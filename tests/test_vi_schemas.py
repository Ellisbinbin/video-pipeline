"""VI G1 契约测试: 合法通过、非法报错、JSON 往返、知识卡加载检索。"""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vi import (Asset, CreativeBrief, DesignDocument, KnowledgeCard, Layer,
               Project, Review, Version)
from vi.knowledge import load_cards, search

SAMPLES = [
    CreativeBrief(id="b1", title="婚礼请帖", domain="graphic", purpose="邀请宾客"),
    Project(id="p1", name="请帖", brief_id="b1"),
    Asset(id="a1", kind="image", uri="assets/x.jpg", license="自制"),
    Version(id="v1", project_id="p1", label="初稿"),
    Review(id="r1", target_id="v1", reviewer="human", verdict="conditional"),
    DesignDocument(id="d1", project_id="p1",
                   canvas={"w": 1080, "h": 1920, "unit": "px", "background": "#fff"},
                   layers=[Layer(id="t1", type="text", text="标题", font_size=64),
                           Layer(id="i1", type="image", asset_id="a1", z=-1)]),
    KnowledgeCard(id="k1", title="层级", domain="common", principle="p",
                  applies_when="a", check="c", source={"type": "通用设计原理"}),
]


class TestContracts(unittest.TestCase):
    def test_valid_and_json_roundtrip(self):
        for obj in SAMPLES:
            obj.validate()
            back = type(obj).from_json(obj.to_json())
            self.assertEqual(back.to_dict(), obj.to_dict(), type(obj).__name__)

    def test_missing_required(self):
        with self.assertRaises(ValueError):
            CreativeBrief(id="", title="t", domain="graphic", purpose="p").validate()
        with self.assertRaises(ValueError):
            Asset(id="a", kind="image", uri="u").validate()  # license 必填

    def test_bad_enum_and_version(self):
        with self.assertRaises(ValueError):
            CreativeBrief(id="b", title="t", domain="audio", purpose="p").validate()
        with self.assertRaises(ValueError):
            Project.from_dict({"id": "p", "name": "n", "brief_id": "b",
                               "schema_version": 99})

    def test_unknown_field_rejected(self):
        with self.assertRaises(ValueError):
            Version.from_dict({"id": "v", "project_id": "p", "label": "x", "foo": 1})

    def test_design_ir_rules(self):
        with self.assertRaises(ValueError):  # 画布无尺寸
            DesignDocument(id="d", project_id="p").validate()
        with self.assertRaises(ValueError):  # 图层 id 重复
            DesignDocument(id="d", project_id="p", canvas={"w": 1, "h": 1},
                           layers=[Layer(id="t", type="shape"),
                                   Layer(id="t", type="shape")]).validate()
        with self.assertRaises(ValueError):  # 文本图层无文字
            Layer(id="t", type="text").validate()
        # dict 图层可导入
        doc = DesignDocument.from_dict(
            {"id": "d", "project_id": "p", "canvas": {"w": 10, "h": 10},
             "layers": [{"id": "t", "type": "text", "text": "hi"}]})
        self.assertIsInstance(doc.layers[0], Layer)

    def test_knowledge_cards_seed(self):
        cards = load_cards()
        self.assertEqual(len(cards), 24)  # G2 扩至24
        self.assertTrue(all(c.source.get("type") for c in cards))
        self.assertTrue(search(cards, domain="video"))       # 含 common
        self.assertTrue(search(cards, tags=["字幕"]))
        self.assertTrue(search(cards, query="层级"))
        self.assertFalse(search(cards, query="不存在的词xyz"))


if __name__ == "__main__":
    unittest.main()
