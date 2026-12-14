"""G5-F1..F5 补证: 时长边界 / 多对多映射 / 转换完整性 / 单镜头隔离 / 检查器正反例。"""
import copy
import os
import sys
import unittest
from dataclasses import asdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import yaml  # noqa: E402
from vi.timeline import (NarrationSegment, Shot, Timeline,  # noqa: E402
                         plan_to_timeline, script_to_timeline, validate_timeline)
from vi.video_checks import check_timeline, hard_issues  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def codes(issues):
    return {i["code"] for i in issues}


def hard_codes(issues):
    return codes(hard_issues(issues))


def base():
    return Timeline(
        narrations=[NarrationSegment("N1", "第一段旁白。", 0, 4),
                    NarrationSegment("N2", "第二段旁白。", 4, 8)],
        shots=[Shot("S1", 0, 4, narration_ids=["N1"]),
               Shot("S2", 4, 8, narration_ids=["N2"])])


class TestF1DurationBoundaries(unittest.TestCase):
    def test_zero_duration_blocked_both_tracks(self):
        tl = base()
        tl.narrations[0].end = tl.narrations[0].start
        tl.shots[1].end = tl.shots[1].start
        refs = {i["ref"] for i in hard_issues(validate_timeline(tl))
                if i["code"] == "non_positive_duration"}
        self.assertEqual(refs, {"N1", "S2"})

    def test_negative_duration_and_negative_start_blocked(self):
        tl = Timeline(
            narrations=[NarrationSegment("N1", "倒退。", 5, 3)],
            shots=[Shot("S1", -2, 3, narration_ids=["N1"])])
        c = hard_codes(validate_timeline(tl))
        self.assertIn("non_positive_duration", c)
        self.assertIn("negative_start", c)

    def test_tiny_positive_duration_legal(self):
        tl = Timeline(
            narrations=[NarrationSegment("N1", "短。", 0, 0.001)],
            shots=[Shot("S1", 0, 0.001, narration_ids=["N1"])])
        self.assertEqual(hard_issues(validate_timeline(tl)), [])

    def test_adjacent_boundary_legal_no_overlap_no_gap(self):
        # end == 下一段 start: 合法相邻, 两轨均不报 overlap, 镜头轨不报空洞
        tl = base()
        self.assertEqual(hard_issues(check_timeline(tl)), [])

    def test_crossing_boundary_is_overlap(self):
        # 越界: 后一段 start 侵入前一段区间 (哪怕只越 0.1s)
        tl = base()
        tl.shots[1].start = 3.9
        tl.narrations[1].start = 3.9
        self.assertIn("overlap", hard_codes(validate_timeline(tl)))

    def test_gap_beyond_tolerance_blocked_within_legal(self):
        tl = base()
        tl.shots[1].start, tl.shots[1].end = 4.04, 8.04  # 0.04s 缝 <= 容忍
        self.assertNotIn("shot_gap", codes(check_timeline(tl)))
        tl.shots[1].start, tl.shots[1].end = 4.2, 8.2    # 0.2s 缝 > 容忍
        self.assertIn("shot_gap", hard_codes(check_timeline(tl)))

    def test_leading_gap_at_tolerance_legal_beyond_blocked(self):
        tl = base()
        tl.shots[0].start = 0.05  # 开头空洞恰为容忍值
        self.assertNotIn("shot_gap", codes(check_timeline(tl)))
        tl.shots[0].start = 0.5
        self.assertIn("shot_gap", hard_codes(check_timeline(tl)))


class TestF2ManyToManyMapping(unittest.TestCase):
    def test_narration_spanning_multiple_shots(self):
        tl = Timeline(
            narrations=[NarrationSegment("N1", "一整段旁白配三个镜头。", 0, 9)],
            shots=[Shot("S1", 0, 3, narration_ids=["N1"]),
                   Shot("S2", 3, 6, narration_ids=["N1"]),
                   Shot("S3", 6, 9, narration_ids=["N1"])])
        self.assertEqual(hard_issues(check_timeline(tl)), [])
        self.assertEqual(tl.narration_map()["N1"], ["S1", "S2", "S3"])

    def test_shot_covering_multiple_narrations(self):
        tl = Timeline(
            narrations=[NarrationSegment("N1", "甲。", 0, 3),
                        NarrationSegment("N2", "乙。", 3, 6),
                        NarrationSegment("N3", "丙。", 6, 9)],
            shots=[Shot("S1", 0, 9, narration_ids=["N1", "N2", "N3"])])
        self.assertEqual(hard_issues(check_timeline(tl)), [])
        self.assertEqual(tl.narration_map(),
                         {"N1": ["S1"], "N2": ["S1"], "N3": ["S1"]})

    def test_empty_shot_legal(self):
        tl = base()
        tl.shots.append(Shot("S3", 8, 11, narration_ids=[]))  # 空镜/插入
        self.assertEqual(hard_issues(check_timeline(tl)), [])
        self.assertEqual(tl.duration, 11)

    def test_isolated_narration_advisory_not_hard(self):
        tl = base()
        tl.narrations.append(NarrationSegment("N3", "纯音频段。", 8, 10))
        issues = check_timeline(tl)
        self.assertEqual(hard_issues(issues), [])
        orphan = [i for i in issues if i["code"] == "narration_without_shot"]
        self.assertEqual([(i["level"], i["ref"]) for i in orphan],
                         [("advisory", "N3")])


PLAN = {"input": {"topic": "证据"},
        "shots": [
            {"id": "S001", "narration": "第一句。第二句；第三句！",
             "visual": {"type": "title"}, "shot": "开场"},
            {"id": "S002", "narration": "只有一句没有标点",
             "visual": {"type": "statement"}, "shot": "展开",
             "assets": [{"kind": "image", "path": "", "required": False}]},
            {"id": "S003", "narration": "收尾一句？再补一句。",
             "visual": {"type": "statement"}, "shot": "结尾"}]}


class TestF3ConversionIntegrity(unittest.TestCase):
    def assert_narration_intact(self, tl, expected_ids, expected_texts):
        self.assertEqual([n.id for n in tl.narrations], expected_ids)
        self.assertEqual([n.text for n in tl.narrations], expected_texts)
        joined = "".join(n.text for n in tl.narrations)
        self.assertEqual(joined, "".join(expected_texts))  # 不丢不重
        starts = [n.start for n in tl.narrations]
        self.assertEqual(starts, sorted(starts))             # 顺序不变
        for a, b in zip(tl.narrations, tl.narrations[1:]):
            self.assertAlmostEqual(a.end, b.start, places=6)  # 首尾相接

    def test_plan_conversion_split_and_unsplit_same_narration(self):
        ids = [s["id"] for s in PLAN["shots"]]
        texts = [s["narration"] for s in PLAN["shots"]]
        split = plan_to_timeline(copy.deepcopy(PLAN), split_shots=True)
        whole = plan_to_timeline(copy.deepcopy(PLAN), split_shots=False)
        self.assert_narration_intact(split, ids, texts)
        self.assert_narration_intact(whole, ids, texts)
        self.assertGreater(len(split.shots), len(whole.shots))
        # 拆出的每个镜头都回指原旁白, 且全部旁白均有镜头覆盖
        self.assertTrue(all(s.narration_ids for s in split.shots))
        self.assertTrue(all(split.narration_map().values()))
        self.assertEqual(hard_issues(check_timeline(split)), [])

    def test_script_conversion_intact(self):
        script = {"meta": {"title": "证据"},
                  "sentences": [{"id": "A", "text": "甲句。乙句。"},
                                {"id": "B", "text": "丙句"},
                                {"id": "C", "text": "丁句！戊句？"}]}
        tl = script_to_timeline(copy.deepcopy(script))
        self.assert_narration_intact(
            tl, ["A", "B", "C"], ["甲句。乙句。", "丙句", "丁句！戊句？"])
        self.assertEqual(hard_issues(check_timeline(tl)), [])

    def test_real_example_files_intact(self):
        with open(os.path.join(ROOT, "examples/gemini-compound/plan.yaml"),
                  encoding="utf-8") as f:
            plan = yaml.safe_load(f)
        tl = plan_to_timeline(plan)
        self.assert_narration_intact(
            tl, [s["id"] for s in plan["shots"]],
            [s["narration"] for s in plan["shots"]])
        with open(os.path.join(ROOT, "examples/gemini-compound/script.yaml"),
                  encoding="utf-8") as f:
            script = yaml.safe_load(f)
        tl = script_to_timeline(script)
        self.assert_narration_intact(
            tl, [s["id"] for s in script["sentences"]],
            [s["text"] for s in script["sentences"]])


class TestF4SingleShotIsolation(unittest.TestCase):
    def test_extending_one_shot_leaves_others_unchanged(self):
        tl = plan_to_timeline(copy.deepcopy(PLAN))
        before_n = [asdict(n) for n in tl.narrations]
        before_s = [asdict(s) for s in tl.shots]
        before_a = copy.deepcopy(tl.assets)
        target = tl.shots[1]
        target.end += 2.5  # 只改单镜头时长
        self.assertEqual([asdict(n) for n in tl.narrations], before_n)
        self.assertEqual(tl.assets, before_a)
        for i, s in enumerate(tl.shots):
            if i == 1:
                self.assertAlmostEqual(s.duration,
                                       before_s[i]["end"] - before_s[i]["start"] + 2.5)
                self.assertEqual(s.start, before_s[i]["start"])
                self.assertEqual(s.narration_ids, before_s[i]["narration_ids"])
            else:
                self.assertEqual(asdict(s), before_s[i])  # 其余对象逐字段不变

    def test_shot_visual_dict_not_shared_between_shots(self):
        tl = plan_to_timeline(copy.deepcopy(PLAN))
        same_source = [s for s in tl.shots if s.id.startswith("S001.")]
        self.assertGreaterEqual(len(same_source), 2)
        same_source[0].visual["type"] = "MUTATED"
        self.assertNotEqual(same_source[1].visual.get("type"), "MUTATED")


class TestF5CheckerPositiveNegative(unittest.TestCase):
    def test_error_samples_all_blocked(self):
        cases = {}

        tl = base(); tl.shots = []
        cases["no_shots"] = tl
        tl = base(); tl.shots[1].id = "S1"
        cases["duplicate_id"] = tl
        tl = base(); tl.narrations[0].text = "   "
        cases["empty_narration"] = tl
        tl = base(); tl.shots[0].narration_ids = ["N404"]
        cases["unknown_narration_ref"] = tl
        tl = base(); tl.shots[0].asset_ids = ["A404"]
        cases["unknown_asset_ref"] = tl
        tl = base()
        tl.assets["A1"] = {"kind": "image", "path": "/no/such.png",
                           "required": True, "description": ""}
        tl.shots[0].asset_ids = ["A1"]
        cases["missing_required_asset"] = tl
        tl = base(); tl.shots[1].start = 6
        cases["shot_gap"] = tl

        for expected, tl in cases.items():
            with self.subTest(code=expected):
                self.assertIn(expected, hard_codes(check_timeline(tl)))

    def test_subtitle_error_samples_blocked(self):
        tl = base()
        mismatch = [{"start": 0, "end": 4, "text": "完全不对。"},
                    {"start": 4, "end": 8, "text": "第二段旁白。"}]
        self.assertIn("subtitle_text_mismatch",
                      hard_codes(check_timeline(tl, subtitle_cues=mismatch)))
        beyond = [{"start": 20, "end": 22, "text": "第一段旁白。"}]
        self.assertIn("subtitle_without_narration",
                      hard_codes(check_timeline(tl, subtitle_cues=beyond)))

    def test_legal_boundary_samples_pass(self):
        tl = base()
        tl.shots.append(Shot("S3", 8, 9.5, narration_ids=[]))  # 空镜收尾
        cues = [{"start": 0, "end": 4, "text": "第一段旁白。"},
                {"start": 4, "end": 8, "text": "第二段旁白。"}]
        issues = check_timeline(tl, target_duration=9.5, subtitle_cues=cues)
        self.assertEqual(issues, [])

    def test_duration_deviation_boundary(self):
        tl = Timeline(
            narrations=[NarrationSegment("N1", "旁白。", 0, 11.5)],
            shots=[Shot("S1", 0, 11.5, narration_ids=["N1"])])
        # 偏差恰 15% = 容忍上限, 不报; 超出才 advisory (且永不 hard)
        self.assertNotIn("duration_deviation",
                         codes(check_timeline(tl, target_duration=10)))
        issues = check_timeline(tl, target_duration=9)
        self.assertIn("duration_deviation", codes(issues))
        self.assertEqual(hard_issues(issues), [])


if __name__ == "__main__":
    unittest.main()
