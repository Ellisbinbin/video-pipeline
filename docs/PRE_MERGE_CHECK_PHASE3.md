# Phase 3 合并前检查（2026-12-14 实测）

分支 `v2-phase3`（HEAD `b9d9f77`），main 含 Phase2 合并 `2df342c`。检查在本地实际运行，非静态推断。

## 1. 模块兼容性

- 旧函数入口导入：`vp.W/H/FPS/THEMES/FONT_B/build/qa/directions/validate_script/draw_scene/draw_sentence/speak_text/sent_hash/PiperTTS` 全部可经 `vp` 访问（兼容转发）；`legacy_content.LEGACY_TYPES` 12 种齐全。
- 旧 CLI 实跑（2 句小项目）：`build --fx` 成片成功；`build --fx2`（通用分镜）成片成功且 `qa` 全部通过；`directions examples/basic` 生成三套主题样张（方向A/B/C png）。
- 旧 FX2 项目：`build examples/demo2-fx2` 成功，打印 Legacy 警告（12 种遗留分镜由 legacy_content 兼容渲染），缓存复用；`qa` 全部通过。旧 YAML 未改。

结论：通过。

## 2. 画幅与字幕

同一 2 句讲稿三种 `meta.output` 各冷构建 + qa + ffprobe：

| 画幅 | ffprobe | qa |
|---|---|---|
| 9:16 | 1080x1920 yuv420p | 全部通过（响度 -14.47 LUFS） |
| 16:9 | 1920x1080 yuv420p | 全部通过（-14.39 LUFS） |
| 1:1 | 1080x1080 yuv420p | 全部通过（-14.34 LUFS） |

- 安全区映射 `safe_area()`：9:16 → x 120–888, sub_bottom 1540；16:9 → x 724–1156, sub_bottom 866；1:1 → x 304–736, sub_bottom 866（等比适配居中，不裁切）。
- SRT 时间轴：cue1 00:00.000–03.889，cue2 04.239 起，间隔正好 0.35s 句间停顿，停顿期无 cue。
- 烧录字幕与 SRT 共用 `cue_timeline`（烧录经 `cue_at`）。一处已知差异：句间停顿期 SRT 无 cue，烧录字幕停留在上一句最后一 cue（抽帧验证 t=2.0 与 t=4.05 字幕带像素一致，为 `cue_at` 的既定行为）。不影响同步，记录为已知差异。

结论：通过（附上述已知差异）。

## 3. Git 完整性

- 提交图：main = Phase2 合并 `2df342c`；v2-phase3 在其上 7 个提交（模块化/字幕/画幅/字体/主题/中性示例/报告），线性历史。
- Phase3 diff（main...v2-phase3）：15 文件，+1046/-617。Phase2+3 全 diff（2926bdd..v2-phase3）：24 文件，均为源码/测试/文档/示例 script.yaml。
- 已跟踪文件中无 .mp4/.wav/.onnx/图片/模型/缓存（grep 仅命中 vp_cache.py、test_cache.py 文件名）。
- 工作区：仅 `models`、`vendor` 两个本地软链未跟踪（.gitignore 的 `vendor/`、`models/` 带斜杠不匹配软链），未提交；examples 的 .cache/out 均被忽略。

结论：通过。

## 合并

三项全通过后：备份标签 `pre-merge-phase3` 指向合并前 main，非强制合并 v2-phase3 → main，main 上重跑全部测试 + 四示例构建 qa（缓存）。不推送远程。
