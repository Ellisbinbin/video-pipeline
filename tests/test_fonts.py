"""Phase3 P1-4: 字体配置 (mock 路径探测)。"""
import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import vp_core as C

class TestFindFont(unittest.TestCase):
    def test_explicit_wins(self):
        p = C.find_font("bold", explicit="/my/b.ttf", env={"VP_FONT_BOLD": "/env.ttf"},
                        exists=lambda x: True)
        self.assertEqual(p, "/my/b.ttf")
    def test_env_next(self):
        p = C.find_font("regular", env={"VP_FONT_REGULAR": "/env.ttf"}, exists=lambda x: True)
        self.assertEqual(p, "/env.ttf")
    def test_autodetect_order(self):
        only_mac = lambda x: x.startswith("/System/")
        self.assertTrue(C.find_font("bold", env={}, exists=only_mac).startswith("/System/"))
        only_win = lambda x: x.startswith("C:/")
        self.assertTrue(C.find_font("regular", env={}, exists=only_win).startswith("C:/"))
    def test_explicit_missing_errors(self):
        with self.assertRaises(ValueError) as cm:
            C.find_font("bold", explicit="/nope.ttf", env={}, exists=lambda x: False)
        self.assertIn("/nope.ttf", str(cm.exception))
    def test_none_found_errors_with_hint(self):
        with self.assertRaises(ValueError) as cm:
            C.find_font("regular", env={}, exists=lambda x: False)
        self.assertIn("VP_FONT_REGULAR", str(cm.exception))
    def test_resolve_fonts_bad_meta(self):
        with self.assertRaises(ValueError):
            C.resolve_fonts({"fonts": "x"})
if __name__ == "__main__":
    unittest.main()
