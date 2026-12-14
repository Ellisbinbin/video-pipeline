# Video Pipeline V2.0 Phase 3 报告

分支 `v2-phase3`（自 main 分出，未推送远程）。每项单独提交、单独跑测试。

## 改动清单

| 任务 | 提交 | 内容 |
|---|---|---|
| P0-1 模块化 | `e335bde` | vp.py（757 行）拆为 vp_core（共享状态/低层工具）、vp_audio（读音+TTS）、vp_subtitles（字幕切分）、vp_render（通用渲染+FX/FX2）、vp_validate（校验）、vp_cache（双指纹缓存）；vp.py 保留 build/qa/directions+CLI，并以模块 `__getattr__` 兼容转发 `vp.W/vp.THEMES/vp.FONT_B` 等旧访问（legacy_content 依赖）。缓存架构未改，仅渲染器签名纳入新模块文件，迁移后视频缓存一次性正确失效 |
| P0-2 字幕时间轴 | `cd773c7` | `cue_timeline(text, speech_dur, start)`：cue 按段长比例分配到该句**实际语音时长**区间，句间 0.35s 停顿不含 cue；烧录字幕与 SRT 共用同一时间轴。实测 SRT：cue2 结束 2.821s → cue3 开始 3.171s，间隔正好停顿 |
| P1-3 画幅配置 | `ea668b0` | `meta.output`：`"9:16"`（默认，兼容旧项目）/`"16:9"`/`"1:1"`/自定义 `{width,height,fps}`。内部按 1080x1920 设计画布排版，非竖屏等比缩放居中、余边填主题底色、不裁切内容；`safe_area()` 给出输出空间安全区；qa 分辨率按配置校验，不再写死 |
| P1-4 字体配置 | `62853ae` | 消除硬编码：`meta.fonts{bold,regular}` > 环境变量 `VP_FONT_BOLD/VP_FONT_REGULAR` > Linux/macOS/Windows 常见路径自动探测；找不到明确报错并给提示；Noto CJK 仍断言 SC 简体字面，单面字体回退 index=0 |
| P1-5 主题系统 | `93c3cb2` | 主题定义独立 `vp_themes.py`，旧名 A-浅底学术/B-深底影院/C-扁平图表兼容；`meta.theme_custom` 覆盖任意色值（校验色键与 #RRGGBB），自定义进入缓存指纹区分 |
| P2-6 中性示例 | `4b698aa` | 新增 `examples/basic/`（占位文案演示 title/statement/flow/compare + fx）；README 入门改为 basic 优先并说明 output/theme_custom/fonts 配置；旧三示例标注 Legacy |

## 测试真实输出

- `python3 -m unittest discover -s tests` → **Ran 46 tests OK**（Phase2 的 24 + 新增字幕 5、画幅 6、字体 6、主题 5）
- 四示例冷构建 + qa（2026-12-14 本地实测）：
  - basic：成片 13.21s，QA 全部通过
  - demo（Legacy）：64.25s，QA 全部通过
  - demo2（Legacy）：48.46s，QA 全部通过
  - demo2-fx2（Legacy 遗留分镜）：48.96s，QA 全部通过，Legacy 警告正常
- basic 成片 ffprobe：1080x1920 yuv420p

## 兼容性

- 旧 YAML 无需修改：默认画幅/主题/字体行为与 Phase2 一致，三旧示例构建 QA 全过
- 旧 CLI 语义不变；`vp.<名字>` 旧导入路径经兼容转发保留（动态状态经 `__getattr__`，`from vp import W` 这类静态导入拿到的是导入时刻值，新代码应读 `vp_core`）
- 缓存架构未动；仅因渲染代码迁移，视频指纹一次性失效重建，音频缓存不受影响

## 未解决问题 / 已知限制

- 非 9:16 画幅为等比适配+底色填充（有边栏），不是按画幅重新排版；横屏原生版式留待后续
- 字幕句内仍按段长比例分配（无词级强制对齐），但已锚定实际语音时长、停顿无 cue
- 语音模型许可仍待核（Phase2 遗留，见 THIRD_PARTY_NOTICES.md）
- macOS/Windows 字体路径为常见路径探测，未在真机验证
- vendor/models 为本地软链，未提交；未推送远程，等验收后决定合并
