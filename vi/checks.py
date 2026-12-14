"""平面硬约束检查 (G3): 机器可验的客观错误直接拦截, 专业建议引用知识卡。

issue: {level: hard|advisory|unknown, code, layer_id, message, card_id,
        category, status}
hard = 信息准确/溢出/对比度不达标/日期非法; advisory = 专业建议;
unknown = 无法机器判定 (如文字压图片), 不得冒充通过, 须人工复核。

溢出分两类 (category): geometry=图层几何框越界; typography=按字宽
估算的排版溢出。字宽估算为近似度量 (CJK 全角=1em, 其余可打印
字符≈0.55em), 不是真实字体度量; 字体缺失/回退时实际宽度会漂移,
以 advisory 明示降级, 不假装精确。

对比度按 WCAG 2.1 AA: 正文 ≥4.5:1, 大字 (≥24px) ≥3:1。三态:
PASS (达标) / FAIL (不达标, hard) / UNKNOWN (文字压形状或图片、
颜色无法解析, 底色不可知)。contrast_check() 给出逐层三态明细,
check_document() 只把 FAIL/UNKNOWN 转成 issue。
"""
import re
import unicodedata
from datetime import date

from .schemas import Layer

_DATE_RE = re.compile(r"(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?")

WCAG_STANDARD = "WCAG 2.1 AA"
WCAG_THRESHOLDS = {"normal_text": 4.5, "large_text": 3.0, "large_text_min_px": 24}
LINE_HEIGHT = 1.4  # 与 render.py 行高一致
_GENERIC_FONTS = {"serif", "sans-serif", "monospace", "cursive", "fantasy",
                  "system-ui"}


def _rgb(color):
    c = (color or "").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return None
    try:
        return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return None


def contrast_ratio(fg, bg):
    """WCAG 2.1 对比度, 无法解析颜色返回 None。"""
    def lum(rgb):
        def f(v):
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        r, g, b = (f(v) for v in rgb)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    a, b = _rgb(fg), _rgb(bg)
    if a is None or b is None:
        return None
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def char_width_em(ch):
    """单字估算字宽 (em): CJK 全角=1, 组合字符=0, 其余≈0.55。"""
    if unicodedata.combining(ch):
        return 0.0
    return 1.0 if unicodedata.east_asian_width(ch) in ("W", "F") else 0.55


def estimate_text_width(text, font_size):
    """估算单行文本宽度 (px); 多行取最宽行。近似值, 非真实字体度量。"""
    size = font_size or 16
    return max((sum(char_width_em(c) for c in line) * size
                for line in str(text).split("\n")), default=0.0)


def estimate_text_height(text, font_size):
    size = font_size or 16
    return len(str(text).split("\n")) * size * LINE_HEIGHT


def _issue(level, code, layer_id, message, card_id="", category="", status=""):
    return {"level": level, "code": code, "layer_id": layer_id,
            "message": message, "card_id": card_id,
            "category": category, "status": status}


def _layers(doc):
    return [l if isinstance(l, Layer) else Layer.from_dict(l) for l in doc.layers]


def _text_bbox(layer):
    size = layer.font_size or 16
    w = layer.w or estimate_text_width(layer.text, size)
    h = layer.h or estimate_text_height(layer.text, size)
    return layer.x, layer.y, w, h


def _overlaps(a, b):
    return (a[0] < b[0] + b[2] and b[0] < a[0] + a[2]
            and a[1] < b[1] + b[3] and b[1] < a[1] + a[3])


def contrast_check(doc):
    """逐文字层对比度三态明细。

    返回 [{layer_id, status: PASS|FAIL|UNKNOWN, ratio, threshold,
           standard, background, reason}]。文字下方 (渲染顺序在前)
    有形状/图片图层与之重叠时底色不可知 → UNKNOWN, 不冒充通过。
    """
    doc.validate()
    layers = _layers(doc)
    order = sorted((l for l in layers if l.type != "group"),
                   key=lambda l: l.z)  # 与 render 绘制顺序一致 (稳定排序)
    bg = doc.canvas.get("background", "#ffffff")
    results = []
    for idx, layer in enumerate(order):
        if layer.type != "text":
            continue
        size = layer.font_size or 16
        need = (WCAG_THRESHOLDS["large_text"]
                if size >= WCAG_THRESHOLDS["large_text_min_px"]
                else WCAG_THRESHOLDS["normal_text"])
        entry = {"layer_id": layer.id, "status": "UNKNOWN", "ratio": None,
                 "threshold": need, "standard": WCAG_STANDARD,
                 "background": "canvas", "reason": ""}
        bbox = _text_bbox(layer)
        under = [u for u in order[:idx] if u.type in ("shape", "image")
                 and u.w and u.h
                 and _overlaps(bbox, (u.x, u.y, u.w, u.h))]
        if under:
            top = under[-1]
            entry["background"] = f"{top.type}:{top.id}"
            entry["reason"] = (f"文字压在{top.type}图层 {top.id} 上, "
                               "实际底色不可知, 须人工复核")
        else:
            ratio = contrast_ratio(layer.color or "#000000", bg)
            if ratio is None:
                entry["reason"] = "文字色或画布底色无法解析, 须人工复核"
            else:
                entry["ratio"] = round(ratio, 2)
                entry["status"] = "PASS" if ratio >= need else "FAIL"
                entry["reason"] = (f"对比度 {ratio:.2f} vs {WCAG_STANDARD} "
                                   f"阈值 {need}")
        results.append(entry)
    return results


def _font_fallback_issue(layer, available_fonts):
    """字体缺失/未指定时的降级说明 (advisory), 无问题返回 None。"""
    family = (layer.font_family or "").strip()
    if not family:
        return _issue("advisory", "font_fallback", layer.id,
                      f"图层 {layer.id} 未指定字体, 渲染回退 sans-serif; "
                      "字宽为通用估算, 实际宽度可能漂移", "type-hierarchy")
    if available_fonts is not None:
        first = family.split(",")[0].strip().strip("'\"")
        if first.lower() not in _GENERIC_FONTS and first not in available_fonts:
            return _issue("advisory", "font_fallback", layer.id,
                          f"图层 {layer.id} 字体 {first} 不在可用字体集, "
                          "将回退到字体栈后续字体; 字宽估算可能漂移",
                          "type-hierarchy")
    return None


def check_document(doc, required_texts=(), available_fonts=None):
    doc.validate()
    layers = _layers(doc)
    cw, ch = doc.canvas["w"], doc.canvas["h"]
    issues = []
    all_text = "\n".join(l.text for l in layers if l.type == "text")
    for req in required_texts:
        if req not in all_text:
            issues.append(_issue("hard", "missing_text", "",
                                 f"必需文字缺失: {req}", "information-accuracy"))
    for l in layers:
        if l.type == "group":
            continue
        if l.x < 0 or l.y < 0 or (l.w and l.x + l.w > cw) or (l.h and l.y + l.h > ch):
            issues.append(_issue("hard", "overflow", l.id,
                                 f"图层 {l.id} 几何框溢出画布 "
                                 f"({l.x},{l.y},{l.w}x{l.h} / {cw}x{ch})",
                                 "grid-system", category="geometry"))
        if l.type != "text":
            continue
        for m in _DATE_RE.finditer(l.text):
            try:
                date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                issues.append(_issue("hard", "bad_date", l.id,
                                     f"图层 {l.id} 日期非法: {m.group(0)}",
                                     "information-accuracy"))
        size = l.font_size or 16
        est_w = estimate_text_width(l.text, size)
        est_h = estimate_text_height(l.text, size)
        reasons = []
        if l.w and est_w > l.w:
            reasons.append(f"估算字宽 {est_w:.0f}px 超图层宽 {l.w}px")
        if l.x + est_w > cw:
            reasons.append(f"估算字宽 {est_w:.0f}px 自 x={l.x} 溢出画布宽 {cw}")
        if l.h and est_h > l.h:
            reasons.append(f"估算文本高 {est_h:.0f}px 超图层高 {l.h}px")
        if l.y + est_h > ch:
            reasons.append(f"估算文本高 {est_h:.0f}px 自 y={l.y} 溢出画布高 {ch}")
        if reasons:
            issues.append(_issue("hard", "text_overflow", l.id,
                                 f"图层 {l.id} 排版溢出: " + "; ".join(reasons)
                                 + " (字宽为估算值)", "grid-system",
                                 category="typography"))
        if size < 12:
            issues.append(_issue("advisory", "small_text", l.id,
                                 f"图层 {l.id} 字号 {size} 偏小, 移动端可读性差",
                                 "type-hierarchy"))
        fallback = _font_fallback_issue(l, available_fonts)
        if fallback:
            issues.append(fallback)
    for entry in contrast_check(doc):
        if entry["status"] == "FAIL":
            issues.append(_issue("hard", "contrast", entry["layer_id"],
                                 f"图层 {entry['layer_id']} {entry['reason']}",
                                 "color-contrast", status="FAIL"))
        elif entry["status"] == "UNKNOWN":
            issues.append(_issue("unknown", "contrast_unknown",
                                 entry["layer_id"],
                                 f"图层 {entry['layer_id']} 对比度 UNKNOWN "
                                 f"({WCAG_STANDARD} 阈值 {entry['threshold']}): "
                                 f"{entry['reason']}",
                                 "color-contrast", status="UNKNOWN"))
    return issues


def hard_issues(issues):
    return [i for i in issues if i["level"] == "hard"]


def unknown_issues(issues):
    """无法机器判定、须人工复核的项 (不算通过)。"""
    return [i for i in issues if i["level"] == "unknown"]
