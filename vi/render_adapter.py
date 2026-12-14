"""渲染适配 (Phase 6 / G6): Timeline -> ffmpeg 真渲染。

镜头三种: 图片素材慢推 (zoompan) / 视频素材截取 / 纯色。字幕用 PIL
排版成透明 PNG 再 overlay 烧录 (TTC 显式选 SC 面, 避开默认 JP 字面)。
旁白音频可选, 无音频时补静音轨。输出 H.264 yuv420p (tv range,
手机播放器兼容)。

视频素材镜头 (asset kind="video" 或视频扩展名): visual.trim_start 为
源内入点秒数 (默认 0), 截取镜头时长; 缩放覆盖画幅后居中裁切。
原音轨策略 visual.audio: "mute" (默认, 静音, 旁白轨为准) / "keep"
(保留源音轨, 与旁白混音)。源损坏/无视频流/可用时长不足直接报错,
不静默凑时长。

局部重渲染: 每镜头按内容哈希缓存 (渲染版本+镜头字段+素材内容+
渲染参数+字幕+字体指纹), 改一镜头只重做该镜头, 其余走缓存再拼接。
缓存文件先校验 (可探针/尺寸/时长) 才复用, 损坏自动回退重渲染;
渲染先落临时文件再原子改名, 中断不留半成品缓存。拼接统一重编码
保证时间戳干净。
"""
import hashlib
import json
import os
import subprocess
from dataclasses import dataclass, asdict
from pathlib import Path

from .timeline import (validate_timeline, effective_subtitle,
                       is_explicit_solid, check_shot_semantics)

RENDER_VERSION = 3  # P1-01 字幕语义隔离  # 渲染逻辑变更时递增, 使旧缓存整体失效
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
SC_INDEX = 2  # Noto CJK TTC 中 SC 面序号 (默认 0 面是 JP 字形)
_FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]


@dataclass
class RenderConfig:
    width: int = 720
    height: int = 1280
    fps: int = 30
    crf: int = 20
    preset: str = "medium"
    subtitles: bool = True
    font_file: str = ""          # 空 = 自动探测 Noto CJK
    default_color: str = "#101418"
    zoom_end: float = 1.08       # 图片镜头慢推终点倍率


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg 失败: {' '.join(cmd[:6])}...\n{r.stderr[-1500:]}")
    return r


def probe(path):
    """ffprobe 验证: 分辨率/编码/pix_fmt/帧率/时长。"""
    r = _run(["ffprobe", "-v", "quiet", "-print_format", "json",
              "-show_streams", "-show_format", str(path)])
    data = json.loads(r.stdout)
    v = next(s for s in data["streams"] if s["codec_type"] == "video")
    num, _, den = v.get("avg_frame_rate", "0/1").partition("/")
    return {"width": v["width"], "height": v["height"], "codec": v["codec_name"],
            "pix_fmt": v["pix_fmt"],
            "fps": round(int(num) / max(int(den or 1), 1), 3),
            "duration": round(float(data["format"]["duration"]), 3),
            "has_audio": any(s["codec_type"] == "audio" for s in data["streams"])}


def probe_source(path):
    """探针源素材。损坏/无视频流抛 ValueError (不让 ffmpeg 含糊失败)。"""
    r = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                        "-show_streams", "-show_format", str(path)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError(f"素材损坏或不可读: {path}")
    try:
        data = json.loads(r.stdout)
        v = next(s for s in data["streams"] if s["codec_type"] == "video")
        duration = float(data["format"]["duration"])
    except (KeyError, StopIteration, TypeError, ValueError):
        raise ValueError(f"素材无可用视频流: {path}") from None
    return {"width": v["width"], "height": v["height"],
            "codec": v["codec_name"], "duration": duration,
            "has_audio": any(s["codec_type"] == "audio"
                             for s in data["streams"])}


def _font_path(cfg):
    if cfg.font_file:
        return cfg.font_file
    for p in _FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    return ""


def _subtitle_png(text, cfg, out):
    """字幕排版: 底部居中, 半透明底条, 按字宽折行。无字体则跳过 (返回 None)。"""
    font_file = _font_path(cfg)
    if not text or not font_file:
        return None
    from PIL import Image, ImageDraw, ImageFont
    size = max(20, cfg.width // 22)
    try:
        font = ImageFont.truetype(font_file, size, index=SC_INDEX)
        if "CJK" in font.getname()[0] and "SC" not in font.getname()[0]:
            font = ImageFont.truetype(font_file, size, index=0)
    except Exception:
        font = ImageFont.truetype(font_file, size, index=0)
    img = Image.new("RGBA", (cfg.width, cfg.height), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    max_w = cfg.width * 0.86
    lines, cur = [], ""
    for ch in text:
        if d.textlength(cur + ch, font=font) > max_w and cur:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    lh = int(size * 1.35)
    block_h = lh * len(lines) + size // 2
    y0 = cfg.height - block_h - int(cfg.height * 0.06)
    d.rounded_rectangle([cfg.width * 0.05, y0, cfg.width * 0.95, y0 + block_h],
                        radius=size // 3, fill=(0, 0, 0, 140))
    y = y0 + size // 4
    for line in lines:
        w = d.textlength(line, font=font)
        d.text(((cfg.width - w) / 2, y), line, font=font, fill=(255, 255, 255, 255))
        y += lh
    img.save(out)
    return out


def _shot_subtitle(tl, shot):
    # P1-01: 唯一来源 effective_subtitle; production_note 永不进字幕,
    # subtitle_text="" 显式无字幕不烧录。
    return effective_subtitle(tl, shot)


def _shot_asset(tl, shot):
    """返回 (path, kind)。kind 以登记为准, 未登记按扩展名推断。"""
    for aid in shot.asset_ids:
        a = tl.assets.get(aid) or {}
        p = a.get("path", "")
        if p and os.path.exists(p):
            kind = a.get("kind", "")
            if kind not in ("image", "video"):
                kind = "video" if Path(p).suffix.lower() in VIDEO_EXTS \
                    else "image"
            return p, kind
    return "", ""


def _shot_hash(tl, shot, cfg, subtitle, asset_path):
    h = hashlib.sha256()
    payload = {"version": RENDER_VERSION, "shot": asdict(shot),
               "cfg": asdict(cfg), "subtitle": subtitle}
    if subtitle:  # 字体是共享依赖: 换字体文件须使带字幕镜头失效
        fp = _font_path(cfg)
        if fp and os.path.exists(fp):
            st = os.stat(fp)
            payload["font"] = [fp, st.st_size, st.st_mtime_ns]
    h.update(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode())
    if asset_path:
        h.update(Path(asset_path).read_bytes())
    return h.hexdigest()[:16]


def _cache_valid(path, shot, cfg):
    """缓存复用前校验: 非空、可探针、尺寸与时长对得上。"""
    try:
        if path.stat().st_size == 0:
            return False
        p = probe(path)
    except Exception:
        return False
    return (p["width"] == cfg.width and p["height"] == cfg.height
            and abs(p["duration"] - shot.duration) <= 0.25)


def _render_shot(tl, shot, cfg, cache_dir):
    """渲染单镜头到缓存, 返回 (path, 是否新渲染)。"""
    subtitle = _shot_subtitle(tl, shot) if cfg.subtitles else ""
    asset, kind = _shot_asset(tl, shot)
    digest = _shot_hash(tl, shot, cfg, subtitle, asset)
    out = cache_dir / f"shot_{shot.id}_{digest}.mp4"
    if out.exists():
        if _cache_valid(out, shot, cfg):
            return out, False
        out.unlink()  # 缓存损坏/不匹配: 回退重渲染, 不复用坏文件
    dur = shot.duration
    frames = max(1, round(dur * cfg.fps))
    W, H = cfg.width, cfg.height
    cmd = ["ffmpeg", "-y", "-v", "error"]
    keep_audio = False
    if asset and kind == "video":
        src = probe_source(asset)  # 损坏/无视频流在此明确报错
        trim = float(shot.visual.get("trim_start", 0.0))
        if trim < 0:
            raise ValueError(f"镜头 {shot.id} trim_start 为负: {trim}")
        if trim + dur > src["duration"] + 0.05:
            raise ValueError(
                f"镜头 {shot.id} 视频素材时长不足: 入点 {trim:.2f}s + "
                f"镜头 {dur:.2f}s > 源时长 {src['duration']:.2f}s ({asset})")
        audio_policy = shot.visual.get("audio", "mute")
        if audio_policy not in ("mute", "keep"):
            raise ValueError(f"镜头 {shot.id} audio 策略非法: {audio_policy}")
        keep_audio = audio_policy == "keep" and src["has_audio"]
        vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,"
              f"crop={W}:{H},fps={cfg.fps},setsar=1")
        cmd += ["-ss", f"{trim:.3f}", "-i", asset]
    elif asset:
        zoom = float(shot.visual.get("zoom", cfg.zoom_end))
        step = (zoom - 1.0) / max(frames - 1, 1)
        vf = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,"
              f"crop={W * 2}:{H * 2},"
              f"zoompan=z='1+{step:.6f}*on':d={frames}:"
              f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={cfg.fps},"
              f"scale=in_range=pc:out_range=tv")  # JPEG 全范围 -> tv, 防 yuvj420p
        cmd += ["-loop", "1", "-i", asset]
    elif is_explicit_solid(shot):
        color = shot.visual.get("color", cfg.default_color).lstrip("#")
        vf = "null"
        cmd += ["-f", "lavfi", "-i",
                f"color=c=0x{color}:s={W}x{H}:r={cfg.fps}:d={dur}"]
    else:
        # P1-01: 无素材又非显式纯色 -> 明确报错, 不静默用默认色伪装空镜
        raise ValueError(
            f"镜头 {shot.id} 无可用素材且未显式配置纯色 "
            f"(visual_intent={shot.visual_intent!r}); "
            "请补素材或设 visual.kind='solid'/visual.color")
    next_idx = 1
    sub_png = cache_dir / f"sub_{digest}.png"
    if subtitle and _subtitle_png(subtitle, cfg, sub_png):
        cmd += ["-loop", "1", "-i", str(sub_png)]
        vchain = (f"[0:v]{vf},setsar=1,format=rgba[base];"
                  f"[base][{next_idx}:v]overlay=0:0,format=yuv420p[v]")
        next_idx += 1
    else:
        vchain = f"[0:v]{vf},setsar=1,format=yuv420p[v]"
    if keep_audio:
        achain = f"[0:a]aresample=44100,apad,atrim=0:{dur:.3f}[a]"
    else:  # 静音轨占位, 保证每镜头都有音频轨可拼接
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
        achain = f"[{next_idx}:a]atrim=0:{dur:.3f}[a]"
    tmp = out.with_suffix(".tmp.mp4")
    cmd += ["-filter_complex", f"{vchain};{achain}",
            "-map", "[v]", "-map", "[a]",
            "-t", f"{dur:.3f}", "-r", str(cfg.fps),
            "-c:v", "libx264", "-profile:v", "high", "-level", "4.0",
            "-pix_fmt", "yuv420p", "-crf", str(cfg.crf),
            "-preset", cfg.preset, "-c:a", "aac", "-b:a", "128k", str(tmp)]
    try:
        _run(cmd)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, out)
    return out, True


def render_timeline(tl, out_path, cfg=None, cache_dir=None, audio_path=""):
    """Timeline -> mp4。返回报告 {output, probe, rendered, cached}。

    硬错误 (重叠/坏引用/镜头空洞>0.1s) 拒绝渲染, 先过 video_checks。
    """
    cfg = cfg or RenderConfig()
    hard = [i for i in validate_timeline(tl) + check_shot_semantics(tl)
            if i["level"] == "hard"]
    if hard:
        raise ValueError(f"时间轴硬错误, 拒绝渲染: {[i['code'] for i in hard]}")
    shots = sorted(tl.shots, key=lambda s: s.start)
    if shots[0].start > 0.1:
        raise ValueError("首镜头前有空洞, 拒绝渲染")
    for a, b in zip(shots, shots[1:]):
        if b.start - a.end > 0.1:
            raise ValueError(f"镜头 {a.id} 与 {b.id} 间空洞 {b.start - a.end:.2f}s")
    out_path = Path(out_path)
    cache_dir = Path(cache_dir or out_path.parent / ".cache" / "vi-render")
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    parts, rendered, cached = [], [], []
    for shot in shots:
        p, fresh = _render_shot(tl, shot, cfg, cache_dir)
        parts.append(p)
        (rendered if fresh else cached).append(shot.id)

    total = shots[-1].end
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for p in parts:
        cmd += ["-i", str(p)]
    # 每镜头自带音频轨 (keep 的源音轨或静音占位), 音视频一起拼
    concat_in = "".join(f"[{i}:v][{i}:a]" for i in range(len(parts)))
    fc = f"{concat_in}concat=n={len(parts)}:v=1:a=1[v][ac];"
    if audio_path:  # 旁白与保留的源音轨混音 (全 mute 时即纯旁白)
        cmd += ["-i", audio_path]
        fc += (f"[{len(parts)}:a]aresample=44100,apad,atrim=0:{total:.3f}[aud];"
               f"[ac][aud]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        fc += "[ac]anull[a]"
    cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-profile:v", "high", "-level", "4.0",
            "-pix_fmt", "yuv420p", "-crf", str(cfg.crf), "-preset", cfg.preset,
            "-r", str(cfg.fps), "-c:a", "aac", "-b:a", "128k",
            "-t", f"{total:.3f}", "-movflags", "+faststart", str(out_path)]
    _run(cmd)
    return {"output": str(out_path), "probe": probe(out_path),
            "rendered": rendered, "cached": cached}
