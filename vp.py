#!/usr/bin/env python3
"""video-pipeline: 讲稿单一真源 -> 逐句配音/画面/字幕 -> 局部返工 -> 合成+QA。

Phase3 模块化: 渲染 vp_render / 音频 vp_audio / 字幕 vp_subtitles /
缓存 vp_cache / 校验 vp_validate / 共享状态 vp_core; 本文件保留
build/qa/directions 与 CLI, 并兼容转发旧的 vp.<名字> 访问 (legacy_content 依赖)。
默认竖屏 1080x1920。文字全部程序化排版 (PIL + Noto Sans CJK SC)。
"""
import argparse, json, os, re, subprocess, sys, time
from pathlib import Path

import vp_core as C
from vp_core import ROOT, yaml, font, hex2rgb, blend, contrast, GENERIC_TYPES, legacy_types
from vp_audio import num2zh, speak_text, PiperTTS, wav_duration
from vp_subtitles import subtitle_cues, wrap14, cue_timeline
from vp_render import (Canvas, draw_header, draw_scene, draw_subtitle,
                       draw_sentence, draw_sentence_fx, draw_sentence_fx2,
                       draw_scene_fx2, render_segment, slam, chip,
                       dashed_ellipse, draw_person, clamp01, seg, ease,
                       ease_out_back, lerp, RED)
from vp_validate import validate_script
import vp_review
from vp_cache import (sent_hash, audio_fingerprint, video_fingerprint, probe_ok)

def __getattr__(name):
    # 兼容转发动态状态: vp.W / vp.H / vp.FPS / vp.SAFE / vp.FONT_B / vp.FONT_R / vp.THEMES
    if name in ("W", "H", "FPS", "SAFE", "FONT_B", "FONT_R", "THEMES", "SC_INDEX"):
        return getattr(C, name)
    raise AttributeError(f"module 'vp' has no attribute {name!r}")

def build(proj, force=False, fx=None, fx2=None):
    t_start = time.time()
    proj = Path(proj)
    doc = validate_script(yaml.safe_load((proj / "script.yaml").read_text(encoding="utf-8")))
    meta, sents = doc["meta"], doc["sentences"]
    C.apply_output(meta); C.resolve_fonts(meta)
    if fx is None: fx = bool(meta.get("fx", False))
    if fx2 is None: fx2 = bool(meta.get("fx2", False))
    if fx and fx2:
        raise ValueError("fx 与 fx2 不能同时开启 (互斥): 请只保留一种动效模式")
    miss = missing_required_assets(doc, proj)
    if miss:
        raise ValueError(f"必需素材缺失, build 拦截 (人工准备后填 assets.path): {miss}")
    legacy_used = sorted({s.get("visual", {}).get("type") for s in sents} & legacy_types())
    if legacy_used:
        print(f"Legacy 警告: 本项目使用遗留题材分镜 {legacy_used}, 由 legacy_content 兼容渲染。")
    theme_name, theme = C.resolve_theme(meta)
    pron = json.loads((C.ROOT / "pronunciation.json").read_text(encoding="utf-8"))
    cache = proj / ".cache"; cache.mkdir(exist_ok=True)
    out = proj / "out"; out.mkdir(exist_ok=True)
    tts = None; rebuilt, reused, assets = [], [], []
    seg_files, wav_files, durs, speech_durs, hashes, synth_sec = [], [], [], [], [], {}
    # 第一遍: 配音 (音频指纹独立; 只改画面不重 TTS)
    for idx, sent in enumerate(sents):
        ah = audio_fingerprint(sent, pron)
        wav = cache / f"{sent['id']}-a{ah}.wav"
        wav_files.append(wav); hashes.append({"audio": ah})
        if force or not probe_ok(wav, "audio"):
            t0 = time.time()
            if tts is None: tts = PiperTTS()
            tmp = wav.with_suffix(".tmp.wav")
            tts.synth(speak_text(sent["text"], pron), tmp)
            os.replace(tmp, wav)
            synth_sec[sent["id"]] = time.time() - t0
        sd = wav_duration(wav); speech_durs.append(sd)
        durs.append(sd + C.PAUSE_SEC)  # 句间停顿
    # 第二遍: 画面片段 (视频指纹独立)
    for idx, sent in enumerate(sents):
        vh = video_fingerprint(sent, meta, theme_name, idx, len(sents), durs[idx], fx, fx2,
                               sents[idx+1] if idx+1 < len(sents) else None,
                               durs[idx+1] if idx+1 < len(sents) else None)
        hashes[idx]["video"] = vh
        seg = cache / f"{sent['id']}-v{vh}.mp4"; seg_files.append(seg)
        if force or not probe_ok(seg, "video"):
            t0 = time.time()
            tmp = seg.with_suffix(".tmp.mp4")
            render_segment(theme, meta, sent, durs[idx], idx, len(sents), tmp, fx=fx, fx2=fx2,
                           next_sent=sents[idx+1] if idx+1 < len(sents) else None,
                           next_dur=durs[idx+1] if idx+1 < len(sents) else None)
            os.replace(tmp, seg)
            rebuilt.append({"id": sent["id"], "hash": vh,
                            "sec": round(synth_sec.get(sent["id"], 0) + time.time()-t0, 2)})
        else:
            reused.append(sent["id"])
        assets.append({"id": sent["id"], "hash": vh, "audio_hash": hashes[idx]["audio"],
                       "source": sent.get("source", ""), "status": sent.get("status", ""),
                       "tts": PiperTTS.name, "gen_attempts": 1, "cost_cny": 0})
    # 合成: 视频 concat + 音频 concat(补停顿) + loudnorm -14 LUFS
    vlist = cache / "vlist.txt"; vlist.write_text("".join(f"file '{p.resolve()}'\n" for p in seg_files))
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
        "-i", str(vlist), "-c", "copy", str(cache / "video.mp4")])
    inputs, filt = [], []
    for i, (wv, dur) in enumerate(zip(wav_files, durs)):
        inputs += ["-i", str(wv)]
        filt.append(f"[{i}:a]apad=whole_dur={dur:.3f}[a{i}]")
    filt.append("".join(f"[a{i}]" for i in range(len(wav_files))) +
                f"concat=n={len(wav_files)}:v=0:a=1[aout]")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex",
        ";".join(filt), "-map", "[aout]", "-c:a", "pcm_s16le", str(cache / "audio_raw.wav")])
    # 两遍 loudnorm: 先测后调 (单遍实测偏差可达1.1LU)
    meas = subprocess.run(["ffmpeg", "-i", str(cache / "audio_raw.wav"), "-af",
        "loudnorm=I=-14:TP=-1:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True).stderr
    m = json.loads(re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", meas).group())
    ln = (f"loudnorm=I=-14:TP=-1:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
          f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
          f":offset={m['target_offset']}:linear=true")
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", str(cache / "audio_raw.wav"),
        "-af", ln, "-c:a", "aac", "-b:a", "192k", str(cache / "audio.m4a")])
    final = out / "final.mp4"
    subprocess.check_call(["ffmpeg", "-y", "-v", "error", "-i", str(cache / "video.mp4"),
        "-i", str(cache / "audio.m4a"), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
        "-c:a", "copy", "-movflags", "+faststart", str(final)])
    # SRT (讲稿直出)
    def ts(x): return f"{int(x//3600):02d}:{int(x%3600//60):02d}:{x%60:06.3f}".replace(".", ",")
    srt, tcur = [], 0.0
    for sent, dur, sd in zip(sents, durs, speech_durs):
        for cu, t0, t1 in cue_timeline(sent["text"], sd, tcur):
            srt.append(f"{len(srt)+1}\n{ts(t0)} --> {ts(t1)}\n" + "\n".join(wrap14(cu)) + "\n")
        tcur += dur
    (out / "subtitles.srt").write_text("\n".join(srt), encoding="utf-8")
    (out / "assets.json").write_text(json.dumps(
        {"theme": theme_name, "fx": fx, "fx2": fx2, "sentences": assets}, ensure_ascii=False, indent=1), encoding="utf-8")
    log = {"time": time.strftime("%F %T"), "rebuilt": rebuilt, "reused": reused,
           "total_sec": round(time.time()-t_start, 2), "duration_sec": round(sum(durs), 2)}
    with open(out / "changelog.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(log, ensure_ascii=False) + "\n")
    print(json.dumps(log, ensure_ascii=False, indent=1))
    print("成片:", final)
    C.reset_output()
    return log

def unreviewed_ids(doc):
    """未通过人工审核的句 id: 只有 status=已通过 (旧名已核兼容) 才算通过;
    待审核/已修改/重新审核/缺失/其他值一律拦截, 未审核不能绕过 qa。"""
    return [s["id"] for s in doc["sentences"]
            if s.get("status") not in ("已通过", "已核")]

def missing_required_assets(doc, proj):
    """必需素材缺失清单 [(句id, 描述)]: required 且无 path 或文件不存在。
    旧项目 assets 无 required 字段时按可选处理 (兼容)。"""
    out = []
    for s in doc["sentences"]:
        for a in s.get("assets", []) or []:
            if not a.get("required"):
                continue
            path = a.get("path", "")
            if not path or not (Path(proj) / path).exists():
                out.append((s["id"], a.get("description", "")))
    return out

def qa(proj):
    proj = Path(proj); final = proj / "out/final.mp4"
    doc = validate_script(yaml.safe_load((proj / "script.yaml").read_text(encoding="utf-8")))
    _, theme = C.resolve_theme(doc["meta"])
    C.resolve_fonts(doc["meta"])
    checks = []
    probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams",
        "-show_format", "-of", "json", str(final)]))
    vs = next(s for s in probe["streams"] if s["codec_type"] == "video")
    checks.append(("编码 yuv420p 标准范围 (小米可播)", vs["pix_fmt"] == "yuv420p", vs["pix_fmt"]))
    ew, eh, _ = C.output_spec(doc["meta"])
    checks.append((f"分辨率 {ew}x{eh} (meta.output)", (vs["width"], vs["height"]) == (ew, eh),
                   f"{vs['width']}x{vs['height']}"))
    ln = subprocess.run(["ffmpeg", "-i", str(final), "-af", "loudnorm=print_format=json",
        "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.search(r'"input_i"\s*:\s*"(-?[\d.]+)"', ln)
    lufs = float(m.group(1)) if m else None
    checks.append(("响度 -14±1 LUFS (惯例)", lufs is not None and abs(lufs+14) <= 1, f"{lufs} LUFS"))
    for fg, bg, need in [("ink", "bg", 4.5), ("muted", "bg", 4.5), ("accent", "bg", 3.0)]:
        r = contrast(theme[fg], theme[bg])
        checks.append((f"对比度 {fg}/{bg} ≥{need}:1 (WCAG A级)", r >= need, f"{r:.2f}:1"))
    checks.append(("字体简体字面", "SC" in C.font(C.FONT_B, 40).getname()[0], C.font(C.FONT_B, 40).getname()[0]))
    bad = unreviewed_ids(doc)
    checks.append(("审核通过 (仅已通过/已核)", not bad, f"未审核: {bad or '无'}"))
    log_problems = vp_review.review_log_problems(doc, proj)
    checks.append(("审核转换日志合法 (导演项目)", not log_problems,
                   "; ".join(log_problems) if log_problems else
                   ("日志重放一致" if vp_review.is_director_project(doc, proj)
                    else "旧项目无日志, 按最终状态兼容")))
    miss = missing_required_assets(doc, proj)
    checks.append(("必需素材齐备", not miss, f"缺失: {miss or '无'}"))
    ok = True
    for name, passed, detail in checks:
        print(("PASS " if passed else "FAIL ") + name + f"  [{detail}]"); ok &= passed
    print("提醒: 发布时须主动声明 AI 合成内容 (配音为 AI 合成), 不得删除平台标识。")
    print("QA:", "全部通过" if ok else "有未通过项")
    C.reset_output()
    return ok

def directions(proj, outdir):
    """主题方向样张: 内部中性预览数据, 不依赖项目含 compare 句。"""
    proj = Path(proj); outdir = Path(outdir); outdir.mkdir(parents=True, exist_ok=True)
    doc = validate_script(yaml.safe_load((proj / "script.yaml").read_text(encoding="utf-8")))
    C.apply_output(doc["meta"]); C.resolve_fonts(doc["meta"])
    meta = {"series": doc["meta"].get("series", "主题预览")}
    sent = {"id": "PREVIEW", "text": "主题方向预览。",
            "visual": {"type": "compare", "heading": "主题方向预览",
                       "left": {"label": "方案甲", "items": ["条目一", "条目二"]},
                       "right": {"label": "方案乙", "items": ["条目一", "条目二"]}}}
    for name, theme in C.THEMES.items():
        img = draw_sentence(theme, meta, sent, 3.0, 6.0, 0, 1)
        p = outdir / f"方向{name}.png"; img.save(p); print(p)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("proj"); b.add_argument("--force", action="store_true"); b.add_argument("--fx", action="store_true", help="动画特效模式 (默认关; 或 script meta fx:true)"); b.add_argument("--fx2", action="store_true", help="强特效视觉演示模式 (默认关; 或 script meta fx2:true)")
    q = sub.add_parser("qa"); q.add_argument("proj")
    d = sub.add_parser("directions"); d.add_argument("proj"); d.add_argument("outdir")
    dr = sub.add_parser("direct", help="导演方案 plan.yaml -> script.yaml + 审核清单 (不自动渲染)")
    dr.add_argument("plan"); dr.add_argument("outdir", nargs="?", default=None)
    dr.add_argument("--check", action="store_true", help="只校验转换, 不写文件")
    rv = sub.add_parser("review", help="受控审核操作 (唯一能改审核状态的入口, 写转换日志)")
    rv.add_argument("proj")
    g = rv.add_mutually_exclusive_group(required=True)
    g.add_argument("--approve", action="store_true", help="通过 (待审核/重新审核 -> 已通过)")
    g.add_argument("--reject", action="store_true", help="打回 (待审核/重新审核 -> 已修改)")
    g.add_argument("--modified", action="store_true", help="标记已修改 (已通过/重新审核 -> 已修改)")
    g.add_argument("--rereview", action="store_true", help="提交复审 (已修改/已通过 -> 重新审核)")
    rv.add_argument("--shot", action="append", default=None, help="只操作指定镜头 id (可重复); 缺省全部")
    a = ap.parse_args()
    if a.cmd == "build": build(a.proj, a.force, fx=True if a.fx else None, fx2=True if a.fx2 else None)
    elif a.cmd == "qa": sys.exit(0 if qa(a.proj) else 1)
    elif a.cmd == "directions": directions(a.proj, a.outdir)
    elif a.cmd == "direct":
        import director
        if not a.check and not a.outdir:
            ap.error("direct 需要输出项目目录 (或加 --check 只校验)")
        _, checklist = director.direct(a.plan, a.outdir, check_only=a.check)
        print(checklist)
        print("校验+转换通过 (未写文件)" if a.check else
              f"已生成 {a.outdir}/script.yaml 与 REVIEW.md; 审核后手动 build")
    elif a.cmd == "review":
        action = ("approve" if a.approve else "reject" if a.reject
                  else "modified" if a.modified else "rereview")
        entries = vp_review.review(a.proj, action, shot_ids=a.shot)
        for e in entries:
            print(f"{e['shot_id']}: {e['from']} -> {e['to']} ({e['action']} {e['time']})")
