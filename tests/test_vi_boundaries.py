"""G1-01 Schema 边界测试矩阵 + G1-02 Design IR 语义 + G1-04 接口契约。

矩阵维度: 缺失字段 / 错误类型 / 非法引用 / 未知字段 / 错误版本,
对每个实体逐项覆盖 (subTest 定位失败格)。
"""
import sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vi import (Asset, CreativeBrief, DesignDocument, KnowledgeCard, Layer,
               Project, Review, Version)
from vi.contracts import CONTRACTS, retrieve_knowledge

# (实体, 合法 dict, 必填字段)
ENTITIES = [
    (CreativeBrief, {"id": "b", "title": "t", "domain": "graphic",
                     "purpose": "p"}, ["id", "title", "domain", "purpose"]),
    (Project, {"id": "p", "name": "n", "brief_id": "b"},
     ["id", "name", "brief_id"]),
    (Asset, {"id": "a", "kind": "image", "uri": "u", "license": "自制"},
     ["id", "kind", "uri", "license"]),
    (Version, {"id": "v", "project_id": "p", "label": "x"},
     ["id", "project_id", "label"]),
    (Review, {"id": "r", "target_id": "v", "reviewer": "h",
              "verdict": "pass"}, ["id", "target_id", "reviewer", "verdict"]),
    (Layer, {"id": "l", "type": "shape"}, ["id", "type"]),
    (KnowledgeCard, {"id": "k", "title": "t", "domain": "common",
                     "principle": "p", "applies_when": "a", "check": "c",
                     "source": {"type": "通用设计原理"}},
     ["id", "title", "domain", "principle", "applies_when", "check"]),
]


class TestBoundaryMatrix(unittest.TestCase):
    def test_missing_fields(self):
        for cls, good, required in ENTITIES:
            for f in required:
                with self.subTest(entity=cls.__name__, case=f"缺失 {f}"):
                    bad = {k: v for k, v in good.items() if k != f}
                    with self.assertRaises((ValueError, TypeError)):
                        cls.from_dict(bad)
                with self.subTest(entity=cls.__name__, case=f"空值 {f}"):
                    with self.assertRaises(ValueError):
                        cls.from_dict({**good, f: "  "})

    def test_wrong_types(self):
        for cls, good, required in ENTITIES:
            for f in required:
                with self.subTest(entity=cls.__name__, case=f"类型 {f}=123"):
                    with self.assertRaises(ValueError):
                        cls.from_dict({**good, f: 123})
        # 列表字段类型
        with self.assertRaises(ValueError):
            CreativeBrief.from_dict({**ENTITIES[0][1], "constraints": "x"})
        with self.assertRaises(ValueError):
            Project.from_dict({**ENTITIES[1][1], "asset_ids": [1]})
        with self.assertRaises(ValueError):
            KnowledgeCard.from_dict({**ENTITIES[6][1], "source": "书"})
        with self.assertRaises(ValueError):
            DesignDocument.from_dict({"id": "d", "project_id": "p",
                                      "canvas": "1080x1920"})

    def test_unknown_field_and_wrong_version(self):
        for cls, good, _ in ENTITIES:
            with self.subTest(entity=cls.__name__, case="未知字段"):
                with self.assertRaises(ValueError):
                    cls.from_dict({**good, "nope": 1})
            for v in (0, 2, 99, "1", None):
                with self.subTest(entity=cls.__name__, case=f"版本 {v!r}"):
                    with self.assertRaises(ValueError):
                        cls.from_dict({**good, "schema_version": v})

    def test_illegal_enums(self):
        cases = [
            (CreativeBrief, {**ENTITIES[0][1], "domain": "audio"}),
            (Project, {**ENTITIES[1][1], "status": "done"}),
            (Asset, {**ENTITIES[2][1], "kind": "model3d"}),
            (Review, {**ENTITIES[4][1], "verdict": "ok"}),
            (Layer, {"id": "l", "type": "video"}),
            (KnowledgeCard, {**ENTITIES[6][1], "domain": "audio"}),
            (KnowledgeCard, {**ENTITIES[6][1], "content_status": "final"}),
            (KnowledgeCard, {**ENTITIES[6][1], "source_status": "trusted"}),
        ]
        for cls, bad in cases:
            with self.subTest(entity=cls.__name__, bad=bad):
                with self.assertRaises(ValueError):
                    cls.from_dict(bad)


def _doc(layers):
    return DesignDocument(id="d", project_id="p",
                          canvas={"w": 1080, "h": 1920}, layers=layers)


class TestDesignIRSemantics(unittest.TestCase):
    def test_layer_numeric_bounds(self):
        for kw in ({"w": -1}, {"h": -0.5}, {"font_size": -12},
                   {"opacity": 1.5}, {"opacity": -0.1}, {"x": "10"},
                   {"z": 1.5}):
            with self.subTest(kw=kw):
                with self.assertRaises(ValueError):
                    Layer(id="l", type="shape", **kw).validate()

    def test_parent_reference_valid(self):
        _doc([Layer(id="g", type="group"),
              Layer(id="t", type="text", text="hi", parent_id="g")]).validate()

    def test_parent_reference_illegal(self):
        with self.assertRaises(ValueError):  # 父不存在
            _doc([Layer(id="t", type="shape", parent_id="ghost")]).validate()
        with self.assertRaises(ValueError):  # 父不是 group
            _doc([Layer(id="s", type="shape"),
                  Layer(id="t", type="shape", parent_id="s")]).validate()
        with self.assertRaises(ValueError):  # 自引用
            Layer(id="t", type="group", parent_id="t").validate()

    def test_parent_cycle(self):
        with self.assertRaises(ValueError):
            _doc([Layer(id="g1", type="group", parent_id="g2"),
                  Layer(id="g2", type="group", parent_id="g1")]).validate()

    def test_canvas_positive(self):
        for canvas in ({"w": 0, "h": 10}, {"w": 10, "h": -1},
                       {"w": "10", "h": 10}, {}):
            with self.subTest(canvas=canvas):
                with self.assertRaises(ValueError):
                    DesignDocument(id="d", project_id="p",
                                   canvas=canvas).validate()


class TestContracts(unittest.TestCase):
    def test_five_modules_registered(self):
        self.assertEqual(set(CONTRACTS), {
            "vision_understanding", "knowledge_retrieval", "creative_planning",
            "production_adapter", "quality_review"})
        for c in CONTRACTS.values():
            self.assertEqual(c.version, 1)
            self.assertTrue(c.input and c.output and c.entry)

    def test_knowledge_retrieval_implemented(self):
        self.assertTrue(CONTRACTS["knowledge_retrieval"].implemented)
        cards = retrieve_knowledge(domain="graphic")
        self.assertTrue(cards)
        self.assertTrue(all(isinstance(c, KnowledgeCard) for c in cards))
        self.assertTrue(retrieve_knowledge(tags=["字幕"]))
        self.assertEqual(retrieve_knowledge(query="不存在xyz"), [])

    def test_unimplemented_raise_explicitly(self):
        from vi import contracts
        for name in ("vision_understanding", "creative_planning",
                     "production_adapter", "quality_review"):
            c = CONTRACTS[name]
            with self.subTest(module=name):
                self.assertFalse(c.implemented)
                fn = getattr(contracts, c.entry)
                with self.assertRaises(NotImplementedError):
                    fn(None) if name != "quality_review" else fn(None, None)


if __name__ == "__main__":
    unittest.main()
