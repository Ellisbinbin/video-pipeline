"""Phase3 P1-5: 主题系统。"""
import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import vp
from vp_themes import THEMES, resolve_theme

class TestThemes(unittest.TestCase):
    def test_legacy_names(self):
        for name in ("A-浅底学术", "B-深底影院", "C-扁平图表"):
            n, t = resolve_theme({"theme": name})
            self.assertEqual(n, name); self.assertEqual(t, THEMES[name])
    def test_default(self):
        self.assertEqual(resolve_theme({})[0], "A-浅底学术")
    def test_custom_override(self):
        n, t = resolve_theme({"theme": "B-深底影院", "theme_custom": {"accent": "#FF0000"}})
        self.assertEqual(t["accent"], "#FF0000")
        self.assertEqual(t["bg"], THEMES["B-深底影院"]["bg"])  # 其余继承
        self.assertIn("custom", n)  # 指纹可区分
        self.assertEqual(THEMES["B-深底影院"]["accent"], "#E8B34B")  # 不污染内置
    def test_invalid(self):
        for meta in ({"theme": "不存在"}, {"theme_custom": {"nope": "#FF0000"}},
                     {"theme_custom": {"accent": "red"}}, {"theme_custom": {}}):
            with self.assertRaises(ValueError): resolve_theme(meta)
    def test_validate_rejects_bad_theme(self):
        doc = {"meta": {"theme_custom": {"accent": "red"}},
               "sentences": [{"id": "S1", "text": "x。"}]}
        with self.assertRaises(ValueError): vp.validate_script(doc)
if __name__ == "__main__":
    unittest.main()
