"""vp_core: 共享状态与低层工具 (Phase3 模块化)。

状态 (画幅 W/H/FPS/SAFE、字体路径、主题表) 集中在此, 其他模块一律经
`import vp_core as C` 动态读取 C.W 等, 以便 meta 配置可在构建前生效。
vp.py 通过模块 __getattr__ 兼容转发旧的 vp.W / vp.THEMES 等访问。
"""
import os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "vendor"))
import yaml  # noqa: F401  (供 vp.py 等模块复用同一 vendor 路径)
from PIL import ImageFont

W, H, FPS = 1080, 1920, 24
SAFE = dict(x0=120, x1=888, y0=288, y1=1400, sub_bottom=1540)  # 审美调研 B 级推导
FONT_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FONT_R = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
SC_INDEX = 2  # Noto CJK TTC: 0=JP 1=KR 2=SC 3=TC 4=HK (已实测 getname)
RENDERER_VERSION = "2.0-phase2"
PAUSE_SEC = 0.35  # 句间停顿 (不含字幕 cue)
GENERIC_TYPES = {"title", "statement", "flow", "compare"}

from vp_themes import THEMES, resolve_theme  # noqa: F401

def legacy():
    import legacy_content
    return legacy_content
def legacy_types():
    return legacy().LEGACY_TYPES

_font_cache = {}
def font(path, size):
    key = (path, size)
    if key not in _font_cache:
        try:
            f = ImageFont.truetype(path, size, index=SC_INDEX)
        except Exception:
            f = ImageFont.truetype(path, size, index=0)  # 单面字体 (.otf/.ttf)
        if "CJK" in f.getname()[0]:
            assert "SC" in f.getname()[0], f"字体字面不是简体: {f.getname()}"
        _font_cache[key] = f
    return _font_cache[key]

def hex2rgb(h): return tuple(int(h[i:i+2], 16) for i in (1, 3, 5))
def blend(a, b, t): return tuple(round(a[i] + (b[i]-a[i])*t) for i in range(3))
def contrast(fg, bg):
    def lum(c):
        v = [x/255 for x in c]
        v = [x/12.92 if x <= 0.03928 else ((x+0.055)/1.055)**2.4 for x in v]
        return 0.2126*v[0] + 0.7152*v[1] + 0.0722*v[2]
    l1, l2 = lum(hex2rgb(fg)), lum(hex2rgb(bg))
    return (max(l1, l2)+0.05) / (min(l1, l2)+0.05)


# ---------- 输出画幅 (Phase3 P1-3) ----------
DESIGN = (1080, 1920)  # 内部排版设计画布; 非 9:16 等比适配+主题底色填充, 不裁切
OUTPUTS = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}
_DESIGN_SAFE = dict(SAFE)

def output_spec(meta):
    """解析 meta.output -> (w, h, fps)。支持 "16:9" 或 {aspect|width,height, fps}。默认 9:16。"""
    o = (meta or {}).get("output")
    if o is None: return (1080, 1920, 24)
    if isinstance(o, str):
        if o not in OUTPUTS:
            raise ValueError(f"未知 meta.output 画幅: {o!r}; 可用: {list(OUTPUTS)} 或 {{width,height}}")
        w, h = OUTPUTS[o]; return (w, h, 24)
    if isinstance(o, dict):
        fps = o.get("fps", 24)
        if "aspect" in o:
            if o["aspect"] not in OUTPUTS:
                raise ValueError(f"未知 meta.output.aspect: {o['aspect']!r}; 可用: {list(OUTPUTS)}")
            w, h = OUTPUTS[o["aspect"]]
        else:
            w, h = o.get("width"), o.get("height")
            if not (isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0):
                raise ValueError("meta.output 须给 aspect 或正整数 width/height")
            if w % 2 or h % 2:
                raise ValueError("meta.output width/height 须为偶数 (yuv420p)")
        if not (isinstance(fps, (int, float)) and fps > 0):
            raise ValueError("meta.output.fps 须为正数")
        return (w, h, fps)
    raise ValueError("meta.output 必须是字符串画幅或对象")

def apply_output(meta):
    """把 meta.output 应用到全局状态; 返回 (w,h,fps)。SAFE 保持设计空间值。"""
    global W, H, FPS
    W, H, FPS = output_spec(meta)
    return (W, H, FPS)

def reset_output():
    global W, H, FPS, SAFE
    W, H, FPS = 1080, 1920, 24
    SAFE = dict(_DESIGN_SAFE)

def safe_area(w=None, h=None):
    """输出空间安全区: 设计安全区经等比适配 (scale-to-fit+居中) 映射后的坐标。"""
    w = W if w is None else w; h = H if h is None else h
    scale = min(w / DESIGN[0], h / DESIGN[1])
    ox, oy = (w - DESIGN[0] * scale) / 2, (h - DESIGN[1] * scale) / 2
    d = _DESIGN_SAFE
    return dict(x0=round(ox + d["x0"] * scale), x1=round(ox + d["x1"] * scale),
                y0=round(oy + d["y0"] * scale), y1=round(oy + d["y1"] * scale),
                sub_bottom=round(oy + d["sub_bottom"] * scale), scale=scale)


# ---------- 字体配置 (Phase3 P1-4) ----------
FONT_CANDIDATES = {
    "bold": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
             "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
             "/System/Library/Fonts/PingFang.ttc",
             "C:/Windows/Fonts/msyhbd.ttc", "C:/Windows/Fonts/simhei.ttf"],
    "regular": ["/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
                "/System/Library/Fonts/PingFang.ttc",
                "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simsun.ttc"],
}
_FONT_ENV = {"bold": "VP_FONT_BOLD", "regular": "VP_FONT_REGULAR"}

def find_font(kind, explicit=None, env=None, exists=os.path.exists):
    """字体路径解析: 显式配置 > 环境变量 > 常见路径自动探测。找不到明确报错。"""
    env = os.environ if env is None else env
    chosen = explicit or env.get(_FONT_ENV[kind])
    if chosen:
        if not exists(chosen):
            raise ValueError(f"配置的{kind}字体不存在: {chosen} (检查 meta.fonts.{kind} 或环境变量 {_FONT_ENV[kind]})")
        return chosen
    for p in FONT_CANDIDATES[kind]:
        if exists(p): return p
    raise ValueError(f"找不到{kind}中文字体: 已探测 {FONT_CANDIDATES[kind]}; "
                     f"请安装 Noto Sans CJK, 或在 meta.fonts.{kind} / 环境变量 {_FONT_ENV[kind]} 指定字体文件")

def resolve_fonts(meta):
    """按 meta.fonts{bold,regular} (或 font_bold/font_regular) 解析并应用字体。"""
    global FONT_B, FONT_R
    meta = meta or {}
    fonts = meta.get("fonts") or {}
    if not isinstance(fonts, dict):
        raise ValueError("meta.fonts 必须是对象 {bold, regular}")
    b = find_font("bold", fonts.get("bold") or meta.get("font_bold"))
    r = find_font("regular", fonts.get("regular") or meta.get("font_regular"))
    if (b, r) != (FONT_B, FONT_R):
        FONT_B, FONT_R = b, r
        _font_cache.clear()
    return (FONT_B, FONT_R)
