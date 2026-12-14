"""vp_validate: script.yaml 前置校验 (Phase3 从 vp.py 拆出)。"""
import vp_core as C

def validate_script(doc):
    """轻量前置校验; 不合格抛 ValueError (含句 id 定位)。返回 doc。"""
    if not isinstance(doc, dict): raise ValueError("script.yaml 顶层必须是对象")
    meta = doc.get("meta")
    if not isinstance(meta, dict): raise ValueError("meta 必须是对象")
    C.resolve_theme(meta)  # 主题名/自定义色值不合法提前报错
    C.output_spec(meta)  # 画幅配置不合法提前报错
    sents = doc.get("sentences")
    if not isinstance(sents, list) or not sents:
        raise ValueError("sentences 必须是非空列表")
    seen = set()
    for i, s in enumerate(sents):
        if not isinstance(s, dict): raise ValueError(f"sentences[{i}] 必须是对象")
        sid = s.get("id")
        if not sid or not isinstance(sid, str):
            raise ValueError(f"sentences[{i}] 缺少字符串 id")
        if sid in seen: raise ValueError(f"重复 id: {sid}")
        seen.add(sid)
        if not isinstance(s.get("text"), str) or not s["text"].strip():
            raise ValueError(f"句 {sid}: text 必须是非空字符串")
        v = s.get("visual", {"type": "statement"})
        if not isinstance(v, dict): raise ValueError(f"句 {sid}: visual 必须是对象")
        vt = v.get("type", "statement")
        if vt not in C.GENERIC_TYPES and vt not in C.legacy_types():
            raise ValueError(f"句 {sid}: 未知 visual.type: {vt!r}; 通用: {sorted(C.GENERIC_TYPES)}, 遗留: {sorted(C.legacy_types())}")
        if vt == "flow" and not (isinstance(v.get("nodes"), list) and v["nodes"]):
            raise ValueError(f"句 {sid}: flow 必须有非空 nodes 列表")
        assets = s.get("assets", [])
        if not isinstance(assets, list) or any(
                not isinstance(a, dict) or "kind" not in a or "description" not in a
                for a in assets):
            raise ValueError(f"句 {sid}: assets 必须是含 kind/description 的对象列表")
        if vt == "compare":
            for side in ("left", "right"):
                if not isinstance(v.get(side), dict) or "label" not in v[side] or "items" not in v[side]:
                    raise ValueError(f"句 {sid}: compare 必须有 {side}.label 与 {side}.items")
    return doc
