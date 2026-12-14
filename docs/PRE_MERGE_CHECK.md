# 合并前检查 (GPT 验收裁决执行, 2026-12-14)

## 1. 许可证收尾
- 语音模型 zh_CN-huayan-medium.onnx 已补 SHA-256
  (9929917bf8cabb26fd528ea44d3a6699c11e87317a14765312420be230be0f3d)
  与配置哈希; 来源查模型目录与 config json: 仅 dataset=huayan 等技术字段,
  无模型卡/下载记录/来源 URL, **来源未知、许可待核**,
  THIRD_PARTY_NOTICES.md 保留"不得宣传无条件商用"标记。提交 ba96b64。

## 2. Git 检查
- main 停在基线 2926bdd (V1 baseline, 对应远程 main a494a919 内容), 未被改动。
- v2-phase2 提交图为线性链: 2926bdd → dfcce8c(任务0) → c22c1af(任务1)
  → 0de297b(任务2) → 3cf1bf5(任务3) → 5b5e8b6(任务4) → 7f42637(任务5)
  → 110f16e(任务2修正) → c4c7697(Phase2报告) → ba96b64(许可证收尾)。
- git status: 无已跟踪文件未提交修改; 仅 models/、vendor/ 两个本地软链未跟踪
  (.gitignore 的目录模式不匹配软链文件), 不会进入提交。
- diff 文件清单 (main..v2-phase2, 10 文件): README.md、SKILL.md、
  THIRD_PARTY_NOTICES.md、docs/PHASE2_REPORT.md、docs/V2_BASELINE.md、
  legacy_content.py、tests/fixtures/generic.yaml、tests/test_cache.py、
  tests/test_compatibility.py、vp.py。
  无模型/缓存/媒体/临时文件混入; diff 新增行无个人绝对路径
  (仅 docs 中提及构建机 /tmp 基线帧存放处, 为历史记录)。
- 结论: 通过。

## 3. 冒烟测试 (2026-12-14, /tmp 小示例, vendor/models 软链)
- 普通 FX2 (title+statement, fx2:true): 构建成功, 成片 6.3s/3.0MB,
  subtitles.srt 2 条时间轴正常; qa 8 项全 PASS (-14.58 LUFS)。
- Legacy FX2 (fleet_title+holes): 构建成功, Legacy 警告正常打印,
  成片 7.33s/4.7MB, subtitles.srt 3 条正常。
- --force 重建: 成功, reused=[] 全量重做, 语义不变。
- 损坏识别: 截断+覆写 final.mp4 后 qa 输出"有未通过项", 退出码 1, 能识别。
- 结论: 通过。
