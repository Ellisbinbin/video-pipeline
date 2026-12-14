"""可逆图片编辑 (G4): 编辑 = 操作链 JSON, 原图永不修改。

链 = {"version":1, "ops":[{"op":..., ...参数}, ...]}
apply_chain(image, chain) 在副本上依次执行; replay(原图路径, chain,
输出路径) 从原图重放。删掉/改动任一 op 即得到不同版本, 可逆性来自
"原图 + 操作列表"而非保存中间图。

支持 op:
- crop_ratio {ratio:"9:16"|"4:5"|"1:1"|"3:4"|"3:2"|"16:9", anchor:"center"|"top"|"bottom"|"left"|"right"}
- crop_box {box:[x0,y0,x1,y1]}  归一化坐标 0-1
- exposure {factor}   亮度倍率, 1.0=不变
- contrast {factor}
- saturation {factor}
factor 须为正数; 未知 op/非法参数直接报错, 不静默跳过。
"""
import json

from PIL import Image, ImageEnhance, ImageOps, UnidentifiedImageError

CHAIN_VERSION = 1
RATIO_PRESETS = {"1:1": (1, 1), "4:5": (4, 5), "3:4": (3, 4),
                 "9:16": (9, 16), "3:2": (3, 2), "16:9": (16, 9)}
_ANCHORS = {"center", "top", "bottom", "left", "right"}


def _to_rgb(im):
    """EXIF 方向校正; 透明图按白底合成 (与分析口径一致)。"""
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(bg, rgba).convert("RGB")
    return im.convert("RGB")


def _factor(op):
    f = op.get("factor")
    if not isinstance(f, (int, float)) or isinstance(f, bool) or f <= 0:
        raise ValueError(f"{op.get('op')}: factor 须为正数, 得到 {f!r}")
    return float(f)


def _crop_ratio(im, op):
    ratio = op.get("ratio")
    if ratio not in RATIO_PRESETS:
        raise ValueError(f"crop_ratio: 未知比例 {ratio!r}, "
                         f"可用 {sorted(RATIO_PRESETS)}")
    anchor = op.get("anchor", "center")
    if anchor not in _ANCHORS:
        raise ValueError(f"crop_ratio: 未知 anchor {anchor!r}")
    rw, rh = RATIO_PRESETS[ratio]
    w, h = im.size
    target = rw / rh
    if w / h > target:      # 太宽, 裁宽
        nw, nh = int(h * target), h
    else:                   # 太高, 裁高
        nw, nh = w, int(w / target)
    x = {"left": 0, "right": w - nw}.get(anchor, (w - nw) // 2)
    y = {"top": 0, "bottom": h - nh}.get(anchor, (h - nh) // 2)
    return im.crop((x, y, x + nw, y + nh))


def _crop_box(im, op):
    box = op.get("box")
    if (not isinstance(box, (list, tuple)) or len(box) != 4
            or not all(isinstance(v, (int, float)) for v in box)
            or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1)):
        raise ValueError(f"crop_box: box 须为归一化 [x0,y0,x1,y1], 得到 {box!r}")
    w, h = im.size
    return im.crop((int(box[0] * w), int(box[1] * h),
                    int(box[2] * w), int(box[3] * h)))


_OPS = {
    "crop_ratio": _crop_ratio,
    "crop_box": _crop_box,
    "exposure": lambda im, op: ImageEnhance.Brightness(im).enhance(_factor(op)),
    "contrast": lambda im, op: ImageEnhance.Contrast(im).enhance(_factor(op)),
    "saturation": lambda im, op: ImageEnhance.Color(im).enhance(_factor(op)),
}


def validate_chain(chain):
    if not isinstance(chain, dict) or chain.get("version") != CHAIN_VERSION:
        raise ValueError(f"操作链 version 须为 {CHAIN_VERSION}")
    ops = chain.get("ops")
    if not isinstance(ops, list):
        raise ValueError("操作链 ops 须为列表")
    for op in ops:
        if not isinstance(op, dict) or op.get("op") not in _OPS:
            raise ValueError(f"未知 op: {op!r}")
    return chain


def make_chain(ops):
    return validate_chain({"version": CHAIN_VERSION, "ops": list(ops)})


def apply_chain(image, chain):
    """在副本上执行操作链, 返回新图; 入参 image 不被修改。"""
    validate_chain(chain)
    im = _to_rgb(image).copy()
    for op in chain["ops"]:
        im = _OPS[op["op"]](im, op)
    return im


def replay(original_path, chain, out_path):
    """从原图文件重放操作链并保存; 原图文件只读。返回输出尺寸。"""
    try:
        with Image.open(original_path) as im:
            im.load()
            result = apply_chain(im, chain)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"无法读取原图: {exc}") from exc
    result.save(out_path)
    return result.size


def chain_to_json(chain):
    return json.dumps(validate_chain(chain), ensure_ascii=False)


def chain_from_json(text):
    return validate_chain(json.loads(text))
