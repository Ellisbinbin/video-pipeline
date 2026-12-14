# V2 Phase2 升级报告

日期: 2026-12-14。分支: `v2-phase2` (本地, 未推送远程, main 未改)。
基线: 远程 main `a494a919` / 本地基线提交 `2926bdd` (见 docs/V2_BASELINE.md)。

## 改动清单 (每任务单独提交)
| 任务 | 提交 | 内容 |
|---|---|---|
| 0 冻结基线 | dfcce8c | docs/V2_BASELINE.md; 三示例 V1 构建+QA 实测 |
| 1 回归测试 | c22c1af | tests/test_compatibility.py + test_cache.py + fixtures; V1 下 5 failures/14 errors (预期红) |
| 2 内容隔离 | 0de297b | legacy_content.py 迁入飞机/弹孔/装甲/12 种遗留分镜/专属震动; 核心只留通用; 遗留类型自动转交+Legacy 警告; 未知类型报错 |
| 2 修正 | (见 git log) | legacy 漏改 RED 前缀 (engine_hit 瞄准线 NameError, 最终验收时发现); 补 12 种遗留类型全渲染测试 |
| 3 校验+directions | 3cf1bf5 | validate_script() 前置校验 build/qa/directions; directions 中性预览数据 |
| 4 缓存重构 | 5b5e8b6 | 音/视频双指纹分离; ffprobe 完整性校验; 临时文件+原子替换; V1 缓存不删除 (新命名 -a/-v 前缀) |
| 5 质量与许可 | 7f42637 | 数字读音修复; fx/fx2 互斥报错; Piper 许可更正; THIRD_PARTY_NOTICES.md |

vp.py: 936 行 -> 758 行; 新增 legacy_content.py。

## 测试命令与真实输出
- `python3 -m unittest discover -s tests` -> `Ran 24 tests in 18.881s / OK`
  (兼容性 17 + 缓存 7; mock TTS/片段渲染, 不依赖真实模型; 渲染类需系统 Noto CJK 字体)
- 三示例冷缓存重建 + qa (2026-12-14 实测):
  | 示例 | 构建 | 时长 | QA | 响度 |
  |---|---|---|---|---|
  | demo | 69.13s | 63.58s | 全部通过 | -14.39 LUFS |
  | demo2 | 51.02s | 48.81s | 全部通过 | -14.25 LUFS |
  | demo2-fx2 | 238.32s | 49.48s | 全部通过 | -14.29 LUFS |
- 遗留分镜一致性: 同 t/dur 单帧渲染与 V1 逐像素一致 (holes/reversal/engine_hit/
  fleet_title/concept_filter 五种哈希相同)。成片关键帧 (2/10/25/40s) 与基线不同,
  原因是数字读音修复改变了旁白时长 (fx2 48.96s->49.48s, demo 66.04s->63.58s),
  时间点错位, 非画面逻辑变化。

## 8 项验收门禁
1. 只改 visual 不重 TTS — PASS (test_visual_only_change_no_retts)
2. 改旁白音视频都重做 — PASS (test_narration_change_redo_both)
3. 改 series 视频重做 — PASS (test_series_change_rerenders_video_only)
4. 加句子进度更新 — PASS (test_add_sentence_updates_progress)
5. 改下一句前句转场更新 — PASS (test_next_sentence_change_updates_transition)
6. 损坏缓存自动重建 — PASS (test_corrupt_cache_rebuilt)
7. --force 语义不变 — PASS (test_force_redo_all)
8. 旧 demo2-fx2 不改 YAML 能渲染 + Legacy 警告 — PASS (实建 238s, QA 全过, 警告已打印)

另: 未知 visual.type 报错 PASS; 重复 ID 报错 PASS; 无 compare directions PASS;
fx+fx2 互斥 PASS; 50%->百分之五十 / 3.5->三点五 / 1000->一千 / -5->负五 PASS。

## 兼容性影响
- 旧 YAML (含 12 种遗留类型) 不改即可构建, 打印 Legacy 警告。
- CLI 语义不变 (build/qa/directions, --force/--fx/--fx2); fx 与 fx2 同开由"fx2 优先"
  变为明确报错 (行为变化, 有意)。
- 未知 visual.type 由静默兜底变为报错 (行为变化, 有意)。
- 缓存文件名变更 (双指纹), 首次构建全量重做; V1 缓存文件保留不删。
- 数字读音变化会改变含数字句子的旁白时长与成片时长 (修复 V1 错读)。
- assets.json 新增 audio_hash 字段; hash 字段改为视频指纹。

## 未解决问题
- 语音模型 zh_CN-huayan-medium 许可待核 (无模型卡); Pillow/PyYAML/字体许可本机无文件, 待核。
  piper-tts 1.9.1 已确认 GPL-3.0-or-later, V1 "MIT/可商用" 说法已删除。
- 字幕仍为字符比例估算对齐 (非语音对齐), 本阶段未动。
- 输出规格仍固定 1080x1920/24FPS; 字体路径仍 Linux 硬编码; 无 pyproject/锁文件。
- 示例仍保留在仓库 (按约束不删); 内容中立化仅完成代码隔离, 示例去留待后续决策。
- 未推送远程; 合并/发布待用户审核。
