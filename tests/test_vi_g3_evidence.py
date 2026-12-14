"""G3 补证测试 F1-F4: 文字度量 / 对比度三态 / 渲染安全 / 渲染一致性。"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples" / "vi-invitation"))
from vi.checks import (WCAG_STANDARD, check_document, contrast_check,
                       estimate_text_width, hard_issues, unknown_issues)
from vi.render import render_html, render_svg
from vi.schemas import DesignDocument, Layer
import build as example


def doc(layers, bg="#ffffff", w=750, h=1334):
    return DesignDocument(id="d", project_id="p",
                          canvas={"w": w, "h": h, "background": bg}, layers=layers)


def text(id="t", x=0, y=0, s="标题", size=32, **kw):
    kw.setdefault("color", "#111111")
    kw.setdefault("font_family", "'Noto Sans SC', sans-serif")
    return Layer(id=id, type="text", x=x, y=y, text=s, font_size=size, **kw)


def codes(issues):
    return {(i["code"], i["category"]) for i in issues}


class TextMetricTest(unittest.TestCase):
    """F1: 字宽估算与几何/排版两类溢出。"""

    def test_width_model(self):
        self.assertEqual(estimate_text_width("中文标题", 50), 200)      # CJK=1em
        self.assertAlmostEqual(estimate_text_width("LOVE", 100), 220)  # ASCII≈0.55em
        self.assertAlmostEqual(estimate_text_width("中A", 100), 155)

    def test_chinese_long_title_typographic_overflow(self):
        d = doc([text(s="这是一个非常非常长的中文标题用来测试溢出检测", size=64, x=80)])
        issues = check_document(d)
        self.assertIn(("text_overflow", "typography"), codes(hard_issues(issues)))
        self.assertNotIn(("overflow", "geometry"), codes(issues))  # 框未越界

    def test_english_long_title_typographic_overflow(self):
        d = doc([text(s="AN EXTREMELY LONG ENGLISH HEADLINE FOR TESTING", size=48)])
        self.assertIn(("text_overflow", "typography"),
                      codes(hard_issues(check_document(d))))

    def test_font_size_change_flips_result(self):
        s = "十个汉字组成的标题啊"  # 10 字
        small = doc([text(s=s, size=32, x=80)])   # 估宽 320, 不溢出
        large = doc([text(s=s, size=80, x=80)])   # 估宽 800, 溢出
        self.assertEqual(hard_issues(check_document(small)), [])
        self.assertIn(("text_overflow", "typography"),
                      codes(hard_issues(check_document(large))))

    def test_explicit_newline_avoids_overflow(self):
        one = doc([text(s="第一行标题文字\n第二行标题文字", size=64, x=80)])
        self.assertEqual(hard_issues(check_document(one)), [])
        # 换行后高度按行数计: 贴近画布底边时排版溢出
        low = doc([text(s="第一行\n第二行", size=64, y=1280)])
        self.assertIn(("text_overflow", "typography"),
                      codes(hard_issues(check_document(low))))

    def test_box_width_and_geometry_categories_distinct(self):
        d = doc([text(s="中文标题中文标题", size=64, w=200),       # 估宽512>框宽200
                 Layer(id="s", type="shape", x=700, y=0, w=200, h=50,
                       fill="#000000")])                            # 几何越界
        found = codes(hard_issues(check_document(d)))
        self.assertIn(("text_overflow", "typography"), found)
        self.assertIn(("overflow", "geometry"), found)

    def test_font_missing_degradation_note(self):
        no_font = doc([text(font_family="")])
        adv = [i for i in check_document(no_font) if i["code"] == "font_fallback"]
        self.assertEqual(len(adv), 1)
        self.assertEqual(adv[0]["level"], "advisory")
        self.assertIn("回退", adv[0]["message"])
        unknown = doc([text(font_family="'No Such Font', serif")])
        adv = [i for i in check_document(unknown, available_fonts={"Noto Sans SC"})
               if i["code"] == "font_fallback"]
        self.assertEqual(len(adv), 1)
        known = doc([text()])
        self.assertEqual([i for i in check_document(
            known, available_fonts={"Noto Sans SC"})
            if i["code"] == "font_fallback"], [])


class ContrastTriStateTest(unittest.TestCase):
    """F2: PASS/FAIL/UNKNOWN 三态, 压形状/图片不冒充通过。"""

    def test_pass_fail_unknown(self):
        d = doc([
            text(id="ok", y=0, s="黑字", color="#000000"),
            text(id="bad", y=100, s="浅字", color="#eeeeee"),
            Layer(id="photo", type="image", x=0, y=200, w=400, h=300,
                  asset_id="a1", z=1),
            text(id="onimg", y=250, s="压图字", color="#000000", z=2),
            Layer(id="panel", type="shape", x=0, y=600, w=400, h=200,
                  fill="#1c1a17", z=1),
            text(id="onshape", y=650, s="压形字", color="#ffffff", z=2),
        ])
        by_id = {e["layer_id"]: e for e in contrast_check(d)}
        self.assertEqual(by_id["ok"]["status"], "PASS")
        self.assertEqual(by_id["bad"]["status"], "FAIL")
        self.assertEqual(by_id["onimg"]["status"], "UNKNOWN")
        self.assertEqual(by_id["onimg"]["background"], "image:photo")
        self.assertEqual(by_id["onshape"]["status"], "UNKNOWN")
        for e in by_id.values():
            self.assertEqual(e["standard"], WCAG_STANDARD)
            self.assertIn(e["threshold"], (3.0, 4.5))
        issues = check_document(d)
        self.assertIn("bad", {i["layer_id"] for i in hard_issues(issues)})
        unknown = unknown_issues(issues)
        self.assertEqual({i["layer_id"] for i in unknown}, {"onimg", "onshape"})
        self.assertTrue(all(i["status"] == "UNKNOWN" for i in unknown))
        self.assertNotIn("ok", {i["layer_id"] for i in issues})

    def test_shape_above_text_does_not_block(self):
        d = doc([text(id="t", y=250, s="字", color="#000000", z=5),
                 Layer(id="s", type="shape", x=0, y=200, w=400, h=300,
                       fill="#000000", z=1)])
        # 形状在文字下方仍压字 → UNKNOWN; 形状 z 更高 (盖住文字) 不算底色
        self.assertEqual(contrast_check(d)[0]["status"], "UNKNOWN")
        d.layers[1].z = 9
        self.assertEqual(contrast_check(d)[0]["status"], "PASS")

    def test_unparseable_color_unknown_not_pass(self):
        d = doc([text(s="字", color="not-a-color")])
        self.assertEqual(contrast_check(d)[0]["status"], "UNKNOWN")
        self.assertEqual(len(unknown_issues(check_document(d))), 1)


class RenderSecurityTest(unittest.TestCase):
    """F3: script/属性注入转义, 危险 URI 拦截。"""

    def test_script_injection_escaped(self):
        d = doc([text(s='<script>alert(1)</script>', font_family='x"><script>')])
        for out in (render_svg(d), render_html(d, title="<script>x</script>")):
            self.assertNotIn("<script>", out)
            self.assertIn("&lt;script&gt;", out)

    def test_attribute_injection_blocked(self):
        evil = text(s="字", color='red" onmouseover="alert(1)',
                    font_family='a";}body{display:none')
        evil.font_weight = '400" onload="alert(1)'
        d = doc([evil, Layer(id='s" onload="x', type="shape", x=0, y=100,
                             w=10, h=10, fill="url(javascript:alert(1))")],
                bg="#fff;position:fixed;inset:0")
        for out in (render_svg(d), render_html(d)):
            self.assertNotIn("onmouseover", out)
            self.assertNotIn("onload=\"alert", out)
            self.assertNotIn("javascript:", out)
            self.assertNotIn("position:fixed", out)
            self.assertNotIn("display:none", out)

    def test_dangerous_uri_blocked(self):
        for uri in ("javascript:alert(1)", "JaVaScRiPt:alert(1)",
                    " java\tscript:alert(1)", "vbscript:msgbox",
                    "data:text/html,<script>alert(1)</script>",
                    "file:///etc/passwd"):
            d = doc([Layer(id="i", type="image", x=0, y=0, w=10, h=10,
                           asset_id="a")])
            for out in (render_svg(d, {"a": uri}), render_html(d, {"a": uri})):
                self.assertNotIn("alert(1)", out, uri)
                self.assertNotIn("passwd", out, uri)
                self.assertIn("data:image/gif;base64", out, uri)  # 占位图

    def test_legit_uri_preserved(self):
        d = doc([Layer(id="i", type="image", x=0, y=0, w=10, h=10, asset_id="a")])
        for uri in ("pic.jpg", "https://example.com/a.png",
                    "data:image/png;base64,iVBORw0KGgo="):
            self.assertIn(uri, render_svg(d, {"a": uri}))
            self.assertIn(uri, render_html(d, {"a": uri}))


def layer_lines(rendered, doc_obj):
    """按图层 id 提取渲染行, 用于逐层一致性比对。"""
    lines = {}
    for line in rendered.split("\n"):
        for layer in doc_obj.layers:
            if f'id="{layer.id}"' in line:
                lines[layer.id] = line
    return lines


class RenderConsistencyTest(unittest.TestCase):
    """F4: 三方向真实输出, 改 IR 重渲染只变目标层。"""

    def test_deterministic_and_roundtrip(self):
        for make in (example.direction_a, example.direction_b, example.direction_c):
            d = make()
            self.assertEqual(render_svg(d), render_svg(d))
            self.assertEqual(render_html(d), render_html(d))
            restored = DesignDocument.from_json(d.to_json())
            self.assertEqual(render_svg(restored), render_svg(d))
            self.assertEqual(render_html(restored), render_html(d))

    def test_edit_one_layer_only_that_line_changes(self):
        for make in (example.direction_a, example.direction_b, example.direction_c):
            before = make()
            after = copy.deepcopy(before)
            for layer in after.layers:
                if layer.id == "date":
                    layer.text = "2026年12月25日 星期五 16:30"
            for render in (render_svg, render_html):
                a = layer_lines(render(before), before)
                b = layer_lines(render(after), after)
                self.assertEqual(set(a), set(b))
                changed = {k for k in a if a[k] != b[k]}
                self.assertEqual(changed, {"date"}, (before.id, render.__name__))
                self.assertIn("12月25日", b["date"])

    def test_edit_color_only_that_line_changes(self):
        before = example.direction_b()
        after = copy.deepcopy(before)
        for layer in after.layers:
            if layer.id == "names":
                layer.color = "#c9a45c"
        a = layer_lines(render_svg(before), before)
        b = layer_lines(render_svg(after), after)
        self.assertEqual({k for k in a if a[k] != b[k]}, {"names"})


if __name__ == "__main__":
    unittest.main()
