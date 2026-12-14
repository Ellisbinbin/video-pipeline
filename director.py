#!/usr/bin/env python3
"""director: AI 导演层 (Phase4 设计+最小原型)。

定位: 导演只产出结构化方案 (storyboard), 引擎只执行 script.yaml。
两者之间隔着本模块的 schema 校验 + 转换 + 人工审核清单:
  导演输入 (主题/受众/时长/画幅/风格/目的)
    -> Planner (本地规则型示例 / 将来接 Gemini/GPT, 见 docs/PHASE4_REPORT.md)
    -> 导演方案 plan.yaml (结构/旁白/分镜/镜头描述/素材需求)
    -> plan_to_script() 转换 -> 现有 validate_script 校验 (不绕过)
    -> 人工审核清单 -> 用户手动 vp.py build (不自动渲染)

约束 (GPT Phase4 限定): 不改底层渲染/缓存; 不自动采购素材 (素材需求
只登记、由人工准备); 无 GUI; 无无人审核全自动 (status 默认"待审核",
qa 只放行"已通过")。
导演层只允许通用画面类型 (title/statement/flow/compare), 不生成
legacy 题材分镜。
"""
import vp_core as C
import vp_review as R
from vp_review import STATUSES, LEGACY_STATUS_ALIAS, REVIEW_TRANSITIONS, normalize_status, validate_transition

SCHEMA_VERSION = 1
ASPECTS = ("9:16", "16:9", "1:1")
MOTIONS = ("none", "fx", "fx2")
ASSET_KINDS = ("image", "video", "audio", "chart", "icon", "other")
# 预计时长估算: Piper 中文约 290 字/分 (SKILL.md 实测口径) + 句间停顿
CHARS_PER_SEC = 290 / 60

# ---- 数据结构定义 (JSON Schema 风格 dict, 供文档/AI 提示词/外部工具引用;
#      实际校验由下方手写函数执行, 不引入 jsonschema 依赖) ----
DIRECTOR_INPUT_SCHEMA = {
    "$id": "video-pipeline/director-input/v1",
    "type": "object",
    "required": ["topic", "audience", "duration_sec", "aspect", "style", "purpose"],
    "properties": {
        "topic": {"type": "string", "description": "主题: 这条视频讲什么"},
        "audience": {"type": "string", "description": "受众: 给谁看"},
        "duration_sec": {"type": "number", "exclusiveMinimum": 0,
                         "description": "目标时长 (秒); 转换时与旁白估算时长对照, 偏差过大在审核清单警告"},
        "aspect": {"type": "string", "enum": list(ASPECTS), "description": "画幅 -> meta.output"},
        "style": {"type": "string", "description": "视觉风格 (自由文本; 含 学术/浅->A-浅底学术, 影院/深/电影->B-深底影院, 图表/扁平->C-扁平图表; 也可用 theme 显式指定)"},
        "purpose": {"type": "string", "description": "表达目的: 看完希望观众知道/感受到/做什么"},
        "series": {"type": "string", "description": "可选: 系列名 -> meta.series (页眉)"},
        "theme": {"type": "string", "description": "可选: 显式主题名, 优先于 style 推断"},
        "motion": {"type": "string", "enum": list(MOTIONS), "default": "none",
                   "description": "可选: 动效模式 -> meta.fx/fx2"},
    },
}

STORYBOARD_SCHEMA = {
    "$id": "video-pipeline/storyboard/v1",
    "type": "object",
    "required": ["input", "structure", "shots"],
    "properties": {
        "schema_version": {"type": "integer", "const": SCHEMA_VERSION},
        "input": DIRECTOR_INPUT_SCHEMA,
        "structure": {
            "type": "array", "minItems": 1, "description": "视频结构: 段落划分",
            "items": {"type": "object", "required": ["section", "goal"],
                      "properties": {"section": {"type": "string"},
                                     "goal": {"type": "string", "description": "本段要达成什么"}}}},
        "shots": {
            "type": "array", "minItems": 1, "description": "分镜列表, 一镜头 = 引擎一句",
            "items": {"type": "object",
                      "required": ["id", "section", "narration", "visual", "shot"],
                      "properties": {
                          "id": {"type": "string", "description": "镜头 id, 唯一, 转换后即句子 id"},
                          "section": {"type": "string", "description": "所属段落, 须在 structure 中"},
                          "narration": {"type": "string", "description": "旁白 -> sentences[].text"},
                          "visual": {"type": "object",
                                     "description": "画面配置, 同 script.yaml visual; type 只允许通用四类"},
                          "shot": {"type": "string", "description": "镜头描述 (给人/AI 看的画面意图, 不进渲染)"},
                          "assets": {"type": "array", "description": "素材需求登记 (只登记不采购)",
                                     "items": {"type": "object", "required": ["kind", "description"],
                                               "properties": {
                                                   "kind": {"type": "string", "enum": list(ASSET_KINDS)},
                                                   "description": {"type": "string"},
                                                   "source": {"type": "string",
                                                              "description": "来源/准备状态, 默认 待人工准备"},
                                                   "path": {"type": "string",
                                                            "description": "本地素材文件路径 (相对项目目录); 无自动搜索/采购"},
                                                   "required": {"type": "boolean", "default": True,
                                                                "description": "必需素材缺失时 REVIEW/QA 拦截; 可选素材写 false"}}}},
                          "source": {"type": "string", "description": "事实来源 -> sentences[].source"},
                          "status": {"type": "string", "enum": list(STATUSES), "default": "待审核",
                                     "description": "plan 里写什么都会被忽略: 转换一律待审核, 只能经 vp.py review 受控操作改状态"},
                      }}},
    },
}

def _req_str(obj, key, where):
    v = obj.get(key)
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"{where}: {key} 必须是非空字符串")
    return v

def validate_director_input(inp):
    """导演输入校验; 不合格抛 ValueError。返回 inp。"""
    if not isinstance(inp, dict):
        raise ValueError("director input 必须是对象")
    for k in ("topic", "audience", "style", "purpose"):
        _req_str(inp, k, "input")
    dur = inp.get("duration_sec")
    if not isinstance(dur, (int, float)) or isinstance(dur, bool) or dur <= 0:
        raise ValueError("input: duration_sec 必须是正数 (秒)")
    if inp.get("aspect") not in ASPECTS:
        raise ValueError(f"input: aspect 须为 {list(ASPECTS)} 之一: {inp.get('aspect')!r}")
    if inp.get("motion", "none") not in MOTIONS:
        raise ValueError(f"input: motion 须为 {list(MOTIONS)} 之一: {inp.get('motion')!r}")
    if "theme" in inp:
        C.resolve_theme({"theme": inp["theme"]})  # 主题名不合法提前报错
    if "series" in inp and not isinstance(inp["series"], str):
        raise ValueError("input: series 必须是字符串")
    return inp

def validate_storyboard(plan):
    """导演方案 (storyboard) 校验; 不合格抛 ValueError (含镜头 id 定位)。返回 plan。"""
    if not isinstance(plan, dict):
        raise ValueError("plan 顶层必须是对象")
    if plan.get("schema_version", SCHEMA_VERSION) != SCHEMA_VERSION:
        raise ValueError(f"plan: schema_version 只支持 {SCHEMA_VERSION}: {plan.get('schema_version')!r}")
    validate_director_input(plan.get("input"))
    structure = plan.get("structure")
    if not isinstance(structure, list) or not structure:
        raise ValueError("plan: structure 必须是非空列表 (视频结构)")
    sections = []
    for i, sec in enumerate(structure):
        if not isinstance(sec, dict):
            raise ValueError(f"structure[{i}] 必须是对象")
        name = _req_str(sec, "section", f"structure[{i}]")
        _req_str(sec, "goal", f"structure[{i}]")
        if name in sections:
            raise ValueError(f"structure: 重复段落名: {name}")
        sections.append(name)
    shots = plan.get("shots")
    if not isinstance(shots, list) or not shots:
        raise ValueError("plan: shots 必须是非空列表 (分镜)")
    seen = set()
    for i, sh in enumerate(shots):
        if not isinstance(sh, dict):
            raise ValueError(f"shots[{i}] 必须是对象")
        sid = sh.get("id")
        if not sid or not isinstance(sid, str):
            raise ValueError(f"shots[{i}] 缺少字符串 id")
        if sid in seen:
            raise ValueError(f"重复镜头 id: {sid}")
        seen.add(sid)
        if sh.get("section") not in sections:
            raise ValueError(f"镜头 {sid}: section {sh.get('section')!r} 不在 structure 段落 {sections} 中")
        _req_str(sh, "narration", f"镜头 {sid}")
        _req_str(sh, "shot", f"镜头 {sid}")
        v = sh.get("visual")
        if not isinstance(v, dict):
            raise ValueError(f"镜头 {sid}: visual 必须是对象")
        vt = v.get("type", "statement")
        if vt not in C.GENERIC_TYPES:
            raise ValueError(f"镜头 {sid}: 导演层只允许通用画面类型 {sorted(C.GENERIC_TYPES)}, "
                             f"得到 {vt!r} (legacy 题材分镜不经导演层生成)")
        if vt == "flow" and not (isinstance(v.get("nodes"), list) and v["nodes"]):
            raise ValueError(f"镜头 {sid}: flow 必须有非空 nodes 列表")
        if vt == "compare":
            for side in ("left", "right"):
                if not isinstance(v.get(side), dict) or "label" not in v[side] or "items" not in v[side]:
                    raise ValueError(f"镜头 {sid}: compare 必须有 {side}.label 与 {side}.items")
        assets = sh.get("assets", [])
        if not isinstance(assets, list):
            raise ValueError(f"镜头 {sid}: assets 必须是列表")
        for j, a in enumerate(assets):
            if not isinstance(a, dict):
                raise ValueError(f"镜头 {sid}: assets[{j}] 必须是对象")
            if a.get("kind") not in ASSET_KINDS:
                raise ValueError(f"镜头 {sid}: assets[{j}].kind 须为 {list(ASSET_KINDS)} 之一: {a.get('kind')!r}")
            _req_str(a, "description", f"镜头 {sid} assets[{j}]")
            if "path" in a and not isinstance(a["path"], str):
                raise ValueError(f"镜头 {sid}: assets[{j}].path 必须是字符串")
            if "required" in a and not isinstance(a["required"], bool):
                raise ValueError(f"镜头 {sid}: assets[{j}].required 必须是布尔值")
        if normalize_status(sh.get("status", "待审核")) not in STATUSES:
            raise ValueError(f"镜头 {sid}: status 须为 {list(STATUSES)} 之一: {sh.get('status')!r}")
    return plan

def estimate_shot_sec(shot):
    """单镜头预计时长 (秒): 旁白字数/语速 + 句间停顿。估算, 非实测。"""
    return len(shot["narration"]) / CHARS_PER_SEC + C.PAUSE_SEC

def estimate_total_sec(plan):
    return sum(estimate_shot_sec(s) for s in plan["shots"])

# 时长偏差容忍带: 2026-12-14 Gemini 三样片预计超目标约 30% 却未触发旧的
# 50% 警告, 故收紧到 15%; 超带时审核清单给出要删/补的旁白字数。
DURATION_TOLERANCE = 0.15

def narration_budget(duration_sec, shot_count):
    """目标时长 -> 旁白总字数预算 (含标点, 与 estimate 同口径)。
    扣掉每镜头句间停顿后按 CHARS_PER_SEC 反推; 返回 (总字数上限, 单镜头均值)。
    给外部 Planner (Gemini/GPT) 写提示词时用, 避免只给秒数、模型不反推字数。"""
    if not isinstance(shot_count, int) or isinstance(shot_count, bool) or shot_count < 1:
        raise ValueError("shot_count 须为正整数")
    speech_sec = duration_sec - shot_count * C.PAUSE_SEC
    total = max(int(speech_sec * CHARS_PER_SEC), 0)
    return total, total // shot_count

def planner_duration_constraints(inp, shot_count=5):
    """给外部 Planner 的时长硬约束文本 (可直接拼进提示词)。"""
    validate_director_input(inp)
    total, per_shot = narration_budget(inp["duration_sec"], shot_count)
    return (f"时长硬约束: 目标 {inp['duration_sec']} 秒, 共 {shot_count} 个镜头。"
            f"旁白按约 {CHARS_PER_SEC:.1f} 字/秒朗读, 全部旁白合计不得超过 {total} 字"
            f"(含标点), 每镜头平均不超过 {per_shot} 字。"
            f"写完后逐镜头数一遍字数, 超了先删减再输出, 不要靠加快语速凑时长。")

# ---- 引擎适配: 方案 -> script.yaml (走现有 validate_script, 不绕过) ----
_STYLE_THEME = [(("影院", "电影", "深底", "深色"), "B-深底影院"),
                (("图表", "扁平"), "C-扁平图表"),
                (("学术", "浅底", "浅色"), "A-浅底学术")]

def theme_for_input(inp):
    if inp.get("theme"):
        return inp["theme"]
    for keys, name in _STYLE_THEME:
        if any(k in inp["style"] for k in keys):
            return name
    return "A-浅底学术"

def plan_to_script(plan):
    """导演方案 -> 引擎 script 文档。先校验方案, 转换后再过 validate_script。"""
    validate_storyboard(plan)
    inp = plan["input"]
    meta = {"title": inp["topic"], "series": inp.get("series", inp["topic"]),
            "theme": theme_for_input(inp), "output": inp["aspect"],
            "director_generated": True}  # qa 据此强制审核日志校验
    motion = inp.get("motion", "none")
    if motion in ("fx", "fx2"):
        meta[motion] = True
    sentences = []
    for sh in plan["shots"]:
        sentences.append({
            "id": sh["id"], "text": sh["narration"], "visual": dict(sh["visual"]),
            "source": sh.get("source", ""), "terms": [],
            "status": "待审核",  # plan 自报状态一律忽略, 防跳步; 只能经 review 操作改
            "shot": sh["shot"], "section": sh["section"],
            # 素材需求契约: 导演 assets -> 引擎 sentences[].assets 同名字段
            "assets": [{"kind": a["kind"], "description": a["description"],
                        "source": a.get("source", "待人工准备"),
                        "path": a.get("path", ""),
                        "required": a.get("required", True)}
                       for a in sh.get("assets", [])],
        })
    from vp_validate import validate_script
    return validate_script({"meta": meta, "sentences": sentences})

def asset_missing(asset, base=None):
    """素材是否缺失: 必需且 (无 path 或 path 文件不存在)。可选素材不算缺失。
    不做任何自动搜索/下载, 只核对人工准备的本地文件。"""
    if not asset.get("required", True):
        return False
    path = asset.get("path", "")
    if not path:
        return True
    from pathlib import Path
    p = Path(path)
    if base and not p.is_absolute():
        p = Path(base) / p
    return not p.exists()

def missing_assets(plan, base=None):
    """[(镜头id, asset)] 必需但缺失的素材清单。"""
    return [(sh["id"], a) for sh in plan["shots"] for a in sh.get("assets", [])
            if asset_missing({**a, "required": a.get("required", True)}, base)]

def review_checklist(plan, base=None):
    """人工审核清单 (文本): 每镜头 id/段落/旁白/画面类型/镜头描述/素材需求/
    预计时长/状态 + 总时长与目标对照。单镜头修改: 改 plan.yaml 对应镜头
    字段后重新 direct 转换即可, 不推翻整片 (引擎缓存按句失效)。"""
    validate_storyboard(plan)
    inp = plan["input"]
    total = estimate_total_sec(plan)
    budget, _ = narration_budget(inp["duration_sec"], len(plan["shots"]))
    chars = sum(len(s["narration"]) for s in plan["shots"])
    ratio = total / inp["duration_sec"]
    if ratio > 1 + DURATION_TOLERANCE:
        duration_note = f"  ⚠ 超目标 {(ratio - 1) * 100:.0f}%, 旁白 {chars} 字 / 预算 {budget} 字, 需删约 {chars - budget} 字或调高目标"
    elif ratio < 1 - DURATION_TOLERANCE:
        duration_note = f"  ⚠ 低于目标 {(1 - ratio) * 100:.0f}%, 旁白 {chars} 字 / 预算 {budget} 字, 可补约 {budget - chars} 字或调低目标"
    else:
        duration_note = f"  (旁白 {chars} 字 / 预算 {budget} 字)"
    lines = [f"审核清单: {inp['topic']} (受众: {inp['audience']}; 目的: {inp['purpose']})",
             f"画幅 {inp['aspect']} / 风格 {inp['style']} / 主题 {theme_for_input(inp)}",
             f"预计总时长 {total:.1f}s / 目标 {inp['duration_sec']}s" + duration_note,
             "-" * 60]
    for sh in plan["shots"]:
        assets = "; ".join(f"{a['kind']}:{a['description']}"
                           f"({a.get('source', '待人工准备')})"
                           + (" ⚠缺失素材" if asset_missing(
                               {**a, "required": a.get("required", True)}, base) else "")
                           for a in sh.get("assets", [])) or "无"
        lines.append(f"[{sh['id']}] {sh['section']} · {sh['visual'].get('type', 'statement')} · "
                     f"预计 {estimate_shot_sec(sh):.1f}s · 状态 待审核"
                     + (f" (plan 自报 {sh['status']} 已忽略)" if normalize_status(sh.get('status','待审核')) != '待审核' else ""))
        lines.append(f"  旁白: {sh['narration']}")
        lines.append(f"  镜头: {sh['shot']}")
        lines.append(f"  素材: {assets}")
    lines.append("-" * 60)
    pending = [s["id"] for s in plan["shots"]]  # 转换后一律待审核
    miss = missing_assets(plan, base)
    lines.append(f"缺失必需素材: {[(i, a['description']) for i, a in miss] or '无'} "
                 f"(人工准备后填 assets.path 指向本地文件; qa 会拦截)")
    lines.append(f"未通过镜头: {pending or '无'} (plan 里改 status 无效; 确认无误后运行 "
                 f"vp.py review <项目目录> --approve 受控通过; qa 校验转换日志)")
    lines.append("正式渲染由人工执行: python3 vp.py build <项目目录> && python3 vp.py qa <项目目录>")
    return "\n".join(lines)

def _shot_hash(shot):
    import hashlib, json
    shot = {k: v for k, v in shot.items() if k != "status"}  # 自报状态不算内容变更
    return hashlib.sha256(json.dumps(shot, ensure_ascii=False, sort_keys=True)
                          .encode("utf-8")).hexdigest()[:16]

def direct(plan_path, outdir=None, check_only=False):
    """CLI 入口: 读方案 -> 校验+转换 (+写 script.yaml 与审核清单)。不自动渲染。
    check_only 时只校验转换, 不写文件。返回 (script 文档, 审核清单文本)。

    变更范围保护: 镜头 id 稳定映射到句子 id; 重转时与
    .director_state.json 记录的镜头哈希比对——方案中未改的镜头保留
    现有 script.yaml 中的句子 (含人工修改), 只更新改过的镜头;
    状态只保留审核日志背书的, 改过的已通过镜头自动转重新审核并记日志。
    无状态文件 (首次转换) 时全量生成, 一律待审核。"""
    import json
    from pathlib import Path
    plan = C.yaml.safe_load(Path(plan_path).read_text(encoding="utf-8"))
    script = plan_to_script(plan)
    checklist = review_checklist(plan, base=outdir)
    if not check_only:
        from datetime import datetime, timezone
        out = Path(outdir); out.mkdir(parents=True, exist_ok=True)
        script_path = out / "script.yaml"
        state = R.load_state(out) or {"shots": {}, "review_log": []}
        log = list(state.get("review_log", []))
        if script_path.exists() and state["shots"]:
            old_doc = C.yaml.safe_load(script_path.read_text(encoding="utf-8"))
            old_sents = {s["id"]: s for s in old_doc["sentences"]}
            replayed, _ = R.replay_statuses(old_doc, log)
            now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
            merged = []
            for sh, sent in zip(plan["shots"], script["sentences"]):
                sid = sh["id"]
                if state["shots"].get(sid) == _shot_hash(sh) and sid in old_sents:
                    kept = dict(old_sents[sid])  # 未改镜头: 保留人工修改
                    # 状态只保留日志背书的; 无记录的已通过降回重放状态
                    kept["status"] = replayed.get(sid, "待审核")
                    merged.append(kept)
                else:
                    prev = replayed.get(sid, "待审核")
                    if sid in old_sents and prev == "已通过":
                        sent["status"] = "重新审核"  # 内容变更使已通过失效
                        log.append({"time": now, "action": "rereview",
                                    "shot_id": sid, "from": prev, "to": "重新审核"})
                    elif sid in old_sents and prev == "重新审核":
                        sent["status"] = "已修改"
                        log.append({"time": now, "action": "modified",
                                    "shot_id": sid, "from": prev, "to": "已修改"})
                    elif sid in old_sents and prev == "已修改":
                        sent["status"] = "已修改"
                    merged.append(sent)
            script = dict(script, sentences=merged)
            from vp_validate import validate_script
            validate_script(script)
        script_path.write_text(
            C.yaml.safe_dump(script, allow_unicode=True, sort_keys=False), encoding="utf-8")
        (out / "REVIEW.md").write_text(checklist + "\n", encoding="utf-8")
        R.save_state(out, {"shots": {sh["id"]: _shot_hash(sh) for sh in plan["shots"]},
                           "review_log": log})
    return script, checklist

# ---- AI 调用接口抽象层 (只定义接口 + 本地规则型示例, 不接真实外部 API) ----
class PlannerError(Exception):
    """Planner 统一错误。kind: invalid_input(输入不合格) / invalid_output
    (输出过不了 schema) / transient(限流/超时等可重试) / permanent(不可重试)。
    retryable 由 kind 决定: 只有 transient 与 invalid_output 可重试。"""
    def __init__(self, message, kind="permanent"):
        super().__init__(message)
        self.kind = kind
        self.retryable = kind in ("transient", "invalid_output")

def run_planner(planner, inp, max_retries=2, sleep_fn=None):
    """Planner 调用约定 (接口层, 不接真实 API):
    - 先校验输入, 不合格抛 PlannerError(invalid_input), 不重试、不调用 planner;
    - 输出必须 schema_version 与本模块一致且过 validate_storyboard,
      否则 PlannerError(invalid_output);
    - retryable 错误最多重试 max_retries 次 (总尝试 max_retries+1),
      间隔由 sleep_fn(attempt) 决定 (默认不等待; 接真实 API 时传退避函数);
    - planner 抛出的其他异常包装为 PlannerError(permanent), 不重试。"""
    try:
        validate_director_input(inp)
    except ValueError as e:
        raise PlannerError(str(e), kind="invalid_input") from e
    attempt = 0
    while True:
        try:
            plan = planner.plan(inp)
            if not isinstance(plan, dict) or plan.get("schema_version") != SCHEMA_VERSION:
                raise PlannerError(
                    f"planner 输出 schema_version 须为 {SCHEMA_VERSION}: "
                    f"{plan.get('schema_version') if isinstance(plan, dict) else type(plan).__name__}",
                    kind="invalid_output")
            return validate_storyboard(plan)
        except PlannerError as e:
            if not e.retryable or attempt >= max_retries:
                raise
        except ValueError as e:  # 输出 schema 校验失败
            if attempt >= max_retries:
                raise PlannerError(str(e), kind="invalid_output") from e
        except Exception as e:
            raise PlannerError(f"{type(e).__name__}: {e}", kind="permanent") from e
        attempt += 1
        if sleep_fn:
            sleep_fn(attempt)

class Planner:
    """导演规划器接口: 导演输入 -> 导演方案 (storyboard dict)。
    实现方必须返回能通过 validate_storyboard 的方案; 不得直接写
    script.yaml 或触发渲染/采购——转换与审核仍走 plan_to_script +
    review_checklist + 人工 build。

    接 Gemini/GPT 的方式 (将来, 需用户批准费用与密钥):
      class GeminiPlanner(Planner):
          def plan(self, inp):
              prompt = 用 DIRECTOR_INPUT_SCHEMA/STORYBOARD_SCHEMA 约束
                       模型只输出 JSON (response_mime_type=application/json
                       或 GPT response_format json_schema)
              data = 调用 API 后 json.loads
              return validate_storyboard(data)  # 不合格抛错, 不静默修复
    密钥走环境变量/安全存储, 不进仓库; 调用前须经用户确认预算。
    """
    name = "planner"
    schema_version = SCHEMA_VERSION
    input_schema_id = DIRECTOR_INPUT_SCHEMA["$id"]
    storyboard_schema_id = STORYBOARD_SCHEMA["$id"]
    def plan(self, inp):
        raise NotImplementedError

class TemplatePlanner(Planner):
    """本地规则型示例实现: 按固定结构骨架 (开场/展开/对比/收束) 用
    输入字段填充模板旁白。零费用、离线、确定性; 产出的是骨架方案,
    旁白为占位文案, 必须人工改写并经 vp.py review --approve 审核后才能交付。"""
    name = "template-local"
    def plan(self, inp):
        validate_director_input(inp)
        t, aud, pur = inp["topic"], inp["audience"], inp["purpose"]
        shots = [
            {"id": "S001", "section": "开场",
             "narration": f"今天聊聊{t}，这是给{aud}的一条视频。",
             "visual": {"type": "title", "heading": t, "sub": pur},
             "shot": "标题大字开场点题", "assets": []},
            {"id": "S002", "section": "展开",
             "narration": f"先说清{t}到底是什么，再说它为什么重要。",
             "visual": {"type": "statement", "kicker": "核心观点",
                        "heading": f"{t}是什么", "sub": "（人工补充一句话定义）"},
             "shot": "陈述句大字 + 解释小字", "assets": []},
            {"id": "S003", "section": "展开",
             "narration": "理解它可以分三步：先看现象，再找原因，最后看结论。",
             "visual": {"type": "flow", "heading": "三步理解",
                        "nodes": ["看现象", "找原因", "看结论"]},
             "shot": "流程节点依次点亮", "assets": []},
            {"id": "S004", "section": "对比",
             "narration": "把两种看法放在一起对照，差别就清楚了。",
             "visual": {"type": "compare", "heading": "两种看法",
                        "left": {"label": "看法甲", "items": ["（人工填写）"]},
                        "right": {"label": "看法乙", "items": ["（人工填写）"]}},
             "shot": "左右两栏对照", "assets": []},
            {"id": "S005", "section": "收束",
             "narration": f"记住这一点，{pur}。",
             "visual": {"type": "statement", "kicker": "收束",
                        "heading": pur, "sub": ""},
             "shot": "收束句定格", "assets": []},
        ]
        return validate_storyboard({
            "schema_version": SCHEMA_VERSION, "input": dict(inp),
            "structure": [{"section": "开场", "goal": "点题并说明受众"},
                          {"section": "展开", "goal": "定义与分步讲解"},
                          {"section": "对比", "goal": "对照两种看法"},
                          {"section": "收束", "goal": "落到表达目的"}],
            "shots": shots})
