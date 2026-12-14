"""整改方案B 完整P1 测试: P1-01..05。"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vi.qa import final_qa_design, final_qa_video
from vi.render import font_issues, font_report, render_svg
from vi.render_adapter import RenderConfig, render_timeline
from vi.schemas import DesignDocument, Layer
from vi.timeline import (NarrationSegment, Shot, Timeline,
                         check_shot_semantics, effective_subtitle)
from vi.video_checks import check_audio, check_shot_repetition, check_timeline

CFG = RenderConfig(width=180, height=320, fps=12, preset="ultrafast")


def codes(issues):
    return {i["code"] for i in issues}


def doc(layers):
    return DesignDocument(id="d", project_id="p",
                          canvas={"w": 750, "h": 1334, "background": "#fff"},
                          layers=layers)


class P101SemanticsTest(unittest.TestCase):
    def test_production_note_never_subtitle(self):
        tl = Timeline(
            narrations=[NarrationSegment("N1", "旁白一句。", 0, 3)],
            shots=[Shot("S1", 0, 3, narration_ids=["N1"],
                        production_note="空镜停顿"),
                   Shot("S2", 3, 5, subtitle_text="",
                        production_note="内部备注")])
        self.assertEqual(effective_subtitle(tl, tl.shots[0]), "旁白一句。")
        self.assertEqual(effective_subtitle(tl, tl.shots[1]), "")

    def test_missing_asset_not_disguised_as_solid(self):
        tl = Timeline(shots=[Shot("S1", 0, 2, visual_intent="海面空镜")])
        self.assertIn("missing_visual_asset", codes(check_shot_semantics(tl)))
        self.assertIn("missing_visual_asset", codes(check_timeline(tl)))

    def test_explicit_solid_legal(self):
        for visual in ({"kind": "solid"}, {"color": "#112233"}):
            tl = Timeline(shots=[Shot("S1", 0, 2, visual=visual,
                                      visual_intent="纯色转场")])
            self.assertEqual(check_shot_semantics(tl), [])

    def test_render_rejects_unconfigured_shot(self):
        tl = Timeline(shots=[Shot("S1", 0, 1, visual_intent="海面")])
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                render_timeline(tl, Path(d) / "o.mp4", CFG,
                                cache_dir=Path(d) / "c")

    def test_render_explicit_solid_no_subtitle(self):
        tl = Timeline(shots=[Shot("S1", 0, 1, visual={"kind": "solid",
                                                      "color": "#223344"},
                                  subtitle_text="",
                                  production_note="备注不进成片")])
        with tempfile.TemporaryDirectory() as d:
            r = render_timeline(tl, Path(d) / "o.mp4", CFG,
                                cache_dir=Path(d) / "c")
            self.assertEqual(r["probe"]["pix_fmt"], "yuv420p")


def _make_media(path, audio):
    """audio: tone|quiet|silent|none|short|clip, 2s 视频。"""
    base = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
            "-i", "color=c=0x223344:s=180x320:r=12:d=2"]
    if audio == "none":
        cmd = base + ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    else:
        src = {"tone": "sine=frequency=440:d=2,volume=1.0",
               "quiet": "sine=frequency=440:d=2,volume=0.05",
               "silent": "anullsrc=r=44100:cl=stereo",
               "short": "sine=frequency=440:d=0.5,volume=1.0",
               "clip": "sine=frequency=440:d=2,volume=8.0"}[audio]
        cmd = base + ["-f", "lavfi", "-i", src,
                      "-map", "0:v", "-map", "1:a", "-t", "2",
                      "-c:v", "libx264", "-pix_fmt", "yuv420p",
                      "-c:a", "aac", str(path)]
    subprocess.run(cmd, check=True, capture_output=True)


class P102AudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.files = {}
        for kind in ("tone", "quiet", "silent", "none", "short", "clip"):
            p = Path(cls.dir) / f"{kind}.mp4"
            _make_media(p, kind)
            cls.files[kind] = str(p)

    def test_normal_narration_pass(self):
        self.assertEqual(check_audio(self.files["tone"],
                                     expect="narration"), [])

    def test_legal_silence_pass(self):
        self.assertEqual(check_audio(self.files["silent"],
                                     expect="silent"), [])
        self.assertEqual(check_audio(self.files["none"],
                                     expect="silent"), [])

    def test_unexpected_silence_fail(self):
        for kind in ("silent", "none"):
            issues = check_audio(self.files[kind], expect="narration")
            self.assertTrue(any(i["level"] == "hard" for i in issues), kind)

    def test_low_volume_and_clipping_warning(self):
        self.assertIn("low_volume",
                      codes(check_audio(self.files["quiet"],
                                        expect="music")))
        self.assertIn("clipping_risk",
                      codes(check_audio(self.files["clip"], expect="music")))

    def test_duration_mismatch(self):
        issues = check_audio(self.files["short"], expect="narration",
                             expected_duration=2.0)
        self.assertIn("audio_duration_mismatch", codes(issues))


class P103FontTest(unittest.TestCase):
    def test_alias_resolved_with_fingerprint(self):
        d = doc([Layer(id="t", type="text", x=10, y=10, text="你好",
                       font_family="'Noto Serif SC', serif", font_size=32)])
        r = font_report(d)[0]
        self.assertTrue(r["available"], r)
        self.assertEqual(r["canonical"], "Noto Serif CJK SC")
        self.assertTrue(r["fingerprint"])
        self.assertIn("Noto Serif CJK SC", render_svg(d))

    def test_missing_font_warns_not_silent(self):
        d = doc([Layer(id="t", type="text", x=10, y=10, text="hi",
                       font_family="NoSuchFontXYZ", font_size=20)])
        self.assertIn("font_missing", codes(font_issues(d)))
        with self.assertRaises(ValueError):
            render_svg(d, strict_fonts=True)

    def test_delivery_mode_metadata(self):
        d = doc([Layer(id="t", type="text", x=10, y=10, text="你好",
                       font_family="serif", font_size=32)])
        svg = render_svg(d, font_mode="delivery")
        self.assertIn("delivery_note", svg)
        self.assertIn("fonts", svg)


class P104RepetitionTest(unittest.TestCase):
    def _tl(self, **kw2):
        tl = Timeline(assets={"A1": {"kind": "image", "path": "/x.jpg"}})
        tl.shots = [Shot("S1", 0, 2, asset_ids=["A1"]),
                    Shot("S2", 2, 4, asset_ids=["A1"], **kw2)]
        return tl

    def test_adjacent_same_asset_warns(self):
        self.assertIn("repeated_shot",
                      codes(check_shot_repetition(self._tl())))

    def test_allow_repeat_exempts(self):
        self.assertEqual(check_shot_repetition(
            self._tl(allow_repeat=True)), [])

    def test_different_visual_task_exempts(self):
        tl = self._tl(visual_task="细节特写")
        tl.shots[0].visual_task = "建立环境"
        self.assertEqual(check_shot_repetition(tl), [])


class P105FinalQaTest(unittest.TestCase):
    def test_video_qa_fail_and_pass(self):
        bad = Timeline(shots=[Shot("S1", 0, 2, visual_intent="海面空镜")])
        self.assertEqual(final_qa_video(bad)["status"], "FAIL")
        good = Timeline(shots=[Shot("S1", 0, 2,
                                    visual={"kind": "solid"})])
        self.assertEqual(final_qa_video(good)["status"], "PASS")

    def test_video_qa_silent_file_fails_when_narration_expected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.mp4"
            _make_media(p, "silent")
            tl = Timeline(shots=[Shot("S1", 0, 2,
                                      visual={"kind": "solid"})])
            r = final_qa_video(tl, video_path=str(p),
                               expect_audio="narration")
            self.assertEqual(r["status"], "FAIL")
            self.assertIn("silent_audio", codes(r["issues"]))

    def test_design_qa_warning_not_fail_for_font(self):
        d = doc([Layer(id="t", type="text", x=10, y=10, text="hi",
                       font_family="NoSuchFontXYZ", font_size=20,
                       color="#111111")])
        self.assertEqual(final_qa_design(d)["status"], "WARNING")
        self.assertEqual(final_qa_design(d, strict_fonts=True)["status"],
                         "FAIL")


if __name__ == "__main__":
    unittest.main()
