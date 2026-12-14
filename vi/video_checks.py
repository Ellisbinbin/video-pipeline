"""视频时间轴检查 (Phase 5 / G5): 完整性、字幕对齐、素材拦截。

在 timeline.validate_timeline 结构校验之上做生产检查:
- 镜头轨空洞 (画面黑场) / 旁白轨空洞 (静默, 仅 advisory)
- 总时长与目标偏差
- 字幕 cue 与旁白段对齐 (文本一致、时间落在旁白区间内)
- 必需素材缺失拦截 (未登记路径或文件不存在 -> hard, 阻止构建)
"""
import os

from .timeline import validate_timeline, check_shot_semantics, EPS

GAP_TOLERANCE = 0.05   # 秒, 小于此的缝隙视为无缝
DURATION_TOLERANCE = 0.15  # 总时长相对偏差容忍


def _issue(level, code, message, ref=""):
    return {"level": level, "code": code, "message": message, "ref": ref}


def _gaps(items):
    ordered = sorted(items, key=lambda x: x.start)
    out = []
    if ordered and ordered[0].start > GAP_TOLERANCE:
        out.append((None, ordered[0].id, ordered[0].start))
    for a, b in zip(ordered, ordered[1:]):
        if b.start - a.end > GAP_TOLERANCE:
            out.append((a.id, b.id, b.start - a.end))
    return out


def check_timeline(tl, target_duration=None, subtitle_cues=None,
                   asset_exists=os.path.exists):
    """返回 issue 列表。hard 非空 = 不应构建。"""
    issues = list(validate_timeline(tl))
    issues.extend(check_shot_semantics(tl, asset_exists=asset_exists))
    issues.extend(check_shot_repetition(tl))

    for a, b, gap in _gaps(tl.shots):
        issues.append(_issue("hard", "shot_gap",
                             f"镜头轨空洞 {gap:.2f}s ({a or '开头'} -> {b}), 画面将黑场", b))
    for a, b, gap in _gaps(tl.narrations):
        issues.append(_issue("advisory", "narration_gap",
                             f"旁白轨静默 {gap:.2f}s ({a or '开头'} -> {b})", b))

    if target_duration:
        dev = abs(tl.duration - target_duration) / target_duration
        if dev > DURATION_TOLERANCE:
            issues.append(_issue(
                "advisory", "duration_deviation",
                f"总时长 {tl.duration:.1f}s 与目标 {target_duration}s 偏差 {dev:.0%}"))

    for aid, a in tl.assets.items():
        if a.get("required") and not (a.get("path") and asset_exists(a["path"])):
            issues.append(_issue("hard", "missing_required_asset",
                                 f"必需素材 {aid} 缺失 (path={a.get('path') or '未登记'})", aid))

    if subtitle_cues is not None:
        issues.extend(_check_subtitles(tl, subtitle_cues))
    return issues


def _norm(text):
    return "".join((text or "").split())


def _check_subtitles(tl, cues):
    """cue: [{start,end,text}]。每条 cue 文本须能在其时间覆盖的旁白段中找到,
    且每段旁白须被字幕覆盖 (拼接后包含)。"""
    issues = []
    for cue in cues:
        covered = [n for n in tl.narrations
                   if n.start < cue["end"] - EPS and cue["start"] < n.end - EPS]
        if not covered:
            issues.append(_issue("hard", "subtitle_without_narration",
                                 f"字幕 {cue['start']:.1f}s 处无对应旁白: {cue['text'][:20]}"))
        elif _norm(cue["text"]) not in _norm("".join(n.text for n in covered)):
            issues.append(_issue("hard", "subtitle_text_mismatch",
                                 f"字幕与旁白文本不一致 @{cue['start']:.1f}s: {cue['text'][:20]}"))
    cue_text = _norm("".join(c["text"] for c in cues))
    for n in tl.narrations:
        if _norm(n.text) not in cue_text:
            issues.append(_issue("advisory", "narration_not_subtitled",
                                 f"旁白 {n.id} 未被字幕完整覆盖", n.id))
    return issues


def hard_issues(issues):
    return [i for i in issues if i["level"] == "hard"]


# ---- P1-04 相邻镜头重复检查 ----
def check_shot_repetition(tl):
    """相邻镜头同素材且视觉任务相同/未声明 -> advisory (WARNING)。
    有意重复: shot.allow_repeat 或 visual.allow_repeat 豁免;
    视觉任务不同 (建立环境->细节) 视为有叙事目的, 不警告。"""
    issues = []
    shots = sorted(tl.shots, key=lambda s: s.start)
    for a, b in zip(shots, shots[1:]):
        shared = set(a.asset_ids) & set(b.asset_ids)
        paths_a = {(tl.assets.get(i) or {}).get("path") for i in a.asset_ids}
        paths_b = {(tl.assets.get(i) or {}).get("path") for i in b.asset_ids}
        same_path = bool((paths_a & paths_b) - {None, ""})
        if not (shared or same_path):
            continue
        if b.allow_repeat or (b.visual or {}).get("allow_repeat"):
            continue
        if a.visual_task and b.visual_task and a.visual_task != b.visual_task:
            continue
        issues.append(_issue(
            "advisory", "repeated_shot",
            f"相邻镜头 {a.id}->{b.id} 使用同一素材且视觉任务未区分, "
            "疑似无理由重复; 有意重复请设 allow_repeat", b.id))
    return issues


# ---- P1-02 音频有效性检查 ----
SILENCE_MAX_DB = -60.0    # max_volume 低于此视为静音
LOW_MEAN_DB = -35.0       # mean_volume 低于此视为音量偏低
CLIP_MAX_DB = -0.1        # max_volume 达到此视为削波风险


def _audio_stats(path):
    """ffprobe + volumedetect。返回 dict 或 None (文件不可读)。"""
    import json
    import re
    import subprocess
    r = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                        "-show_streams", "-show_format", str(path)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None
    try:
        data = json.loads(r.stdout)
    except ValueError:
        return None
    streams = data.get("streams", [])
    audio = [s for s in streams if s["codec_type"] == "audio"]
    fmt_dur = float((data.get("format") or {}).get("duration") or 0)
    stats = {"has_audio": bool(audio), "duration": fmt_dur,
             "audio_duration": 0.0, "mean_db": None, "max_db": None}
    if not audio:
        return stats
    stats["audio_duration"] = float(audio[0].get("duration") or fmt_dur)
    r = subprocess.run(["ffmpeg", "-i", str(path), "-map", "0:a:0",
                        "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.search(r"mean_volume:\s*(-?[\d.]+) dB", r.stderr)
    x = re.search(r"max_volume:\s*(-?[\d.]+) dB", r.stderr)
    if m:
        stats["mean_db"] = float(m.group(1))
    if x:
        stats["max_db"] = float(x.group(1))
    return stats


def check_audio(path, expect="any", expected_duration=None):
    """expect: narration|music|silent|any。
    明确静音 PASS; 要求旁白/音乐却无有效音频 FAIL (hard);
    音量偏低/削波风险 WARNING (advisory)。"""
    if expect not in ("narration", "music", "silent", "any"):
        raise ValueError(f"expect 非法: {expect}")
    issues = []
    stats = _audio_stats(path)
    if stats is None:
        return [_issue("hard", "audio_unreadable", f"文件不可读: {path}")]
    want_sound = expect in ("narration", "music")
    if not stats["has_audio"]:
        if want_sound:
            issues.append(_issue("hard", "missing_audio",
                                 f"要求{expect}但文件无音轨"))
        return issues
    silent = (stats["max_db"] is not None
              and stats["max_db"] <= SILENCE_MAX_DB)
    if silent:
        if want_sound:
            issues.append(_issue(
                "hard", "silent_audio",
                f"要求{expect}但音轨实际静音 (max {stats['max_db']} dB)"))
        elif expect == "any":
            issues.append(_issue(
                "advisory", "unexpected_silence",
                f"有音轨但实际静音 (max {stats['max_db']} dB), "
                "若为有意静音请声明 expect=silent"))
        return issues
    if expect == "silent":
        issues.append(_issue("advisory", "unexpected_audio",
                             "声明静音但音轨有实际声音"))
    if stats["mean_db"] is not None and stats["mean_db"] < LOW_MEAN_DB:
        issues.append(_issue("advisory", "low_volume",
                             f"平均音量偏低 (mean {stats['mean_db']} dB)"))
    if stats["max_db"] is not None and stats["max_db"] >= CLIP_MAX_DB:
        issues.append(_issue("advisory", "clipping_risk",
                             f"峰值 {stats['max_db']} dB, 有削波风险"))
    ref = expected_duration or stats["duration"]
    if ref and abs(stats["audio_duration"] - ref) > max(0.5, ref * 0.1):
        level = "hard" if want_sound else "advisory"
        issues.append(_issue(
            level, "audio_duration_mismatch",
            f"音轨时长 {stats['audio_duration']:.2f}s 与预期 {ref:.2f}s 不匹配"))
    return issues
