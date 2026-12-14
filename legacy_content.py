"""legacy_content: 遗留题材内容包 (二战轰炸机/幸存者偏差专属分镜)。

Phase2 内容隔离: 此模块承载 V1 硬编码的题材专属视觉逻辑, 核心 vp.py 只保留
通用能力。旧项目使用下列 visual.type 时由核心自动转交本模块并打印 Legacy 警告;
新项目不应再使用这些类型。渲染结果与 V1 一致 (代码原样迁入, 仅 helper 改走 vp.*)。
"""
import math
import vp

LEGACY_TYPES = {"fleet_title", "holes", "armor_wrong", "reversal", "sample_split",
                "engine_blank", "engine_hit", "armor_compare", "concept_filter",
                "stage", "path_fail", "missing_question"}

def shake_offset(vt, t):
    """V1 专属冲击震动: reversal@0.8s / engine_hit@1.22s。返回 x 方向偏移。"""
    for hit_t, amp in [(0.8, 13), (1.22, 17)]:
        if (vt == "reversal" and hit_t == 0.8) or (vt == "engine_hit" and hit_t == 1.22):
            dt = t - hit_t
            if 0 <= dt < 0.45:
                return amp * (1 - dt / 0.45) * math.sin(dt * 90)
    return 0.0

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
    a = round(255 * vp.clamp01(alpha))
    if a <= 0: return
    pts = _xform(_PLANE, cx, cy, s, ang)
    if ghost:
        for i in range(len(pts)):
            p0, p1 = pts[i], pts[(i+1) % len(pts)]
            seglen = math.hypot(p1[0]-p0[0], p1[1]-p0[1]); n = max(1, int(seglen // 34))
            for k in range(n):
                u0, u1 = k/n, min(1, (k+0.55)/n)
                d.line([vp.lerp(p0[0],p1[0],u0), vp.lerp(p0[1],p1[1],u0),
                        vp.lerp(p0[0],p1[0],u1), vp.lerp(p0[1],p1[1],u1)],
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
            vp.dashed_ellipse(d, [ec[0]-er*1.75, ec[1]-er*1.75, ec[0]+er*1.75, ec[1]+er*1.75],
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
            p = vp.clamp01(armor_engine); rr = er * vp.lerp(2.6, 1.45, vp.ease_out_back(p))
            d.ellipse([ec[0]-rr, ec[1]-rr, ec[0]+rr, ec[1]+rr],
                      outline=T["accent"] + (round(a*min(1,p*2)),), width=max(8, round(s*0.045)))
    # 弹孔逐个打上 (红点 + 扩散环由调用方按 holes 小数部分处理最近一孔)
    whole = int(holes); frac = holes - whole
    for i, (hx, hy) in enumerate(_HOLES):
        if i > whole: break
        hc = _xform([(hx, hy)], cx, cy, s, ang)[0]
        pop = 1.0 if i < whole else vp.ease_out_back(frac)
        if pop <= 0: continue
        r = s * 0.045 * max(pop, 0.2)
        if i == whole and frac < 1:
            ring = r * (1 + frac * 3.2)
            d.ellipse([hc[0]-ring, hc[1]-ring, hc[0]+ring, hc[1]+ring],
                      outline=vp.RED + (round(a * (1-frac) * 0.9),), width=5)
        d.ellipse([hc[0]-r, hc[1]-r, hc[0]+r, hc[1]+r], fill=vp.RED + (a,))
        d.ellipse([hc[0]-r*0.45, hc[1]-r*0.45, hc[0]+r*0.45, hc[1]+r*0.45],
                  fill=(30, 8, 8, a))
    # 翼面装甲板 (金色, 砸落)
    if armor_wing > 0:
        p = vp.clamp01(armor_wing); drop = (1 - vp.ease_out_back(p)) * s * 0.55
        aa = round(a * min(1, p * 2.2))
        for sgn in (-1, 1):
            plate = [(sgn*.20,-.10),(sgn*.92,.14),(sgn*.94,.23),(sgn*.22,.28)]
            pp = _xform(plate, cx, cy - drop, s, ang)
            d.polygon(pp, fill=T["accent"] + (aa,), outline=(90, 62, 8, aa), width=4)
            for k in range(1, 5):
                u = k / 5
                p0 = _xform([(sgn*vp.lerp(.22,.92,u), vp.lerp(-.08,.15,u))], cx, cy-drop, s, ang)[0]
                p1 = _xform([(sgn*vp.lerp(.24,.94,u), vp.lerp(.27,.22,u))], cx, cy-drop, s, ang)[0]
                d.line([p0, p1], fill=(120, 84, 16, aa), width=3)


def draw_legacy_scene(c, meta, sent, t, dur, idx, total):
    """12 种遗留分镜 (V1 draw_scene_fx2 题材分支原样迁入)。"""
    """视觉演示分镜: 旁白讲到哪, 画面演到哪。排字只做标注。"""
    T, d = c.t, c.d
    v = sent.get("visual", {}); vt = v.get("type", "statement")
    u = vp.clamp01(t / max(dur, 0.01))
    cx = vp.W / 2
    if vt == "fleet_title":
        # 编队出发: 7 架飞机向上飞, 尾迹拉长; 大字砸入
        fleet = [(-300, 250, 150), (0, 60, 190), (300, 250, 150),
                 (-430, 520, 118), (430, 520, 118), (-190, 700, 104), (190, 700, 104)]
        fly = vp.ease(vp.seg(t, 0, dur)) * 330
        for dx, dy, s in fleet:
            px, py = cx + dx, 560 + dy - fly
            for k in range(3):
                d.line([px + (k-1)*s*0.34, py + s*0.95, px + (k-1)*s*0.34, py + s*0.95 + 90 + fly*0.55],
                       fill=T["accent2"] + (90,), width=5)
            draw_plane(c, px, py, s, t, alpha=vp.seg(t, 0, 0.5))
        vp.slam(c, cx, 1050, v.get("heading", ""), 132, vp.seg(t, 0.35, 0.95), T["ink"],
             block=T["accent"], block_color=vp.RED)
        vp.chip(c, cx, 1230, v.get("sub", ""), vp.seg(t, 0.9, 1.4), T["ink"], (18, 20, 26, 255), 42)
    elif vt == "holes":
        vp.slam(c, cx, 480, "弹孔在哪里？", 84, vp.seg(t, 0.1, 0.6), T["ink"])
        holes = vp.seg(t, 0.55, dur - 0.7) * len(_HOLES)
        draw_plane(c, cx, 920, 430, t, holes=holes, engine_glow=vp.seg(t, dur-1.6, dur-0.4))
        n = int(holes)
        vp.chip(c, 250, 620, f"弹孔 ×{n}", vp.seg(t, 0.5, 0.9), (255,255,255), vp.RED + (255,), 46)
        vp.chip(c, cx, 1225, "机翼 · 机身：密密麻麻", vp.seg(t, 1.0, 1.5), T["ink"], (18,20,26,255), 44)
        vp.chip(c, cx, 1305, "发动机 · 驾驶舱：几乎没有", vp.seg(t, dur-1.7, dur-1.0),
             (10,16,22), T["accent2"] + (255,), 44)
    elif vt == "armor_wrong":
        draw_plane(c, cx, 880, 430, t, holes=len(_HOLES),
                   armor_wing=vp.seg(t, 0.7, 1.25))
        if 0.7 < t < 1.5:  # 装甲落地震波
            p = vp.seg(t, 0.7, 1.5); rr = 120 + p * 560
            d.ellipse([cx-rr, 880-rr*0.55, cx+rr, 880+rr*0.55],
                      outline=T["accent"] + (round(180*(1-p)),), width=7)
        vp.slam(c, cx, 480, "哪里多，补哪里", 88, vp.seg(t, 0.15, 0.65), T["accent"])
        vp.chip(c, cx, 1345, "军官方案：给机翼加装甲", vp.seg(t, 1.15, 1.6), (20,16,6), T["accent"] + (255,), 46)
    elif vt == "reversal":
        draw_plane(c, cx, 760, 330, t, holes=len(_HOLES), armor_wing=1.0, alpha=0.92)
        p = vp.seg(t, 0.55, 1.0)
        if p > 0:  # 红色大叉划掉旧方案
            x0, y0, x1, y1 = 170, 470, 910, 1050
            d.line([x0, y0, vp.lerp(x0, x1, p), vp.lerp(y0, y1, p)], fill=vp.RED + (255,), width=34)
            d.line([x1, y0, vp.lerp(x1, x0, p), vp.lerp(y0, y1, p)], fill=vp.RED + (255,), width=34)
        vp.slam(c, cx, 1240, "正好反了", 168, vp.seg(t, 0.75, 1.3), (255,255,255),
             block=vp.RED, block_color=T["accent"])
    elif vt == "sample_split":
        vp.slam(c, cx, 470, "你只统计了回来的", 76, vp.seg(t, 0.1, 0.6), T["ink"])
        # 左: 看到的样本框
        d.rounded_rectangle([96, 580, 512, 1240], 28, fill=T["card"] + (235,),
                            outline=T["accent"], width=5)
        vp.chip(c, 304, 650, "看得到的", vp.seg(t, 0.4, 0.8), (20,16,6), T["accent"] + (255,), 44)
        for i, (dx, dy) in enumerate([(-95, 130), (95, 130), (0, 330)]):
            draw_plane(c, 304+dx, 720+dy, 105, t, alpha=vp.seg(t, 0.5+i*0.25, 1.0+i*0.25))
        vp.chip(c, 304, 1170, "样本 ×3", vp.seg(t, 1.2, 1.6), T["ink"], (18,20,26,255), 44)
        # 右: 没看到的, 坠落消失
        d.rounded_rectangle([568, 580, 984, 1240], 28, fill=(10,12,18,235),
                            outline=vp.RED, width=5)
        vp.chip(c, 776, 650, "没被统计的", vp.seg(t, 0.7, 1.1), (255,255,255), vp.RED + (255,), 44)
        for i, (dx, dy) in enumerate([(-95, 110), (95, 110), (-95, 320), (95, 320)]):
            fp = vp.seg(t, 1.0+i*0.35, 2.2+i*0.35)
            draw_plane(c, 776+dx, 720+dy, 105, t, ghost=True, alpha=fp*0.85)
            draw_plane(c, 776+dx, 720+dy+fp*fp*300, 105, t, ang=fp*2.4,
                       alpha=1-fp*0.92, body=(120,126,138))
            if fp > 0.15:
                sx, sy = 776+dx, 720+dy+fp*fp*300
                for k in range(6):
                    r = 12 + k*11 + fp*26
                    d.ellipse([sx-r, sy-r*0.7-k*22, sx+r, sy+r*0.7-k*22],
                              fill=(90,94,104, round(120*(1-fp))), outline=None)
        vp.chip(c, 776, 1170, "样本之外 ×4", vp.seg(t, 1.5, 1.9), (255,255,255), vp.RED + (255,), 44)
    elif vt == "engine_blank":
        vp.slam(c, cx, 470, "没弹孔 = 安全？", 92, vp.seg(t, 0.1, 0.6), T["ink"])
        zoom = vp.lerp(420, 505, vp.ease(vp.seg(t, 0, dur)))
        draw_plane(c, cx, 905, zoom, t, holes=len(_HOLES), engine_glow=1.0)
        p = vp.seg(t, dur-1.3, dur-0.5)
        if p > 0:  # 等号被划掉
            d.line([cx-150, 520, vp.lerp(cx-150, cx+170, p), 430], fill=vp.RED + (255,), width=22)
        vp.chip(c, cx, 1300, "发动机：一片空白", vp.seg(t, 0.8, 1.3), (10,16,22), T["accent2"] + (255,), 46)
    elif vt == "engine_hit":
        hit = vp.seg(t, 1.15, 1.3)
        fall = vp.seg(t, 1.35, dur - 0.3)
        gx, gy = cx, 830
        draw_plane(c, gx, gy, 400, t, ghost=True, alpha=vp.seg(t, 1.5, 2.2))
        px = gx + fall*fall*260; py = gy + fall*fall*620
        draw_plane(c, px, py, 400*(1-fall*0.35), t, ang=fall*2.7,
                   alpha=1-fall*0.85, holes=6)
        if t < 1.2:  # 瞄准圈锁定发动机
            ec = (cx - 0.40*400, gy - 0.015*400); rr = vp.lerp(210, 92, vp.ease(vp.seg(t, 0.1, 1.1)))
            vp.dashed_ellipse(d, [ec[0]-rr, ec[1]-rr, ec[0]+rr, ec[1]+rr], vp.RED + (255,), width=7)
            d.line([ec[0]-rr-36, ec[1], ec[0]-rr+30, ec[1]], fill=vp.RED+(255,), width=7)
            d.line([ec[0]+rr-30, ec[1], ec[0]+rr+36, ec[1]], fill=vp.RED+(255,), width=7)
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
                sx = vp.lerp(gx-160, px-120, u) + rng.uniform(-36, 36)
                sy = vp.lerp(gy, py, u) - u*90 + rng.uniform(-24, 24)
                r = 16 + u*44
                d.ellipse([sx-r, sy-r*0.75, sx+r, sy+r*0.75],
                          fill=(96,100,110, round(130*fall*(1-u*0.5))))
        vp.slam(c, cx, 470, "发动机中弹", 96, vp.seg(t, 0.15, 0.65), vp.RED)
        vp.slam(c, cx, 1330, "根本没回来", 116, vp.seg(t, dur-1.5, dur-0.9), (255,255,255),
             block=vp.RED, block_color=T["accent"])
    elif vt == "armor_compare":
        vp.slam(c, cx, 460, "装甲该补在哪？", 84, vp.seg(t, 0.1, 0.6), T["ink"])
        for side, (label, wing, eng, colr, bar) in enumerate([
                ("军官：补机翼", 1.0, 0.0, vp.RED, 0.30), ("沃尔德：补发动机", 0.0, 1.0, T["accent"], 0.96)]):
            px = 300 if side == 0 else 780
            draw_plane(c, px, 820, 235, t, holes=len(_HOLES),
                       armor_wing=wing*vp.seg(t, 0.6+side*0.5, 1.15+side*0.5),
                       armor_engine=eng*vp.seg(t, 0.6+side*0.5, 1.15+side*0.5),
                       engine_glow=eng)
            vp.chip(c, px, 1120, label, vp.seg(t, 0.8+side*0.5, 1.25+side*0.5),
                 (255,255,255) if side == 0 else (20,16,6), colr + (255,), 42)
            # 条形生长 (定性示意, 无数字)
            bp = vp.ease(vp.seg(t, 1.3+side*0.4, 2.2+side*0.4))
            d.rounded_rectangle([px-190, 1210, px+190, 1262], 14, fill=T["card"] + (255,),
                                outline=T["line"], width=3)
            if bp > 0:
                d.rounded_rectangle([px-190, 1210, px-190+380*bar*bp, 1262], 14, fill=colr + (255,))
            mark = "✕ 补错" if side == 0 else "✓ 补对"
            vp.chip(c, px, 1345, mark, vp.seg(t, 1.9+side*0.4, 2.35+side*0.4),
                 (255,255,255) if side == 0 else (20,16,6), colr + (255,), 46)
    elif vt == "concept_filter":
        # 样本过滤演示: 40 个点, 滤掉大半, 只剩幸存者被看见
        import random
        rng = random.Random(7)
        dots = [(rng.uniform(150, 930), rng.uniform(500, 980)) for _ in range(40)]
        sweep = vp.seg(t, 0.7, 2.0)
        d.line([vp.lerp(110, 970, sweep), 460, vp.lerp(110, 970, sweep), 1030],
               fill=T["accent"] + (200,), width=6)
        for i, (dx, dy) in enumerate(dots):
            survivor = i % 5 == 0
            passed = dx < vp.lerp(110, 970, sweep)
            if not passed:
                d.ellipse([dx-13, dy-13, dx+13, dy+13], fill=T["muted"] + (200,))
            elif survivor:
                r = 20 + 5*math.sin(t*5+i)
                d.ellipse([dx-r, dy-r, dx+r, dy+r], fill=T["accent"] + (255,),
                          outline=(255,255,255,255), width=3)
            else:
                drop = vp.seg(t, 0.7 + (dx-110)/860*1.3, 1.6 + (dx-110)/860*1.3)
                yy = dy + drop*drop*330
                d.ellipse([dx-13, yy-13, dx+13, yy+13],
                          fill=(100,106,118, round(190*(1-drop))))
        vp.chip(c, cx, 1100, "只看活下来的样本", vp.seg(t, 1.6, 2.1), T["ink"], (18,20,26,255), 46)
        vp.slam(c, cx, 1285, "幸存者偏差", 140, vp.seg(t, dur-1.9, dur-1.2), (20,16,6),
             block=T["accent"], block_color=vp.RED, stroke_color=(255, 244, 214))
    elif vt == "stage":
        # 聚光灯舞台: 台上一人, 台下众多暗影
        d.polygon([(cx-70, 400), (cx+70, 400), (cx+330, 1080), (cx-330, 1080)],
                  fill=T["accent"] + (52,))
        d.ellipse([cx-330, 1010, cx+330, 1150], fill=T["accent"] + (70,))
        vp.draw_person(c, cx, 830, 190, T["ink"], alpha=vp.seg(t, 0.3, 0.9))
        d.rounded_rectangle([cx-120, 980, cx+120, 1080], 14, fill=T["card"] + (255,),
                            outline=T["accent"], width=4)
        vp.chip(c, cx, 1030, "成功经验", vp.seg(t, 0.8, 1.25), T["accent"], (18,20,26,0), 42)
        for i in range(9):
            px = 150 + i * 97; py = 1175 + (i % 2) * 85
            vp.draw_person(c, px, py, 62, (70,76,88), alpha=vp.seg(t, 1.0+i*0.12, 1.6+i*0.12))
        vp.slam(c, cx, 480, "台上全是活下来的", 80, vp.seg(t, 0.15, 0.65), T["ink"])
        vp.chip(c, cx, 1355, "台下的人，没机会开口", vp.seg(t, dur-1.6, dur-1.0),
             (255,255,255), vp.RED + (255,), 44)
    elif vt == "path_fail":
        vp.slam(c, cx, 470, "同样的方法", 88, vp.seg(t, 0.1, 0.6), T["ink"])
        # 路径 + 终点旗
        pts = [(150, 1180), (360, 1010), (300, 830), (560, 760), (700, 600), (880, 520)]
        prog = vp.ease(vp.seg(t, 0.4, dur-0.6))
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
                    return vp.lerp(pts[i][0], pts[i+1][0], f), vp.lerp(pts[i][1], pts[i+1][1], f)
                acc += ln
            return pts[-1]
        for i in range(6):
            limit = [1.0, 0.72, 0.55, 0.40, 0.26, 0.14][i]
            u = min(prog, limit)
            px, py = path_at(u)
            fallen = prog > limit + 0.04 and limit < 1
            fp = vp.seg(t, 0.4 + limit*(dur-1.0), 1.1 + limit*(dur-1.0)) if fallen else 0
            vp.draw_person(c, px, py-66+fp*70, 72,
                        T["accent"] if limit == 1 else T["ink"],
                        alpha=1-fp*0.75, fall=fp)
            if fallen and fp > 0.3:
                vp.chip(c, px, py-185, "✕", fp, (255,255,255), vp.RED + (255,), 40)
        vp.chip(c, cx, 1305, "失败的人，不会上台", vp.seg(t, dur-1.6, dur-1.0),
             (255,255,255), vp.RED + (255,), 48)
    elif vt == "missing_question":
        # 样本框扩张: 框外没被统计的飞机逐个显形
        expand = vp.ease(vp.seg(t, 0.6, 2.0))
        x0 = vp.lerp(300, 90, expand); x1 = vp.lerp(780, 990, expand)
        y0 = vp.lerp(620, 500, expand); y1 = vp.lerp(1010, 1120, expand)
        d.rounded_rectangle([x0, y0, x1, y1], 30, outline=T["accent"], width=7)
        vp.chip(c, cx, y0-6, "你的样本", vp.seg(t, 0.3, 0.8), (20,16,6), T["accent"] + (255,), 44)
        for dx, dy in [(-150, 0), (150, 0), (0, 40)]:
            draw_plane(c, cx+dx, 815+dy, 120, t)
        ghosts = [(205, 585), (875, 585), (205, 1025), (875, 1025)]
        for i, (gx, gy) in enumerate(ghosts):
            draw_plane(c, gx, gy, 92, t, ghost=True,
                       alpha=vp.seg(t, 1.1+i*0.28, 1.8+i*0.28))
        vp.slam(c, cx, 1310, "没被统计的，是谁？", 92, vp.seg(t, dur-1.8, dur-1.1),
             (255,255,255), block=vp.RED, block_color=T["accent"])
