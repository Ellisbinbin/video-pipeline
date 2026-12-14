"""Phase4 导演层测试: 输入/方案 schema 校验、转换、审核清单、Planner 接口。
不依赖真实 TTS/FFmpeg; 转换结果必须过现有 validate_script。"""
import copy, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import director
from vp_validate import validate_script

INPUT = {"topic": "示例主题", "audience": "新手", "duration_sec": 60,
         "aspect": "9:16", "style": "浅底学术", "purpose": "讲清一个概念"}

def plan():
    return {"schema_version": 1, "input": dict(INPUT),
            "structure": [{"section": "开场", "goal": "点题"},
                          {"section": "展开", "goal": "讲清"}],
            "shots": [
                {"id": "S001", "section": "开场", "narration": "这是开场旁白。",
                 "visual": {"type": "title", "heading": "标题", "sub": "副标题"},
                 "shot": "标题大字居中", "assets": []},
                {"id": "S002", "section": "展开", "narration": "这是展开旁白，讲清概念。",
                 "visual": {"type": "flow", "heading": "三步", "nodes": ["甲", "乙", "丙"]},
                 "shot": "流程节点依次出现",
                 "assets": [{"kind": "icon", "description": "步骤图标"}]},
            ]}

class TestInputSchema(unittest.TestCase):
    def test_ok(self):
        director.validate_director_input(dict(INPUT))

    def test_missing_topic(self):
        bad = dict(INPUT); del bad["topic"]
        with self.assertRaises(ValueError): director.validate_director_input(bad)

    def test_bad_aspect_duration_motion(self):
        for k, v in [("aspect", "4:3"), ("duration_sec", 0), ("duration_sec", "60"),
                     ("motion", "turbo")]:
            bad = dict(INPUT); bad[k] = v
            with self.assertRaises(ValueError, msg=k): director.validate_director_input(bad)

    def test_bad_theme(self):
        bad = dict(INPUT, theme="不存在的主题")
        with self.assertRaises(ValueError): director.validate_director_input(bad)

class TestStoryboardSchema(unittest.TestCase):
    def test_ok(self):
        director.validate_storyboard(plan())

    def test_unknown_section_and_dup_id(self):
        p = plan(); p["shots"][0]["section"] = "不存在"
        with self.assertRaises(ValueError): director.validate_storyboard(p)
        p = plan(); p["shots"][1]["id"] = "S001"
        with self.assertRaises(ValueError): director.validate_storyboard(p)

    def test_legacy_type_rejected(self):
        p = plan(); p["shots"][0]["visual"] = {"type": "holes", "heading": "x"}
        with self.assertRaises(ValueError): director.validate_storyboard(p)

    def test_bad_asset_and_status(self):
        p = plan(); p["shots"][1]["assets"] = [{"kind": "spaceship", "description": "x"}]
        with self.assertRaises(ValueError): director.validate_storyboard(p)
        p = plan(); p["shots"][0]["status"] = "已发布"
        with self.assertRaises(ValueError): director.validate_storyboard(p)

    def test_estimate(self):
        self.assertGreater(director.estimate_total_sec(plan()), 0)

if __name__ == "__main__":
    unittest.main()

class TestConvert(unittest.TestCase):
    def test_plan_to_script_passes_validate(self):
        script = director.plan_to_script(plan())
        validate_script(script)  # 不绕过现有校验
        self.assertEqual(script["meta"]["output"], "9:16")
        self.assertEqual(script["sentences"][0]["text"], "这是开场旁白。")
        self.assertEqual(script["sentences"][0]["status"], "待审核")  # 默认待审核
        self.assertEqual(script["sentences"][1]["assets"][0]["source"], "待人工准备")

    def test_style_theme_and_motion(self):
        p = plan(); p["input"].update(style="深色影院", motion="fx", aspect="16:9")
        script = director.plan_to_script(p)
        self.assertEqual(script["meta"]["theme"], "B-深底影院")
        self.assertTrue(script["meta"]["fx"]); self.assertEqual(script["meta"]["output"], "16:9")

    def test_single_shot_edit_reconvert(self):
        p = plan(); before = director.plan_to_script(p)
        p["shots"][1]["narration"] = "改过的旁白。"
        after = director.plan_to_script(p)
        self.assertEqual(before["sentences"][0], after["sentences"][0])  # 其他镜头不变
        self.assertEqual(after["sentences"][1]["text"], "改过的旁白。")

class TestChecklistAndCli(unittest.TestCase):
    def test_checklist_contents(self):
        text = director.review_checklist(plan())
        for token in ("S001", "S002", "这是开场旁白", "title", "flow", "步骤图标", "待审核"):
            self.assertIn(token, text)

    def test_direct_write_and_check_only(self):
        import vp_core as C
        with tempfile.TemporaryDirectory() as td:
            plan_path = Path(td) / "plan.yaml"
            plan_path.write_text(C.yaml.safe_dump(plan(), allow_unicode=True), encoding="utf-8")
            out = Path(td) / "proj"
            director.direct(plan_path, out)
            self.assertTrue((out / "script.yaml").exists())
            self.assertTrue((out / "REVIEW.md").exists())
            validate_script(C.yaml.safe_load((out / "script.yaml").read_text(encoding="utf-8")))
            out2 = Path(td) / "proj2"
            director.direct(plan_path, out2, check_only=True)
            self.assertFalse(out2.exists())  # --check 不写文件

class TestReviewGateAndReconvert(unittest.TestCase):
    def test_default_status_pending_all_paths(self):
        # plan 未写 status / TemplatePlanner 生成: 一律默认待审核
        script = director.plan_to_script(plan())
        self.assertTrue(all(s["status"] == "待审核" for s in script["sentences"]))
        p2 = director.TemplatePlanner().plan(dict(INPUT))
        self.assertTrue(all(s.get("status", "待审核") == "待审核" for s in p2["shots"]))

    def test_qa_blocks_unreviewed_no_bypass(self):
        import vp
        doc = {"sentences": [{"id": "A", "status": "已核"},
                             {"id": "B", "status": "待核"},
                             {"id": "C"},                      # 缺失不能绕过
                             {"id": "D", "status": "随便写的"}]}  # 其他值不能绕过
        self.assertEqual(vp.unreviewed_ids(doc), ["B", "C", "D"])

    def test_reconvert_preserves_manual_edits(self):
        import vp_core as C
        with tempfile.TemporaryDirectory() as td:
            plan_path = Path(td) / "plan.yaml"; out = Path(td) / "proj"
            plan_path.write_text(C.yaml.safe_dump(plan(), allow_unicode=True), encoding="utf-8")
            director.direct(plan_path, out)
            import vp_review
            vp_review.review(out, "approve")  # 受控审核通过 (写日志)
            # 人工改 script.yaml 的 S001 旁白, 方案里只改 S002
            doc = C.yaml.safe_load((out / "script.yaml").read_text(encoding="utf-8"))
            doc["sentences"][0]["text"] = "人工改过的开场。"
            (out / "script.yaml").write_text(
                C.yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
            p = plan(); p["shots"][1]["narration"] = "方案改过的展开。"
            plan_path.write_text(C.yaml.safe_dump(p, allow_unicode=True), encoding="utf-8")
            script, _ = director.direct(plan_path, out)
            by_id = {s["id"]: s for s in script["sentences"]}
            self.assertEqual(by_id["S001"]["text"], "人工改过的开场。")  # 未改镜头不覆盖
            self.assertEqual(by_id["S001"]["status"], "已通过")  # 日志背书状态保留
            self.assertEqual(by_id["S002"]["status"], "重新审核")  # 改过镜头已通过失效
            self.assertEqual(by_id["S002"]["text"], "方案改过的展开。")  # 改过镜头更新

    def test_stable_shot_id_on_reorder(self):
        p = plan(); p["shots"] = [p["shots"][1], p["shots"][0]]
        script = director.plan_to_script(p)
        self.assertEqual([s["id"] for s in script["sentences"]], ["S002", "S001"])
        self.assertEqual(script["sentences"][0]["text"], "这是展开旁白，讲清概念。")

class TestReviewStates(unittest.TestCase):
    def test_transitions(self):
        for old, new in [("待审核", "已通过"), ("已通过", "重新审核"),
                         ("已修改", "重新审核"), ("重新审核", "已通过"),
                         ("待审核", "待审核"), ("待核", "已核")]:  # 旧名兼容
            self.assertEqual(director.validate_transition(old, new),
                             director.normalize_status(new))
        for old, new in [("已通过", "待审核"), ("已修改", "已通过"),
                         ("待审核", "重新审核"), ("已通过", "不存在")]:
            with self.assertRaises(ValueError, msg=f"{old}->{new}"):
                director.validate_transition(old, new)

    def test_qa_only_approved_passes(self):
        import vp
        doc = {"sentences": [{"id": s, "status": s} for s in
                             ("待审核", "已通过", "已修改", "重新审核", "已核", "待核")]}
        self.assertEqual(vp.unreviewed_ids(doc), ["待审核", "已修改", "重新审核", "待核"])

    def test_plan_self_declared_status_ignored_on_convert(self):
        # Phase4c 防跳步: plan 手写已通过/已核一律忽略, 转换后待审核
        for st in ("已通过", "已核", "已修改", "重新审核"):
            p = plan(); p["shots"][0]["status"] = st
            script = director.plan_to_script(p)
            self.assertEqual(script["sentences"][0]["status"], "待审核", st)

class TestAssetContract(unittest.TestCase):
    def test_mapping_defaults_required(self):
        script = director.plan_to_script(plan())
        a = script["sentences"][1]["assets"][0]
        self.assertEqual(a, {"kind": "icon", "description": "步骤图标",
                             "source": "待人工准备", "path": "", "required": True})

    def test_missing_marked_in_review_and_qa_helper(self):
        import vp
        text = director.review_checklist(plan())
        self.assertIn("⚠缺失素材", text); self.assertIn("缺失必需素材", text)
        doc = director.plan_to_script(plan())
        self.assertEqual(vp.missing_required_assets(doc, ROOT), [("S002", "步骤图标")])

    def test_optional_and_present_file_not_missing(self):
        p = plan(); p["shots"][1]["assets"][0]["required"] = False
        self.assertEqual(director.missing_assets(p), [])
        with tempfile.TemporaryDirectory() as td:
            Path(td, "icon.png").write_bytes(b"x")
            p["shots"][1]["assets"][0].update(required=True, path="icon.png")
            self.assertEqual(director.missing_assets(p, base=td), [])
            p["shots"][1]["assets"][0]["path"] = "nope.png"
            self.assertEqual(len(director.missing_assets(p, base=td)), 1)

    def test_bad_asset_fields_rejected(self):
        p = plan(); p["shots"][1]["assets"][0]["required"] = "yes"
        with self.assertRaises(ValueError): director.validate_storyboard(p)

class TestPlanner(unittest.TestCase):
    def test_template_planner_end_to_end(self):
        p = director.TemplatePlanner().plan(dict(INPUT))
        director.validate_storyboard(p)
        script = director.plan_to_script(p)
        validate_script(script)
        self.assertTrue(all(s["status"] == "待审核" for s in script["sentences"]))

    def test_planner_interface_abstract(self):
        with self.assertRaises(NotImplementedError):
            director.Planner().plan(dict(INPUT))

    def test_schema_version_identifiers(self):
        p = director.TemplatePlanner()
        self.assertEqual(p.schema_version, director.SCHEMA_VERSION)
        self.assertIn("/v1", p.input_schema_id); self.assertIn("/v1", p.storyboard_schema_id)
        plan = director.run_planner(p, dict(INPUT))
        self.assertEqual(plan["schema_version"], director.SCHEMA_VERSION)

    def test_run_planner_retry_transient(self):
        calls = []
        class Flaky(director.Planner):
            def plan(self, inp):
                calls.append(1)
                if len(calls) < 3:
                    raise director.PlannerError("rate limited", kind="transient")
                return director.TemplatePlanner().plan(inp)
        director.run_planner(Flaky(), dict(INPUT), max_retries=2)
        self.assertEqual(len(calls), 3)

    def test_run_planner_no_retry_permanent_and_bad_input(self):
        calls = []
        class Boom(director.Planner):
            def plan(self, inp):
                calls.append(1); raise RuntimeError("boom")
        with self.assertRaises(director.PlannerError) as cm:
            director.run_planner(Boom(), dict(INPUT))
        self.assertEqual(cm.exception.kind, "permanent"); self.assertEqual(len(calls), 1)
        with self.assertRaises(director.PlannerError) as cm:
            director.run_planner(Boom(), {"topic": "x"})  # 输入不合格不调用 planner
        self.assertEqual(cm.exception.kind, "invalid_input"); self.assertEqual(len(calls), 1)

    def test_run_planner_invalid_output_exhausts_retries(self):
        calls = []
        class Bad(director.Planner):
            def plan(self, inp):
                calls.append(1); return {"schema_version": 99}
        with self.assertRaises(director.PlannerError) as cm:
            director.run_planner(Bad(), dict(INPUT), max_retries=1)
        self.assertEqual(cm.exception.kind, "invalid_output"); self.assertEqual(len(calls), 2)

class TestDurationBudget(unittest.TestCase):
    def test_budget_50s_5shots(self):
        total, per_shot = director.narration_budget(50, 5)
        # (50 - 5*0.35) * 290/60 = 233.2 -> 233; 均值 46
        self.assertEqual((total, per_shot), (233, 46))

    def test_budget_bad_shot_count(self):
        for n in (0, -1, 2.5, True):
            with self.assertRaises(ValueError, msg=str(n)):
                director.narration_budget(50, n)

    def test_constraints_text_carries_numbers(self):
        text = director.planner_duration_constraints(dict(INPUT, duration_sec=50), 5)
        for token in ("50 秒", "233 字", "46 字"):
            self.assertIn(token, text)

    def test_checklist_warns_at_30pct_over(self):
        # 复现 2026-12-14 Gemini 样片: 目标 50s, 旁白约 325 字 -> 预计约 69s
        p = plan(); p["input"]["duration_sec"] = 50
        p["shots"][0]["narration"] = "旁" * 160
        p["shots"][1]["narration"] = "白" * 165
        text = director.review_checklist(p)
        self.assertIn("⚠ 超目标", text)
        self.assertIn("需删约", text)

    def test_checklist_no_warn_within_tolerance(self):
        p = plan(); p["input"]["duration_sec"] = 50
        p["shots"][0]["narration"] = "旁" * 115
        p["shots"][1]["narration"] = "白" * 115
        text = director.review_checklist(p)
        self.assertNotIn("⚠ 超目标", text)
        self.assertNotIn("⚠ 低于目标", text)
