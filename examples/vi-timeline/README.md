# vi-timeline 示例 (Phase 5 / G5)

`examples/gemini-compound/plan.yaml` 经 `vi.timeline.plan_to_timeline()`
转换: 5 段旁白按分句拆成 9 个镜头 (一段旁白多镜头), 总时长估算 66.6s。
`timeline.yaml` 为转换结果, `check_report.json` 为 `vi.video_checks`
检查报告: hard 0 项; advisory 1 项 (总时长与目标 50s 偏差 33%,
即 Gemini 样片已知的旁白超量问题, 时间轴层如实报出)。
