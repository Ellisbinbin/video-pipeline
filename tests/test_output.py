"""Phase3 P1-3: 画幅配置。"""
import os, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import vp, vp_core as C

SENT = {"id": "S1", "text": "旁白。", "visual": {"type": "statement", "heading": "标题"}}
class TestOutput(unittest.TestCase):
    def tearDown(self): C.reset_output()
    def test_default_9_16(self):
        self.assertEqual(C.output_spec({}), (1080, 1920, 24))
        self.assertEqual(C.output_spec({"output": "9:16"}), (1080, 1920, 24))
    def test_aspects(self):
        self.assertEqual(C.output_spec({"output": "16:9"}), (1920, 1080, 24))
        self.assertEqual(C.output_spec({"output": "1:1"}), (1080, 1080, 24))
        self.assertEqual(C.output_spec({"output": {"width": 720, "height": 1280, "fps": 30}}), (720, 1280, 30))
    def test_invalid(self):
        for bad in ("4:3", {"width": 721, "height": 100}, {"fps": 0}, 42):
            with self.assertRaises(ValueError): C.output_spec({"output": bad})
    def test_validate_rejects_bad_output(self):
        doc = {"meta": {"output": "4:3"}, "sentences": [SENT]}
        with self.assertRaises(ValueError): vp.validate_script(doc)
    def test_safe_area_within_bounds(self):
        for w, h in [(1080,1920),(1920,1080),(1080,1080)]:
            sa = C.safe_area(w, h)
            self.assertTrue(0 <= sa["x0"] < sa["x1"] <= w)
            self.assertTrue(0 <= sa["y0"] < sa["sub_bottom"] <= h)
    @unittest.skipUnless(os.path.exists(C.FONT_B), "无系统字体")
    def test_render_sizes(self):
        theme = C.THEMES["A-浅底学术"]
        for aspect, size in [("9:16",(1080,1920)),("16:9",(1920,1080)),("1:1",(1080,1080))]:
            C.apply_output({"output": aspect})
            img = vp.draw_sentence(theme, {"series": "t"}, SENT, 1.0, 4.0, 0, 1)
            self.assertEqual(img.size, size, aspect)
            img2 = vp.draw_sentence(theme, {"series": "t"}, SENT, 1.0, 4.0, 0, 1, fx=True)
            self.assertEqual(img2.size, size, aspect+" fx")
if __name__ == "__main__":
    unittest.main()
