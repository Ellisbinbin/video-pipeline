"""示例: 3 镜头时间轴真渲染 (图片慢推 + 真实空镜 + 图片慢推, 字幕烧录)。
跑法: python3 examples/vi-render/build.py
产物: out.mp4 (gitignore) + report.json (ffprobe 验证 + 缓存命中记录)。
再跑一次应全部走缓存 (rendered=[]), 改一镜头字幕只重做该镜头。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from vi.timeline import NarrationSegment, Shot, Timeline
from vi.render_adapter import RenderConfig, render_timeline

HERE = Path(__file__).parent
IMG_A = str(ROOT / "examples" / "vi-image" / "grade_a.jpg")
IMG_B = str(ROOT / "examples" / "vi-image" / "grade_b.jpg")


def make_timeline():
    tl = Timeline(title="海边清晨 (渲染适配示例)")
    tl.assets = {
        "A001": {"kind": "image", "path": IMG_A, "required": True},
        "A002": {"kind": "image", "path": IMG_B, "required": True},
    }
    tl.narrations = [
        NarrationSegment("N1", "天还没亮透, 渔船已经出海了。", 0.0, 3.0),
        NarrationSegment("N2", "海面把第一缕光, 还给了岸边的人。", 5.0, 8.0),
    ]
    tl.shots = [
        Shot("S1", 0.0, 3.0, narration_ids=["N1"], asset_ids=["A001"],
             visual_intent="黎明海面渔船远景", visual_task="建立环境"),
        # 空镜 = 真实环境画面 + 显式无字幕; 备注只进 production_note
        Shot("S2", 3.0, 5.0, asset_ids=["A002"], subtitle_text="",
             visual_intent="海面细节空镜", visual_task="情绪停顿",
             production_note="空镜停顿, 不烧字幕"),
        Shot("S3", 5.0, 8.0, narration_ids=["N2"], asset_ids=["A001"],
             visual_intent="海面晨光收束", visual_task="情绪收束"),
    ]
    return tl


if __name__ == "__main__":
    cfg = RenderConfig(width=720, height=1280, fps=30)
    report = render_timeline(make_timeline(), HERE / "out.mp4", cfg,
                             cache_dir=HERE / ".cache")
    (HERE / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
