#!/usr/bin/env python3
"""video-pipeline v1: 讲稿单一真源 -> 逐句配音/画面/字幕 -> 局部返工 -> 合成+QA.
竖屏 1080x1920。文字全部程序化排版 (PIL + Noto Sans CJK SC index=2)。
"""
import argparse, hashlib, json, math, os, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "vendor"))
import yaml
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 24
SAFE = dict(x0=120, x1=888, y0=288, y1=1400, sub_bottom=1540)  # 审美调研 B 级推导
FONT_B = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"
FONT_R = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
SC_INDEX = 2  # Noto CJK TTC: 0=JP 1=KR 2=SC 3=TC 4=HK (已实测 getname)

THEMES = {
    "A-浅底学术": dict(bg="#FAF7F0", ink="#1A1A2E", muted="#5A5A6E",
                        accent="#0072B2", accent2="#B25F00", card="#FFFFFF", line="#D8D2C4"),
    "B-深底影院": dict(bg="#12141A", ink="#F2EFE6", muted="#A8A29A",
                        accent="#E8B34B", accent2="#6EC1E4", card="#1D2029", line="#333845"),
    "C-扁平图表": dict(bg="#FFFFFF", ink="#111111", muted="#555555",
                        accent="#0E7C66", accent2="#C0392B", card="#F4F6F5", line="#DDE3E0"),
}

_font_cache = {}
def font(path, size):
    key = (path, size)
    if key not in _font_cache:
        f = ImageFont.truetype(path, size, index=SC_INDEX)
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

# ---------- 读音预处理 (仅用于合成, 字幕保留原文) ----------
DIGITS = "零一二三四五六七八九"
def num2zh(n):
    if n < 10: return DIGITS[n]
    if n < 100:
        return (DIGITS[n//10] if n//10 > 1 else "") + "十" + (DIGITS[n % 10] if n % 10 else "")
    return "".join(DIGITS[int(c)] for c in str(n))
def speak_text(text, pron):
    t = text
    for k, v in pron.items(): t = t.replace(k, v)
    t = re.sub(r"\d+(\.\d+)?%?", lambda m: num2zh(int(float(m.group().rstrip('%')))) +
               ("百分之" if m.group().endswith('%') else ""), t)
    return t

# ---------- TTS 接口 (可替换; 当前后端 piper, MIT) ----------
class PiperTTS:
    name = "piper/zh_CN-huayan-medium (MIT, 本地CPU)"
    def __init__(self):
        from piper import PiperVoice
        self.voice = PiperVoice.load(str(ROOT / "models/zh_CN-huayan-medium.onnx"))
    def synth(self, text, out_wav):
        import wave
        from piper.config import SynthesisConfig
        cfg = SynthesisConfig(length_scale=1.12)  # 语速降至约270字/分 (审美B级240-280)
        with wave.open(str(out_wav), "wb") as wf:
            self.voice.synthesize_wav(text, wf, syn_config=cfg)

def wav_duration(p):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "format=duration", "-of", "csv=p=0", str(p)])
    return float(out)

# ---------- 字幕切分: 语义断句, 每行<=14字, <=2行 ----------
def subtitle_cues(text):
    parts = [p for p in re.split(r"(?<=[，。；：！？、])", text) if p.strip()]
    cues = []
    for p in parts:
        p = p.strip("，。；：、")
        while len(p) > 28:
            cues.append(p[:28]); p = p[28:]
        if p: cues.append(p)
    return cues or [text]
def wrap14(s):
    return [s[i:i+14] for i in range(0, len(s), 14)][:2]

# ---------- 画面渲染 ----------
def ease(t): return 1 - (1-t)**3
class Canvas:
    def __init__(self, theme, size=(W, H), transparent=False):
        self.t = {k: hex2rgb(v) for k, v in theme.items()}
        self.transparent = transparent
        self.img = (Image.new("RGBA", size, (0, 0, 0, 0)) if transparent
                    else Image.new("RGB", size, self.t["bg"]))
        self.d = ImageDraw.Draw(self.img, "RGBA")
    def col(self, color, a=1.0):
        # 不透明模式: 与旧 blend(bg,color,a) 完全一致; 透明层: 真 alpha
        return color + (round(255*a),) if self.transparent else blend(self.t["bg"], color, a)
    def text(self, xy, s, f, color, anchor="la", alpha=1.0):
        self.d.text(xy, s, font=f, fill=self.col(color, alpha), anchor=anchor)
    def wrap(self, s, f, maxw):
        lines, cur = [], ""
        for ch in s:
            if self.d.textlength(cur+ch, font=f) > maxw and cur:
                lines.append(cur); cur = ch
            else: cur += ch
        if cur: lines.append(cur)
        return lines
    def para(self, x, y, s, f, color, maxw, lh, alpha=1.0, align="left"):
        for ln in self.wrap(s, f, maxw):
            xx = x if align == "left" else x + (maxw - self.d.textlength(ln, font=f))/2
            self.text((xx, y), ln, f, color, alpha=alpha); y += lh
        return y

def draw_header(c, meta, idx, total):
    T, d = c.t, c.d
    c.text((SAFE["x0"], 300), meta.get("series", ""), font(FONT_R, 34), T["muted"])
    pw = (SAFE["x1"]-SAFE["x0"]) * (idx+1)/total
    d.rounded_rectangle([SAFE["x0"], 352, SAFE["x1"], 360], 4, fill=T["line"])
    d.rounded_rectangle([SAFE["x0"], 352, SAFE["x0"]+pw, 360], 4, fill=T["accent"])

def draw_scene(c, meta, sent, t, dur, idx, total):
    """场景层: 元素逐个淡入上移 (Mayer 信令/时间邻近)。"""
    T, d = c.t, c.d
    v = sent.get("visual", {"type": "statement"})
    vt = v.get("type", "statement")
    def reveal(i):  # 第 i 个元素的入场进度
        return ease(min(1, max(0, (t - 0.25*i) / 0.45)))
    if vt == "title":
        a = reveal(0)
        c.para(SAFE["x0"], 640, v.get("heading", ""), font(FONT_B, 96), T["ink"], 768, 128, a)
        a = reveal(1)
        d.rectangle([SAFE["x0"], 640+128*2+30, SAFE["x0"]+120, 640+128*2+42], fill=c.col(T["accent"], a))
        c.para(SAFE["x0"], 640+128*2+80, v.get("sub", ""), font(FONT_R, 44), T["muted"], 768, 64, a)
    elif vt == "flow":
        c.para(SAFE["x0"], 430, v.get("heading", ""), font(FONT_B, 64), T["ink"], 768, 84, reveal(0))
        nodes = v["nodes"]; y = 600
        for i, n in enumerate(nodes):
            a = reveal(i+1); dy = (1-a)*36
            col = T["accent"] if i == len(nodes)-1 else T["ink"]
            d.rounded_rectangle([SAFE["x0"], y+dy, SAFE["x1"], y+118+dy], 24,
                                fill=c.col(T["card"], a), outline=c.col(T["line"], a), width=2)
            c.text((SAFE["x0"]+36, y+30+dy), n, font(FONT_B, 46), col, alpha=a)
            if i < len(nodes)-1:
                ax = (SAFE["x0"]+SAFE["x1"])/2
                d.line([ax, y+122+dy, ax, y+162+dy], fill=c.col(T["accent"], a), width=6)
                d.polygon([(ax-14, y+150+dy), (ax+14, y+150+dy), (ax, y+172+dy)], fill=c.col(T["accent"], a))
            y += 176
    elif vt == "compare":
        c.para(SAFE["x0"], 430, v.get("heading", ""), font(FONT_B, 64), T["ink"], 768, 84, reveal(0))
        for side, key in enumerate(["left", "right"]):
            a = reveal(side+1); dy = (1-a)*36
            x0 = SAFE["x0"] + side*400; x1 = x0 + 368
            col = T["accent"] if side == 0 else T["accent2"]
            d.rounded_rectangle([x0, 590+dy, x1, 1180+dy], 28,
                                fill=c.col(T["card"], a), outline=c.col(col, a), width=4)
            c.para(x0+28, 640+dy, v[key]["label"], font(FONT_B, 50), col, 312, 66, a)
            yy = 820+dy
            for it in v[key]["items"]:
                yy = c.para(x0+28, yy, "· " + it, font(FONT_R, 42), T["ink"], 312, 60, a) + 26
    else:  # statement
        a = reveal(0)
        if v.get("kicker"):
            c.text((SAFE["x0"], 560), v["kicker"], font(FONT_B, 40), T["accent"], alpha=a)
        c.para(SAFE["x0"], 660, v.get("heading", sent["text"]), font(FONT_B, 78), T["ink"], 768, 108, a)
        if v.get("sub"):
            c.para(SAFE["x0"], 1020, v["sub"], font(FONT_R, 46), T["muted"], 768, 68, reveal(1))
def draw_subtitle(c, sent, t, dur):
    """字幕 (烧录): 当前 cue 按字符比例定位; 底边<=1540。FX 下不参与镜头运动。"""
    d = c.d
    cues = subtitle_cues(sent["text"])
    total_chars = sum(len(x) for x in cues) or 1
    pos, cur = t/dur*total_chars, cues[-1]
    acc = 0
    for cu in cues:
        if pos <= acc + len(cu): cur = cu; break
        acc += len(cu)
    lines = wrap14(cur)
    f = font(FONT_B, 66)  # 行高约80px = 画面高4.2% (BBC 3.9-4.5%)
    box_h = len(lines)*82 + 36
    y1 = SAFE["sub_bottom"]; y0 = y1 - box_h
    d.rounded_rectangle([SAFE["x0"]-24, y0, SAFE["x1"]+24, y1], 20, fill=(0, 0, 0, 165))
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=f)
        d.text(((W-tw)/2, y0+18+i*82), ln, font=f, fill=(255, 255, 255))

# ---------- FX 层 (默认关; meta fx:true 或 build --fx 开启) ----------
# 设计纪律: 特效服务信令与节奏。粒子在文字层之下; 字幕/页眉不参与镜头运动;
# 镜头幅度小 (缩放<=3.5%, 平移<=24px), 不抢内容。
BG_PAD_X, BG_PAD_Y = 40, 60
_bg_cache = {}
def fx_background(theme):
    """预计算背景层: 纵向渐变 + 两团柔光晕 (语义色低透明), 尺寸含视差余量。"""
    key = theme["bg"]
    if key in _bg_cache: return _bg_cache[key]
    T = {k: hex2rgb(v) for k, v in theme.items()}
    bw, bh = W + 2*BG_PAD_X, H + 2*BG_PAD_Y
    img = Image.new("RGB", (bw, bh), T["bg"])
    d = ImageDraw.Draw(img, "RGBA")
    top = blend(T["bg"], T["accent2"], 0.10)   # 上部微亮
    bot = blend(T["bg"], (0, 0, 0), 0.25)      # 下部压暗 (浅底主题亦成立)
    for y in range(bh):
        u = y / bh
        col = blend(top, T["bg"], min(1, u*2)) if u < 0.5 else blend(T["bg"], bot, (u-0.5)*2)
        d.line([0, y, bw, y], fill=col)
    glow = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for cx, cy, r, colr, a in [(bw*0.85, bh*0.18, 360, T["accent"], 46),
                                (bw*0.10, bh*0.78, 460, T["accent2"], 36)]:
        gd.ellipse([cx-r, cy-r, cx+r, cy+r], fill=colr + (a,))
    glow = glow.filter(ImageFilter.GaussianBlur(110))  # 柔边, 防实心盘硬边
    img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")
    _bg_cache[key] = img
    return img

def fx_particles_draw(frame, theme, idx, t, ox, oy):
    """浮尘光点: 确定性伪随机, 缓慢上浮+摆动; 直接以 blend 色画在背景帧上 (文字层之下)。"""
    import random
    T = {k: hex2rgb(v) for k, v in theme.items()}
    bw, bh = W + 2*BG_PAD_X, H + 2*BG_PAD_Y
    d = ImageDraw.Draw(frame)
    rng = random.Random(1000 + idx)
    for _ in range(64):
        x0, y0 = rng.uniform(0, bw), rng.uniform(0, bh)
        r = rng.uniform(1.5, 4.5); speed = rng.uniform(8, 26)
        sway = rng.uniform(6, 20); phase = rng.uniform(0, 6.28)
        a = rng.randint(28, 80) / 255
        colr = T["accent"] if rng.random() < 0.4 else T["muted"]
        x = x0 + math.sin(t*0.5 + phase) * sway - ox
        y = (y0 - speed*t) % bh - oy
        if -8 < x < W+8 and -8 < y < H+8:
            d.ellipse([x-r, y-r, x+r, y+r], fill=blend(T["bg"], colr, a))

def draw_sentence_fx(theme, meta, sent, t, dur, idx, total):
    u = ease(min(1, t / max(dur, 0.01)))          # 本句镜头进度 (ease-out)
    push = (idx % 2 == 0)                          # 偶句推近, 奇句拉远, 交替呼吸
    scale = 1.0 + 0.035*u if push else 1.035 - 0.035*u
    pan_x = (-12 + 24*u) if push else (12 - 24*u)  # 缓慢平移
    pan_y = -8*u if push else 8*u
    # 背景层 (含粒子): 以 0.4 倍幅度反向移动 = 视差
    ox = round(BG_PAD_X - pan_x*0.4); oy = round(BG_PAD_Y - pan_y*0.4)
    frame = fx_background(theme).crop((ox, oy, ox+W, oy+H))
    fx_particles_draw(frame, theme, idx, t, ox, oy)
    # 场景层: 透明画布 -> 镜头缩放/平移 -> 合成 (粒子在其下, 不脏字)
    scene = Canvas(theme, transparent=True)
    draw_scene(scene, meta, sent, t, dur, idx, total)
    sw, sh = round(W*scale), round(H*scale)
    scene_img = scene.img.resize((sw, sh), Image.BILINEAR)
    frame_rgba = frame.convert("RGBA")
    frame_rgba.alpha_composite(scene_img, (round((W-sw)/2 + pan_x), round((H-sh)/2 + pan_y)))
    frame = frame_rgba.convert("RGB")
    # 页眉+字幕固定层 (不参与镜头运动, 保安全区与字幕底边)
    top = Canvas(theme); top.img = frame; top.d = ImageDraw.Draw(frame, "RGBA")
    draw_header(top, meta, idx, total)
    draw_subtitle(top, sent, t, dur)
    return frame

# ---------- FX2 强特效视觉演示层 (默认关; meta fx2:true 或 build --fx2) ----------
# 定位: 把论证演出来, 排字只做标注。动态大字砸入 / 主题示意动画 / 强镜头 /
# 色块扫切 / 条形计数 / 呼吸光晕网格背景。字幕与页眉仍为固定层, 不挡不脏。
RED = (232, 64, 64)
def clamp01(x): return min(1.0, max(0.0, x))
def seg(t, a, b): return clamp01((t - a) / max(b - a, 0.001))
def ease_out_back(p, s=1.9):
    p = clamp01(p); return 1 + (s + 1) * (p - 1) ** 3 + s * (p - 1) ** 2
def lerp(a, b, p): return a + (b - a) * p

_text_sprite_cache = {}
def _text_sprite(text, size, color, stroke_color=(10, 10, 16), stroke_w=None):
    key = (text, size, color, stroke_color, stroke_w)
    if key in _text_sprite_cache: return _text_sprite_cache[key]
    f = font(FONT_B, size)
    sw = stroke_w if stroke_w is not None else max(2, size // 16)
    tmp = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    lines = text.split("\n"); lh = int(size * 1.18)
    widths = [tmp.textlength(ln, font=f) for ln in lines]
    w = int(max(widths)) + sw * 2 + 24; h = lh * len(lines) + sw * 2 + 16
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    for i, ln in enumerate(lines):
        d.text(((w - widths[i]) / 2, sw + 8 + i * lh), ln, font=f,
               fill=color + (255,), stroke_width=sw, stroke_fill=stroke_color + (255,))
    _text_sprite_cache[key] = img
    return img

def slam(c, cx, cy, text, size, p, color, block=None, block_color=(10, 10, 16), stroke_color=(10, 10, 16)):
    """关键词砸入: 大->落定(overshoot) + 落地轻震; 可带反色块。p 为 0..1 入场进度。"""
    if p <= 0: return
    p = clamp01(p)
    scale = lerp(2.3, 1.0, ease_out_back(p, 1.4))
    scale = max(scale, 0.92)
    shake = (1 - p) ** 2 * 16 * math.sin(p * 42)
    spr = _text_sprite(text, size, color, stroke_color=stroke_color)
    if p >= 1:
        nw, nh, img = spr.width, spr.height, spr
    else:
        nw, nh = max(2, round(spr.width * scale)), max(2, round(spr.height * scale))
        img = spr.resize((nw, nh), Image.BILINEAR)
    if p < 0.35:
        a = img.getchannel("A").point(lambda v: int(v * (p / 0.35)))
        img.putalpha(a)
    if block is not None:
        bw, bh = spr.width + 56, spr.height + 30
        reveal = ease_out_back(p, 1.2)
        x0 = cx - bw / 2; x1 = x0 + bw * clamp01(reveal)
        c.d.rectangle([x0, cy - bh / 2, x1, cy + bh / 2], fill=block + (235,))
        c.d.rectangle([x0, cy + bh / 2 - 10, x1, cy + bh / 2], fill=block_color + (255,))
    c.img.alpha_composite(img, (round(cx - nw / 2 + shake), round(cy - nh / 2)))

def chip(c, cx, cy, text, p, fg, bg, size=44):
    if p <= 0: return
    p = clamp01(p); f = font(FONT_B, size)
    tw = c.d.textlength(text, font=f); w, h = tw + 52, size + 34
    dy = (1 - ease_out_back(p)) * 46
    a = round(240 * min(1, p * 2.5) * (bg[3]/255 if len(bg) > 3 else 1))
    c.d.rounded_rectangle([cx - w/2, cy - h/2 + dy, cx + w/2, cy + h/2 + dy], 18, fill=bg[:3] + (a,))
    spr = _text_sprite(text, size, fg, stroke_w=0)
    c.img.alpha_composite(spr, (round(cx - spr.width/2), round(cy - spr.height/2 + dy)))

def dashed_ellipse(d, box, color, width=5, dash=26, gap=16):
    x0, y0, x1, y1 = box; cx, cy = (x0+x1)/2, (y0+y1)/2
    rx, ry = (x1-x0)/2, (y1-y0)/2
    circ = math.pi * (rx + ry); n = max(8, int(circ / (dash + gap)))
    for i in range(n):
        a0 = i / n * 2 * math.pi; a1 = a0 + (dash / circ) * 2 * math.pi
        pts = [(cx + rx*math.cos(a0 + (a1-a0)*k/4), cy + ry*math.sin(a0 + (a1-a0)*k/4)) for k in range(5)]
        d.line(pts, fill=color, width=width, joint="curve")

# 飞机俯视图轮廓 (单位坐标: 鼻 (0,-1), 翼展 x -1..1)
_PLANE = [(0,-1.0),(.085,-.78),(.11,-.42),(.15,-.20),(.98,.16),(1.0,.24),(.20,.30),
          (.11,.52),(.44,.86),(.45,.94),(.09,.84),(0,.96),(-.09,.84),(-.45,.94),
          (-.44,.86),(-.11,.52),(-.20,.30),(-1.0,.24),(-.98,.16),(-.15,-.20),
          (-.11,-.42),(-.085,-.78)]
_ENGINES = [(-.40,-.015),(.40,-.015)]          # 发动机位置 (翼上)
_HOLES = [(-.78,.10),(-.62,.05),(-.55,.16),(-.70,.20),(-.30,.14),(.30,.14),
          (.58,.04),(.72,.12),(.84,.18),(.64,.20),(-.05,-.30),(.06,-.08),
          (-.04,.22),(.05,.42),(-.88,.15),(.90,.10),(-.48,.22),(.48,.24)]
def _xform(pts, cx, cy, s, ang=0.0):
    ca, sa = math.cos(ang), math.sin(ang)
    return [(cx + (x*ca - y*sa)*s, cy + (x*sa + y*ca)*s) for x, y in pts]

def draw_plane(c, cx, cy, s, t=0.0, ang=0.0, alpha=1.0, body=(216, 222, 230),
               holes=0, armor_wing=0.0, armor_engine=0.0, engine_glow=0.0,
               ghost=False, prop=True):
    """俯视轰炸机。holes=已打上的弹孔数; armor_* 为 0..1 装甲落定进度。"""
    d, T = c.d, c.t
    a = round(255 * clamp01(alpha))
    if a <= 0: return
    pts = _xform(_PLANE, cx, cy, s, ang)
    if ghost:
        for i in range(len(pts)):
            p0, p1 = pts[i], pts[(i+1) % len(pts)]
            seglen = math.hypot(p1[0]-p0[0], p1[1]-p0[1]); n = max(1, int(seglen // 34))
            for k in range(n):
                u0, u1 = k/n, min(1, (k+0.55)/n)
                d.line([lerp(p0[0],p1[0],u0), lerp(p0[1],p1[1],u0),
                        lerp(p0[0],p1[0],u1), lerp(p0[1],p1[1],u1)],
                       fill=T["accent2"] + (a,), width=5)
        return
    shadow = _xform(_PLANE, cx + s*0.05, cy + s*0.07, s, ang)
    d.polygon(shadow, fill=(0, 0, 0, round(a*0.45)))
    d.polygon(pts, fill=body + (a,), outline=(24, 28, 38, a), width=max(3, round(s*0.012)))
    # 机身中线与驾驶舱
    nose = _xform([(0,-.96)], cx, cy, s, ang)[0]; tail = _xform([(0,.92)], cx, cy, s, ang)[0]
    d.line([nose, tail], fill=(120, 132, 148, a), width=max(2, round(s*0.014)))
    cock = _xform([(0,-.68)], cx, cy, s, ang)[0]
    r = s * 0.085
    d.ellipse([cock[0]-r*0.75, cock[1]-r*1.5, cock[0]+r*0.75, cock[1]+r*1.5],
              fill=T["accent2"] + (a,), outline=(24,28,38,a), width=3)
    # 发动机 + 螺旋桨
    for ex, ey in _ENGINES:
        ec = _xform([(ex, ey)], cx, cy, s, ang)[0]; er = s * 0.105
        if engine_glow > 0:
            pulse = 0.65 + 0.35 * math.sin(t * 6)
            gr = er * (1.9 + 0.35 * pulse)
            d.ellipse([ec[0]-gr, ec[1]-gr, ec[0]+gr, ec[1]+gr],
                      fill=T["accent2"] + (round(a * 0.20 * engine_glow * pulse),))
            dashed_ellipse(d, [ec[0]-er*1.75, ec[1]-er*1.75, ec[0]+er*1.75, ec[1]+er*1.75],
                           T["accent2"] + (round(a*engine_glow),), width=6)
        if prop:
            pa = t * 22 + (0 if ex < 0 else 1.3)
            for k in range(2):
                aa = pa + k * math.pi/2
                d.line([ec[0]-math.cos(aa)*er*1.55, ec[1]-math.sin(aa)*er*1.55,
                        ec[0]+math.cos(aa)*er*1.55, ec[1]+math.sin(aa)*er*1.55],
                       fill=(200, 208, 220, round(a*0.55)), width=max(3, round(s*0.016)))
        d.ellipse([ec[0]-er, ec[1]-er, ec[0]+er, ec[1]+er],
                  fill=(52, 60, 74, a), outline=(16, 20, 28, a), width=4)
        d.ellipse([ec[0]-er*0.38, ec[1]-er*0.38, ec[0]+er*0.38, ec[1]+er*0.38],
                  fill=T["accent"] + (a,))
        if armor_engine > 0:
            p = clamp01(armor_engine); rr = er * lerp(2.6, 1.45, ease_out_back(p))
            d.ellipse([ec[0]-rr, ec[1]-rr, ec[0]+rr, ec[1]+rr],
                      outline=T["accent"] + (round(a*min(1,p*2)),), width=max(8, round(s*0.045)))
    # 弹孔逐个打上 (红点 + 扩散环由调用方按 holes 小数部分处理最近一孔)
    whole = int(holes); frac = holes - whole
    for i, (hx, hy) in enumerate(_HOLES):
        if i > whole: break
        hc = _xform([(hx, hy)], cx, cy, s, ang)[0]
        pop = 1.0 if i < whole else ease_out_back(frac)
        if pop <= 0: continue
        r = s * 0.045 * max(pop, 0.2)
        if i == whole and frac < 1:
            ring = r * (1 + frac * 3.2)
            d.ellipse([hc[0]-ring, hc[1]-ring, hc[0]+ring, hc[1]+ring],
                      outline=RED + (round(a * (1-frac) * 0.9),), width=5)
        d.ellipse([hc[0]-r, hc[1]-r, hc[0]+r, hc[1]+r], fill=RED + (a,))
        d.ellipse([hc[0]-r*0.45, hc[1]-r*0.45, hc[0]+r*0.45, hc[1]+r*0.45],
                  fill=(30, 8, 8, a))
    # 翼面装甲板 (金色, 砸落)
    if armor_wing > 0:
        p = clamp01(armor_wing); drop = (1 - ease_out_back(p)) * s * 0.55
        aa = round(a * min(1, p * 2.2))
        for sgn in (-1, 1):
            plate = [(sgn*.20,-.10),(sgn*.92,.14),(sgn*.94,.23),(sgn*.22,.28)]
            pp = _xform(plate, cx, cy - drop, s, ang)
            d.polygon(pp, fill=T["accent"] + (aa,), outline=(90, 62, 8, aa), width=4)
            for k in range(1, 5):
                u = k / 5
                p0 = _xform([(sgn*lerp(.22,.92,u), lerp(-.08,.15,u))], cx, cy-drop, s, ang)[0]
                p1 = _xform([(sgn*lerp(.24,.94,u), lerp(.27,.22,u))], cx, cy-drop, s, ang)[0]
                d.line([p0, p1], fill=(120, 84, 16, aa), width=3)

def draw_person(c, cx, cy, s, color, alpha=1.0, fall=0.0):
    d = c.d; a = round(255 * clamp01(alpha))
    if a <= 0: return
    ang = fall * 1.35; ca, sa = math.cos(ang), math.sin(ang)
    def P(x, y): return (cx + (x*ca - y*sa)*s, cy + (x*sa + y*ca)*s)
    head = P(0, -0.85); r = 0.30*s
    d.ellipse([head[0]-r, head[1]-r, head[0]+r, head[1]+r], fill=color + (a,))
    d.line([P(0,-0.55), P(0,0.25)], fill=color + (a,), width=max(5, round(s*0.20)))
    d.line([P(0,-0.35), P(-0.55,0.05)], fill=color + (a,), width=max(4, round(s*0.15)))
    d.line([P(0,-0.35), P(0.55,0.05)], fill=color + (a,), width=max(4, round(s*0.15)))
    d.line([P(0,0.25), P(-0.42,1.0)], fill=color + (a,), width=max(4, round(s*0.16)))
    d.line([P(0,0.25), P(0.42,1.0)], fill=color + (a,), width=max(4, round(s*0.16)))

_glow_sprite_cache = {}
def _glow_sprite(color):
    if color in _glow_sprite_cache: return _glow_sprite_cache[color]
    n = 256; img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    px = img.load()
    for y in range(n):
        for x in range(n):
            dd = math.hypot(x-n/2, y-n/2) / (n/2)
            if dd < 1: px[x, y] = color + (round(150 * (1-dd) ** 2),)
    _glow_sprite_cache[color] = img
    return img

_glow_resized_cache = {}
def _glow_resized(color, r):
    key = (color, r)
    if key not in _glow_resized_cache:
        _glow_resized_cache[key] = _glow_sprite(color).resize((r, r), Image.BILINEAR)
    return _glow_resized_cache[key]

_particle_cache = {}
def _particles(idx):
    if idx not in _particle_cache:
        import random
        rng = random.Random(7000 + idx)
        _particle_cache[idx] = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(1.6, 4.6),
                                 rng.uniform(26, 78), rng.uniform(10, 34),
                                 rng.uniform(0, 6.28), rng.random() < 0.45,
                                 rng.randint(40, 120)) for _ in range(80)]
    return _particle_cache[idx]

def fx2_background(theme, t, idx):
    T = {k: hex2rgb(v) for k, v in theme.items()}
    frame = fx_background(theme).crop((BG_PAD_X, BG_PAD_Y, BG_PAD_X+W, BG_PAD_Y+H))
    fr = frame.convert("RGBA")
    # 呼吸光晕 (语义色, 大面积)
    for cx, cy, base, colr, ph in [(880, 420, 760, T["accent"], 0.0),
                                     (160, 1250, 880, T["accent2"], 2.1)]:
        r = round(base * (1 + 0.10 * math.sin(t * 1.6 + ph)) / 24) * 24
        spr = _glow_resized(colr, r)
        fr.alpha_composite(spr, (cx - r//2, cy - r//2))
    d = ImageDraw.Draw(fr, "RGBA")
    # 流动网格
    off = int(t * 34) % 92
    for x in range(-92 + off, W + 92, 92):
        d.line([x, 0, x, H], fill=T["line"] + (44,), width=2)
    for y in range(-92 + int(t * 18) % 92, H + 92, 92):
        d.line([0, y, W, y], fill=T["line"] + (34,), width=2)
    # 等高线扩散
    for k in range(4):
        rr = ((t * 90 + k * 210) % 840) + 60
        d.ellipse([W/2-rr, 1560-rr*0.62, W/2+rr, 1560+rr*0.62],
                  outline=T["accent2"] + (max(0, 52 - int(rr*0.055)),), width=3)
    # 余烬粒子 (文字层之下)
    for x0, y0, r, speed, sway, phase, is_accent, aa in _particles(idx):
        x = x0 + math.sin(t*0.9 + phase) * sway
        y = (y0 - speed * t) % H
        colr = T["accent"] if is_accent else T["muted"]
        d.ellipse([x-r, y-r, x+r, y+r], fill=colr + (aa,))
    return fr

def draw_scene_fx2(c, meta, sent, t, dur, idx, total):
    """视觉演示分镜: 旁白讲到哪, 画面演到哪。排字只做标注。"""
    T, d = c.t, c.d
    v = sent.get("visual", {}); vt = v.get("type", "statement")
    u = clamp01(t / max(dur, 0.01))
    cx = W / 2
    if vt == "fleet_title":
        # 编队出发: 7 架飞机向上飞, 尾迹拉长; 大字砸入
        fleet = [(-300, 250, 150), (0, 60, 190), (300, 250, 150),
                 (-430, 520, 118), (430, 520, 118), (-190, 700, 104), (190, 700, 104)]
        fly = ease(seg(t, 0, dur)) * 330
        for dx, dy, s in fleet:
            px, py = cx + dx, 560 + dy - fly
            for k in range(3):
                d.line([px + (k-1)*s*0.34, py + s*0.95, px + (k-1)*s*0.34, py + s*0.95 + 90 + fly*0.55],
                       fill=T["accent2"] + (90,), width=5)
            draw_plane(c, px, py, s, t, alpha=seg(t, 0, 0.5))
        slam(c, cx, 1050, v.get("heading", ""), 132, seg(t, 0.35, 0.95), T["ink"],
             block=T["accent"], block_color=RED)
        chip(c, cx, 1230, v.get("sub", ""), seg(t, 0.9, 1.4), T["ink"], (18, 20, 26, 255), 42)
    elif vt == "holes":
        slam(c, cx, 480, "弹孔在哪里？", 84, seg(t, 0.1, 0.6), T["ink"])
        holes = seg(t, 0.55, dur - 0.7) * len(_HOLES)
        draw_plane(c, cx, 920, 430, t, holes=holes, engine_glow=seg(t, dur-1.6, dur-0.4))
        n = int(holes)
        chip(c, 250, 620, f"弹孔 ×{n}", seg(t, 0.5, 0.9), (255,255,255), RED + (255,), 46)
        chip(c, cx, 1225, "机翼 · 机身：密密麻麻", seg(t, 1.0, 1.5), T["ink"], (18,20,26,255), 44)
        chip(c, cx, 1305, "发动机 · 驾驶舱：几乎没有", seg(t, dur-1.7, dur-1.0),
             (10,16,22), T["accent2"] + (255,), 44)
    elif vt == "armor_wrong":
        draw_plane(c, cx, 880, 430, t, holes=len(_HOLES),
                   armor_wing=seg(t, 0.7, 1.25))
        if 0.7 < t < 1.5:  # 装甲落地震波
            p = seg(t, 0.7, 1.5); rr = 120 + p * 560
            d.ellipse([cx-rr, 880-rr*0.55, cx+rr, 880+rr*0.55],
                      outline=T["accent"] + (round(180*(1-p)),), width=7)
        slam(c, cx, 480, "哪里多，补哪里", 88, seg(t, 0.15, 0.65), T["accent"])
        chip(c, cx, 1345, "军官方案：给机翼加装甲", seg(t, 1.15, 1.6), (20,16,6), T["accent"] + (255,), 46)
    elif vt == "reversal":
        draw_plane(c, cx, 760, 330, t, holes=len(_HOLES), armor_wing=1.0, alpha=0.92)
        p = seg(t, 0.55, 1.0)
        if p > 0:  # 红色大叉划掉旧方案
            x0, y0, x1, y1 = 170, 470, 910, 1050
            d.line([x0, y0, lerp(x0, x1, p), lerp(y0, y1, p)], fill=RED + (255,), width=34)
            d.line([x1, y0, lerp(x1, x0, p), lerp(y0, y1, p)], fill=RED + (255,), width=34)
        slam(c, cx, 1240, "正好反了", 168, seg(t, 0.75, 1.3), (255,255,255),
             block=RED, block_color=T["accent"])
    elif vt == "sample_split":
        slam(c, cx, 470, "你只统计了回来的", 76, seg(t, 0.1, 0.6), T["ink"])
        # 左: 看到的样本框
        d.rounded_rectangle([96, 580, 512, 1240], 28, fill=T["card"] + (235,),
                            outline=T["accent"], width=5)
        chip(c, 304, 650, "看得到的", seg(t, 0.4, 0.8), (20,16,6), T["accent"] + (255,), 44)
        for i, (dx, dy) in enumerate([(-95, 130), (95, 130), (0, 330)]):
            draw_plane(c, 304+dx, 720+dy, 105, t, alpha=seg(t, 0.5+i*0.25, 1.0+i*0.25))
        chip(c, 304, 1170, "样本 ×3", seg(t, 1.2, 1.6), T["ink"], (18,20,26,255), 44)
        # 右: 没看到的, 坠落消失
        d.rounded_rectangle([568, 580, 984, 1240], 28, fill=(10,12,18,235),
                            outline=RED, width=5)
        chip(c, 776, 650, "没被统计的", seg(t, 0.7, 1.1), (255,255,255), RED + (255,), 44)
        for i, (dx, dy) in enumerate([(-95, 110), (95, 110), (-95, 320), (95, 320)]):
            fp = seg(t, 1.0+i*0.35, 2.2+i*0.35)
            draw_plane(c, 776+dx, 720+dy, 105, t, ghost=True, alpha=fp*0.85)
            draw_plane(c, 776+dx, 720+dy+fp*fp*300, 105, t, ang=fp*2.4,
                       alpha=1-fp*0.92, body=(120,126,138))
            if fp > 0.15:
                sx, sy = 776+dx, 720+dy+fp*fp*300
                for k in range(6):
                    r = 12 + k*11 + fp*26
                    d.ellipse([sx-r, sy-r*0.7-k*22, sx+r, sy+r*0.7-k*22],
                              fill=(90,94,104, round(120*(1-fp))), outline=None)
        chip(c, 776, 1170, "样本之外 ×4", seg(t, 1.5, 1.9), (255,255,255), RED + (255,), 44)
    elif vt == "engine_blank":
        slam(c, cx, 470, "没弹孔 = 安全？", 92, seg(t, 0.1, 0.6), T["ink"])
        zoom = lerp(420, 505, ease(seg(t, 0, dur)))
        draw_plane(c, cx, 905, zoom, t, holes=len(_HOLES), engine_glow=1.0)
        p = seg(t, dur-1.3, dur-0.5)
        if p > 0:  # 等号被划掉
            d.line([cx-150, 520, lerp(cx-150, cx+170, p), 430], fill=RED + (255,), width=22)
        chip(c, cx, 1300, "发动机：一片空白", seg(t, 0.8, 1.3), (10,16,22), T["accent2"] + (255,), 46)
    elif vt == "engine_hit":
        hit = seg(t, 1.15, 1.3)
        fall = seg(t, 1.35, dur - 0.3)
        gx, gy = cx, 830
        draw_plane(c, gx, gy, 400, t, ghost=True, alpha=seg(t, 1.5, 2.2))
        px = gx + fall*fall*260; py = gy + fall*fall*620
        draw_plane(c, px, py, 400*(1-fall*0.35), t, ang=fall*2.7,
                   alpha=1-fall*0.85, holes=6)
        if t < 1.2:  # 瞄准圈锁定发动机
            ec = (cx - 0.40*400, gy - 0.015*400); rr = lerp(210, 92, ease(seg(t, 0.1, 1.1)))
            dashed_ellipse(d, [ec[0]-rr, ec[1]-rr, ec[0]+rr, ec[1]+rr], RED + (255,), width=7)
            d.line([ec[0]-rr-36, ec[1], ec[0]-rr+30, ec[1]], fill=RED+(255,), width=7)
            d.line([ec[0]+rr-30, ec[1], ec[0]+rr+36, ec[1]], fill=RED+(255,), width=7)
        if hit > 0 and fall < 0.9:  # 命中火光 + 烟迹
            ec = (px - 0.40*400*(1-fall*0.35), py)
            fr = (1-fall) * 150 + 40
            d.ellipse([ec[0]-fr, ec[1]-fr, ec[0]+fr, ec[1]+fr],
                      fill=(255, 140, 40, round(200*(1-fall))))
            d.ellipse([ec[0]-fr*0.55, ec[1]-fr*0.55, ec[0]+fr*0.55, ec[1]+fr*0.55],
                      fill=(255, 220, 130, round(230*(1-fall))))
            import random
            rng = random.Random(42)
            for k in range(16):
                u = k / 16
                sx = lerp(gx-160, px-120, u) + rng.uniform(-36, 36)
                sy = lerp(gy, py, u) - u*90 + rng.uniform(-24, 24)
                r = 16 + u*44
                d.ellipse([sx-r, sy-r*0.75, sx+r, sy+r*0.75],
                          fill=(96,100,110, round(130*fall*(1-u*0.5))))
        slam(c, cx, 470, "发动机中弹", 96, seg(t, 0.15, 0.65), RED)
        slam(c, cx, 1330, "根本没回来", 116, seg(t, dur-1.5, dur-0.9), (255,255,255),
             block=RED, block_color=T["accent"])
    elif vt == "armor_compare":
        slam(c, cx, 460, "装甲该补在哪？", 84, seg(t, 0.1, 0.6), T["ink"])
        for side, (label, wing, eng, colr, bar) in enumerate([
                ("军官：补机翼", 1.0, 0.0, RED, 0.30), ("沃尔德：补发动机", 0.0, 1.0, T["accent"], 0.96)]):
            px = 300 if side == 0 else 780
            draw_plane(c, px, 820, 235, t, holes=len(_HOLES),
                       armor_wing=wing*seg(t, 0.6+side*0.5, 1.15+side*0.5),
                       armor_engine=eng*seg(t, 0.6+side*0.5, 1.15+side*0.5),
                       engine_glow=eng)
            chip(c, px, 1120, label, seg(t, 0.8+side*0.5, 1.25+side*0.5),
                 (255,255,255) if side == 0 else (20,16,6), colr + (255,), 42)
            # 条形生长 (定性示意, 无数字)
            bp = ease(seg(t, 1.3+side*0.4, 2.2+side*0.4))
            d.rounded_rectangle([px-190, 1210, px+190, 1262], 14, fill=T["card"] + (255,),
                                outline=T["line"], width=3)
            if bp > 0:
                d.rounded_rectangle([px-190, 1210, px-190+380*bar*bp, 1262], 14, fill=colr + (255,))
            mark = "✕ 补错" if side == 0 else "✓ 补对"
            chip(c, px, 1345, mark, seg(t, 1.9+side*0.4, 2.35+side*0.4),
                 (255,255,255) if side == 0 else (20,16,6), colr + (255,), 46)
    elif vt == "concept_filter":
        # 样本过滤演示: 40 个点, 滤掉大半, 只剩幸存者被看见
        import random
        rng = random.Random(7)
        dots = [(rng.uniform(150, 930), rng.uniform(500, 980)) for _ in range(40)]
        sweep = seg(t, 0.7, 2.0)
        d.line([lerp(110, 970, sweep), 460, lerp(110, 970, sweep), 1030],
               fill=T["accent"] + (200,), width=6)
        for i, (dx, dy) in enumerate(dots):
            survivor = i % 5 == 0
            passed = dx < lerp(110, 970, sweep)
            if not passed:
                d.ellipse([dx-13, dy-13, dx+13, dy+13], fill=T["muted"] + (200,))
            elif survivor:
                r = 20 + 5*math.sin(t*5+i)
                d.ellipse([dx-r, dy-r, dx+r, dy+r], fill=T["accent"] + (255,),
                          outline=(255,255,255,255), width=3)
            else:
                drop = seg(t, 0.7 + (dx-110)/860*1.3, 1.6 + (dx-110)/860*1.3)
                yy = dy + drop*drop*330
                d.ellipse([dx-13, yy-13, dx+13, yy+13],
                          fill=(100,106,118, round(190*(1-drop))))
        chip(c, cx, 1100, "只看活下来的样本", seg(t, 1.6, 2.1), T["ink"], (18,20,26,255), 46)
        slam(c, cx, 1285, "幸存者偏差", 140, seg(t, dur-1.9, dur-1.2), (20,16,6),
             block=T["accent"], block_color=RED, stroke_color=(255, 244, 214))
    elif vt == "stage":
        # 聚光灯舞台: 台上一人, 台下众多暗影
        d.polygon([(cx-70, 400), (cx+70, 400), (cx+330, 1080), (cx-330, 1080)],
                  fill=T["accent"] + (52,))
        d.ellipse([cx-330, 1010, cx+330, 1150], fill=T["accent"] + (70,))
        draw_person(c, cx, 830, 190, T["ink"], alpha=seg(t, 0.3, 0.9))
        d.rounded_rectangle([cx-120, 980, cx+120, 1080], 14, fill=T["card"] + (255,),
                            outline=T["accent"], width=4)
        chip(c, cx, 1030, "成功经验", seg(t, 0.8, 1.25), T["accent"], (18,20,26,0), 42)
        for i in range(9):
            px = 150 + i * 97; py = 1175 + (i % 2) * 85
            draw_person(c, px, py, 62, (70,76,88), alpha=seg(t, 1.0+i*0.12, 1.6+i*0.12))
        slam(c, cx, 480, "台上全是活下来的", 80, seg(t, 0.15, 0.65), T["ink"])
        chip(c, cx, 1355, "台下的人，没机会开口", seg(t, dur-1.6, dur-1.0),
             (255,255,255), RED + (255,), 44)
    elif vt == "path_fail":
        slam(c, cx, 470, "同样的方法", 88, seg(t, 0.1, 0.6), T["ink"])
        # 路径 + 终点旗
        pts = [(150, 1180), (360, 1010), (300, 830), (560, 760), (700, 600), (880, 520)]
        prog = ease(seg(t, 0.4, dur-0.6))
        for i in range(len(pts)-1):
            d.line([pts[i], pts[i+1]], fill=T["line"] + (255,), width=14)
        d.line([880, 520, 880, 400], fill=T["accent"] + (255,), width=8)
        d.polygon([(880, 400), (975, 432), (880, 464)], fill=T["accent"] + (255,))
        def path_at(u):
            total_len = sum(math.hypot(pts[i+1][0]-pts[i][0], pts[i+1][1]-pts[i][1])
                            for i in range(len(pts)-1)); target = u * total_len; acc = 0
            for i in range(len(pts)-1):
                ln = math.hypot(pts[i+1][0]-pts[i][0], pts[i+1][1]-pts[i][1])
                if acc + ln >= target:
                    f = (target-acc)/ln
                    return lerp(pts[i][0], pts[i+1][0], f), lerp(pts[i][1], pts[i+1][1], f)
                acc += ln
            return pts[-1]
        for i in range(6):
            limit = [1.0, 0.72, 0.55, 0.40, 0.26, 0.14][i]
            u = min(prog, limit)
            px, py = path_at(u)
            fallen = prog > limit + 0.04 and limit < 1
            fp = seg(t, 0.4 + limit*(dur-1.0), 1.1 + limit*(dur-1.0)) if fallen else 0
            draw_person(c, px, py-66+fp*70, 72,
                        T["accent"] if limit == 1 else T["ink"],
                        alpha=1-fp*0.75, fall=fp)
            if fallen and fp > 0.3:
                chip(c, px, py-185, "✕", fp, (255,255,255), RED + (255,), 40)
        chip(c, cx, 1305, "失败的人，不会上台", seg(t, dur-1.6, dur-1.0),
             (255,255,255), RED + (255,), 48)
    elif vt == "missing_question":
        # 样本框扩张: 框外没被统计的飞机逐个显形
        expand = ease(seg(t, 0.6, 2.0))
        x0 = lerp(300, 90, expand); x1 = lerp(780, 990, expand)
        y0 = lerp(620, 500, expand); y1 = lerp(1010, 1120, expand)
        d.rounded_rectangle([x0, y0, x1, y1], 30, outline=T["accent"], width=7)
        chip(c, cx, y0-6, "你的样本", seg(t, 0.3, 0.8), (20,16,6), T["accent"] + (255,), 44)
        for dx, dy in [(-150, 0), (150, 0), (0, 40)]:
            draw_plane(c, cx+dx, 815+dy, 120, t)
        ghosts = [(205, 585), (875, 585), (205, 1025), (875, 1025)]
        for i, (gx, gy) in enumerate(ghosts):
            draw_plane(c, gx, gy, 92, t, ghost=True,
                       alpha=seg(t, 1.1+i*0.28, 1.8+i*0.28))
        slam(c, cx, 1310, "没被统计的，是谁？", 92, seg(t, dur-1.8, dur-1.1),
             (255,255,255), block=RED, block_color=T["accent"])
    else:  # 兜底: 大字标题 + 原场景
        draw_scene(c, meta, sent, t, dur, idx, total)
        if v.get("heading"):
            slam(c, cx, 1250, v["heading"], 92, seg(t, 0.2, 0.7), T["accent"])

def draw_sentence_fx2(theme, meta, sent, t, dur, idx, total):
    T = {k: hex2rgb(v) for k, v in theme.items()}
    frame = fx2_background(theme, t, idx)
    scene = Canvas(theme, transparent=True)
    draw_scene_fx2(scene, meta, sent, t, dur, idx, total)
    # 强镜头: 推/拉 10-12% + 开场甩镜平移 + 冲击震动
    u = ease(clamp01(t / max(dur, 0.01)))
    if idx % 2 == 0: scale = lerp(1.01, 1.13, u)
    else: scale = lerp(1.13, 1.02, u)
    whip = (1 - ease(seg(t, 0, 0.42))) * (190 if idx % 2 == 0 else -190)
    pan_x = whip + lerp(-26, 26, u) * (1 if idx % 2 == 0 else -1)
    pan_y = lerp(18, -18, u)
    shake = 0.0
    vt = sent.get("visual", {}).get("type", "")
    for hit_t, amp in [(0.8, 13), (1.22, 17)]:
        if (vt == "reversal" and hit_t == 0.8) or (vt == "engine_hit" and hit_t == 1.22):
            dt = t - hit_t
            if 0 <= dt < 0.45: shake = amp * (1 - dt/0.45) * math.sin(dt * 90)
    sw, sh = round(W*scale), round(H*scale)
    scene_img = scene.img.resize((sw, sh), Image.BILINEAR)
    fr = frame
    fr.alpha_composite(scene_img, (round((W-sw)/2 + pan_x + shake),
                                   round((H-sh)/2 + pan_y + shake*0.6)))
    # 色块扫切转场 (场景层之上, 字幕层之下): 三色斜带句首横扫, 不整屏遮盖
    wp = seg(t, 0, 0.34)
    if 0 < wp < 1:
        edge = lerp(-560, W + 560, ease(wp))
        wd = ImageDraw.Draw(fr, "RGBA")
        for off, colr, wid in [(0, T["accent"], 300), (300, RED, 110), (410, T["accent2"], 150)]:
            e = edge - off
            wd.polygon([(e-wid-420, H), (e-420, 0), (e, 0), (e-wid, H)], fill=colr + (255,))
    frame = fr.convert("RGB")
    top = Canvas(theme); top.img = frame; top.d = ImageDraw.Draw(frame, "RGBA")
    draw_header(top, meta, idx, total)
    draw_subtitle(top, sent, t, dur)
    return frame


def draw_sentence(theme, meta, sent, t, dur, idx, total, fx=False, fx2=False):
    if fx2: return draw_sentence_fx2(theme, meta, sent, t, dur, idx, total)
    if fx: return draw_sentence_fx(theme, meta, sent, t, dur, idx, total)
    c = Canvas(theme)
    draw_header(c, meta, idx, total)
    draw_scene(c, meta, sent, t, dur, idx, total)
    draw_subtitle(c, sent, t, dur)
    return c.img

def render_segment(theme, meta, sent, dur, idx, total, out_mp4, fx=False, next_sent=None, next_dur=None, fx2=False):
    n = max(1, round(dur*FPS))
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-an",
           "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "medium",
           "-crf", "18", "-profile:v", "high", "-level", "4.0", str(out_mp4)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    # FX 转场: 句间 0.35s 停顿期内交叉淡化到下一句首帧; 末句淡至底色
    trans_img, trans_len = None, 0.35
    if fx:
        if next_sent is not None:
            trans_img = draw_sentence(theme, meta, next_sent, 0, next_dur or dur, idx+1, total, fx=True)
        else:
            trans_img = Image.new("RGB", (W, H), hex2rgb(theme["bg"])); trans_len = 0.5
    for i in range(n):
        t = i/FPS
        img = draw_sentence(theme, meta, sent, t, dur, idx, total, fx=fx, fx2=fx2)
        if trans_img is not None and t > dur - trans_len:
            a = ease(min(1, (t - (dur - trans_len)) / trans_len))
            img = Image.blend(img, trans_img, a)
        p.stdin.write(img.tobytes())
    p.stdin.close(); p.wait()
    assert p.returncode == 0, "segment encode failed"

# ---------- 构建 (哈希缓存 = 局部返工) ----------
def sent_hash(sent, theme_name, pron, fx=False, fx2=False):
    payload = {"s": sent, "theme": theme_name, "pron": pron, "v": 2}
    if fx: payload["fx"] = True  # 仅 FX 时入哈希, 保 v1 缓存不变
    if fx2: payload["fx2"] = 2
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False,
                         sort_keys=True).encode()).hexdigest()[:16]

def build(proj, force=False, fx=None, fx2=None):
    t_start = time.time()
    proj = Path(proj)
    doc = yaml.safe_load((proj / "script.yaml").read_text(encoding="utf-8"))
    meta, sents = doc["meta"], doc["sentences"]
    if fx is None: fx = bool(meta.get("fx", False))
    if fx2 is None: fx2 = bool(meta.get("fx2", False))
    theme_name = meta.get("theme", "A-浅底学术"); theme = THEMES[theme_name]
    pron = json.loads((ROOT / "pronunciation.json").read_text(encoding="utf-8"))
    cache = proj / ".cache"; cache.mkdir(exist_ok=True)
    out = proj / "out"; out.mkdir(exist_ok=True)
    tts = None; rebuilt, reused, assets = [], [], []
    seg_files, wav_files, durs, hashes, synth_sec = [], [], [], [], {}
    # 第一遍: 配音 (FX 转场需预知下一句时长, 故先齐音频)
    for idx, sent in enumerate(sents):
        h = sent_hash(sent, theme_name, pron, fx, fx2)
        seg = cache / f"{sent['id']}-{h}.mp4"; wav = cache / f"{sent['id']}-{h}.wav"
        hashes.append(h); seg_files.append(seg); wav_files.append(wav)
        if force or not wav.exists():
            t0 = time.time()
            if tts is None: tts = PiperTTS()
            tts.synth(speak_text(sent["text"], pron), wav)
            synth_sec[sent["id"]] = time.time() - t0
        durs.append(wav_duration(wav) + 0.35)  # 句间停顿
    # 第二遍: 画面片段
    for idx, sent in enumerate(sents):
        seg, wav, h = seg_files[idx], wav_files[idx], hashes[idx]
        if force or not seg.exists() or sent["id"] in synth_sec:
            t0 = time.time()
            render_segment(theme, meta, sent, durs[idx], idx, len(sents), seg, fx=fx, fx2=fx2,
                           next_sent=sents[idx+1] if idx+1 < len(sents) else None,
                           next_dur=durs[idx+1] if idx+1 < len(sents) else None)
            rebuilt.append({"id": sent["id"], "hash": h,
                            "sec": round(synth_sec.get(sent["id"], 0) + time.time()-t0, 2)})
        else:
            reused.append(sent["id"])
        assets.append({"id": sent["id"], "hash": h, "source": sent.get("source", ""),
                       "status": sent.get("status", ""), "tts": PiperTTS.name,
                       "gen_attempts": 1, "cost_cny": 0})
    # 合成: 视频 concat + 音频 concat(补停顿) + loudnorm -14 LUFS
    vlist = cache / "vlist.txt"; vlist.write_text("".join(f"file '{p.resolve()}'\n" for p in seg_files))
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
        "-i", str(vlist), "-c", "copy", str(cache / "video.mp4")])
    inputs, filt = [], []
    for i, (wv, dur) in enumerate(zip(wav_files, durs)):
        inputs += ["-i", str(wv)]
        filt.append(f"[{i}:a]apad=whole_dur={dur:.3f}[a{i}]")
    filt.append("".join(f"[a{i}]" for i in range(len(wav_files))) +
                f"concat=n={len(wav_files)}:v=0:a=1[aout]")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex",
        ";".join(filt), "-map", "[aout]", "-c:a", "pcm_s16le", str(cache / "audio_raw.wav")])
    # 两遍 loudnorm: 先测后调 (单遍实测偏差可达1.1LU)
    meas = subprocess.run(["ffmpeg", "-i", str(cache / "audio_raw.wav"), "-af",
        "loudnorm=I=-14:TP=-1:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    m = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", meas).group())
    ln = (f"loudnorm=I=-14:TP=-1:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
          f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
          f":offset={m['target_offset']}:linear=true")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", str(cache / "audio_raw.wav"),
        "-af", ln, "-c:a", "aac", "-b:a", "192k", str(cache / "audio.m4a")])
    final = out / "final.mp4"
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", str(cache / "video.mp4"),
        "-i", str(cache / "audio.m4a"), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
        "-c:a", "copy", "-movflags", "+faststart", str(final)])
    # SRT (讲稿直出)
    def ts(x): return f"{int(x//3600):02d}:{int(x%3600//60):02d}:{x%60:06.3f}".replace(".", ",")
    srt, tcur = [], 0.0
    for sent, dur in zip(sents, durs):
        cues = subtitle_cues(sent["text"]); tot = sum(len(c) for c in cues) or 1; acc = tcur
        for cu in cues:
            cd = dur * len(cu)/tot
            srt.append(f"{len(srt)+1}\n{ts(acc)} --> {ts(acc+cd)}\n" + "\n".join(wrap14(cu)) + "\n")
            acc += cd
        tcur += dur
    (out / "subtitles.srt").write_text("\n".join(srt), encoding="utf-8")
    (out / "assets.json").write_text(json.dumps(
        {"theme": theme_name, "fx": fx, "fx2": fx2, "sentences": assets}, ensure_ascii=False, indent=1), encoding="utf-8")
    log = {"time": time.strftime("%F %T"), "rebuilt": rebuilt, "reused": reused,
           "total_sec": round(time.time()-t_start, 2), "duration_sec": round(sum(durs), 2)}
    with open(out / "changelog.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(log, ensure_ascii=False) + "\n")
    print(json.dumps(log, ensure_ascii=False, indent=1))
    print("成片:", final)
    return log

def qa(proj):
    proj = Path(proj); final = proj / "out/final.mp4"
    doc = yaml.safe_load((proj / "script.yaml").read_text(encoding="utf-8"))
    theme = THEMES[doc["meta"].get("theme", "A-浅底学术")]
    checks = []
    probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
        "-show_format", "-of", "json", str(final)]))
    vs = next(s for s in probe["streams"] if s["codec_type"] == "video")
    checks.append(("编码 yuv420p 标准范围 (小米可播)", vs["pix_fmt"] == "yuv420p", vs["pix_fmt"]))
    checks.append(("分辨率 1080x1920", (vs["width"], vs["height"]) == (1080, 1920),
                   f"{vs['width']}x{vs['height']}"))
    ln = subprocess.run(["ffmpeg", "-i", str(final), "-af", "loudnorm=print_format=json",
        "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.search(r'"input_i"\s*:\s*"(-?[\d.]+)"', ln)
    lufs = float(m.group(1)) if m else None
    checks.append(("响度 -14±1 LUFS (惯例)", lufs is not None and abs(lufs+14) <= 1, f"{lufs} LUFS"))
    for fg, bg, need in [("ink", "bg", 4.5), ("muted", "bg", 4.5), ("accent", "bg", 3.0)]:
        r = contrast(theme[fg], theme[bg])
        checks.append((f"对比度 {fg}/{bg} ≥{need}:1 (WCAG A级)", r >= need, f"{r:.2f}:1"))
    checks.append(("字体简体字面", "SC" in font(FONT_B, 40).getname()[0], font(FONT_B, 40).getname()[0]))
    bad = [s["id"] for s in doc["sentences"] if s.get("status") == "待核"]
    checks.append(("待核项清零", not bad, f"待核: {bad or '无'}"))
    ok = True
    for name, passed, detail in checks:
        print(("PASS " if passed else "FAIL ") + name + f"  [{detail}]"); ok &= passed
    print("提醒: 发布时须主动声明 AI 合成内容 (配音为 AI 合成), 不得删除平台标识。")
    print("QA:", "全部通过" if ok else "有未通过项")
    return ok

def directions(proj, outdir):
    proj = Path(proj); outdir = Path(outdir); outdir.mkdir(parents=True, exist_ok=True)
    doc = yaml.safe_load((proj / "script.yaml").read_text(encoding="utf-8"))
    sent = next(s for s in doc["sentences"] if s["visual"]["type"] == "compare")
    idx = doc["sentences"].index(sent)
    for name, theme in THEMES.items():
        img = draw_sentence(theme, doc["meta"], sent, 3.0, 6.0, idx, len(doc["sentences"]))
        p = outdir / f"方向{name}.png"; img.save(p); print(p)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("proj"); b.add_argument("--force", action="store_true"); b.add_argument("--fx", action="store_true", help="动画特效模式 (默认关; 或 script meta fx:true)"); b.add_argument("--fx2", action="store_true", help="强特效视觉演示模式 (默认关; 或 script meta fx2:true)")
    q = sub.add_parser("qa"); q.add_argument("proj")
    d = sub.add_parser("directions"); d.add_argument("proj"); d.add_argument("outdir")
    a = ap.parse_args()
    if a.cmd == "build": build(a.proj, a.force, fx=True if a.fx else None, fx2=True if a.fx2 else None)
    elif a.cmd == "qa": sys.exit(0 if qa(a.proj) else 1)
    elif a.cmd == "directions": directions(a.proj, a.outdir)
