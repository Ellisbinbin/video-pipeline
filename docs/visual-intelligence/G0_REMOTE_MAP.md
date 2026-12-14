# G0 远程基线映射（整改 R2）

日期：2026-12-14。目的：本地历史与远程无共同祖先，远程备份当前文件集，防本地丢失。

| 项 | 值 |
|---|---|
| 本地分支 | visual-intelligence |
| 本地提交 | bd9f65990d4b0e9079379aa40b99a304f2922b76 |
| 本地基线标签 | vi-phase0-baseline → 070d318da8a3b3f0a766f49c28ea06224473ba75 |
| 远程仓库 | Ellisbinbin/video-pipeline |
| 远程备份分支 | visual-intelligence-backup（自 main fd83d6307a71b172626866992f0169c366861d74 创建，未动 main） |
| 远程备份提交 | 59c77407dd23896afa626a6172bdb2ae4c6cc5d8 |
| 推送方式 | GitHub 连接器 snapshot push（push-files），63 个跟踪文件 |
| 未推送 | models/、vendor/ 本地软链（快照不支持软链，历来排除）；本地 git 历史与标签（快照不带） |

证据包映射：docs/visual-intelligence/PHASE0_BASELINE.md、G0_EVIDENCE.md、ENV_SETUP.md 均在远程备份提交内。
恢复路径：远程分支文件集即本地 bd9f659 工作树；本地历史恢复靠本地仓库与标签 vi-phase0-baseline。
注：本文件为映射记录，写于推送之后，未包含在远程备份提交内；下次快照推送时一并带上。
