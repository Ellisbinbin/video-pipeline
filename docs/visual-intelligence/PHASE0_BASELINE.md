# Visual Intelligence Phase 0 基线封存报告

日期：2026-12-14。方案：《Visual Intelligence 实施方案 v1.0》（GPT），审查门 G0。
本报告只封存现状，不改功能代码。细节引用既有 docs，不重复。

## 基线坐标

- 仓库：Ellisbinbin/video-pipeline（本地 ~/workspace/video-pipeline-repo）
- 基线分支：`visual-intelligence`（自 `v2-gemini-samples` 切出）
- 基线提交：`3d7ddcb`（showcase 样片）；其父链含字数预算修复 `3509651`、Gemini 三样片 `a5daf39`、Phase4b/4c 合并 `b551524`
- 远程 main：`fd83d630`（snapshot push，2026-12-14 17:29；本地历史不进远程）
- 本地标签：`pre-merge-v1`、`pre-merge-phase3`、`pre-merge-phase4`、`pre-merge-phase4b`，本阶段新增 `vi-phase0-baseline`
- 未跟踪：`models/`、`vendor/`（gitignore 的本地软链，不随仓库分发）

## 测试复现（2026-12-14 实跑）

`python3 -m unittest discover -s tests` → **Ran 90 tests，OK**（24.7s）。
测试文件：cache/compatibility/director/fonts/output/review_gate/subtitles/themes。
注：GPT 审查提及的 62/85 为旧数字，现行基线为 90，以此为准。

## 模块清单（2008 行）

| 模块 | 行数 | 职责 |
|---|---|---|
| director.py | 483 | 导演方案 schema/校验/转换/字数预算 |
| vp_render.py | 418 | 程序化画面渲染（title/statement/flow/compare） |
| legacy_content.py | 337 | 遗留题材分镜隔离兼容 |
| vp.py | 238 | CLI：build/qa/directions/direct/review |
| vp_review.py | 161 | 受控审核状态转换+日志 |
| vp_core.py | 146 | 核心数据/工具 |
| vp_audio/cache/validate/themes/subtitles | 33–60 | 配音/缓存指纹/校验/主题/字幕 |

示例项目：basic、demo、demo2(-fx2)、director-demo、gemini-phone/compound/room、showcase。
既有报告：docs/PHASE2/3/4/4B/4C_REPORT.md、V2_BASELINE.md、GEMINI_PLANNER_SAMPLES.md、REVIEW_STATES.md。

## 依赖与许可（详见 THIRD_PARTY_NOTICES.md）

- 本仓库代码 MIT。
- **Piper TTS 1.9.1：GPL-3.0-or-later**（非 MIT，旧说法已更正）；独立进程调用、未捆绑分发；再分发打包产物须履行 GPL 义务。
- **语音模型 zh_CN-huayan-medium.onnx：来源与许可待核**（SHA-256 已记录于 THIRD_PARTY_NOTICES.md）；核实前不得宣称可商用。
- FFmpeg 8.1.2 系统版，libx264 编码，分发二进制须自行核对 LGPL/GPL。
- Pillow/PyYAML/Noto CJK 字体：本机无许可文件随附，上游许可为常识标注，正式分发前待核。
- 其余（onnxruntime MIT、numpy BSD 等）见清单表。

## 已知缺陷与风险（G0 登记）

1. 导演层未接真实 AI API：Planner 仅本地 TemplatePlanner；Gemini 方案靠人工/浏览器搬运，无正式 API 通道。
2. 素材只登记未渲染：assets 契约与缺失拦截已实现，渲染不消费图片/视频素材。
3. 审核日志为明文 JSON：防跳步与伪造状态，但不防伪造整条合法日志链（无哈希链/权限隔离）。
4. 旁白与镜头未解耦：一镜头一句旁白，无空镜/插入/无旁白镜头（方案 Phase 4 处理）。
5. 通用画面仅四类，非通用设计工具；横屏为等比适配带边栏，非原生重排版。
6. 配音机读感（Piper），语音模型许可未核（见上）。
7. 本地 git 历史与远程无共同祖先，推送靠 snapshot push；标签不进远程。

## 回滚方式

- 代码回滚：`git checkout vi-phase0-baseline`（或 pre-merge-* 标签）即回到封存点；新工作只在 `visual-intelligence` 分支推进，不动 main 与 v2-gemini-samples。
- 远程回滚：远程 main 快照 `fd83d630` 为已发布基线，未经批准不推送覆盖。
- 旧项目兼容：legacy 分镜自动转交渲染，回归由 test_compatibility 守。

## G0 结论（自评，待 GPT 审查裁决）

基线可复现（90 tests OK）、许可风险已登记隔离、回滚点齐备。P0：无。P1：语音模型许可待核（商用阻断，非开发阻断）。建议进入 Phase 1 前先过 GPT G0 审查。
