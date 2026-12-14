# Phase4c 报告：审核状态跳步缺口修复

GPT 指出：plan 输入可自行声明审核通过、qa 只看最终状态，审核机制可跳步。本阶段修复并合并。

## 修复

1. **plan 自报状态无效**：`director.plan_to_script()` 忽略 plan 里手写的
   `status`（已通过/已核/已修改/重新审核一律不认），新生成镜头一律
   `待审核`；审核清单标注自报状态已忽略。镜头哈希不再含 status。
   转换产物 `meta.director_generated: true`，qa 据此强制日志校验。
2. **受控审核操作**：新增 `vp.py review <项目> --approve/--reject/
   --modified/--rereview [--shot ID]`（`vp_review.py`），是唯一改状态入口。
   每次转换往 `.director_state.json` 的 `review_log` 追加记录
   （time/action/shot_id/from/to）；非法跳步（如已修改直接 approve）
   整体报错、不写文件。状态文件升级 v2 格式（shots + review_log），
   旧格式纯哈希兼容读入。
3. **qa 重放日志**：导演项目每句最终状态必须能由日志从待审核按合法
   转换重放得到。无记录的已通过、删日志/删状态文件、伪造最终状态、
   日志跳步、记录不完整一律拦截（新增 qa 检查项「审核转换日志合法」）。
   重转时未改镜头只保留日志背书状态，改过的已通过镜头自动转重新审核
   并记日志。
4. **必需素材双拦截**：`build` 在配音前检查必需素材缺失并报错，
   `qa` 原有检查保留；测试实测两者都拦截。
5. **旧项目兼容**：非导演生成且无状态文件的项目（如 examples/demo 已核）
   无日志可查，qa 按旧规则只看最终状态，`review` 拒绝接管。
   旧导演项目迁移：重新 direct（无日志已通过降回待审核）→ review --approve。
   `examples/director-demo` 已按此迁移，qa 全过（含日志重放一致）；
   其 `.director_state.json` 强制纳入版本库，否则克隆后无日志 qa 会拦截。

## 测试

新增 `tests/test_review_gate.py` 8 项：plan 手写已通过、伪造最终状态、
删日志文件/删日志条目、伪造日志跳步与记录不完整、review 转换与跳步拒绝、
旧项目兼容、必需素材 build+qa 双拦截、qa 日志门禁端到端。
既有两项编码旧行为的测试已更新（plan 自报忽略、重转保留日志背书状态）。
全量 85 tests OK（合并前分支与合并后 main 各跑一遍，结果见提交记录）。

## 边界

日志为明文 JSON：防自报、跳步、误删与手改最终状态；不防蓄意伪造
整条合法日志链（需签名密钥，超出本阶段）。未推送远程。
