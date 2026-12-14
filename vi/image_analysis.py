"""图片可观察指标 (G4): 只报告可测量的观察量, 不是审美判定。

所有指标均为像素统计 (尺寸/直方图/颜色/明暗/清晰度/噪点/显著区域),
不回答"好不好看"。审美评价须走知识卡+人工盲评, 本模块只提供证据。
实现仅用 PIL + 标准库; 大图先等比缩到长边 <=512 再统计 (尺寸字段
保留原图尺寸), 统计口径在报告 analysis_size 中明示。EXIF 方向先校正再统计/报告尺寸;
带透明通道的图按白底合成后统计 (透明像素的隐藏 RGB 不计入)。
指标边界: 清晰度是拉普拉斯响应方差, 只适合同一内容/构图下相对比较;
高频纹理、噪点、锐化光晕都会抬高数值, 高分不等于对焦准确或画质好。
"""
from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

DISCLAIMER = "观察指标, 非审美判定: 数值描述像素统计, 不构成质量结论。"
_MAX_EDGE = 512


def _load(src):
    """返回 (EXIF 校正后副本, 原始 mode, EXIF orientation)。"""
    try:
        if isinstance(src, Image.Image):
            im = src
            mode = im.mode
            orientation = im.getexif().get(274) if hasattr(im, "getexif") else None
            return ImageOps.exif_transpose(im).copy(), mode, orientation
        with Image.open(src) as im:
            im.load()
            mode = im.mode
            orientation = im.getexif().get(274)
            return ImageOps.exif_transpose(im).copy(), mode, orientation
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"无法读取图片: {exc}") from exc


def _to_rgb(im):
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(bg, rgba).convert("RGB")
    return im.convert("RGB")


def _prep(im):
    rgb = _to_rgb(im)
    if max(rgb.size) > _MAX_EDGE:
        rgb = rgb.copy()
        rgb.thumbnail((_MAX_EDGE, _MAX_EDGE), Image.LANCZOS)
    return rgb


def _mean_std(values):
    n = len(values)
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / n
    return mean, var ** 0.5


def _luminance_stats(gray):
    hist = gray.histogram()  # 256 bins
    total = sum(hist)
    mean = sum(i * c for i, c in enumerate(hist)) / total
    var = sum(c * (i - mean) ** 2 for i, c in enumerate(hist)) / total

    def pct(p):
        acc, target = 0, total * p
        for i, c in enumerate(hist):
            acc += c
            if acc >= target:
                return i
        return 255

    bins16 = [round(sum(hist[i * 16:(i + 1) * 16]) / total, 4)
              for i in range(16)]
    return {
        "mean": round(mean, 2), "std": round(var ** 0.5, 2),
        "p5": pct(0.05), "p50": pct(0.50), "p95": pct(0.95),
        "shadow_frac": round(sum(hist[:64]) / total, 4),      # <64
        "midtone_frac": round(sum(hist[64:192]) / total, 4),  # 64-191
        "highlight_frac": round(sum(hist[192:]) / total, 4),  # >=192
        "histogram16": bins16,
    }


def _colors(rgb):
    small = rgb.copy()
    small.thumbnail((128, 128), Image.LANCZOS)
    px = list(small.getdata())
    avg = [round(sum(p[i] for p in px) / len(px)) for i in range(3)]
    # 主色: 量化到 5 色调色板, 按像素占比排序
    q = small.quantize(colors=5, method=Image.MEDIANCUT)
    palette = q.getpalette()
    counts = sorted(q.getcolors(), reverse=True)
    total = sum(c for c, _ in counts)
    dominant = [{"rgb": palette[i * 3:i * 3 + 3],
                 "hex": "#%02x%02x%02x" % tuple(palette[i * 3:i * 3 + 3]),
                 "frac": round(c / total, 4)} for c, i in counts]
    # 平均饱和度 (HSV S 通道均值, 0-255)
    hsv = small.convert("HSV")
    s_mean = sum(p[1] for p in hsv.getdata()) / len(px)
    return {"average_rgb": avg,
            "average_hex": "#%02x%02x%02x" % tuple(avg),
            "dominant": dominant,
            "saturation_mean": round(s_mean, 2)}


def _sharpness(gray):
    """拉普拉斯响应方差: 越高边缘越锐 (也受噪点/纹理影响, 非画质分)。"""
    lap = gray.filter(ImageFilter.Kernel(
        (3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=1, offset=128))
    _, std = _mean_std(list(lap.getdata()))
    return round(std ** 2, 2)


def _noise(gray):
    """噪点粗估: 原图与高斯模糊 (r=1) 残差的标准差。
    纹理丰富的画面会高估, 仅作同图编辑前后的相对比较。"""
    blur = gray.filter(ImageFilter.GaussianBlur(1))
    diff = [a - b for a, b in zip(gray.getdata(), blur.getdata())]
    _, std = _mean_std(diff)
    return round(std, 2)


def _saliency(gray):
    """显著区域粗估: 梯度幅值 top 10% 像素的质心与扩散 (归一化坐标)。
    只是边缘密度重心, 不等于语义主体。"""
    gx = gray.filter(ImageFilter.Kernel(
        (3, 3), [-1, 0, 1, -2, 0, 2, -1, 0, 1], scale=4, offset=128))
    gy = gray.filter(ImageFilter.Kernel(
        (3, 3), [-1, -2, -1, 0, 0, 0, 1, 2, 1], scale=4, offset=128))
    w, h = gray.size
    mag = [abs(a - 128) + abs(b - 128)
           for a, b in zip(gx.getdata(), gy.getdata())]
    thresh = sorted(mag)[int(len(mag) * 0.9)]
    pts = [(i % w, i // w) for i, m in enumerate(mag) if m > thresh]
    if not pts:
        return {"centroid": [0.5, 0.5], "spread": [0.0, 0.0], "frac": 0.0}
    cx = sum(p[0] for p in pts) / len(pts) / w
    cy = sum(p[1] for p in pts) / len(pts) / h
    sx = (sum((p[0] / w - cx) ** 2 for p in pts) / len(pts)) ** 0.5
    sy = (sum((p[1] / h - cy) ** 2 for p in pts) / len(pts)) ** 0.5
    return {"centroid": [round(cx, 3), round(cy, 3)],
            "spread": [round(sx, 3), round(sy, 3)],
            "frac": round(len(pts) / len(mag), 4)}


def analyze(src):
    """src: 路径或 PIL Image。返回结构化观察报告 dict。"""
    im, source_mode, orientation = _load(src)
    rgb = _prep(im)
    gray = rgb.convert("L")
    w, h = im.size
    return {
        "kind": "image_observation",
        "disclaimer": DISCLAIMER,
        "size": [w, h],
        "aspect_ratio": round(w / h, 4) if h else None,
        "mode": source_mode,
        "exif_orientation": orientation,
        "orientation_corrected": orientation not in (None, 1),
        "alpha_background": "white" if source_mode in ("RGBA", "LA") else None,
        "analysis_size": list(rgb.size),
        "luminance": _luminance_stats(gray),
        "color": _colors(rgb),
        "sharpness_laplacian_var": _sharpness(gray),
        "sharpness_note": "高频纹理/噪点也会抬高; 高分不等于对焦准确",
        "noise_estimate": _noise(gray),
        "saliency": _saliency(gray),
    }
