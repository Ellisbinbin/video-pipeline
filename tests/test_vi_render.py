import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "vi-invitation"))
from vi.checks import check_document, contrast_ratio, hard_issues
from vi.render import render_html, render_svg
from vi.schemas import DesignDocument, Layer
import build as example


def doc(layers, bg="#ffffff"):
    return DesignDocument(id="d", project_id="p",
                          canvas={"w": 750, "h": 1334, "background": bg}, layers=layers)


class RenderTest(unittest.TestCase):
    def test_svg_text_shape_image(self):
        d = doc([Layer(id="t", type="text", x=10, y=20, text="你好<世界>",
                       font_size=32, color="#111111"),
                 Layer(id="s", type="shape", x=0, y=0, w=100, h=50, fill="#ff0000"),
                 Layer(id="i", type="image", x=0, y=100, w=200, h=100, asset_id="a1")])
        svg = render_svg(d, {"a1": "pic.jpg"})
        self.assertIn("你好&lt;世界&gt;", svg)
        self.assertIn('fill="#ff0000"', svg)
        self.assertIn('href="pic.jpg"', svg)

    def test_html_and_z_order(self):
        d = doc([Layer(id="top", type="text", x=0, y=0, text="上", font_size=20, z=5),
                 Layer(id="bot", type="shape", x=0, y=0, w=10, h=10, fill="#000000", z=1)])
        html = render_html(d)
        self.assertLess(html.index('id="bot"'), html.index('id="top"'))


class ChecksTest(unittest.TestCase):
    def test_contrast_wcag(self):
        self.assertAlmostEqual(contrast_ratio("#000000", "#ffffff"), 21.0, places=1)
        self.assertAlmostEqual(contrast_ratio("#ffffff", "#ffffff"), 1.0, places=2)
        self.assertIsNone(contrast_ratio("red", "#ffffff"))

    def test_hard_issues_located(self):
        d = doc([Layer(id="t", type="text", x=700, y=20, w=200, text="2026年2月30日",
                       font_size=20, color="#eeeeee")])
        codes = {(i["code"], i["layer_id"]) for i in hard_issues(
            check_document(d, ["必需文字"] ) )}
        self.assertIn(("missing_text", ""), codes)
        self.assertIn(("overflow", "t"), codes)
        self.assertIn(("bad_date", "t"), codes)
        self.assertIn(("contrast", "t"), codes)

    def test_advisory_references_card(self):
        d = doc([Layer(id="t", type="text", x=0, y=0, text="小字", font_size=10,
                       color="#000000")])
        issues = check_document(d)
        self.assertEqual(len(hard_issues(issues)), 0)
        self.assertEqual(issues[0]["card_id"], "type-hierarchy")


class ExampleTest(unittest.TestCase):
    def test_three_directions_pass(self):
        for make in (example.direction_a, example.direction_b, example.direction_c):
            d = make()
            self.assertEqual(hard_issues(check_document(d, example.REQUIRED)), [], d.id)
            self.assertIn(d.layers[0].id, render_svg(d))
            # Design IR JSON 往返可编辑
            self.assertEqual(DesignDocument.from_json(d.to_json()).id, d.id)

    def test_local_edit_only_one_layer(self):
        before = example.direction_a()
        after = copy.deepcopy(before)
        for layer in after.layers:
            if layer.id == "date":
                layer.text = "2026年12月25日 星期五 16:30"
        changed = [a.id for a, b in zip(before.layers, after.layers)
                   if a.to_dict() != b.to_dict()]
        self.assertEqual(changed, ["date"])


class RenderAdapterTest(unittest.TestCase):
    """G6 渲染适配: 小尺寸快测 (180x320/12fps/ultrafast)。"""

    def _timeline(self, subtitle2="第二镜"):
        from vi.timeline import NarrationSegment, Shot, Timeline
        tl = Timeline(title="t")
        tl.narrations = [NarrationSegment("N1", "第一句旁白", 0.0, 1.0)]
        tl.shots = [
            Shot("S1", 0.0, 1.0, visual={"color": "#223344",
                                         "subtitle": "第一镜"},
                 narration_ids=["N1"]),
            Shot("S2", 1.0, 2.0, visual={"color": "#442233",
                                         "subtitle": subtitle2}),
        ]
        return tl

    def _cfg(self):
        from vi.render_adapter import RenderConfig
        return RenderConfig(width=180, height=320, fps=12, preset="ultrafast")

    def test_render_probe_and_cache(self):
        import tempfile
        from vi.render_adapter import render_timeline
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out.mp4"
            r1 = render_timeline(self._timeline(), out, self._cfg(),
                                 cache_dir=Path(td) / "cache")
            self.assertEqual(sorted(r1["rendered"]), ["S1", "S2"])
            p = r1["probe"]
            self.assertEqual((p["width"], p["height"]), (180, 320))
            self.assertEqual(p["codec"], "h264")
            self.assertEqual(p["pix_fmt"], "yuv420p")
            self.assertAlmostEqual(p["duration"], 2.0, delta=0.2)
            self.assertTrue(p["has_audio"])
            # 第二次全走缓存; 改一镜头字幕只重做该镜头
            r2 = render_timeline(self._timeline(), out, self._cfg(),
                                 cache_dir=Path(td) / "cache")
            self.assertEqual(r2["rendered"], [])
            self.assertEqual(sorted(r2["cached"]), ["S1", "S2"])
            r3 = render_timeline(self._timeline("改过的字幕"), out, self._cfg(),
                                 cache_dir=Path(td) / "cache")
            self.assertEqual(r3["rendered"], ["S2"])
            self.assertEqual(r3["cached"], ["S1"])

    def test_gap_and_hard_error_rejected(self):
        import tempfile
        from vi.render_adapter import render_timeline
        tl = self._timeline()
        tl.shots[1].start, tl.shots[1].end = 1.5, 2.5  # 空洞 0.5s
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                render_timeline(tl, Path(td) / "x.mp4", self._cfg(),
                                cache_dir=Path(td) / "c")

    def test_image_shot_slow_push(self):
        import tempfile
        from PIL import Image
        from vi.timeline import Shot, Timeline
        from vi.render_adapter import render_timeline
        with tempfile.TemporaryDirectory() as td:
            img = Path(td) / "a.jpg"
            Image.new("RGB", (200, 300), (80, 120, 160)).save(img)
            tl = Timeline(title="img")
            tl.assets = {"A1": {"kind": "image", "path": str(img),
                                "required": True}}
            tl.shots = [Shot("S1", 0.0, 1.0, visual={"subtitle": "图片镜头"},
                             asset_ids=["A1"])]
            r = render_timeline(tl, Path(td) / "o.mp4", self._cfg(),
                                cache_dir=Path(td) / "c")
            self.assertEqual(r["probe"]["pix_fmt"], "yuv420p")


class PreferencesTest(unittest.TestCase):
    def test_cold_start_no_recommendation(self):
        import tempfile
        from vi.preferences import PreferenceStore
        with tempfile.TemporaryDirectory() as td:
            s = PreferenceStore(Path(td) / "p.json")
            r = s.recommend("style", ["极简", "水彩"])
            self.assertEqual(r["status"], "insufficient")
            self.assertIsNone(r["recommendation"])
            s.record("style", "极简", "水彩")
            self.assertEqual(s.recommend("style", ["极简", "水彩"])["status"],
                             "insufficient")

    def test_weights_and_recommend(self):
        import tempfile
        from vi.preferences import PreferenceStore
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "p.json"
            s = PreferenceStore(path)
            for _ in range(3):
                s.record("style", "极简", "水彩", context="请帖")
            s.record("style", "水彩", "极简")
            r = s.recommend("style", ["极简", "水彩"])
            self.assertEqual(r["recommendation"], "极简")
            self.assertEqual(r["samples"], 4)
            self.assertGreater(r["margin"], 0)
            # 落盘读回一致
            s2 = PreferenceStore(path)
            self.assertEqual(s2.weights("style"), s.weights("style"))
            with self.assertRaises(ValueError):
                s.record("style", "极简", "极简")


if __name__ == "__main__":
    unittest.main()
