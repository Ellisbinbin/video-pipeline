import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import yaml  # noqa: E402
from vi.timeline import (NarrationSegment, Shot, Timeline,  # noqa: E402
                         plan_to_timeline, script_to_timeline, validate_timeline)
from vi.video_checks import check_timeline, hard_issues  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def codes(issues):
    return {i["code"] for i in issues}


class TestModel(unittest.TestCase):
    def test_empty_shot_and_many_to_many_legal(self):
        tl = Timeline(
            narrations=[NarrationSegment("N1", "第一段。", 0, 4),
                        NarrationSegment("N2", "第二段。", 4, 8)],
            shots=[Shot("S1", 0, 3, narration_ids=["N1"]),
                   Shot("S2", 3, 6, narration_ids=["N1", "N2"]),  # 一镜头跨两旁白
                   Shot("S3", 6, 8, narration_ids=[])])           # 空镜
        self.assertEqual(hard_issues(validate_timeline(tl)), [])
        self.assertEqual(tl.narration_map()["N1"], ["S1", "S2"])

    def test_overlap_and_bad_refs(self):
        tl = Timeline(
            narrations=[NarrationSegment("N1", "甲", 0, 5),
                        NarrationSegment("N2", "乙", 4, 8)],
            shots=[Shot("S1", 0, 8, narration_ids=["N9"], asset_ids=["A9"])])
        c = codes(validate_timeline(tl))
        self.assertTrue({"overlap", "unknown_narration_ref",
                         "unknown_asset_ref"} <= c)


class TestConvert(unittest.TestCase):
    def test_plan_splits_one_narration_into_many_shots(self):
        with open(os.path.join(ROOT, "examples/gemini-compound/plan.yaml"),
                  encoding="utf-8") as f:
            plan = yaml.safe_load(f)
        tl = plan_to_timeline(plan)
        self.assertEqual(len(tl.narrations), 5)
        self.assertGreater(len(tl.shots), 5)  # 拆镜头演示
        self.assertEqual(hard_issues(check_timeline(tl)), [])
        self.assertAlmostEqual(tl.duration, tl.shots[-1].end, places=6)
        # 素材登记: S002 可选图片 -> 引用存在且非必需
        self.assertTrue(tl.assets)
        self.assertFalse(any(a["required"] for a in tl.assets.values()))

    def test_script_convert_no_split(self):
        with open(os.path.join(ROOT, "examples/gemini-compound/script.yaml"),
                  encoding="utf-8") as f:
            script = yaml.safe_load(f)
        tl = script_to_timeline(script, split_shots=False)
        self.assertEqual(len(tl.shots), len(tl.narrations))


class TestChecks(unittest.TestCase):
    def base(self):
        return Timeline(
            narrations=[NarrationSegment("N1", "你好世界。", 0, 4)],
            shots=[Shot("S1", 0, 4, narration_ids=["N1"])])

    def test_shot_gap_hard(self):
        tl = self.base()
        tl.shots.append(Shot("S2", 6, 8))
        self.assertIn("shot_gap", codes(check_timeline(tl)))

    def test_missing_required_asset_blocks(self):
        tl = self.base()
        tl.assets["A1"] = {"kind": "image", "path": "/no/such.png",
                           "required": True, "description": ""}
        tl.shots[0].asset_ids = ["A1"]
        self.assertIn("missing_required_asset", codes(check_timeline(tl)))
        tl.assets["A1"]["required"] = False
        self.assertNotIn("missing_required_asset", codes(check_timeline(tl)))

    def test_subtitle_alignment(self):
        tl = self.base()
        ok = [{"start": 0, "end": 4, "text": "你好世界。"}]
        self.assertEqual(hard_issues(check_timeline(tl, subtitle_cues=ok)), [])
        bad = [{"start": 0, "end": 4, "text": "完全不对。"}]
        self.assertIn("subtitle_text_mismatch",
                      codes(check_timeline(tl, subtitle_cues=bad)))
        orphan = [{"start": 10, "end": 12, "text": "你好世界。"}]
        self.assertIn("subtitle_without_narration",
                      codes(check_timeline(tl, subtitle_cues=orphan)))

    def test_duration_deviation_advisory(self):
        issues = check_timeline(self.base(), target_duration=50)
        self.assertIn("duration_deviation", codes(issues))
        self.assertEqual(hard_issues(issues), [])


if __name__ == "__main__":
    unittest.main()
