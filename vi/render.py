"""DesignDocument (Design IR) → SVG / HTML 渲染 (G3)。

可编辑源是 Design IR JSON (schemas.DesignDocument), SVG/HTML 只是导出。
图层坐标为绝对坐标 (x,y 左上角), 按 z 升序绘制; group 仅作容器。
shape: 默认矩形, text="ellipse" 椭圆, text="line" 直线 (x,y→x+w,y+h)。
image: asset_id 经 assets={asset_id: uri} 映射, 未映射时用 asset_id 本身。
"""
import hashlib
import html
import json
import os
import re
import subprocess

from .schemas import DesignDocument, Layer


def _layers(doc):
    doc.validate()
    layers = [l if isinstance(l, Layer) else Layer.from_dict(l) for l in doc.layers]
    return sorted((l for l in layers if l.type != "group"), key=lambda l: l.z)


def _esc(s):
    return html.escape(str(s), quote=True)


# 危险 URI 过滤: 仅放行 http/https、栅格 data:image 与相对路径;
# javascript:/vbscript:/data:text/html/file: 等一律替换为透明占位图。
# 先剥离控制字符与空白, 防 "java\tscript:" 类混淆绕过。
_PLACEHOLDER = "data:image/gif;base64,R0lGODlhAQABAAAAACw="
_SAFE_DATA = re.compile(r"^data:image/(png|jpe?g|gif|webp);", re.I)
_SCHEME = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")


def _safe_uri(uri):
    cleaned = re.sub(r"[\x00-\x20\x7f]", "", str(uri or ""))
    if not cleaned:
        return _PLACEHOLDER
    if _SAFE_DATA.match(cleaned):
        return cleaned
    m = _SCHEME.match(cleaned)
    if m and m.group(1).lower() not in ("http", "https"):
        return _PLACEHOLDER
    return cleaned


# CSS 值消毒: 颜色/填充/背景只放行 hex、简单函数与命名色字符集,
# 拒绝 ; } url( expression( 等样式注入; 字体族只放行名称字符。
_CSS_VALUE = re.compile(r"^[#a-zA-Z0-9(),.%\s-]+$")
_FONT_FAMILY = re.compile(r"^[a-zA-Z0-9 ,.'\"-]+$")


def _css_color(value, fallback):
    v = str(value or "").strip()
    return v if v and _CSS_VALUE.match(v) and "url" not in v.lower() else fallback


def _css_font(value):
    v = str(value or "").strip()
    return v if v and _FONT_FAMILY.match(v) else "sans-serif"


def _weight(value):
    try:
        return max(100, min(900, int(value)))
    except (TypeError, ValueError):
        return 400


_GENERIC = {"serif", "sans-serif", "monospace", "cursive", "fantasy",
            "system-ui"}
# 常见写法与 fontconfig 注册名不一致的别名 (GPT 方框问题根源之一):
# 设计稿写 Noto Serif SC, 本机注册为 Noto Serif CJK SC。
_FONT_ALIASES = {"noto serif sc": "Noto Serif CJK SC",
                 "noto sans sc": "Noto Sans CJK SC"}


def _fc_match(family):
    """fc-match 解析字体族 -> (实际族名, 文件路径); 无 fontconfig 返回空。"""
    try:
        r = subprocess.run(["fc-match", "-f", "%{family}|%{file}", family],
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return "", ""
    fam, _, path = r.stdout.strip().partition("|")
    return fam.split(",")[0].strip(), path.strip()


def font_report(doc):
    """P1-03 字体治理: 逐字体族记录名称/可用性/文件指纹。
    缺失 = 系统无此字体 (fc-match 回退到别的族), 必须警告, 不静默替换。"""
    families = []
    for l in _layers(doc):
        if l.type == "text":
            first = (l.font_family or "").split(",")[0].strip().strip("'\"")
            # 消毒: 报告/metadata 不回显注入字符
            first = re.sub(r"[^a-zA-Z0-9 _.'-]", "", first).strip()
            if first and first not in families:
                families.append(first)
    report = []
    for fam in families:
        if fam.lower() in _GENERIC:
            report.append({"family": fam, "available": True, "generic": True,
                           "path": "", "fingerprint": ""})
            continue
        canonical = _FONT_ALIASES.get(fam.lower(), fam)
        matched, path = _fc_match(canonical)
        available = matched.lower() == canonical.lower() and bool(path) \
            and os.path.exists(path)
        fingerprint = ""
        if available:
            h = hashlib.sha256()
            with open(path, "rb") as f:
                h.update(f.read())
            fingerprint = h.hexdigest()[:16]
        report.append({"family": fam, "available": available,
                       "generic": False, "matched": matched,
                       "canonical": canonical if canonical != fam else "",
                       "path": path if available else "",
                       "fingerprint": fingerprint})
    return report


def font_issues(doc):
    """缺失字体 -> advisory 警告 (交付 QA 中映射 WARNING)。"""
    return [{"level": "advisory", "code": "font_missing", "layer_id": "",
             "message": f"字体 {r['family']} 在本机不可用 (回退为 "
                        f"{r.get('matched') or '未知'}), 换设备可能变方框; "
                        "请安装字体、换字体或用交付版",
             "card_id": "type-hierarchy", "category": "font", "status": ""}
            for r in font_report(doc) if not r["available"]]


def render_svg(doc, assets=None, font_mode="editable", strict_fonts=False):
    """font_mode: editable=保留文字对象+字体依赖清单 (metadata);
    delivery=同上并附交付说明 (字体须随附/嵌入或转路径, 本渲染器不
    内嵌字体以免许可风险)。strict_fonts=True 时字体缺失直接报错。"""
    if font_mode not in ("editable", "delivery"):
        raise ValueError(f"font_mode 非法: {font_mode}")
    fonts = font_report(doc)
    missing = [r["family"] for r in fonts if not r["available"]]
    if strict_fonts and missing:
        raise ValueError(f"字体缺失, 拒绝渲染: {missing}")
    assets = assets or {}
    w, h = doc.canvas["w"], doc.canvas["h"]
    bg = _css_color(doc.canvas.get("background"), "#ffffff")
    meta = {"font_mode": font_mode, "fonts": fonts}
    if font_mode == "delivery":
        meta["delivery_note"] = ("交付版: 文字仍为可编辑对象; 字体未内嵌 "
                                 "(许可未核), 交付时须随附字体、嵌入或转路径")
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
           f'viewBox="0 0 {w} {h}">',
           f'<metadata>{_esc(json.dumps(meta, ensure_ascii=False))}</metadata>',
           f'<rect width="{w}" height="{h}" fill="{_esc(bg)}"/>']
    for l in _layers(doc):
        op = f' opacity="{l.opacity}"' if l.opacity != 1 else ""
        if l.type == "shape":
            fill = _esc(_css_color(l.fill or l.color, "#000000"))
            if l.text == "ellipse":
                out.append(f'<ellipse id="{_esc(l.id)}" cx="{l.x + l.w / 2}" cy="{l.y + l.h / 2}" '
                           f'rx="{l.w / 2}" ry="{l.h / 2}" fill="{fill}"{op}/>')
            elif l.text == "line":
                out.append(f'<line id="{_esc(l.id)}" x1="{l.x}" y1="{l.y}" x2="{l.x + l.w}" '
                           f'y2="{l.y + l.h}" stroke="{fill}" stroke-width="{max(l.h, 1) if l.h else 1}"{op}/>')
            else:
                out.append(f'<rect id="{_esc(l.id)}" x="{l.x}" y="{l.y}" width="{l.w}" '
                           f'height="{l.h}" fill="{fill}"{op}/>')
        elif l.type == "image":
            uri = _safe_uri(assets.get(l.asset_id, l.asset_id))
            out.append(f'<image id="{_esc(l.id)}" x="{l.x}" y="{l.y}" width="{l.w}" '
                       f'height="{l.h}" href="{_esc(uri)}" preserveAspectRatio="xMidYMid slice"{op}/>')
        elif l.type == "text":
            size = l.font_size or 16
            lines = l.text.split("\n")
            tspans = "".join(
                f'<tspan x="{l.x}" dy="{0 if i == 0 else size * 1.4}">{_esc(t)}</tspan>'
                for i, t in enumerate(lines))
            out.append(
                f'<text id="{_esc(l.id)}" x="{l.x}" y="{l.y + size}" '
                f'font-family="{_esc(_css_font(_canonical_family(l.font_family)))}" font-size="{size}" '
                f'font-weight="{_weight(l.font_weight)}" fill="{_esc(_css_color(l.color, "#000000"))}"{op}>{tspans}</text>')
    out.append("</svg>")
    return "\n".join(out)


def _canonical_family(family):
    """把字体栈首选族的别名换成注册名, 其余原样保留。"""
    parts = [p.strip() for p in str(family or "").split(",") if p.strip()]
    if not parts:
        return family
    first = parts[0].strip("'\"")
    canon = _FONT_ALIASES.get(first.lower())
    if canon:
        parts[0] = f"'{canon}'"
    return ", ".join(parts)


def render_html(doc, assets=None, title=""):
    assets = assets or {}
    w, h = doc.canvas["w"], doc.canvas["h"]
    bg = _css_color(doc.canvas.get("background"), "#ffffff")
    parts = [f'<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
             f'<title>{_esc(title or doc.id)}</title></head><body style="margin:0">',
             f'<div style="position:relative;width:{w}px;height:{h}px;'
             f'background:{_esc(bg)};overflow:hidden">']
    for l in _layers(doc):
        base = (f'position:absolute;left:{l.x}px;top:{l.y}px;'
                f'opacity:{l.opacity}')
        if l.type == "shape":
            fill = _esc(_css_color(l.fill or l.color, "#000000"))
            radius = "border-radius:50%;" if l.text == "ellipse" else ""
            parts.append(f'<div id="{_esc(l.id)}" style="{base};width:{l.w}px;'
                         f'height:{l.h}px;background:{fill};{radius}"></div>')
        elif l.type == "image":
            uri = _safe_uri(assets.get(l.asset_id, l.asset_id))
            parts.append(f'<img id="{_esc(l.id)}" src="{_esc(uri)}" alt="" '
                         f'style="{base};width:{l.w}px;height:{l.h}px;object-fit:cover">')
        elif l.type == "text":
            size = l.font_size or 16
            text = "<br>".join(_esc(t) for t in l.text.split("\n"))
            parts.append(
                f'<div id="{_esc(l.id)}" style="{base};font-family:{_esc(_css_font(_canonical_family(l.font_family)))};'
                f'font-size:{size}px;font-weight:{_weight(l.font_weight)};line-height:1.4;'
                f'color:{_esc(_css_color(l.color, "#000000"))}">{text}</div>')
    parts.append("</div></body></html>")
    return "\n".join(parts)
