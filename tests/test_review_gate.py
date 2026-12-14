"""Phase4c 审核防跳步测试: plan 自报/删日志/伪造状态攻击、受控 review、
必需素材 build+qa 双拦截、旧项目兼容。不依赖真实 TTS (build 在配音前拦截)。"""
import io, json, subprocess, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import director, vp, vp_review
import vp_core as C
try:
    from test_director import plan
except ImportError:
    from tests.test_director import plan

def make_proj(td, plan_obj=None):
    plan_path = Path(td) / "plan.yaml"; out = Path(td) / "proj"
    plan_path.write_text(C.yaml.safe_dump(plan_obj or plan(), allow_unicode=True),
                         encoding="utf-8")
    director.direct(plan_path, out)
    return out

def make_final_mp4(out):
    """自备最小真实成片 (1080x1920/yuv420p/带音轨), 供 qa 走完检查项。
    不依赖工作区遗留产物 (examples/*/out 已 gitignore, 干净检出不存在)。"""
    final = out / "out/final.mp4"; final.parent.mkdir(parents=True, exist_ok=True)
    subprocess.check_call(["ffmpeg", "-y", "-v", "error",
        "-f", "lavfi", "-i", "color=c=black:s=1080x1920:r=24:d=1",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
        "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "ultrafast",
        "-c:a", "aac", "-shortest", str(final)])
    return final

def load_doc(out):
    return C.yaml.safe_load((out / "script.yaml").read_text(encoding="utf-8"))

def save_doc(out, doc):
    (out / "script.yaml").write_text(
        C.yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")

class TestSkipAttacks(unittest.TestCase):
    def test_plan_handwritten_approved_blocked(self):
        p = plan()
        for sh in p["shots"]: sh["status"] = "已通过"
        with tempfile.TemporaryDirectory() as td:
            out = make_proj(td, p)
            doc = load_doc(out)
            self.assertTrue(all(s["status"] == "待审核" for s in doc["sentences"]))
            self.assertEqual(vp.unreviewed_ids(doc), ["S001", "S002"])  # qa 拦截

    def test_forged_final_status_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            out = make_proj(td)
            doc = load_doc(out)
            for s in doc["sentences"]: s["status"] = "已通过"  # 手改最终状态
            save_doc(out, doc)
            self.assertEqual(vp.unreviewed_ids(doc), [])  # 只看最终状态会被骗
            problems = vp_review.review_log_problems(doc, out)
            self.assertEqual(len(problems), 2)  # 无转换记录不放行

    def test_deleted_log_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            out = make_proj(td)
            vp_review.review(out, "approve")
            self.assertEqual(vp_review.review_log_problems(load_doc(out), out), [])
            (out / ".director_state.json").unlink()  # 删整个状态/日志文件
            self.assertTrue(vp_review.review_log_problems(load_doc(out), out))
            # 只删日志条目同样拦截
            Path(td, "second").mkdir()
            out2 = make_proj(str(Path(td, "second")))
            vp_review.review(out2, "approve")
            state = vp_review.load_state(out2); state["review_log"] = []
            vp_review.save_state(out2, state)
            self.assertTrue(vp_review.review_log_problems(load_doc(out2), out2))

    def test_forged_log_skip_and_incomplete_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            out = make_proj(td)
            vp_review.review(out, "reject")  # 待审核 -> 已修改
            state = vp_review.load_state(out)
            # 伪造跳步条目: 已修改 -> 已通过 (须经重新审核)
            for sid in ("S001", "S002"):
                state["review_log"].append(
                    {"time": "2026-01-01T00:00:00+08:00", "action": "approve",
                     "shot_id": sid, "from": "已修改", "to": "已通过"})
            vp_review.save_state(out, state)
            doc = load_doc(out)
            for s in doc["sentences"]: s["status"] = "已通过"
            save_doc(out, doc)
            self.assertTrue(vp_review.review_log_problems(doc, out))
            # 记录不完整也拦截
            state["review_log"] = [{"action": "approve", "shot_id": "S001"}]
            vp_review.save_state(out, state)
            self.assertTrue(vp_review.review_log_problems(doc, out))

    def test_review_cli_transitions_and_skip_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            out = make_proj(td)
            vp_review.review(out, "reject", shot_ids=["S001"])
            with self.assertRaises(ValueError):  # 已修改不能直接 approve 跳步
                vp_review.review(out, "approve", shot_ids=["S001"])
            vp_review.review(out, "rereview", shot_ids=["S001"])
            entries = vp_review.review(out, "approve", shot_ids=["S001"])
            self.assertEqual(entries[0]["from"], "重新审核")
            self.assertTrue(all(k in entries[0] for k in
                                ("time", "action", "shot_id", "from", "to")))
            doc = load_doc(out)
            self.assertEqual(doc["sentences"][0]["status"], "已通过")
            self.assertEqual(vp_review.review_log_problems(doc, out), [])
            with self.assertRaises(ValueError):  # 不存在的镜头
                vp_review.review(out, "approve", shot_ids=["S999"])

    def test_legacy_project_compat(self):
        # 非导演生成、无日志旧项目: 按最终状态兼容 (已核放行), review 拒绝接管
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "old"; out.mkdir()
            doc = {"meta": {"title": "旧", "series": "旧", "theme": "A-浅底学术"},
                   "sentences": [{"id": "S001", "text": "旧句。",
                                  "visual": {"type": "statement", "heading": "旧"},
                                  "status": "已核"}]}
            save_doc(out, doc)
            self.assertEqual(vp_review.review_log_problems(doc, out), [])
            self.assertEqual(vp.unreviewed_ids(doc), [])
            with self.assertRaises(ValueError):
                vp_review.review(out, "approve")

class TestMissingAssetGate(unittest.TestCase):
    def test_build_and_qa_both_block_missing_required_asset(self):
        with tempfile.TemporaryDirectory() as td:
            out = make_proj(td)  # S002 必需 icon 素材无 path
            with self.assertRaises(ValueError) as cm:
                vp.build(out)
            self.assertIn("必需素材缺失", str(cm.exception))
            # qa: 自备最小真实成片让 qa 走到检查项, 必需素材项应 FAIL
            make_final_mp4(out)
            buf = io.StringIO()
            with redirect_stdout(buf):
                ok = vp.qa(out)
            self.assertFalse(ok)
            self.assertIn("FAIL 必需素材齐备", buf.getvalue())

    def test_qa_log_gate_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            p = plan(); p["shots"][1]["assets"][0]["required"] = False
            out = make_proj(td, p)
            make_final_mp4(out)
            buf = io.StringIO()
            with redirect_stdout(buf): vp.qa(out)
            self.assertIn("PASS 审核转换日志合法", buf.getvalue())  # 待审核+空日志一致
            self.assertIn("FAIL 审核通过", buf.getvalue())
            vp_review.review(out, "approve")
            buf = io.StringIO()
            with redirect_stdout(buf): vp.qa(out)
            self.assertIn("PASS 审核通过", buf.getvalue())
            self.assertIn("PASS 审核转换日志合法", buf.getvalue())

if __name__ == "__main__":
    unittest.main()
