import unittest
from vi.knowledge import load_cards, search
from vi.eval import run_eval
from vi.schemas import KnowledgeCard

class TestRetrieval(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.cards = load_cards()
    def test_24_cards_status_distribution(self):
        # G2整改R1/R2: 14卡有经典来源支撑 reviewed/partial, 10卡保持 draft/unverified
        self.assertEqual(len(self.cards), 24)
        pairs = {(c.content_status, c.source_status) for c in self.cards}
        self.assertEqual(pairs, {("reviewed", "partial"), ("draft", "unverified")})
        self.assertEqual(sum(c.source_status == "partial" for c in self.cards), 14)
        for c in self.cards:  # partial 必须有具体来源, unverified 不得冒充
            if c.source_status == "partial":
                self.assertTrue(c.source.get("refs"), c.id)
    def test_rule_types_valid_and_hard_exists(self):
        self.assertTrue(all(c.rule_type in ("hard", "advisory", "style") for c in self.cards))
        self.assertTrue(any(c.rule_type == "hard" for c in self.cards))
    def test_bad_rule_type_rejected(self):
        with self.assertRaises(ValueError):
            KnowledgeCard(id="k", title="t", domain="common", principle="p", applies_when="a",
                          check="c", source={"type": "x"}, rule_type="must").validate()
    def test_domain_filter_excludes_other_domains(self):
        got = search(self.cards, domain="photo")
        self.assertTrue(all(c.domain in ("photo", "common") for c in got))
        self.assertNotIn("grid-system", [c.id for c in got])
    def test_query_relevance_topical(self):
        ids = [c.id for c in search(self.cards, domain="graphic", query="请帖")]
        self.assertIn("invitation-hierarchy", ids)
    def test_no_match_empty(self):
        self.assertEqual(search(self.cards, query="不存在的词xyz"), [])
    def test_eval_hit_rate(self):
        res = run_eval(cards=self.cards)
        self.assertEqual(res["total"], 20)
        self.assertGreaterEqual(res["hit_rate"], 0.9)
        kinds = {r["kind"] for r in res["rows"]}
        self.assertEqual(kinds, {"positive", "negative", "boundary"})
if __name__ == "__main__": unittest.main()
