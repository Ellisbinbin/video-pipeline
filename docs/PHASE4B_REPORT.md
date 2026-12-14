# Phase 4 合并 + Phase4b 报告

## Phase4 合并（GPT 裁决后续）

合并前确认两点（提交 `799f72f`，在 v2-phase4 上）：
1. 审核门禁：导演层新生成项目 status 默认待核；qa 改为只有已核放行，
   待核/缺失/其他值一律拦截（此前只拦"待核"，删字段可绕过——已堵）。
2. 单镜头稳定 ID 与变更范围保护：镜头 id 稳定映射句子 id（重排不串位）；
   `direct` 重转按 `.director_state.json` 镜头哈希比对，方案未改的镜头
   保留现有 script.yaml 原样（含人工修改），只更新改过的镜头。

合并：备份标签 `pre-merge-phase4`，`v2-phase4` 非 squash 合并到 main，
合并提交 `8a35a76`，独立提交保留。main 重跑：66 tests OK；
端到端样片 director-demo direct→build（133.96s，成片 50.57s）→qa
全部通过（-14.26 LUFS，exit 0）。未推送远程（推送确认卡等用户）。

## Phase4b（分支 v2-phase4b，基于 main）

| 任务 | 提交 | 内容 |
|---|---|---|
| a 素材需求契约 | `fdab489` | 导演 assets 映射到引擎 `sentences[].assets` 同名字段 kind/description/source/path/required（默认必需）；无自动搜索/采购，只核对人工准备的本地 path；缺失必需素材在 REVIEW.md 标 ⚠缺失素材 并汇总，qa 新增"必需素材齐备"拦截；旧项目 assets 无 required 按可选兼容；demo 可选图片素材标 required:false |
| b 审核状态机制 | `4e704f8` | 四状态 待审核/已通过/已修改/重新审核 + 转换规则（`REVIEW_TRANSITIONS`/`validate_transition`，禁止已通过→待审核、已修改→已通过等跳步）；qa 只有已通过放行；旧名 待核/已核 兼容归一化，导演输出写新名、默认待审核；文档 docs/REVIEW_STATES.md |
| c Planner 接口稳定性 | `794cfa1` | schema 版本标识（Planner.schema_version/input_schema_id/storyboard_schema_id）；`PlannerError` 分类 invalid_input/invalid_output/transient/permanent；`run_planner()` 重试约定（输入不合格不调用不重试、可重试错误上限+退避注入、输出 schema_version 与校验强制、其他异常包装 permanent）；接口层，未接真实 API |

## 测试（实测）

`python3 -m unittest discover -s tests` → **77 tests OK**
（main 基线 66 + 4b 新增 11：素材契约 4、审核状态 3、Planner 稳定性 4）。

## 未解决 / 说明

- 渲染仍不消费图片/视频素材，素材契约只登记+核对存在性，不打通画面。
- 审核状态转换为代码层规则，plan.yaml 里手写 status 仍可跳步填写
  （qa 只认最终状态）；强制转换需交互式审核工具，未做。
- Planner 未接真实 Gemini/GPT（费用/密钥待批），重试约定为接口层。
- 未推送远程；v2-phase4b 未合并 main，等 GPT/用户验收。
