"""vp_render: 通用画面渲染 + FX/FX2 通用动效 (Phase3 从 vp.py 拆出)。
题材专属分镜在 legacy_content.py, 不在此。"""
import math, subprocess
import vp_core as C
from PIL import Image, ImageDraw, ImageFilter
from vp_subtitles import subtitle_cues, wrap14, cue_at

# ---------- 画面渲染 ----------
def ease(t): return 1 - (1-t)**3
class Canvas:
    def __init__(self, theme, size=None, transparent=False):
        size = size or (C.W, C.H)
        self.t = {k: C.hex2rgb(v) for k, v in theme.items()}
        self.transparent = transparent
        self.img = (Image.new("RGBA", size, (0, 0, 0, 0)) if transparent
                    else Image.new("RGB", size, self.t["bg"]))
        self.d = ImageDraw.Draw(self.img, "RGBA")
    def col(self, color, a=1.0):
        # 不透明模式: 与旧 C.blend(bg,color,a) 完全一致; 透明层: 真 alpha
        return color + (round(255*a),) if self.transparent else C.blend(self.t["bg"], color, a)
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
    c.text((C.SAFE["x0"], 300), meta.get("series", ""), C.font(C.FONT_R, 34), T["muted"])
    pw = (C.SAFE["x1"]-C.SAFE["x0"]) * (idx+1)/total
    d.rounded_rectangle([C.SAFE["x0"], 352, C.SAFE["x1"], 360], 4, fill=T["line"])
    d.rounded_rectangle([C.SAFE["x0"], 352, C.SAFE["x0"]+pw, 360], 4, fill=T["accent"])

def draw_scene(c, meta, sent, t, dur, idx, total):
    """场景层: 元素逐个淡入上移 (Mayer 信令/时间邻近)。"""
    T, d = c.t, c.d
    v = sent.get("visual", {"type": "statement"})
    vt = v.get("type", "statement")
    def reveal(i):  # 第 i 个元素的入场进度
        return ease(min(1, max(0, (t - 0.25*i) / 0.45)))
    if vt == "title":
        a = reveal(0)
        c.para(C.SAFE["x0"], 640, v.get("heading", ""), C.font(C.FONT_B, 96), T["ink"], 768, 128, a)
        a = reveal(1)
        d.rectangle([C.SAFE["x0"], 640+128*2+30, C.SAFE["x0"]+120, 640+128*2+42], fill=c.col(T["accent"], a))
        c.para(C.SAFE["x0"], 640+128*2+80, v.get("sub", ""), C.font(C.FONT_R, 44), T["muted"], 768, 64, a)
    elif vt == "flow":
        c.para(C.SAFE["x0"], 430, v.get("heading", ""), C.font(C.FONT_B, 64), T["ink"], 768, 84, reveal(0))
        nodes = v["nodes"]; y = 600
        for i, n in enumerate(nodes):
            a = reveal(i+1); dy = (1-a)*36
            col = T["accent"] if i == len(nodes)-1 else T["ink"]
            d.rounded_rectangle([C.SAFE["x0"], y+dy, C.SAFE["x1"], y+118+dy], 24,
                                fill=c.col(T["card"], a), outline=c.col(T["line"], a), width=2)
            c.text((C.SAFE["x0"]+36, y+30+dy), n, C.font(C.FONT_B, 46), col, alpha=a)
            if i < len(nodes)-1:
                ax = (C.SAFE["x0"]+C.SAFE["x1"])/2
                d.line([ax, y+122+dy, ax, y+162+dy], fill=c.col(T["accent"], a), width=6)
                d.polygon([(ax-14, y+150+dy), (ax+14, y+150+dy), (ax, y+172+dy)], fill=c.col(T["accent"], a))
            y += 176
    elif vt == "compare":
        c.para(C.SAFE["x0"], 430, v.get("heading", ""), C.font(C.FONT_B, 64), T["ink"], 768, 84, reveal(0))
        for side, key in enumerate(["left", "right"]):
            a = reveal(side+1); dy = (1-a)*36
            x0 = C.SAFE["x0"] + side*400; x1 = x0 + 368
            col = T["accent"] if side == 0 else T["accent2"]
            d.rounded_rectangle([x0, 590+dy, x1, 1180+dy], 28,
                                fill=c.col(T["card"], a), outline=c.col(col, a), width=4)
            c.para(x0+28, 640+dy, v[key]["label"], C.font(C.FONT_B, 50), col, 312, 66, a)
            yy = 820+dy
            for it in v[key]["items"]:
                yy = c.para(x0+28, yy, "· " + it, C.font(C.FONT_R, 42), T["ink"], 312, 60, a) + 26
    elif vt == "statement":
        a = reveal(0)
        if v.get("kicker"):
            c.text((C.SAFE["x0"], 560), v["kicker"], C.font(C.FONT_B, 40), T["accent"], alpha=a)
        c.para(C.SAFE["x0"], 660, v.get("heading", sent["text"]), C.font(C.FONT_B, 78), T["ink"], 768, 108, a)
        if v.get("sub"):
            c.para(C.SAFE["x0"], 1020, v["sub"], C.font(C.FONT_R, 46), T["muted"], 768, 68, reveal(1))
    else:
        raise ValueError(f"未知 visual.type: {vt!r} (句 {sent.get('id')}); 通用类型: {sorted(C.GENERIC_TYPES)}")
def draw_subtitle(c, sent, t, dur):
    """字幕 (烧录): 当前 cue 按实际语音时长的时间轴定位; 底边<=1540。FX 下不参与镜头运动。"""
    d = c.d
    speech = max(dur - C.PAUSE_SEC, 0.01)  # dur 含句间停顿, cue 只占语音区间
    cur = cue_at(sent["text"], speech, t)
    lines = wrap14(cur)
    f = C.font(C.FONT_B, 66)  # 行高约80px = 画面高4.2% (BBC 3.9-4.5%)
    box_h = len(lines)*82 + 36
    y1 = C.SAFE["sub_bottom"]; y0 = y1 - box_h
    d.rounded_rectangle([C.SAFE["x0"]-24, y0, C.SAFE["x1"]+24, y1], 20, fill=(0, 0, 0, 165))
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=f)
        d.text(((C.W-tw)/2, y0+18+i*82), ln, font=f, fill=(255, 255, 255))

# ---------- FX 层 (默认关; meta fx:true 或 build --fx 开启) ----------
# 设计纪律: 特效服务信令与节奏。粒子在文字层之下; 字幕/页眉不参与镜头运动;
# 镜头幅度小 (缩放<=3.5%, 平移<=24px), 不抢内容。
BG_PAD_X, BG_PAD_Y = 40, 60
_bg_cache = {}
def fx_background(theme):
    """预计算背景层: 纵向渐变 + 两团柔光晕 (语义色低透明), 尺寸含视差余量。"""
    key = (theme["bg"], C.W, C.H)
    if key in _bg_cache: return _bg_cache[key]
    T = {k: C.hex2rgb(v) for k, v in theme.items()}
    bw, bh = C.W + 2*BG_PAD_X, C.H + 2*BG_PAD_Y
    img = Image.new("RGB", (bw, bh), T["bg"])
    d = ImageDraw.Draw(img, "RGBA")
    top = C.blend(T["bg"], T["accent2"], 0.10)   # 上部微亮
    bot = C.blend(T["bg"], (0, 0, 0), 0.25)      # 下部压暗 (浅底主题亦成立)
    for y in range(bh):
        u = y / bh
        col = C.blend(top, T["bg"], min(1, u*2)) if u < 0.5 else C.blend(T["bg"], bot, (u-0.5)*2)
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
    T = {k: C.hex2rgb(v) for k, v in theme.items()}
    bw, bh = C.W + 2*BG_PAD_X, C.H + 2*BG_PAD_Y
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
        if -8 < x < C.W+8 and -8 < y < C.H+8:
            d.ellipse([x-r, y-r, x+r, y+r], fill=C.blend(T["bg"], colr, a))

def draw_sentence_fx(theme, meta, sent, t, dur, idx, total):
    u = ease(min(1, t / max(dur, 0.01)))          # 本句镜头进度 (ease-out)
    push = (idx % 2 == 0)                          # 偶句推近, 奇句拉远, 交替呼吸
    scale = 1.0 + 0.035*u if push else 1.035 - 0.035*u
    pan_x = (-12 + 24*u) if push else (12 - 24*u)  # 缓慢平移
    pan_y = -8*u if push else 8*u
    # 背景层 (含粒子): 以 0.4 倍幅度反向移动 = 视差
    ox = round(BG_PAD_X - pan_x*0.4); oy = round(BG_PAD_Y - pan_y*0.4)
    frame = fx_background(theme).crop((ox, oy, ox+C.W, oy+C.H))
    fx_particles_draw(frame, theme, idx, t, ox, oy)
    # 场景层: 透明画布 -> 镜头缩放/平移 -> 合成 (粒子在其下, 不脏字)
    scene = Canvas(theme, transparent=True)
    draw_scene(scene, meta, sent, t, dur, idx, total)
    sw, sh = round(C.W*scale), round(C.H*scale)
    scene_img = scene.img.resize((sw, sh), Image.BILINEAR)
    frame_rgba = frame.convert("RGBA")
    frame_rgba.alpha_composite(scene_img, (round((C.W-sw)/2 + pan_x), round((C.H-sh)/2 + pan_y)))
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
    f = C.font(C.FONT_B, size)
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
    p = clamp01(p); f = C.font(C.FONT_B, size)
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
        _particle_cache[idx] = [(rng.uniform(0, C.W), rng.uniform(0, C.H), rng.uniform(1.6, 4.6),
                                 rng.uniform(26, 78), rng.uniform(10, 34),
                                 rng.uniform(0, 6.28), rng.random() < 0.45,
                                 rng.randint(40, 120)) for _ in range(80)]
    return _particle_cache[idx]

def fx2_background(theme, t, idx):
    T = {k: C.hex2rgb(v) for k, v in theme.items()}
    frame = fx_background(theme).crop((BG_PAD_X, BG_PAD_Y, BG_PAD_X+C.W, BG_PAD_Y+C.H))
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
    for x in range(-92 + off, C.W + 92, 92):
        d.line([x, 0, x, C.H], fill=T["line"] + (44,), width=2)
    for y in range(-92 + int(t * 18) % 92, C.H + 92, 92):
        d.line([0, y, C.W, y], fill=T["line"] + (34,), width=2)
    # 等高线扩散
    for k in range(4):
        rr = ((t * 90 + k * 210) % 840) + 60
        d.ellipse([C.W/2-rr, 1560-rr*0.62, C.W/2+rr, 1560+rr*0.62],
                  outline=T["accent2"] + (max(0, 52 - int(rr*0.055)),), width=3)
    # 余烬粒子 (文字层之下)
    for x0, y0, r, speed, sway, phase, is_accent, aa in _particles(idx):
        x = x0 + math.sin(t*0.9 + phase) * sway
        y = (y0 - speed * t) % C.H
        colr = T["accent"] if is_accent else T["muted"]
        d.ellipse([x-r, y-r, x+r, y+r], fill=colr + (aa,))
    return fr


_legacy_warned = set()
def draw_scene_fx2(c, meta, sent, t, dur, idx, total):
    """通用强动态分镜。遗留题材类型转交 legacy_content 并警告; 未知类型报错。"""
    v = sent.get("visual", {}); vt = v.get("type", "statement")
    if vt in C.legacy_types():
        if vt not in _legacy_warned:
            _legacy_warned.add(vt)
            print(f"Legacy 警告: visual.type={vt} 为遗留题材分镜, 已转交 legacy_content 兼容渲染; 新项目请改用通用类型。")
        C.legacy().draw_legacy_scene(c, meta, sent, t, dur, idx, total)
    elif vt in C.GENERIC_TYPES:
        draw_scene(c, meta, sent, t, dur, idx, total)
        if v.get("heading"):
            slam(c, C.W / 2, 1250, v["heading"], 92, seg(t, 0.2, 0.7), c.t["accent"])
    else:
        raise ValueError(f"未知 visual.type: {vt!r} (句 {sent.get('id')}); 通用类型: {sorted(C.GENERIC_TYPES)}")

def draw_sentence_fx2(theme, meta, sent, t, dur, idx, total):
    T = {k: C.hex2rgb(v) for k, v in theme.items()}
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
    vt = sent.get("visual", {}).get("type", "")
    shake = C.legacy().shake_offset(vt, t) if vt in C.legacy_types() else 0.0
    sw, sh = round(C.W*scale), round(C.H*scale)
    scene_img = scene.img.resize((sw, sh), Image.BILINEAR)
    fr = frame
    fr.alpha_composite(scene_img, (round((C.W-sw)/2 + pan_x + shake),
                                   round((C.H-sh)/2 + pan_y + shake*0.6)))
    # 色块扫切转场 (场景层之上, 字幕层之下): 三色斜带句首横扫, 不整屏遮盖
    wp = seg(t, 0, 0.34)
    if 0 < wp < 1:
        edge = lerp(-560, C.W + 560, ease(wp))
        wd = ImageDraw.Draw(fr, "RGBA")
        for off, colr, wid in [(0, T["accent"], 300), (300, RED, 110), (410, T["accent2"], 150)]:
            e = edge - off
            wd.polygon([(e-wid-420, C.H), (e-420, 0), (e, 0), (e-wid, C.H)], fill=colr + (255,))
    frame = fr.convert("RGB")
    top = Canvas(theme); top.img = frame; top.d = ImageDraw.Draw(frame, "RGBA")
    draw_header(top, meta, idx, total)
    draw_subtitle(top, sent, t, dur)
    return frame


def _draw_sentence_design(theme, meta, sent, t, dur, idx, total, fx=False, fx2=False):
    if fx2: return draw_sentence_fx2(theme, meta, sent, t, dur, idx, total)
    if fx: return draw_sentence_fx(theme, meta, sent, t, dur, idx, total)
    c = Canvas(theme)
    draw_header(c, meta, idx, total)
    draw_scene(c, meta, sent, t, dur, idx, total)
    draw_subtitle(c, sent, t, dur)
    return c.img

def draw_sentence(theme, meta, sent, t, dur, idx, total, fx=False, fx2=False):
    """输出画幅适配: 设计画布 (1080x1920) 渲染后等比缩放居中, 余边填主题底色, 不裁切。"""
    if (C.W, C.H) == C.DESIGN:
        return _draw_sentence_design(theme, meta, sent, t, dur, idx, total, fx=fx, fx2=fx2)
    ow, oh = C.W, C.H
    C.W, C.H = C.DESIGN
    try:
        img = _draw_sentence_design(theme, meta, sent, t, dur, idx, total, fx=fx, fx2=fx2)
    finally:
        C.W, C.H = ow, oh
    scale = min(ow / C.DESIGN[0], oh / C.DESIGN[1])
    nw, nh = round(C.DESIGN[0] * scale), round(C.DESIGN[1] * scale)
    canvas = Image.new("RGB", (ow, oh), C.hex2rgb(theme["bg"]))
    canvas.paste(img.resize((nw, nh), Image.BILINEAR), ((ow - nw) // 2, (oh - nh) // 2))
    return canvas

def render_segment(theme, meta, sent, dur, idx, total, out_mp4, fx=False, next_sent=None, next_dur=None, fx2=False):
    n = max(1, round(dur*C.FPS))
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{C.W}x{C.H}", "-r", str(C.FPS), "-i", "-", "-an",
           "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "medium",
           "-crf", "18", "-profile:v", "high", "-level", "4.0", str(out_mp4)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    # FX 转场: 句间 0.35s 停顿期内交叉淡化到下一句首帧; 末句淡至底色
    trans_img, trans_len = None, 0.35
    if fx:
        if next_sent is not None:
            trans_img = draw_sentence(theme, meta, next_sent, 0, next_dur or dur, idx+1, total, fx=True)
        else:
            trans_img = Image.new("RGB", (C.W, C.H), C.hex2rgb(theme["bg"])); trans_len = 0.5
    for i in range(n):
        t = i/C.FPS
        img = draw_sentence(theme, meta, sent, t, dur, idx, total, fx=fx, fx2=fx2)
        if trans_img is not None and t > dur - trans_len:
            a = ease(min(1, (t - (dur - trans_len)) / trans_len))
            img = Image.blend(img, trans_img, a)
        p.stdin.write(img.tobytes())
    p.stdin.close(); p.wait()
    assert p.returncode == 0, "segment encode failed"
