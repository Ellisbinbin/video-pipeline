"""Phase3 P0-2: 字幕时间轴基于实际语音时长。"""
import sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from vp_subtitles import cue_timeline, cue_at

class TestCueTimeline(unittest.TestCase):
    TEXT = "第一句话在这里，第二段稍微长一点点，第三段收尾。"
    def test_bounds_and_contiguity(self):
        tl = cue_timeline(self.TEXT, 6.0, start=10.0)
        self.assertAlmostEqual(tl[0][1], 10.0)
        self.assertAlmostEqual(tl[-1][2], 16.0)  # 末尾=语音结束, 不侵入停顿
        for (_, _, e), (_, s2, _) in zip(tl, tl[1:]):
            self.assertAlmostEqual(e, s2)  # 连续无缝
        for _, s, e in tl:
            self.assertTrue(10.0 <= s < e <= 16.0)
    def test_proportional_to_segment_length(self):
        tl = cue_timeline("短，长长长长长长长长。", 9.0)
        d0, d1 = tl[0][2]-tl[0][1], tl[1][2]-tl[1][1]
        self.assertLess(d0, d1)
        self.assertAlmostEqual(d0 + d1, 9.0)
    def test_total_equals_speech(self):
        for dur in (0.5, 3.7, 12.0):
            tl = cue_timeline(self.TEXT, dur)
            self.assertAlmostEqual(sum(e-s for _, s, e in tl), dur)
    def test_cue_at(self):
        tl = cue_timeline(self.TEXT, 6.0)
        self.assertEqual(cue_at(self.TEXT, 6.0, 0.0), tl[0][0])
        self.assertEqual(cue_at(self.TEXT, 6.0, 5.99), tl[-1][0])
        self.assertEqual(cue_at(self.TEXT, 6.0, 6.35), tl[-1][0])  # 停顿期停留末 cue
    def test_single_cue(self):
        tl = cue_timeline("只有一句", 2.0, start=1.0)
        self.assertEqual(len(tl), 1)
        self.assertAlmostEqual(tl[0][1], 1.0); self.assertAlmostEqual(tl[0][2], 3.0)

if __name__ == "__main__":
    unittest.main()
