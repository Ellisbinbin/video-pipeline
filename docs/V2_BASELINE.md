# V2 Phase2 基线冻结 (任务0)

日期: 2026-12-14。分支: `v2-phase2` (本地, 未推送)。

## V1 版本锚点
- GitHub 远程 main commit: `a494a919b6dcc99972c83e637d741deb6566a141` (Ellisbinbin/video-pipeline)
- 本地仓库此前无 .git (仅同步快照), 本次 `git init` 后首个提交为 V1 内容原样,
  本地基线 commit: `2926bdd76f65d3419bc76298884e9eefff478d86`
- vp.py: 936 行

## 环境版本 (实测)
| 组件 | 版本 |
|---|---|
| Python | 3.12.3 |
| Pillow | 10.2.0 (vendor/) |
| PyYAML | 6.0.1 (vendor/) |
| Piper (piper-tts) | 1.9.1 (vendor/, METADATA 标注 License: GPL-3.0-or-later) |
| TTS 模型 | models/zh_CN-huayan-medium.onnx (22050Hz, espeak cmn; 许可待核, 见 THIRD_PARTY_NOTICES.md) |
| FFmpeg | 8.1.2 |
| 字体 | /usr/share/fonts/opentype/noto/NotoSansCJK-{Bold,Regular}.ttc, SC index=2 |

vendor/ 与 models/ 不进仓库 (.gitignore), 本地以软链引用既有安装。

## V1 三示例基线构建 (冷缓存, /tmp 副本, 2026-12-14 实测)
| 示例 | 构建耗时 | 成片时长 | QA | 响度 |
|---|---|---|---|---|
| examples/demo | 69.92s | 66.04s | 全部通过 (exit 0) | -14.39 LUFS |
| examples/demo2 | 50.17s | 48.17s | 全部通过 (exit 0) | -14.23 LUFS |
| examples/demo2-fx2 | 247.59s | 48.96s | 全部通过 (exit 0) | -14.27 LUFS |

QA 项: yuv420p / 1080x1920 / 响度 -14±1 / 对比度 ink·muted·accent / 字体 SC / 待核清零, 三例全 PASS。
demo2-fx2 基线关键帧 (2s/10s/25s/40s) 已抽存于构建机 /tmp/vp-baseline/frames/, 供任务2 隔离后比对。
