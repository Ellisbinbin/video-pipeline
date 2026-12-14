"""vp_audio: 读音预处理 + TTS 接口 (Phase3 从 vp.py 拆出)。"""
import re, subprocess
import vp_core as C

# ---------- 读音预处理 (仅用于合成, 字幕保留原文) ----------
DIGITS = "零一二三四五六七八九"
def num2zh(n):
    """非负整数中文读法 (万/亿以内基本规则)。"""
    if n == 0: return "零"
    units = ["", "十", "百", "千"]
    def section(x, top=False):
        out, zero = "", False
        for i in range(3, -1, -1):
            d = x // 10**i % 10
            if d == 0:
                if out: zero = True
            else:
                if zero: out += "零"; zero = False
                if not (i == 1 and d == 1 and top and not out):
                    out += DIGITS[d]
                out += units[i]
        return out
    parts = []
    for i, big in enumerate(["", "万", "亿"]):
        sec = n // 10000**i % 10000
        if sec: parts.append(section(sec, top=(n < 10000)) + big)
        elif parts and n // 10000**(i+1): parts.append("零")
    return "".join(reversed(parts)).replace("零零", "零").rstrip("零") or "零"
def _num_token(m):
    s = m.group(); pct = s.endswith("%"); s = s.rstrip("%")
    neg = s.startswith("-"); s = s.lstrip("-")
    if "." in s:
        ip, fp = s.split(".")
        out = num2zh(int(ip)) + "点" + "".join(DIGITS[int(c)] for c in fp)
    else:
        out = num2zh(int(s))
    if neg: out = "负" + out
    return ("百分之" + out) if pct else out
def speak_text(text, pron):
    t = text
    for k, v in pron.items(): t = t.replace(k, v)
    return re.sub(r"-?\d+(\.\d+)?%?", _num_token, t)

# ---------- TTS 接口 (可替换; 当前后端 piper-tts, 许可见 THIRD_PARTY_NOTICES.md) ----------
class PiperTTS:
    name = "piper-tts/zh_CN-huayan-medium (本地CPU, 许可见 THIRD_PARTY_NOTICES.md)"
    def __init__(self):
        from piper import PiperVoice
        self.voice = PiperVoice.load(str(C.ROOT / "models/zh_CN-huayan-medium.onnx"))
    def synth(self, text, out_wav):
        import wave
        from piper.config import SynthesisConfig
        cfg = SynthesisConfig(length_scale=1.12)  # 语速降至约270字/分 (审美B级240-280)
        with wave.open(str(out_wav), "wb") as wf:
            self.voice.synthesize_wav(text, wf, syn_config=cfg)

def wav_duration(p):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "format=duration", "-of", "csv=p=0", str(p)])
    return float(out)
