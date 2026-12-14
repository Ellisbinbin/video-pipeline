# G0 证据包（Phase 0 基线封存）

日期：2026-12-14。配套报告：`PHASE0_BASELINE.md`。本文只记录原始证据，不改功能代码、不动标签。

## 1. 基线坐标

- 分支：`visual-intelligence`
- HEAD 完整 SHA：`070d318da8a3b3f0a766f49c28ea06224473ba75`
- 标签 `vi-phase0-baseline` 指向：`070d318da8a3b3f0a766f49c28ea06224473ba75`（与 HEAD 一致，轻量标签）
- 其他标签：`pre-merge-v1`、`pre-merge-phase3`、`pre-merge-phase4`、`pre-merge-phase4b`
- 近期提交链：`070d318` VI Phase0 基线报告 ← `3d7ddcb` showcase 样片 ← `3509651` 字数预算 ← `a5daf39` Gemini 三样片 ← `b551524` Phase4b/4c 合并
- `git status`：`## visual-intelligence`，未跟踪仅 `models`、`vendor`（指向 `~/workspace/custom-skills/video-pipeline/` 的本地软链，gitignore，不分发）

## 2. 基线提交变更摘要

`git show --stat HEAD`：

```
070d318 VI Phase0: 基线封存报告 (90 tests OK, 许可/缺陷登记, 回滚点)
 docs/visual-intelligence/PHASE0_BASELINE.md | 63 +++++++++++++++++++++++++++++
 1 file changed, 63 insertions(+)
```

即基线提交只新增报告文档，零功能代码变更。

## 3. 全量测试原始输出（2026-12-14 实跑）

环境：Python 3.12.3。命令：`python3 -m unittest discover -s tests`，退出码 **0**。

关键行（原始输出尾部含 legacy 兼容渲染警告，属预期）：

```
Ran 90 tests in 24.483s
OK
```

## 4. 旧项目构建 QA（examples/basic，已有产物直接 qa，未冷构建）

命令：`python3 vp.py qa examples/basic`，退出码 **0**，产物 `examples/basic/out/final.mp4`（1,719,497 字节）。

```
PASS 编码 yuv420p 标准范围 (小米可播)  [yuv420p]
PASS 分辨率 1080x1920 (meta.output)  [1080x1920]
PASS 响度 -14±1 LUFS (惯例)  [-14.4 LUFS]
PASS 对比度 ink/bg ≥4.5:1 (WCAG A级)  [15.94:1]
PASS 对比度 muted/bg ≥4.5:1 (WCAG A级)  [6.29:1]
PASS 对比度 accent/bg ≥3.0:1 (WCAG A级)  [4.85:1]
PASS 字体简体字面  [Noto Sans CJK SC]
PASS 审核通过 (仅已通过/已核)  [未审核: 无]
PASS 审核转换日志合法 (导演项目)  [旧项目无日志, 按最终状态兼容]
PASS 必需素材齐备  [缺失: 无]
QA: 全部通过
```

## 5. 依赖许可清单摘要（详见根目录 THIRD_PARTY_NOTICES.md）

- 本仓库代码：MIT。
- **piper-tts 1.9.1：GPL-3.0-or-later**（非 MIT，旧说法已更正删除）；独立进程调用、未捆绑分发，再分发打包产物须履行 GPL 义务。
- **语音模型 zh_CN-huayan-medium.onnx：来源与许可待核**（SHA-256 `9929917b…be0f3d` 已登记）；核实前不得宣称可商用——商用阻断项，非开发阻断项。
- FFmpeg 8.1.2（系统版）：依构建选项 LGPL/GPL，以子进程调用 libx264，分发二进制须自行核对。
- Pillow 10.2.0 / PyYAML 6.0.1 / Noto Sans CJK SC：本机无许可文件随附，上游许可（HPND 风格 / MIT / SIL OFL 1.1）为常识标注，正式分发前待核。
- 其余：onnxruntime 1.32.0 MIT、numpy 2.5.5 BSD 等、flatbuffers Apache-2.0、protobuf BSD-3-Clause、pathvalidate MIT、packaging Apache-2.0 OR BSD-2-Clause。

## 6. 回滚演练（2026-12-14 实跑，已清理）

方法：`git worktree add --detach /tmp/g0-rollback vi-phase0-baseline`，恢复点 HEAD=`070d318da8a3b3f0a766f49c28ea06224473ba75` 与标签一致。

- 第一轮（干净 worktree，无未跟踪文件）：`python3 -m unittest tests.test_director tests.test_review_gate` → `Ran 44 tests`，`FAILED (errors=2)`，退出码 1。两个 ERROR 均为 `FileNotFoundError: examples/basic/out/final.mp4`——`test_review_gate` 依赖未跟踪的构建产物，干净检出不自带。
- 补齐本地资产后复跑（复制 `examples/basic/out/final.mp4` + 软链 `models`/`vendor`）：`Ran 44 tests in 5.063s`，`OK`，退出码 **0**。
- 结论：代码回滚本身可运行；完整恢复需同时备齐三项未跟踪本地资产（`models/`、`vendor/`、`examples/basic/out/final.mp4`）。此依赖登记为已知缺陷，后续应让测试自备 fixture 或跳过缺产物用例。
- 清理：`git worktree remove --force /tmp/g0-rollback` 已执行，`git worktree list` 仅剩主工作区。

## 7. 本地 / 远程映射说明

- 远程：`origin https://github.com/Ellisbinbin/video-pipeline.git`，远程 main 当前快照提交 `fd83d6307a71b172626866992f0169c366861d74`（2026-12-14 17:29 snapshot push，43 个文件；同步记录 `~/workspace/video-pipeline-repo.muse-github-snapshot-sync.json`）。
- 本地 git 历史与远程 main **无共同祖先**（本地 V1 基线与远程首提交内容相同、SHA 不同），普通 `git push` 推不上去；推送走 GitHub 连接器 snapshot push（只推文件快照，不推本地历史/标签/删除）。本机无直推凭据。
- 因此 `visual-intelligence` 分支与 `vi-phase0-baseline` 标签目前**只在本地**，远程无对应物；样品与 Phase 0 报告未经批准不上传（用户 2026-12-14 指示样品先不上传）。
- 恢复路径：本地恢复靠标签 `vi-phase0-baseline`（见第 6 节演练）；远程已发布基线恢复靠快照提交 `fd83d630`，回退即以该快照文件集重新 snapshot push 覆盖 main，须经用户批准。

## G0 证据结论

基线坐标、测试（90 OK，退出码 0）、旧项目 QA（10 项 PASS）、许可清单、回滚演练（补齐本地资产后 44 tests OK）证据齐备。已知阻断项：语音模型许可待核（商用阻断）；干净检出测试依赖未跟踪产物（2 errors，已登记）。待 GPT G0 审查裁决。
