"""Phase2 回归测试: 通用类型/FX/通用FX2/遗留兼容/未知类型/重复ID/directions。
不依赖真实 TTS 模型; 渲染单帧需要系统 Noto CJK 字体, 缺失时跳过渲染类用例。
注: 未知类型报错、重复ID报错、无 compare 的 directions 在 V1 为失败, Phase2 修复后转绿。
"""
import io, os, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import vp

THEME = vp.THEMES["A-浅底学术"]
META = {"series": "测试系列"}
SENTS = {
    "title": {"id": "S1", "text": "旁白。", "visual": {"type": "title", "heading": "标题", "sub": "副"}},
    "statement": {"id": "S2", "text": "旁白。", "visual": {"type": "statement", "heading": "陈述"}},
    "flow": {"id": "S3", "text": "旁白。", "visual": {"type": "flow", "heading": "流程", "nodes": ["甲", "乙"]}},
    "compare": {"id": "S4", "text": "旁白。", "visual": {"type": "compare", "heading": "对比",
                "left": {"label": "左", "items": ["一"]}, "right": {"label": "右", "items": ["二"]}}},
}
LEGACY = {"id": "S5", "text": "旁白。", "visual": {"type": "holes", "heading": "弹孔在哪里？"}}
UNKNOWN = {"id": "S6", "text": "旁白。", "visual": {"type": "no_such_type", "heading": "x"}}

def doc(sents):
    return {"meta": dict(META), "sentences": sents}

@unittest.skipUnless(os.path.exists(vp.FONT_B), "无系统字体")
class TestRender(unittest.TestCase):
    def test_generic_types(self):
        for vt, s in SENTS.items():
            img = vp.draw_sentence(THEME, META, s, 1.0, 4.0, 0, 4)
            self.assertEqual(img.size, (vp.W, vp.H), vt)

    def test_fx(self):
        img = vp.draw_sentence(THEME, META, SENTS["statement"], 1.0, 4.0, 0, 4, fx=True)
        self.assertEqual(img.size, (vp.W, vp.H))

    def test_generic_fx2(self):
        img = vp.draw_sentence(THEME, META, SENTS["statement"], 1.0, 4.0, 0, 4, fx2=True)
        self.assertEqual(img.size, (vp.W, vp.H))

    def test_legacy_fx2_compat(self):
        img = vp.draw_sentence(THEME, META, LEGACY, 1.0, 4.0, 0, 4, fx2=True)
        self.assertEqual(img.size, (vp.W, vp.H))

    def test_all_legacy_types_render(self):
        for vt in sorted(vp.legacy_types()):
            s = {"id": "S", "text": "旁白。", "visual": {"type": vt, "heading": "h", "sub": "s"}}
            img = vp.draw_sentence(THEME, META, s, 1.0, 4.0, 0, 12, fx2=True)
            self.assertEqual(img.size, (vp.W, vp.H), vt)

    def test_unknown_type_render_raises(self):
        with self.assertRaises((ValueError, KeyError)):
            vp.draw_sentence(THEME, META, UNKNOWN, 1.0, 4.0, 0, 4, fx2=True)

class TestValidate(unittest.TestCase):
    def test_valid_doc(self):
        vp.validate_script(doc(list(SENTS.values()) + [LEGACY]))

    def test_unknown_type_raises(self):
        with self.assertRaises(ValueError):
            vp.validate_script(doc([UNKNOWN]))

    def test_duplicate_id_raises(self):
        with self.assertRaises(ValueError):
            vp.validate_script(doc([SENTS["title"], dict(SENTS["statement"], id="S1")]))

    def test_empty_sentences_raises(self):
        with self.assertRaises(ValueError):
            vp.validate_script(doc([]))

    def test_flow_needs_nodes(self):
        bad = {"id": "S1", "text": "x", "visual": {"type": "flow", "heading": "h"}}
        with self.assertRaises(ValueError):
            vp.validate_script(doc([bad]))

    def test_compare_needs_sides(self):
        bad = {"id": "S1", "text": "x", "visual": {"type": "compare", "heading": "h", "left": {"label": "l", "items": []}}}
        with self.assertRaises(ValueError):
            vp.validate_script(doc([bad]))

    def test_fx_fx2_mutual_exclusion(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "script.yaml").write_text(
                "meta: {series: s, fx: true, fx2: true}\n"
                "sentences: [{id: S1, text: 旁白。, visual: {type: statement, heading: h}}]\n",
                encoding="utf-8")
            with self.assertRaises(ValueError):
                vp.build(p)

@unittest.skipUnless(os.path.exists(vp.FONT_B), "无系统字体")
class TestDirections(unittest.TestCase):
    def test_directions_without_compare(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "proj"; p.mkdir()
            (p / "script.yaml").write_text(
                "meta: {series: s}\n"
                "sentences: [{id: S1, text: 旁白。, visual: {type: statement, heading: h}}]\n",
                encoding="utf-8")
            out = Path(td) / "out"
            with redirect_stdout(io.StringIO()):
                vp.directions(p, out)
            self.assertEqual(len(list(out.glob("*.png"))), 3)

class TestSpeakText(unittest.TestCase):
    def test_percent(self):
        self.assertEqual(vp.speak_text("增长50%", {}), "增长百分之五十")

    def test_decimal(self):
        self.assertEqual(vp.speak_text("是3.5倍", {}), "是三点五倍")

    def test_integer_and_negative(self):
        self.assertEqual(vp.speak_text("共1000个", {}), "共一千个")
        self.assertEqual(vp.speak_text("下降-5度", {}), "下降负五度")

if __name__ == "__main__":
    unittest.main()
