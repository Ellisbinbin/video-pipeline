"""G4: 图片观察指标 + 可逆编辑链。"""
import hashlib
import os
import tempfile
import unittest

from PIL import Image, ImageDraw

from vi.image_analysis import DISCLAIMER, analyze
from vi.image_edit import (apply_chain, chain_from_json, chain_to_json,
                           make_chain, replay)


def _img(w=200, h=100):
    im = Image.new("RGB", (w, h), (30, 60, 120))
    d = ImageDraw.Draw(im)
    d.rectangle([w * 0.7, h * 0.2, w * 0.95, h * 0.8], fill=(240, 200, 80))
    return im


class TestAnalysis(unittest.TestCase):
    def test_report_shape_and_disclaimer(self):
        r = analyze(_img())
        self.assertEqual(r["disclaimer"], DISCLAIMER)
        self.assertEqual(r["size"], [200, 100])
        self.assertEqual(r["aspect_ratio"], 2.0)
        lum = r["luminance"]
        self.assertEqual(len(lum["histogram16"]), 16)
        self.assertAlmostEqual(lum["shadow_frac"] + lum["midtone_frac"]
                               + lum["highlight_frac"], 1.0, places=3)
        self.assertTrue(r["color"]["dominant"])
        self.assertAlmostEqual(
            sum(d["frac"] for d in r["color"]["dominant"]), 1.0, places=2)

    def test_dark_vs_bright(self):
        dark = analyze(Image.new("RGB", (64, 64), (10, 10, 10)))
        bright = analyze(Image.new("RGB", (64, 64), (245, 245, 245)))
        self.assertLess(dark["luminance"]["mean"], 20)
        self.assertGreater(bright["luminance"]["mean"], 240)
        self.assertGreater(dark["luminance"]["shadow_frac"], 0.99)
        self.assertGreater(bright["luminance"]["highlight_frac"], 0.99)

    def test_sharpness_edges_vs_flat(self):
        flat = analyze(Image.new("RGB", (128, 128), (128, 128, 128)))
        checker = Image.new("L", (128, 128))
        checker.putdata([255 if (x // 8 + y // 8) % 2 else 0
                         for y in range(128) for x in range(128)])
        self.assertGreater(analyze(checker)["sharpness_laplacian_var"],
                           flat["sharpness_laplacian_var"] + 100)

    def test_saliency_centroid_toward_block(self):
        # 亮块在右侧, 边缘质心应在右半
        r = analyze(_img())
        self.assertGreater(r["saliency"]["centroid"][0], 0.5)
        self.assertTrue(0 <= r["saliency"]["centroid"][1] <= 1)


class TestEdit(unittest.TestCase):
    def test_crop_ratio_and_box(self):
        im = _img(400, 200)
        out = apply_chain(im, make_chain(
            [{"op": "crop_ratio", "ratio": "1:1"}]))
        self.assertEqual(out.size, (200, 200))
        out = apply_chain(im, make_chain(
            [{"op": "crop_ratio", "ratio": "9:16", "anchor": "left"}]))
        self.assertAlmostEqual(out.size[0] / out.size[1], 9 / 16, places=2)
        out = apply_chain(im, make_chain(
            [{"op": "crop_box", "box": [0.5, 0, 1.0, 1.0]}]))
        self.assertEqual(out.size, (200, 200))

    def test_adjust_direction(self):
        im = Image.new("RGB", (64, 64), (100, 80, 60))
        brighter = apply_chain(im, make_chain(
            [{"op": "exposure", "factor": 1.5}]))
        self.assertGreater(analyze(brighter)["luminance"]["mean"],
                           analyze(im)["luminance"]["mean"])
        desat = apply_chain(im, make_chain(
            [{"op": "saturation", "factor": 0.0 + 0.01}]))
        self.assertLess(analyze(desat)["color"]["saturation_mean"],
                        analyze(im)["color"]["saturation_mean"])

    def test_original_unchanged_and_replay(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "src.png")
            _img().save(src)
            before = hashlib.sha256(open(src,"rb").read()).hexdigest()
            chain = make_chain([{"op": "exposure", "factor": 1.2},
                                {"op": "crop_ratio", "ratio": "4:5"}])
            out = os.path.join(td, "out.png")
            size = replay(src, chain, out)
            self.assertEqual(hashlib.sha256(
                open(src, "rb").read()).hexdigest(), before)
            # 重放确定性: 同链再跑像素一致
            out2 = os.path.join(td, "out2.png")
            replay(src, chain_from_json(chain_to_json(chain)), out2)
            self.assertEqual(list(Image.open(out).getdata()),
                             list(Image.open(out2).getdata()))
            self.assertEqual(size, Image.open(out).size)

    def test_apply_does_not_mutate_input(self):
        im = _img()
        px = list(im.getdata())
        apply_chain(im, make_chain([{"op": "contrast", "factor": 2.0}]))
        self.assertEqual(list(im.getdata()), px)

    def test_invalid_ops_rejected(self):
        im = _img()
        for bad in ([{"op": "blur"}],
                    [{"op": "exposure", "factor": 0}],
                    [{"op": "exposure", "factor": -1}],
                    [{"op": "crop_ratio", "ratio": "7:3"}],
                    [{"op": "crop_box", "box": [0.8, 0, 0.2, 1]}]):
            with self.assertRaises(ValueError):
                apply_chain(im, make_chain(bad) if bad[0]["op"] != "blur"
                            else {"version": 1, "ops": bad})


if __name__ == "__main__":
    unittest.main()
