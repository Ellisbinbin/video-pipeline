"""G4-F1..F4 补证: 重放恢复 / 输入边界 / 指标正反例 / 记录完整性。"""
import hashlib
import json
import os
import random
import tempfile
import unittest

from PIL import Image, ImageDraw, ImageFilter

from vi.image_analysis import analyze
from vi.image_edit import (apply_chain, chain_from_json, chain_to_json,
                           make_chain, replay)


def _source(w=240, h=160):
    im = Image.new("RGB", (w, h), (35, 70, 130))
    d = ImageDraw.Draw(im)
    d.rectangle([w * .55, h * .15, w * .9, h * .75], fill=(245, 205, 80))
    d.ellipse([w * .1, h * .2, w * .4, h * .8], fill=(180, 60, 50))
    return im


def _pixels(path):
    with Image.open(path) as im:
        return im.size, im.mode, list(im.convert("RGB").getdata())


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class TestF1ReplayRecovery(unittest.TestCase):
    OPS = [{"op": "crop_box", "box": [0.1, 0.1, 0.95, 0.9]},
           {"op": "exposure", "factor": 1.18},
           {"op": "crop_ratio", "ratio": "4:5", "anchor": "right"},
           {"op": "saturation", "factor": 0.82}]

    def test_same_chain_twice_pixel_identical(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src.png")
            _source().save(src)
            outs = []
            for name in ("a.png", "b.png"):
                out = os.path.join(td, name)
                # 第二次经 JSON 往返, 模拟跨进程恢复记录后重放
                chain = make_chain(self.OPS)
                if name == "b.png":
                    chain = chain_from_json(chain_to_json(chain))
                replay(src, chain, out)
                outs.append(_pixels(out))
            self.assertEqual(outs[0], outs[1])

    def test_every_prefix_is_a_recoverable_historical_version(self):
        src = _source()
        versions = [apply_chain(src, make_chain(self.OPS[:n]))
                    for n in range(len(self.OPS) + 1)]
        self.assertEqual(versions[0].size, src.size)
        # 前缀逐步生效: 裁剪改变尺寸, 后续调色改变像素
        self.assertNotEqual(versions[1].size, versions[0].size)
        self.assertNotEqual(list(versions[2].getdata()),
                            list(versions[1].getdata()))
        self.assertAlmostEqual(versions[3].size[0] / versions[3].size[1],
                               4 / 5, places=2)
        # 从历史版本继续执行剩余 ops, 与整链一次重放像素一致
        resumed = apply_chain(versions[2], make_chain(self.OPS[2:]))
        self.assertEqual(list(resumed.getdata()),
                         list(versions[-1].getdata()))


class TestF2InputBoundaries(unittest.TestCase):
    def test_exif_orientation_corrected_in_analysis_and_replay(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "sideways.jpg")
            exif = Image.Exif()
            exif[274] = 6  # 显示时须顺时针旋转 90 度: 40x20 -> 20x40
            Image.new("RGB", (40, 20), (200, 80, 40)).save(src, exif=exif)
            report = analyze(src)
            self.assertEqual(report["size"], [20, 40])
            self.assertEqual(report["exif_orientation"], 6)
            self.assertTrue(report["orientation_corrected"])
            out = os.path.join(td, "out.png")
            self.assertEqual(replay(src, make_chain([]), out), (20, 40))

    def test_rgba_transparency_composited_on_white(self):
        # 全透明红: 隐藏 RGB 不得计入, 白底合成后应为白
        report = analyze(Image.new("RGBA", (32, 32), (255, 0, 0, 0)))
        self.assertEqual(report["mode"], "RGBA")
        self.assertEqual(report["alpha_background"], "white")
        self.assertEqual(report["color"]["average_rgb"], [255, 255, 255])
        # 半透明黑压白底约为中灰; 编辑链同口径
        half = Image.new("RGBA", (16, 16), (0, 0, 0, 128))
        self.assertAlmostEqual(analyze(half)["luminance"]["mean"], 127,
                               delta=2)
        self.assertAlmostEqual(
            apply_chain(half, make_chain([])).getpixel((0, 0))[0], 127,
            delta=2)

    def test_grayscale_and_cmyk_modes(self):
        gray = analyze(Image.new("L", (32, 32), 128))
        self.assertEqual((gray["mode"], gray["color"]["average_rgb"]),
                         ("L", [128, 128, 128]))
        # CMYK (0,255,255,0) = 红
        cmyk = analyze(Image.new("CMYK", (32, 32), (0, 255, 255, 0)))
        self.assertEqual(cmyk["mode"], "CMYK")
        self.assertEqual(cmyk["color"]["average_rgb"], [255, 0, 0])
        edited = apply_chain(Image.new("CMYK", (16, 16), (0, 255, 255, 0)),
                             make_chain([]))
        self.assertEqual((edited.mode, edited.getpixel((0, 0))),
                         ("RGB", (255, 0, 0)))

    def test_corrupt_file_raises_clear_error(self):
        with tempfile.TemporaryDirectory() as td:
            bad = os.path.join(td, "bad.jpg")
            with open(bad, "wb") as f:
                f.write(b"not an image at all" * 8)
            with self.assertRaisesRegex(ValueError, "无法读取图片"):
                analyze(bad)
            with self.assertRaisesRegex(ValueError, "无法读取原图"):
                replay(bad, make_chain([]), os.path.join(td, "out.png"))

    def test_oversized_image_scaled_for_statistics_only(self):
        report = analyze(Image.new("RGB", (3000, 1000), (90, 120, 160)))
        self.assertEqual(report["size"], [3000, 1000])       # 原尺寸保留
        self.assertEqual(report["aspect_ratio"], 3.0)
        self.assertEqual(report["analysis_size"], [512, 171])  # 长边封顶
        self.assertAlmostEqual(report["luminance"]["mean"],
                               analyze(Image.new("RGB", (30, 10),
                                                 (90, 120, 160)))
                               ["luminance"]["mean"], delta=1)


class TestF3MetricControls(unittest.TestCase):
    def _stripes(self):
        im = Image.new("L", (160, 160))
        im.putdata([255 if (x // 16) % 2 else 0
                    for y in range(160) for x in range(160)])
        return im

    def test_sharpness_orders_clear_above_blurred_same_content(self):
        clear = analyze(self._stripes())["sharpness_laplacian_var"]
        blurred = analyze(self._stripes().filter(
            ImageFilter.GaussianBlur(3)))["sharpness_laplacian_var"]
        flat = analyze(Image.new("L", (160, 160), 128))[
            "sharpness_laplacian_var"]
        self.assertGreater(clear, blurred)
        self.assertGreater(blurred, flat)

    def test_texture_noise_can_outscore_focused_image(self):
        # 反例: 随机纹理没有"对焦"可言, 指标却高于清晰条纹图。
        # 这证明数值只测高频能量, 不能当对焦/画质结论 (文档已注明)。
        rng = random.Random(20261214)
        texture = Image.new("L", (160, 160))
        texture.putdata([rng.randrange(256) for _ in range(160 * 160)])
        report = analyze(texture)
        self.assertGreater(report["sharpness_laplacian_var"],
                           analyze(self._stripes())["sharpness_laplacian_var"])
        self.assertIn("不等于对焦", report["sharpness_note"])


class TestF4RecordIntegrity(unittest.TestCase):
    def test_original_hash_unchanged_and_two_version_records_complete(self):
        versions = {
            "v1": [{"op": "crop_ratio", "ratio": "4:5", "anchor": "center"},
                   {"op": "exposure", "factor": 1.12}],
            "v2": [{"op": "crop_box", "box": [0.05, 0.1, 0.9, 0.95]},
                   {"op": "contrast", "factor": 1.25},
                   {"op": "saturation", "factor": 0.75}],
        }
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "original.png")
            _source().save(src)
            before = _sha(src)
            outputs = {}
            for name, ops in versions.items():
                record = os.path.join(td, f"{name}.json")
                with open(record, "w", encoding="utf-8") as f:
                    f.write(chain_to_json(make_chain(ops)))
                with open(record, encoding="utf-8") as f:
                    loaded = chain_from_json(f.read())
                # 参数记录完整: version 与每个 op 的全部参数逐项往返一致
                self.assertEqual(loaded, {"version": 1, "ops": ops})
                self.assertEqual(json.loads(chain_to_json(loaded)), loaded)
                out = os.path.join(td, f"{name}.png")
                replay(src, loaded, out)
                outputs[name] = _pixels(out)
                self.assertEqual(_sha(src), before)  # 每版重放后原图不变
            self.assertNotEqual(outputs["v1"], outputs["v2"])
            self.assertEqual(_sha(src), before)

    def test_record_actually_drives_output_and_rejects_tampering(self):
        src = _source()
        base = [{"op": "exposure", "factor": 1.0}]
        changed = [{"op": "exposure", "factor": 1.4}]
        self.assertNotEqual(
            list(apply_chain(src, chain_from_json(
                chain_to_json(make_chain(base)))).getdata()),
            list(apply_chain(src, chain_from_json(
                chain_to_json(make_chain(changed)))).getdata()))
        for bad in ('{"ops": []}',                       # 缺 version
                    '{"version": 2, "ops": []}',          # 未知版本
                    '{"version": 1, "ops": [{"op": "blur"}]}'):
            with self.assertRaises(ValueError):
                chain_from_json(bad)


if __name__ == "__main__":
    unittest.main()
