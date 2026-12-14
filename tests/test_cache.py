"""Phase2 缓存测试: 音视频双指纹分离。mock TTS + mock 片段渲染 (产出真实可探测 mp4)。"""
import subprocess, sys, tempfile, unittest, wave
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import vp

SCRIPT = """meta: {{series: {series}, theme: A-浅底学术{fx}}}
sentences:
  - {{id: S001, text: 第一句旁白内容。, visual: {{type: statement, heading: {heading}}}, status: 已核}}
  - {{id: S002, text: {text2}, visual: {{type: statement, heading: 第二}}, status: 已核}}
{extra}"""

class FakeTTS:
    name = 'fake-tts'
    calls = 0
    def synth(self, text, out_wav):
        FakeTTS.calls += 1
        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(22050)
            wf.writeframes(b"\x00\x10" * 22050)  # 1 秒

def fake_render(theme, meta, sent, dur, idx, total, out_mp4, fx=False, next_sent=None, next_dur=None, fx2=False):
    fake_render.calls += 1
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
        "-i", f"color=c=black:s=1080x1920:r=24:d={dur:.3f}", "-vf", "format=yuv420p",
        "-c:v", "libx264", "-preset", "ultrafast", str(out_mp4)])
fake_render.calls = 0

class TestCache(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory(); self.proj = Path(self.td.name)
        FakeTTS.calls = 0; fake_render.calls = 0
        p1 = mock.patch.object(vp, "PiperTTS", FakeTTS)
        p2 = mock.patch.object(vp, "render_segment", fake_render)
        p1.start(); p2.start(); self.addCleanup(p1.stop); self.addCleanup(p2.stop)

    def tearDown(self): self.td.cleanup()

    def write(self, series="系列甲", heading="第一", text2="第二句旁白内容。", fx="", extra=""):
        (self.proj / "script.yaml").write_text(
            SCRIPT.format(series=series, heading=heading, text2=text2, fx=fx, extra=extra),
            encoding="utf-8")

    def test_visual_only_change_no_retts(self):
        self.write(); vp.build(self.proj)
        tts1, ren1 = FakeTTS.calls, fake_render.calls
        self.write(heading="改过的标题"); vp.build(self.proj)
        self.assertEqual(FakeTTS.calls, tts1)                 # 不重 TTS
        self.assertEqual(fake_render.calls, ren1 + 1)         # 只重渲染改动句

    def test_narration_change_redo_both(self):
        self.write(); vp.build(self.proj)
        tts1, ren1 = FakeTTS.calls, fake_render.calls
        self.write(text2="完全不同的第二句。"); vp.build(self.proj)
        self.assertEqual(FakeTTS.calls, tts1 + 1)
        self.assertEqual(fake_render.calls, ren1 + 1)

    def test_series_change_rerenders_video_only(self):
        self.write(); vp.build(self.proj)
        tts1, ren1 = FakeTTS.calls, fake_render.calls
        self.write(series="系列乙"); vp.build(self.proj)
        self.assertEqual(FakeTTS.calls, tts1)
        self.assertEqual(fake_render.calls, ren1 + 2)         # 两句页眉都变

    def test_add_sentence_updates_progress(self):
        self.write(); vp.build(self.proj)
        ren1 = fake_render.calls
        extra = "  - {id: S003, text: 第三句。, visual: {type: statement, heading: 第三}, status: 已核}\n"
        self.write(extra=extra); vp.build(self.proj)
        self.assertEqual(fake_render.calls, ren1 + 3)         # 总句数变, 全部进度条更新

    def test_next_sentence_change_updates_transition(self):
        self.write(fx=", fx: true"); vp.build(self.proj)
        ren1 = fake_render.calls
        self.write(fx=", fx: true", text2="第二句改了转场目标。"); vp.build(self.proj)
        self.assertEqual(fake_render.calls, ren1 + 2)         # 前句转场 + 本句

    def test_corrupt_cache_rebuilt(self):
        self.write(); vp.build(self.proj)
        ren1 = fake_render.calls
        segs = list((self.proj / ".cache").glob("S001-v*.mp4"))
        self.assertTrue(segs)
        segs[0].write_bytes(b"garbage")
        vp.build(self.proj)
        self.assertEqual(fake_render.calls, ren1 + 1)

    def test_force_redo_all(self):
        self.write(); vp.build(self.proj)
        tts1, ren1 = FakeTTS.calls, fake_render.calls
        vp.build(self.proj, force=True)
        self.assertEqual(FakeTTS.calls, tts1 + 2)
        self.assertEqual(fake_render.calls, ren1 + 2)

if __name__ == "__main__":
    unittest.main()
