"""G4 示例: 分析一张图 + 两种调色版本 (可逆操作链重放)。

源图默认 ~/workspace/showcase2/ 的 coast-1 (黎明渔船), 可传参替换。
产物: report.json (原图观察 + 两版本操作链与观察), grade_a/b.jpg。
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from vi.image_analysis import analyze
from vi.image_edit import make_chain, replay

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = (sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser(
    "~/workspace/showcase2/"
    "media-generation-coast-1-0-2b9920ce-27c0-4217-a438-75ae7a50ce39.webp"))

VERSIONS = {
    # A 清透: 提亮+微对比+降饱和 (黎明冷调)
    "grade_a": make_chain([
        {"op": "exposure", "factor": 1.12},
        {"op": "contrast", "factor": 1.08},
        {"op": "saturation", "factor": 0.85}]),
    # B 浓郁: 压暗+强对比+加饱和+竖版裁切
    "grade_b": make_chain([
        {"op": "crop_ratio", "ratio": "4:5", "anchor": "center"},
        {"op": "exposure", "factor": 0.92},
        {"op": "contrast", "factor": 1.18},
        {"op": "saturation", "factor": 1.25}]),
}


def main():
    report = {"source": os.path.basename(SRC),
              "original": analyze(SRC), "versions": {}}
    for name, chain in VERSIONS.items():
        out = os.path.join(HERE, f"{name}.jpg")
        size = replay(SRC, chain, out)
        report["versions"][name] = {
            "chain": chain, "output": f"{name}.jpg",
            "output_size": list(size), "observation": analyze(out)}
    with open(os.path.join(HERE, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    o = report["original"]
    print(f"原图 {o['size']} 亮度均值 {o['luminance']['mean']} "
          f"清晰度 {o['sharpness_laplacian_var']} 噪点 {o['noise_estimate']}")
    for name, v in report["versions"].items():
        print(name, v["output_size"],
              "亮度", v["observation"]["luminance"]["mean"],
              "饱和", v["observation"]["color"]["saturation_mean"])


if __name__ == "__main__":
    main()
