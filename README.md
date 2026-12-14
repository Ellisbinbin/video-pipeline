# video-pipeline

中文 | [English](README.en.md)

AI 知识讲解视频流水线插件：讲稿单一真源、逐句 ID、局部返工、程序化视觉模板、本地开源配音、字幕直出、交付检验。

定位是虚拟剧组——编剧、美术、摄影、场记、剪辑、调色混音交付各管一摊，创作者坐导演位，只做四次点头：定题材、挑视觉方向、看分镜（讲稿）、看成片。

## 核心能力

- **讲稿真源**：YAML 逐句唯一 ID，含画面类型、来源、术语、审核状态（待核未清零 QA 不过）
- **局部返工**：逐句内容哈希缓存配音与画面片段，改哪句只重做哪句（实测改一句 13.4s vs 全量 80.5s）
- **视觉模板**：title / statement / flow 流程图 / compare 对比图，PIL 参数化渲染，文字全程序化排版
- **三套主题**：A 浅底学术 / B 深底影院 / C 扁平图表，语义色 ≤4
- **特效模式**：`--fx` 克制动效（推镜、视差、粒子、转场）；`--fx2` 强特效视觉演示（动态大字、演示分镜、扫切转场）
- **配音**：Piper 本地 CPU 合成（piper-tts 为 GPL-3.0-or-later，模型许可待核，见 THIRD_PARTY_NOTICES.md），读音词典 + 数字读法，逐句可重合成，接口可替换
- **字幕**：讲稿直出，烧录 + SRT，语义断句，字号/安全区按可读性标准
- **交付 QA**：编码（yuv420p 标准范围）、响度（-14±1 LUFS）、对比度、简体字面、待核项、AI 标识提醒

## Visual Intelligence（`vi/`）

流水线之上的跨媒介视觉创作层（经 G0–G6 七个审查门，206 个测试全过）：

- **知识底座**：24 张知识卡分硬规则/专业建议/风格选择，带来源与许可台账；检索评测如实报分（当前集 top1 54%、top3 68%，不凑数）
- **平面设计**：可编辑 Design IR（JSON）渲染 SVG/HTML；硬约束检查含必需文字、溢出（几何/排版两类）、WCAG 对比度 PASS/FAIL/UNKNOWN 三态、输出安全（注入过滤）；改一图层其余不动
- **图片工作流**：只报可观察指标（直方图/主色/清晰度/噪点粗估，明确非审美判定）；可逆编辑链（裁切/曝光/对比/饱和）从未改动的原图重放
- **视频时间轴**：旁白段落、镜头、时间轴三对象解耦多对多；plan/script 转换旁白逐字不丢；检查拦截空洞、素材缺失、字幕错位
- **真渲染**：时间轴经 ffmpeg 出片（图片慢推/视频素材截取/字幕烧录/yuv420p），单镜头哈希缓存，改一镜头只重做那一镜头
- **偏好学习**：二选一记录转分领域权重，三态置信（样本不足/初步倾向/有据推荐）；样本不够时拒绝推荐，不瞎猜

如实边界：仅硬切转场、字幕无逐字对齐、审美判断为规则辅助非专家级、语音模型许可未核、知识检索尚无无答案评测。示例：`examples/vi-invitation/`、`examples/vi-image/`、`examples/vi-timeline/`、`examples/vi-render/`。

## 用法

```bash
python3 vp.py build <项目目录>          # 增量构建（改哪句只重做哪句）
python3 vp.py build <项目目录> --force  # 全量重跑
python3 vp.py build <项目目录> --fx     # 克制特效
python3 vp.py build <项目目录> --fx2    # 强特效演示
python3 vp.py qa <项目目录>             # 交付检验
python3 vp.py directions <项目目录> <输出目录>  # 三套方向样张
python3 vp.py direct <plan.yaml> <项目目录>     # 导演方案 -> script.yaml + 审核清单 (不自动渲染)
python3 vp.py direct --check <plan.yaml>        # 只校验转换
python3 vp.py review <项目目录> --approve       # 受控审核通过 (唯一改审核状态入口, 写转换日志)
```

导演层（Phase4 原型，`director.py`）：结构化方案 `plan.yaml`（主题/受众/时长/画幅/风格/目的 + 结构/旁白/分镜/镜头描述/素材需求）经 schema 校验后转换为 `script.yaml` 并生成人工审核清单，转换后一律待审核（plan 自报状态无效），经 `review --approve` 受控通过后手动 `build`；qa 校验审核转换日志。示例见 `examples/director-demo/`；AI 规划接口为抽象层（本地规则型示例实现），未接真实外部 API。

项目目录放 `script.yaml`，入门先看中性示例 `examples/basic/`（四种通用场景 + fx，复制改文案即可）。产物在 `<项目>/out/`。

可选配置（`meta` 内）：`output: "9:16"|"16:9"|"1:1"` 画幅（默认 9:16，非竖屏等比适配不裁切）；`theme_custom: {accent: "#RRGGBB"}` 覆盖主题色；`fonts: {bold: 路径, regular: 路径}` 指定字体（也可环境变量 `VP_FONT_BOLD`/`VP_FONT_REGULAR`，默认自动探测三平台常见路径）。

示例目录：`examples/basic/` 中性入门；`examples/demo`、`demo2`、`demo2-fx2` 为 Legacy 历史示例（demo2-fx2 用遗留题材分镜，由 legacy_content 兼容渲染，新项目勿用）。

## 依赖

- Python 3.12+，ffmpeg
- `pip install piper-tts pillow pyyaml`（配音模型 zh_CN-huayan-medium 需另行下载放入 `models/`，不随仓库分发）
- Noto Sans CJK 字体（须选 SC 简体面，渲染前自动断言字面）

## 说明

插件管流水线与交付下限，不管创意本身：演示装置、比喻与分镜设计仍需创作者判断。审美标准编码依据见 SKILL.md（A 级硬编码 / B 级惯例默认值 / C 级不采用）。

## 许可证

MIT
