# G2 知识可信度报告 (Phase 2 精简版)

## 交付
1. 知识卡 12 -> 24 张 (新增平面12: 网格/对齐/字体搭配/行距字距/色彩情绪/图片裁切/
   图标一致性/信息密度/品牌识别/请帖信息层级/海报视觉焦点/版式呼吸感),
   全部 draft/unverified; 全卡新增 rule_type (hard 4 / advisory 14 / style 6),
   区分客观错误/专业建议/风格选择, schema 枚举校验。
2. SOURCE_REGISTRY.md: 24 卡来源类别与待核实路径, 无编造出处。
3. LICENSE_LEDGER.md: 五维许可模板 + 现有组件登记 (语音模型商用 unknown 阻断)。
4. eval/cases.yaml 20 案例 (正例/反例/边界) + vi/eval.py 检索评测。

## 检索评测结果
案例 20, 检索命中 20, 命中率 100%; 判定类型一致 18/18 (单卡期望案例)。

| id | kind | 场景 | 期望卡 | 命中 |
|---|---|---|---|---|
| e01 | positive | 海报主标题不突出 | visual-hierarchy | ✓ |
| e02 | negative | 请帖日期写错 | information-accuracy | ✓ |
| e03 | negative | 请帖地点埋在花纹里找不到 | invitation-hierarchy | ✓ |
| e04 | positive | 杂志版面元素参差 | grid-system | ✓ |
| e05 | negative | 文字块居中左对齐混用 | alignment | ✓ |
| e06 | positive | 标题正文字体似是而非 | type-pairing,type-hierarchy | ✓ |
| e07 | negative | 正文行行打架 | leading-tracking | ✓ |
| e08 | boundary | 婚礼请帖用了灰冷色是风格还是错误 | color-emotion | ✓ |
| e09 | negative | 人物头顶贴边 | image-cropping | ✓ |
| e10 | negative | 图标线框填充混用 | icon-consistency | ✓ |
| e11 | negative | 海报塞满小字远看不清 | information-density | ✓ |
| e12 | boundary | 系列海报每张换语言认不出品牌 | brand-recognition | ✓ |
| e13 | positive | 海报多个元素同等抢眼 | poster-focal-point | ✓ |
| e14 | boundary | 版面贴边窒息还是极繁风格 | layout-breathing | ✓ |
| e15 | positive | 版面太挤没有留白 | white-space | ✓ |
| e16 | negative | 字幕太小看不清 | subtitle-readability | ✓ |
| e17 | negative | 镜头间人物服装变了 | shot-continuity | ✓ |
| e18 | positive | 风景照主体放正中呆板 | rule-of-thirds | ✓ |
| e19 | boundary | 全片色相太多太乱 | color-harmony,color-contrast | ✓ |
| e20 | positive | 动效节奏拖沓 | motion-rhythm | ✓ |

## 如实说明 (不夸大)
- 命中率 100% 是关键词子串检索对标签/标题的平凡命中, 只证明检索管线通、
  卡片标签覆盖了评测场景词, **不证明语义理解或审美判定能力**。
- 判定类型一致 18/18 同理: 期望类型由建卡时自定, 是自洽检查非独立验证。
- 真正的审美评测 (盲测/专家一致率) 未做, 待评测集扩充与独立评审。
- 24 卡出处全部 unverified, G2 不宣称知识已核实, 只宣称台账与状态如实。

## G2 整改 (R1-R5)
- R3: 4 张 hard 卡补 objective_condition/applicability/exception_conditions,
  schema 校验 hard 必填、partial/verified 须列 source.refs。
- R1/R2: 14 卡补经典来源 (WCAG 2.2 / Mayer / 格式塔 / Itten / Bringhurst /
  Müller-Brockmann / Bordwell&Thompson / Thomas&Johnston / Smith 1797),
  状态 reviewed/partial (未核页码, 不宣称 verified); 10 卡保持 draft/unverified。
- R4/R5: eval/semantic_cases.yaml 30 例同义改写 (不含期望卡标签原词, 测试强制),
  vi/eval.py 语义模式 CJK 二元组 TF-IDF 重叠打分 (卡文本不含 tags)。
  实测 top1 20/30=67%, top3 24/30=80%。未命中主因: 近义卡互相竞争
  (视觉层级/焦点/字体层级)、改写词与卡面词面重叠不足。不刷分, 此为真实基线。

## G2 补证 (F1-F5, 2026-12-14)
- F1/F2: CARD_REVIEWS.md 14 张 reviewed 卡逐张审核 (主张/来源支持档位/
  适用反例/结论/遗留)。直接支持 4、原理支持+推论 7、外推 3; 全部未核
  页码, 维持 reviewed/partial 不升 verified。
- F3: 语义评测 30 -> 50 题 (新增 s31-s50 同义改写, 无标签原词)。
  TF-IDF 实测 top1 27/50=54%, top3 34/50=68% (原 30 题 67%/80%;
  新增 20 题 top1 7/20、top3 10/20, 难度更高, 如实下降不刷分)。
- F4: semantic_cases.yaml 预留 annotation 块 (annotator_1=Muse,
  annotator_2=Gemini pending, disagreements 分歧登记格式); 第二标注
  由主代理后续执行, 复标前不看 expect_cards。
- F5: 失败分析 (vi/eval.py failure_analysis, 报告自动输出):
  近义竞争 7 题 (s09,s11,s13,s30,s31,s42,s44: top1 错 top3 含期望,
  多为层级/焦点/密度类近义卡互抢); 错误命中 16 题
  (s01,s05,s08,s15,s24,s25,s33,s34,s35,s36,s37,s40,s41,s47,s48,s49:
  top3 亦无期望, 改写词与卡面词面重叠不足); 无答案误命中 0 题
  (集内无无答案题; TF-IDF 无阈值必然返回 top1, 该风险未测, 记遗留)。
