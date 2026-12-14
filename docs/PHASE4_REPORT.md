# Phase 4 报告：AI 导演层设计 + 最小原型

分支 `v2-phase4`（从 main 建，未推送远程）。范围按 GPT 限定四项：
导演输入/输出数据结构、引擎适配、人工审核、AI 接口抽象层；外加端到端样片。
约束遵守：未改底层渲染/缓存（vp.py 仅 +11 行 CLI）；不自动采购素材；
无 GUI；无无人审核全自动（status 默认"待核"，qa 拦截，渲染手动 build）。

## 每项状态（单独提交）

| 项 | 提交 | 内容 |
|---|---|---|
| 1 导演输入 schema | `c70c7ee`（与 2 同提交） | `director.DIRECTOR_INPUT_SCHEMA` + `validate_director_input()`：topic/audience/duration_sec/aspect(9:16·16:9·1:1)/style/purpose 必填，series/theme/motion 可选；主题名提前校验 |
| 2 导演输出 schema | `c70c7ee` | `director.STORYBOARD_SCHEMA` + `validate_storyboard()`：structure（段落+目标）+ shots（id 唯一/section 须在结构内/narration/visual/shot 镜头描述/assets 素材需求 kind 枚举/source/status）；visual 只允许通用四类，legacy 题材分镜拒绝 |
| 3 引擎适配 | `dc5e2fc`（与 4 同提交） | `plan_to_script()`：style 关键词→主题（也可 theme 显式指定）、aspect→meta.output、motion→meta.fx/fx2；转换后走现有 `validate_script` 不绕过。CLI `vp.py direct <plan> <项目目录>` 生成 script.yaml+REVIEW.md 不自动渲染；`vp.py direct --check <plan>` 只校验转换不写文件 |
| 4 人工审核 | `dc5e2fc` | `review_checklist()`：每镜头 id/段落/旁白/画面类型/镜头描述/素材需求/预计时长（字数÷290字/分+停顿，估算）/状态，总时长与目标偏差 >50% 警告；单镜头改 plan.yaml 字段后重新 direct 即可，其他镜头转换结果不变（测试覆盖），引擎缓存按句失效 |
| 5 端到端样片 | `07d4a40` | `examples/director-demo/plan.yaml` 手写中性方案《把待办清单写短一点》（6 镜头，未调用真实 AI，status 已核为演示人工审核）；direct→build→qa 全流程跑通 |
| 6 AI 接口抽象层 | `52f8be3` | `Planner` 接口（输入→方案，必须过 validate_storyboard）+ `TemplatePlanner` 本地规则型示例（开场/展开/对比/收束骨架，零费用离线确定性，旁白占位须人工改写）；接 Gemini/GPT 方式写在 `Planner` docstring，未接真实 API、无费用 |

## 测试与样片结果（实测）

- 全测试：`python3 -m unittest discover -s tests` → **62 tests OK**（Phase3 基线 46 + 新增 test_director 16）。
- 样片：`direct --check` 通过；`direct` 生成 script.yaml/REVIEW.md；预计时长 52.2s / 目标 50s。
- build：冷构建 144.1s，6 句全重建；成片 50.57s（ffprobe 50.60s），1080x1920 yuv420p h264+aac，5.27MB。
- qa：全部通过（yuv420p、分辨率、响度 -14.26 LUFS、对比度、简体字面、待核清零），exit 0。
- 产物 `out/`、`.cache/` 按 .gitignore 未提交；工作区 models/vendor 软链未动、未提交。

## 设计要点

- 导演与引擎只通过 plan.yaml → script.yaml 单向转换耦合；方案文件是审核对象，
  script.yaml 是执行对象，改方案单镜头不推翻整片。
- schema 以 JSON Schema 风格 dict 定义（供将来 AI 提示词/结构化输出约束引用），
  实际校验手写，未引入 jsonschema 依赖。
- 素材需求只登记（kind/description/source，默认"待人工准备"）并进入审核清单与
  script.yaml 的 assets 字段留痕；当前渲染不使用图片素材，不自动采购/生成。
- 预计时长为估算（Piper 约 290 字/分口径），与实测成片 50.6s 对预计 52.2s 接近，
  但不作承诺。

## 未解决 / 后续（需 GPT/用户批准再做）

- 未接真实 Gemini/GPT Planner（费用、密钥、结构化输出可靠性待批）。
- TemplatePlanner 旁白为模板占位，不是可直接发布的文案质量。
- 素材需求未与渲染打通（图片/视频镜头类型不存在，引擎仍只有程序化排版四类）。
- 审核清单为文本/Markdown，无交互式逐镜头批准状态机。
- 事实核查仍靠人工 status 标记，导演层不验证 source 真实性。
