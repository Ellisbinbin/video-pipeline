"""G2 整改: hard 卡三字段必填、partial 须有来源、语义评测 (同义改写无标签原词)。"""
import unittest
import yaml
from pathlib import Path
from vi.knowledge import load_cards
from vi.schemas import KnowledgeCard
from vi.eval import run_semantic_eval, failure_analysis, SEMANTIC_CASES

BASE = dict(id="k", title="t", domain="common", principle="p",
            applies_when="a", check="c", source={"type": "x"})

class TestHardFields(unittest.TestCase):
    def test_hard_requires_three_fields(self):
        for missing in ("objective_condition", "applicability", "exception_conditions"):
            kw = dict(objective_condition="o", applicability="a",
                      exception_conditions="e", rule_type="hard")
            del kw[missing]
            with self.assertRaises(ValueError, msg=missing):
                KnowledgeCard(**BASE, **kw).validate()
    def test_hard_complete_and_advisory_optional(self):
        KnowledgeCard(**BASE, rule_type="hard", objective_condition="o",
                      applicability="a", exception_conditions="e").validate()
        KnowledgeCard(**BASE).validate()  # advisory 不强制
    def test_partial_requires_refs(self):
        with self.assertRaises(ValueError):
            KnowledgeCard(**BASE, source_status="partial").validate()
        KnowledgeCard(**{**BASE, "source": {"type": "x", "refs": ["WCAG 2.2"]}},
                      source_status="partial").validate()
    def test_real_hard_cards_complete(self):
        hard = [c for c in load_cards() if c.rule_type == "hard"]
        self.assertEqual(len(hard), 4)
        for c in hard:
            self.assertTrue(c.objective_condition and c.applicability
                            and c.exception_conditions, c.id)

class TestSemanticEval(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.cards = load_cards()
    def test_50_cases_no_tag_words(self):
        data = yaml.safe_load(Path(SEMANTIC_CASES).read_text(encoding="utf-8"))
        self.assertEqual(len(data["cases"]), 50)
        by_id = {c.id: c for c in self.cards}
        for case in data["cases"]:
            for cid in case["expect_cards"]:
                for tag in by_id[cid].tags:
                    self.assertNotIn(tag, case["query"], f"{case['id']} 含标签原词 {tag}")
    def test_semantic_hit_rate_reported(self):
        res = run_semantic_eval(cards=self.cards)
        self.assertEqual(res["total"], 50)
        # 如实基线 (2026-12-14 实测 top1 27/50, top3 34/50), 下限防回归, 不刷分
        self.assertGreaterEqual(res["top1_hits"], 25)
        self.assertGreaterEqual(res["top3_hits"], 32)
        self.assertGreaterEqual(res["top3_hits"], res["top1_hits"])

    def test_annotation_and_failure_analysis(self):
        data = yaml.safe_load(Path(SEMANTIC_CASES).read_text(encoding="utf-8"))
        ann = data["annotation"]  # F4: 第二标注者预留, 分歧格式齐备
        self.assertEqual(ann["annotator_2"], "Gemini")
        self.assertEqual(ann["annotator_2_status"], "pending")
        self.assertIn("disagreements", ann)
        cats = failure_analysis(run_semantic_eval(cards=self.cards))  # F5
        self.assertEqual(set(cats), {"近义竞争", "错误命中", "无答案误命中"})
        res = run_semantic_eval(cards=self.cards)
        self.assertEqual(sum(len(v) for v in cats.values()),
                         res["total"] - res["top1_hits"])

if __name__ == "__main__": unittest.main()
