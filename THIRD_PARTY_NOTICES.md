# 第三方依赖与许可证清单

本仓库代码为 MIT (见 LICENSE)。以下第三方组件不随仓库分发 (vendor/、models/ 已 gitignore),
由使用者自行安装; 版本与许可为 2026-12-14 在作者本机 vendor/ 实测核对 (dist-info METADATA)。

| 组件 | 实测版本 | 许可证 (METADATA 标注) | 用途 |
|---|---|---|---|
| piper-tts | 1.9.1 | **GPL-3.0-or-later** | 本地 TTS 合成 |
| onnxruntime | 1.32.0 | MIT | Piper 推理运行时 |
| Pillow | 10.2.0 | 待核 (本机 vendor 无 dist-info, 上游为 HPND 风格许可) | 画面渲染 |
| PyYAML | 6.0.1 | 待核 (本机 vendor 无 dist-info, 上游为 MIT) | script.yaml 解析 |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Piper 依赖 |
| flatbuffers | 25.12.19 | Apache-2.0 | Piper 依赖 |
| protobuf | 7.37.0 | BSD-3-Clause | Piper 依赖 |
| pathvalidate | 3.3.1 | MIT | Piper 依赖 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause | Piper 依赖 |
| FFmpeg | 8.1.2 (系统) | 依构建选项 LGPL/GPL; 本项目以子进程调用 libx264 编码, 分发二进制时须自行核对 | 合成/编码/响度 |
| Noto Sans CJK SC | 系统字体 | SIL OFL 1.1 (上游标注, 本机未附许可文件, 待核) | 画面文字 |

## 重要更正 (Phase2 任务5)
- V1 文档曾称 "Piper (MIT)、可商用", **该说法错误, 已删除**。实装 piper-tts 1.9.1 为
  GPL-3.0-or-later (Open Home Foundation piper1-gpl)。本项目以独立进程/库调用方式使用,
  未捆绑分发; 使用者若再分发含 Piper 的打包产物, 须遵守 GPL-3.0 义务。
- 语音模型 `zh_CN-huayan-medium.onnx`: 本地仅有模型与 config json, **无模型卡/许可文件,
  训练数据许可与商用条件待核**。在核实前不得宣称可商用; 商用前请查模型原始发布页
  (rhasspy/piper-voices) 的 MODEL_CARD。
- Pillow/PyYAML/字体三项本机无许可文件随附, 上表上游许可为常识性标注, 标"待核",
  正式分发前应以实际安装包内 LICENSE 为准。

## 语音模型来源与校验 (合并前收尾, 2026-12-14)
- 文件: `zh_CN-huayan-medium.onnx` (63,201,294 字节, 不随仓库分发)
  - SHA-256: `9929917bf8cabb26fd528ea44d3a6699c11e87317a14765312420be230be0f3d`
- 配置: `zh_CN-huayan-medium.onnx.json`
  - SHA-256: `d521dc45504a8ccc99e325822b35946dd701840bfb07e3dbb31a40929ed6a82b`
  - 配置内可确认信息: dataset=`huayan`, language=`zh_CN`, sample_rate=22050,
    quality=`medium`, espeak voice=`cmn`, piper_version=`1.0.0`, num_speakers=1。
- 来源: **未知/待核**。本地模型目录仅有上述两个文件, 无模型卡、无下载记录、
  无来源 URL、无许可文件; 配置 json 内亦无来源或许可字段。命名与格式与
  rhasspy/piper-voices 的 zh_CN-huayan-medium 一致, 但未经原始发布页核对,
  不得据此断言来源。
- **许可待核, 不得宣传无条件商用**: 训练数据许可与商用条件未核实前,
  本项目不作任何商用承诺; 商用前须查模型原始发布页的 MODEL_CARD 并留档。
