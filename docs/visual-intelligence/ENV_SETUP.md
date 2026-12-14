# 环境初始化（ENV_SETUP）

日期：2026-12-14。G0 整改 R3：干净检出如何补齐未跟踪依赖、缺依赖时在哪里报错。
`models/`、`vendor/` 已 gitignore，不随仓库分发（许可原因见 `THIRD_PARTY_NOTICES.md`）。

## 本机现状（作者机器）

仓库根目录下是两个软链，指向 custom-skills 里的实体目录：

| 软链 | 目标 | 内容 | 体积 |
|---|---|---|---|
| `models` | `~/workspace/custom-skills/video-pipeline/models` | `zh_CN-huayan-medium.onnx` + `.onnx.json`（Piper 中文音色） | 61M |
| `vendor` | `~/workspace/custom-skills/video-pipeline/vendor` | piper-tts 1.9.1 及其依赖栈（onnxruntime 1.32、numpy 2.5.5、flatbuffers、protobuf 等） | 196M |

注意：`vendor/` 里**没有** PyYAML 和 Pillow。本机 `yaml`、`PIL` 来自系统包
（`/usr/lib/python3/dist-packages`）。`vp_core.py` 把 `vendor/` 插入 `sys.path`
只是为了让 `piper` 可导入，插入不存在的目录无害。

## 初始化步骤

### 路线 A：本机复用（作者机器 / 已有 custom-skills）

```bash
cd <仓库根目录>
ln -s ~/workspace/custom-skills/video-pipeline/models models
ln -s ~/workspace/custom-skills/video-pipeline/vendor vendor
```

### 路线 B：干净机器从零

```bash
# 1. 系统依赖：ffmpeg/ffprobe（合成与 QA）、Noto CJK SC 字体（或见下方环境变量）
# 2. Python 依赖
pip install piper-tts pillow pyyaml
# 3. 语音模型：自行下载 zh_CN-huayan-medium.onnx 与 .onnx.json 放入 models/
mkdir -p models   # 把两个模型文件放进来
# vendor/ 可不建：pip 装的 piper-tts 走系统 site-packages，vp_core 的 vendor 路径插入无害
```

模型来源与许可待核（G0 P1 登记项）：核实前不得随包分发、不得宣称可商用，
SHA-256 见 `THIRD_PARTY_NOTICES.md`。Piper 本体 GPL-3.0-or-later，隔离使用、不捆绑分发。

字体：默认探测 Noto Sans CJK（Linux/macOS/Windows 候选路径见 `vp_core.FONT_CANDIDATES`，
TTC 选 SC 面 index 2）。探测不到时用环境变量指定：
`VP_FONT_BOLD=<粗体路径> VP_FONT_REGULAR=<常规路径>`，或在 script.yaml 的 `meta.fonts` 里写。

## 缺依赖时的报错路径（实测行为）

| 缺什么 | 何时暴露 | 报错形态 |
|---|---|---|
| PyYAML / Pillow | 任何入口 import 时 | `ModuleNotFoundError: No module named 'yaml'`（或 `'PIL'`），`vp_core` 顶层导入即失败 |
| `vendor/` 且未 pip 装 piper-tts | `build` 配音阶段（`PiperTTS.__init__`） | `ModuleNotFoundError: No module named 'piper'`；`direct`/`review`/`qa` 不受影响 |
| `models/zh_CN-huayan-medium.onnx` | `build` 配音阶段（`PiperVoice.load`） | onnxruntime 文件不存在异常；缓存指纹对缺失模型记 `"missing"`（`vp_cache._file_sig`），不崩 |
| ffmpeg / ffprobe | `build` 合成、`qa` 检查 | `FileNotFoundError: 'ffprobe'`（subprocess 找不到命令） |
| 中文字体 | `build`/`qa` 的 `resolve_fonts` | `ValueError`，消息含 `VP_FONT_BOLD`/`VP_FONT_REGULAR` 设置提示 |
| 字体字面非简体 | 首次取字 | `AssertionError: 字体字面不是简体`（TTC 选错面，如 JP 面） |

## 测试的依赖面

`python3 -m unittest discover -s tests`（90 tests）**不需要** `models/`、`vendor/`
和任何 `examples/*/out/` 产物：TTS 被 mock、缓存指纹容忍模型缺失、
qa 类测试自备临时最小 mp4。需要：ffmpeg/ffprobe、PyYAML、Pillow；
个别渲染测试在无系统字体时 skip（`skipUnless`），其余照常跑。
