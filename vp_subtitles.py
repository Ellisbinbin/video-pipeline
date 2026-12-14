"""vp_subtitles: 字幕切分 (Phase3 从 vp.py 拆出)。"""
import re

# ---------- 字幕切分: 语义断句, 每行<=14字, <=2行 ----------
def subtitle_cues(text):
    parts = [p for p in re.split(r"(?<=[，。；：！？、])", text) if p.strip()]
    cues = []
    for p in parts:
        p = p.strip("，。；：、")
        while len(p) > 28:
            cues.append(p[:28]); p = p[28:]
        if p: cues.append(p)
    return cues or [text]
def wrap14(s):
    return [s[i:i+14] for i in range(0, len(s), 14)][:2]

def cue_timeline(text, speech_dur, start=0.0):
    """基于实际语音时长的字幕时间轴: cue 按段长比例分配到 [start, start+speech_dur]。
    返回 [(cue, t0, t1)]; 首尾与语音区间严丝合缝, 句间停顿不含 cue。"""
    cues = subtitle_cues(text)
    tot = sum(len(c) for c in cues) or 1
    out, acc = [], start
    for i, cu in enumerate(cues):
        end = start + speech_dur if i == len(cues) - 1 else acc + speech_dur * len(cu) / tot
        out.append((cu, acc, end)); acc = end
    return out

def cue_at(text, speech_dur, t):
    """t 时刻应显示的 cue (t 超出语音区间时停留在最后一 cue, 即句间停顿)。"""
    tl = cue_timeline(text, speech_dur)
    for cu, t0, t1 in tl:
        if t < t1: return cu
    return tl[-1][0]
