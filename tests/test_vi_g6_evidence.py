"""G6 补证: 视频素材镜头 / 缓存正确性 / 偏好三态与领域隔离。"""
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from vi.render_adapter import RenderConfig, render_timeline
from vi.timeline import Shot, Timeline


def cfg():
    return RenderConfig(width=180, height=320, fps=12, preset="ultrafast")


def make_source(path, seconds=3):
    """红/绿/蓝各 1 秒 + 正弦音轨的源视频 (横屏, 验缩放裁切)。"""
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error",
         "-f", "lavfi", "-i", "color=c=red:s=320x180:r=12:d=1",
         "-f", "lavfi", "-i", "color=c=green:s=320x180:r=12:d=1",
         "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=12:d=1",
         "-f", "lavfi", "-i", f"sine=frequency=440:d={seconds}",
         "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]",
         "-map", "[v]", "-map", "3:a", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        check=True)


def mean_volume(path):
    r = subprocess.run(["ffmpeg", "-i", str(path), "-af", "volumedetect",
                        "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"mean_volume: (-?[\d.]+|-inf) dB", r.stderr)
    return float("-inf") if m.group(1) == "-inf" else float(m.group(1))


def frame_mean_color(path, at=0.5):
    from PIL import Image
    png = Path(str(path) + ".png")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", str(at),
                    "-i", str(path), "-frames:v", "1", str(png)], check=True)
    img = Image.open(png).convert("RGB").resize((1, 1))
    return img.getpixel((0, 0))


def video_timeline(src, visual=None, dur=1.0):
    tl = Timeline(title="v")
    tl.assets = {"A1": {"kind": "video", "path": str(src), "required": True}}
    tl.shots = [Shot("S1", 0.0, dur, visual=visual or {}, asset_ids=["A1"])]
    return tl


class VideoShotTest(unittest.TestCase):
    def test_trim_scale_and_mute_default(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.mp4"
            make_source(src)
            out = Path(td) / "o.mp4"
            r = render_timeline(video_timeline(src, {"trim_start": 1.0}),
                                out, cfg(), cache_dir=Path(td) / "c")
            p = r["probe"]
            self.assertEqual((p["width"], p["height"]), (180, 320))
            self.assertEqual(p["pix_fmt"], "yuv420p")
            self.assertAlmostEqual(p["duration"], 1.0, delta=0.2)
            red, green, blue = frame_mean_color(out)  # 入点 1s = 绿段
            self.assertGreater(green, red + 40)
            self.assertGreater(green, blue + 40)
            self.assertLess(mean_volume(out), -60)  # 默认静音原音轨

    def test_keep_audio(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "src.mp4"
            make_source(src)
            out = Path(td) / "o.mp4"
            render_timeline(video_timeline(src, {"audio": "keep"}),
                            out, cfg(), cache_dir=Path(td) / "c")
            self.assertGreater(mean_volume(out), -40)  # 源音轨保留

    def test_corrupt_and_insufficient_and_bad_params(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.mp4"
            bad.write_bytes(b"not a video at all")
            with self.assertRaises(ValueError):
                render_timeline(video_timeline(bad), Path(td) / "o.mp4",
                                cfg(), cache_dir=Path(td) / "c")
            src = Path(td) / "src.mp4"
            make_source(src)
            for visual in ({"trim_start": 2.5},          # 2.5+1 > 3s 源
                           {"trim_start": -1.0},
                           {"audio": "loud"}):
                with self.assertRaises(ValueError):
                    render_timeline(video_timeline(src, visual),
                                    Path(td) / "o.mp4", cfg(),
                                    cache_dir=Path(td) / "c")


class CacheCorrectnessTest(unittest.TestCase):
    def _image_timeline(self, img):
        tl = Timeline(title="img")
        tl.assets = {"A1": {"kind": "image", "path": str(img),
                            "required": True}}
        tl.shots = [Shot("S1", 0.0, 1.0, visual={"subtitle": "一"},
                         asset_ids=["A1"]),
                    Shot("S2", 1.0, 2.0, visual={"color": "#223344",
                                                 "subtitle": "二"})]
        return tl

    def test_asset_content_and_param_change_invalidate(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            img = Path(td) / "a.jpg"
            Image.new("RGB", (200, 300), (200, 40, 40)).save(img)
            out, cache = Path(td) / "o.mp4", Path(td) / "c"
            r1 = render_timeline(self._image_timeline(img), out, cfg(), cache)
            self.assertEqual(sorted(r1["rendered"]), ["S1", "S2"])
            # 同路径改素材内容 -> 仅 S1 失效
            Image.new("RGB", (200, 300), (40, 40, 200)).save(img)
            r2 = render_timeline(self._image_timeline(img), out, cfg(), cache)
            self.assertEqual(r2["rendered"], ["S1"])
            self.assertEqual(r2["cached"], ["S2"])
            # 改渲染参数 -> 全部失效
            c2 = cfg()
            c2.crf = 28
            r3 = render_timeline(self._image_timeline(img), out, c2, cache)
            self.assertEqual(sorted(r3["rendered"]), ["S1", "S2"])

    def test_corrupt_cache_falls_back(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            img = Path(td) / "a.jpg"
            Image.new("RGB", (200, 300), (80, 120, 160)).save(img)
            out, cache = Path(td) / "o.mp4", Path(td) / "c"
            render_timeline(self._image_timeline(img), out, cfg(), cache)
            cached = sorted(cache.glob("shot_*.mp4"))
            self.assertEqual(len(cached), 2)
            cached[0].write_bytes(b"garbage")   # 损坏
            cached[1].write_bytes(b"")          # 零字节
            r = render_timeline(self._image_timeline(img), out, cfg(), cache)
            self.assertEqual(sorted(r["rendered"]), ["S1", "S2"])
            self.assertEqual(r["cached"], [])
            self.assertEqual(r["probe"]["pix_fmt"], "yuv420p")
            self.assertAlmostEqual(r["probe"]["duration"], 2.0, delta=0.2)


class PreferenceStatesTest(unittest.TestCase):
    def test_three_states_boundaries(self):
        from vi.preferences import PreferenceStore
        with tempfile.TemporaryDirectory() as td:
            s = PreferenceStore(Path(td) / "p.json")
            for _ in range(2):
                s.record("style", "极简", "水彩")
            r = s.recommend("style", ["极简", "水彩"])
            self.assertEqual(r["status"], "insufficient")
            self.assertIsNone(r["recommendation"])
            s.record("style", "极简", "水彩")  # n=3
            r = s.recommend("style", ["极简", "水彩"])
            self.assertEqual(r["status"], "provisional")
            self.assertEqual(r["recommendation"], "极简")
            for _ in range(6):
                s.record("style", "极简", "水彩")  # n=9
            self.assertEqual(s.recommend("style", ["极简", "水彩"])["status"],
                             "provisional")
            s.record("style", "极简", "水彩")  # n=10
            self.assertEqual(s.recommend("style", ["极简", "水彩"])["status"],
                             "supported")

    def test_domain_isolation_and_legacy(self):
        from vi.preferences import PreferenceStore
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "p.json"
            s = PreferenceStore(path)
            for _ in range(10):
                s.record("style", "极简", "水彩", domain="graphic")
            self.assertEqual(
                s.recommend("style", ["极简", "水彩"],
                            domain="graphic")["status"], "supported")
            r = s.recommend("style", ["极简", "水彩"], domain="video")
            self.assertEqual(r["status"], "insufficient")  # 不跨领域推导
            self.assertEqual(s.weights("style", domain="video"), {})
            self.assertEqual(s.summary()["graphic"]["style"]["samples"], 10)
            # 旧记录无 domain -> general
            legacy = Path(td) / "legacy.json"
            legacy.write_text(json.dumps({"version": 1, "choices": [
                {"dimension": "style", "chosen": "极简", "rejected": "水彩",
                 "context": "", "ts": 0}] * 3}), encoding="utf-8")
            s2 = PreferenceStore(legacy)
            self.assertEqual(s2.samples("style"), 3)
            self.assertEqual(s2.recommend("style", ["极简", "水彩"])["status"],
                             "provisional")


if __name__ == "__main__":
    unittest.main()
