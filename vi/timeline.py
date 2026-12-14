"""视频时间轴解耦 (Phase 5 / G5): 旁白段落、镜头、时间轴三对象独立。

旧模型一镜头=一句旁白, 无法表达: 一段旁白配多镜头、空镜/插入镜头、
无旁白镜头、多段旁白共用一镜头。本模块只做数据模型+校验+转换,
不渲染、不改现有 director/script 流程。

时间单位秒 (float)。映射为多对多: Shot.narration_ids 引用旁白段;
空镜 = narration_ids 为空, 合法。素材以 id 登记在 Timeline.assets,
Shot.asset_ids 引用; 素材缺失的拦截在 video_checks。
"""
import re
from dataclasses import dataclass, field, asdict

CHARS_PER_SEC = 290 / 60  # Piper 中文实测口径, 同 director.py
EPS = 1e-6
_CLAUSE_RE = re.compile(r"[^。；;！？!?]+[。；;！？!?]?")


@dataclass
class NarrationSegment:
    id: str
    text: str
    start: float
    end: float

    @property
    def duration(self):
        return self.end - self.start


@dataclass
class Shot:
    id: str
    start: float
    end: float
    visual: dict = field(default_factory=dict)
    description: str = ""        # 旧字段: 镜头描述, 兼容保留
    narration_ids: list = field(default_factory=list)  # 空 = 空镜/无旁白
    asset_ids: list = field(default_factory=list)
    # P1-01 语义隔离: 三者不得混用。production_note 是内部制作备注,
    # 绝不进字幕; subtitle_text=None 表示沿用旁白/旧 visual.subtitle,
    # ="" 表示显式无字幕 (不烧录)。
    visual_intent: str = ""      # 镜头想表达的真实画面
    production_note: str = ""    # 内部备注, 永不出现在成片
    subtitle_text: object = None
    visual_task: str = ""        # P1-04: 建立环境/补充信息/情绪表达等
    allow_repeat: bool = False   # P1-04: 有意重复相邻画面时豁免警告

    @property
    def duration(self):
        return self.end - self.start


@dataclass
class Timeline:
    narrations: list = field(default_factory=list)
    shots: list = field(default_factory=list)
    assets: dict = field(default_factory=dict)  # id -> {kind,path,required,description}
    title: str = ""

    @property
    def duration(self):
        ends = [x.end for x in self.narrations + self.shots]
        return max(ends) if ends else 0.0

    def narration_map(self):
        """旁白 id -> 覆盖它的镜头 id 列表 (多对多的一侧)。"""
        m = {n.id: [] for n in self.narrations}
        for s in self.shots:
            for nid in s.narration_ids:
                if nid in m:
                    m[nid].append(s.id)
        return m

    def to_dict(self):
        return {"title": self.title, "duration": round(self.duration, 3),
                "narrations": [asdict(n) for n in self.narrations],
                "shots": [asdict(s) for s in self.shots],
                "assets": self.assets}


def _issue(level, code, message, ref=""):
    return {"level": level, "code": code, "message": message, "ref": ref}


def _check_track(items, track, issues):
    seen = set()
    for x in items:
        if x.id in seen:
            issues.append(_issue("hard", "duplicate_id",
                                 f"{track} id 重复: {x.id}", x.id))
        seen.add(x.id)
        if x.start < -EPS:
            issues.append(_issue("hard", "negative_start",
                                 f"{track} {x.id} 起始为负", x.id))
        if x.end <= x.start + EPS:
            issues.append(_issue("hard", "non_positive_duration",
                                 f"{track} {x.id} 时长非正", x.id))
    ordered = sorted(items, key=lambda x: x.start)
    for a, b in zip(ordered, ordered[1:]):
        if b.start < a.end - EPS:
            issues.append(_issue("hard", "overlap",
                                 f"{track} {a.id} 与 {b.id} 时间重叠", b.id))


def effective_subtitle(tl, shot):
    """成片字幕的唯一来源: subtitle_text > 旧 visual.subtitle > 旁白。
    production_note / description 永不参与 (P1-01)。"""
    if shot.subtitle_text is not None:
        return shot.subtitle_text
    if "subtitle" in (shot.visual or {}):
        return shot.visual.get("subtitle") or ""
    texts = {n.id: n.text for n in tl.narrations}
    return "".join(texts.get(i, "") for i in shot.narration_ids)


def is_explicit_solid(shot):
    """纯色镜头须显式配置: visual.kind="solid" 或显式给了 color。"""
    v = shot.visual or {}
    return v.get("kind") == "solid" or bool(v.get("color"))


def check_shot_semantics(tl, asset_exists=None):
    """P1-01: 镜头语义与实际画面一致性。要求真实画面 (有 visual_intent
    或旧 description) 却无可用素材、又非显式纯色 -> hard, 不许拿
    纯色块伪装空镜。无意图的抽象镜头不在此拦截 (渲染层另行把关)。"""
    import os
    exists = asset_exists or os.path.exists
    issues = []
    for s in tl.shots:
        # 仅显式 visual_intent / 素材型 kind 视为"要求真实画面";
        # 旧 description 与程序化模板 (visual.type) 不误拦。
        intent = (s.visual_intent or "").strip()
        if not intent and (s.visual or {}).get("kind") in ("image", "video", "scene"):
            intent = (s.description or "真实画面").strip()
        note = (s.production_note or "").strip()
        sub = effective_subtitle(tl, s)
        if note and note in sub and s.subtitle_text is None \
                and "subtitle" not in (s.visual or {}):
            issues.append(_issue("hard", "production_note_in_subtitle",
                                 f"镜头 {s.id} 内部制作备注混入字幕", s.id))
        if is_explicit_solid(s):
            continue
        usable = [aid for aid in s.asset_ids
                  if (tl.assets.get(aid) or {}).get("path")
                  and exists(tl.assets[aid]["path"])]
        if intent and not usable:
            issues.append(_issue(
                "hard", "missing_visual_asset",
                f"镜头 {s.id} 要求真实画面「{intent[:30]}」但无可用素材, "
                "拒绝以纯色伪装; 请补素材或显式配置纯色", s.id))
    return issues


def validate_timeline(tl):
    """结构校验, 返回 issue 列表 (hard/advisory)。空镜合法, 不报错。"""
    issues = []
    if not tl.shots:
        issues.append(_issue("hard", "no_shots", "时间轴没有镜头"))
    _check_track(tl.narrations, "旁白", issues)
    _check_track(tl.shots, "镜头", issues)
    nids = {n.id for n in tl.narrations}
    for n in tl.narrations:
        if not n.text.strip():
            issues.append(_issue("hard", "empty_narration",
                                 f"旁白 {n.id} 文本为空", n.id))
    for s in tl.shots:
        for nid in s.narration_ids:
            if nid not in nids:
                issues.append(_issue("hard", "unknown_narration_ref",
                                     f"镜头 {s.id} 引用不存在的旁白 {nid}", s.id))
        for aid in s.asset_ids:
            if aid not in tl.assets:
                issues.append(_issue("hard", "unknown_asset_ref",
                                     f"镜头 {s.id} 引用未登记素材 {aid}", s.id))
    for nid, sids in tl.narration_map().items():
        if not sids:
            issues.append(_issue("advisory", "narration_without_shot",
                                 f"旁白 {nid} 没有镜头覆盖 (纯音频段)", nid))
    return issues


def estimate_duration(text):
    return max(len(text.strip()) / CHARS_PER_SEC, 0.5)


def split_clauses(text):
    """按句末标点切分句, 供一段旁白拆多镜头。"""
    parts = [p.strip() for p in _CLAUSE_RE.findall(text) if p.strip()]
    return parts or [text.strip()]


def _register_assets(tl, assets, counter):
    ids = []
    for a in assets or []:
        counter[0] += 1
        aid = f"A{counter[0]:03d}"
        tl.assets[aid] = {"kind": a.get("kind", "other"),
                          "path": a.get("path", "") or "",
                          "required": bool(a.get("required", False)),
                          "description": a.get("description", "")}
        ids.append(aid)
    return ids


def _build(items, title, split_shots):
    """items: [{id, narration, visual, description, assets}] -> Timeline。
    split_shots=True 时按分句把一段旁白拆成多镜头 (时长按字数比例)。"""
    tl = Timeline(title=title)
    counter = [0]
    t = 0.0
    for it in items:
        dur = estimate_duration(it["narration"])
        tl.narrations.append(NarrationSegment(it["id"], it["narration"], t, t + dur))
        asset_ids = _register_assets(tl, it.get("assets"), counter)
        clauses = split_clauses(it["narration"]) if split_shots else [it["narration"]]
        total = sum(len(c) for c in clauses) or 1
        ct = t
        for i, clause in enumerate(clauses):
            cdur = dur * len(clause) / total
            sid = it["id"] if len(clauses) == 1 else f"{it['id']}.{i + 1}"
            tl.shots.append(Shot(
                sid, ct, ct + cdur, visual=dict(it.get("visual") or {}),
                description=it.get("description", ""),
                narration_ids=[it["id"]], asset_ids=list(asset_ids),
                visual_intent=it.get("visual_intent", ""),
                production_note=it.get("production_note", ""),
                visual_task=it.get("visual_task", "")))
            ct += cdur
        t += dur
    return tl


def plan_to_timeline(plan, split_shots=True):
    """director plan.yaml (dict) -> Timeline。"""
    items = [{"id": s["id"], "narration": s["narration"],
              "visual": s.get("visual"), "description": s.get("shot", ""),
              "visual_intent": s.get("visual_intent", ""),
              "production_note": s.get("production_note", ""),
              "visual_task": s.get("visual_task", ""),
              "assets": s.get("assets")} for s in plan.get("shots", [])]
    return _build(items, (plan.get("input") or {}).get("topic", ""), split_shots)


def script_to_timeline(script, split_shots=True):
    """script.yaml (dict) -> Timeline。"""
    items = [{"id": s["id"], "narration": s["text"],
              "visual": s.get("visual"), "description": s.get("shot", ""),
              "visual_intent": s.get("visual_intent", ""),
              "production_note": s.get("production_note", ""),
              "visual_task": s.get("visual_task", ""),
              "assets": s.get("assets")} for s in script.get("sentences", [])]
    return _build(items, (script.get("meta") or {}).get("title", ""), split_shots)
