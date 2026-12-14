"""vp_review: 受控审核状态转换与转换日志校验 (Phase4c)。

防跳步原则: 审核状态不能由 plan 输入自报, 也不能手改 script.yaml
最终状态蒙混。导演生成项目 (meta.director_generated 或存在
.director_state.json) 的每个镜头状态必须能由 .director_state.json
里的 review_log 从初始「待审核」按合法转换规则重放得到; 无记录的
「已通过」、删日志、伪造最终状态、非法跳步一律不放行。

状态只能由受控审核操作产生: vp.py review <项目> --approve/--reject/
--modified/--rereview, 每次转换追加日志 (时间/操作/镜头id/from/to)。

旧项目兼容: 非导演生成且无状态文件的项目 (如 examples/demo 的
已核) 无转换日志可查, 按旧规则只看最终状态 (已通过/已核放行)。
导演项目删掉状态文件也逃不掉: meta.director_generated 标记仍在,
无日志即拦截。

边界说明: 日志是明文 JSON, 本机制防自报/跳步/误删, 不防蓄意伪造
整条合法日志链 (那需要签名密钥, 超出本阶段范围)。
"""
import json
from datetime import datetime, timezone
from pathlib import Path

STATUSES = ("待审核", "已通过", "已修改", "重新审核")
LEGACY_STATUS_ALIAS = {"待核": "待审核", "已核": "已通过"}
REVIEW_TRANSITIONS = {
    "待审核": ("已通过", "已修改"),
    "已通过": ("已修改", "重新审核"),
    "已修改": ("重新审核", "待审核"),
    "重新审核": ("已通过", "已修改"),
}
# 受控审核操作 -> 目标状态
ACTIONS = {"approve": "已通过", "reject": "已修改",
           "modified": "已修改", "rereview": "重新审核"}
INITIAL_STATUS = "待审核"
STATE_NAME = ".director_state.json"

def normalize_status(status):
    return LEGACY_STATUS_ALIAS.get(status, status)

def validate_transition(old, new):
    old, new = normalize_status(old), normalize_status(new)
    if old not in STATUSES or new not in STATUSES:
        raise ValueError(f"未知审核状态: {old!r} -> {new!r}")
    if old != new and new not in REVIEW_TRANSITIONS[old]:
        raise ValueError(f"非法审核状态转换: {old} -> {new}; "
                         f"{old} 只能转到 {list(REVIEW_TRANSITIONS[old])}")
    return new

def load_state(proj):
    """读 .director_state.json, 归一为 {version, shots, review_log}。
    旧格式 (纯 {镜头id: 哈希}) 兼容读入, review_log 为空。无文件返回 None。"""
    p = Path(proj) / STATE_NAME
    if not p.exists():
        return None
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "shots" in data:
        return {"version": data.get("version", 2),
                "shots": data.get("shots", {}),
                "review_log": data.get("review_log", [])}
    return {"version": 1, "shots": data if isinstance(data, dict) else {},
            "review_log": []}

def save_state(proj, state):
    p = Path(proj) / STATE_NAME
    p.write_text(json.dumps({"version": 2, "shots": state.get("shots", {}),
                             "review_log": state.get("review_log", [])},
                            ensure_ascii=False, indent=1), encoding="utf-8")

def is_director_project(doc, proj):
    return bool(doc.get("meta", {}).get("director_generated")) \
        or (Path(proj) / STATE_NAME).exists()

def replay_statuses(doc, log):
    """按日志重放每句状态。返回 (replayed dict, problems list)。"""
    ids = [s["id"] for s in doc["sentences"]]
    replayed = {sid: INITIAL_STATUS for sid in ids}
    problems = []
    if not isinstance(log, list):
        return replayed, ["review_log 不是列表"]
    for i, e in enumerate(log):
        if not isinstance(e, dict) or not all(
                k in e for k in ("time", "action", "shot_id", "from", "to")):
            problems.append(f"日志[{i}] 记录不完整 (须含 time/action/shot_id/from/to): {e!r}")
            continue
        sid = e["shot_id"]
        if sid not in replayed:
            continue  # 已删除镜头的历史记录, 不影响现存镜头
        if e["action"] not in ACTIONS or ACTIONS[e["action"]] != normalize_status(e["to"]):
            problems.append(f"日志[{i}] 操作与目标状态不符: {e['action']} -> {e['to']}")
            continue
        if normalize_status(e["from"]) != replayed[sid]:
            problems.append(f"镜头 {sid}: 日志[{i}] 起点 {e['from']} 与重放状态 "
                            f"{replayed[sid]} 不符 (疑删日志/跳步)")
            continue
        try:
            replayed[sid] = validate_transition(e["from"], e["to"])
        except ValueError as ex:
            problems.append(f"镜头 {sid}: 日志[{i}] {ex}")
    return replayed, problems

def review_log_problems(doc, proj):
    """qa 用: 导演项目校验转换日志; 旧项目返回 [] (按最终状态兼容)。"""
    if not is_director_project(doc, proj):
        return []
    state = load_state(proj)
    if state is None:
        return ["导演生成项目缺失 .director_state.json 审核日志, 无记录的已通过不放行"]
    replayed, problems = replay_statuses(doc, state["review_log"])
    for s in doc["sentences"]:
        final = normalize_status(s.get("status", ""))
        if final not in STATUSES:
            problems.append(f"句 {s['id']}: status 不合法: {s.get('status')!r}")
        elif replayed[s["id"]] != final:
            problems.append(f"句 {s['id']}: 最终状态 {final} 与日志重放 "
                            f"{replayed[s['id']]} 不符 (无转换记录/伪造最终状态)")
    return problems

def review(proj, action, shot_ids=None):
    """受控审核操作: 校验转换合法后改 script.yaml 状态并追加日志。
    shot_ids 为空 = 全部镜头。任一镜头转换非法则整体不写。返回日志条目列表。"""
    import vp_core as C
    from vp_validate import validate_script
    if action not in ACTIONS:
        raise ValueError(f"未知审核操作: {action!r}; 可用 {sorted(ACTIONS)}")
    proj = Path(proj)
    doc = validate_script(C.yaml.safe_load(
        (proj / "script.yaml").read_text(encoding="utf-8")))
    target = ACTIONS[action]
    targets = [s for s in doc["sentences"]
               if shot_ids is None or s["id"] in shot_ids]
    if shot_ids is not None:
        missing = set(shot_ids) - {s["id"] for s in doc["sentences"]}
        if missing:
            raise ValueError(f"镜头 id 不存在: {sorted(missing)}")
    # 先全部校验 (含日志重放一致性, 防在伪造状态上继续转换), 再写
    if not is_director_project(doc, proj):
        raise ValueError("非导演生成项目无审核日志机制: qa 按旧规则看最终状态; "
                         "要用受控审核, 请经 vp.py direct 生成, 或在 meta 加 "
                         "director_generated: true 且各句 status 从待审核起步")
    state = load_state(proj) or {"shots": {}, "review_log": []}
    problems = review_log_problems(doc, proj)
    if problems:
        raise ValueError("现有审核状态与日志不一致, 拒绝在此基础上转换 "
                         "(导演项目请先重新 direct 转换重置无日志状态): "
                         + "; ".join(problems))
    entries = []
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    for s in targets:
        old = normalize_status(s.get("status", INITIAL_STATUS))
        validate_transition(old, target)  # 非法跳步直接抛错, 不写任何文件
        entries.append({"time": now, "action": action, "shot_id": s["id"],
                        "from": old, "to": target})
    for s in targets:
        s["status"] = target
    doc["meta"]["director_generated"] = True
    (proj / "script.yaml").write_text(
        C.yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    state["review_log"] = state.get("review_log", []) + entries
    save_state(proj, state)
    return entries
