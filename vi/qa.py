"""最终交付 QA (P1-05): 视频+平面统一 PASS/WARNING/FAIL 报告。

整合现有检查 (timeline/video_checks/checks/render 字体治理),
不另建系统。映射: hard->FAIL (不许标记最终成品),
advisory/unknown->WARNING (可交付但须知情)。
审美判断不在客观 QA 内: 本报告只查可机器验证的问题,
不把"不好看"伪装成 FAIL。
"""
from .checks import check_document
from .render import font_issues, font_report
from .video_checks import check_audio, check_timeline

_LEVEL = {"hard": "FAIL", "advisory": "WARNING", "unknown": "WARNING"}


def _normalize(issues, source):
    out = []
    for i in issues:
        out.append({"level": _LEVEL.get(i["level"], "WARNING"),
                    "code": i["code"], "message": i["message"],
                    "ref": i.get("ref") or i.get("layer_id", ""),
                    "source": source})
    return out


def _report(kind, issues, extra=None):
    fails = [i for i in issues if i["level"] == "FAIL"]
    warns = [i for i in issues if i["level"] == "WARNING"]
    status = "FAIL" if fails else ("WARNING" if warns else "PASS")
    report = {"kind": kind, "status": status,
              "counts": {"FAIL": len(fails), "WARNING": len(warns)},
              "issues": issues,
              "note": "客观交付检查; 审美判断不在本报告内"}
    if extra:
        report.update(extra)
    return report


def final_qa_video(tl, video_path=None, expect_audio="any",
                   target_duration=None, subtitle_cues=None):
    """时间轴检查 + (可选) 成片文件检查: 编码/像素格式/音频有效性。"""
    issues = _normalize(check_timeline(
        tl, target_duration=target_duration,
        subtitle_cues=subtitle_cues), "timeline")
    extra = {}
    if video_path:
        from .render_adapter import probe
        try:
            info = probe(video_path)
            extra["probe"] = info
            if info["pix_fmt"] != "yuv420p":
                issues.append({"level": "FAIL", "code": "pix_fmt",
                               "message": f"像素格式 {info['pix_fmt']} 非 "
                                          "yuv420p, 手机播放器可能拒播",
                               "ref": "", "source": "file"})
            if target_duration and abs(info["duration"] - target_duration) \
                    > max(0.5, target_duration * 0.15):
                issues.append({"level": "WARNING", "code": "file_duration",
                               "message": f"成片时长 {info['duration']}s 与"
                                          f"目标 {target_duration}s 偏差大",
                               "ref": "", "source": "file"})
        except Exception as e:  # 文件损坏/无视频流
            issues.append({"level": "FAIL", "code": "file_unreadable",
                           "message": f"成片不可读: {e}",
                           "ref": "", "source": "file"})
        issues.extend(_normalize(
            check_audio(video_path, expect=expect_audio,
                        expected_duration=target_duration), "audio"))
    return _report("video", issues, extra)


def final_qa_design(doc, required_texts=(), available_fonts=None,
                    strict_fonts=False):
    """平面检查 + 字体治理。strict_fonts 时字体缺失升级 FAIL。"""
    issues = _normalize(check_document(
        doc, required_texts=required_texts,
        available_fonts=available_fonts), "design")
    fonts = font_report(doc)
    for i in _normalize(font_issues(doc), "font"):
        if strict_fonts:
            i["level"] = "FAIL"
        issues.append(i)
    return _report("design", issues, {"fonts": fonts})
