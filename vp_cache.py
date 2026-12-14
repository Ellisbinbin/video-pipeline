"""vp_cache: 音/视频双指纹缓存与完整性校验 (Phase3 从 vp.py 拆出;
架构与 Phase2 一致, 仅迁移位置)。"""
import hashlib, json, subprocess
from pathlib import Path
import vp_core as C
from vp_audio import PiperTTS, speak_text

def sent_hash(sent, theme_name, pron, fx=False, fx2=False):
    payload = {"s": sent, "theme": theme_name, "pron": pron, "v": 2}
    if fx: payload["fx"] = True  # 仅 FX 时入哈希, 保 v1 缓存不变
    if fx2: payload["fx2"] = 2
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False,
                         sort_keys=True).encode()).hexdigest()[:16]


def _fp(payload):
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False,
                         sort_keys=True, default=str).encode()).hexdigest()[:16]
def _file_sig(p):
    p = Path(p)
    if not p.exists(): return "missing"
    st = p.stat(); return f"{st.st_size}:{int(st.st_mtime)}"
def _renderer_sig():
    return _fp({"v": C.RENDERER_VERSION,
                "vp": _file_sig(C.ROOT / 'vp.py'),
                "legacy": _file_sig(C.ROOT / "legacy_content.py")})
def audio_fingerprint(sent, pron):
    """音频指纹: 旁白读音文本 + 读音词典 + TTS 模型/参数。只改画面不失效。"""
    return _fp({"speak": speak_text(sent["text"], pron), "pron": pron,
                "tts": PiperTTS.name, "model": _file_sig(C.ROOT / "models/zh_CN-huayan-medium.onnx"),
                "length_scale": 1.12, "v": 2})
def video_fingerprint(sent, meta, theme_name, idx, total, dur, fx, fx2, next_sent, next_dur):
    """视频指纹: visual/字幕文本/主题/字体/series/句序/总句数/规格/FX/转场依赖/音频时长/渲染器。"""
    trans = None
    if fx and next_sent is not None:
        trans = {"visual": next_sent.get("visual"), "text": next_sent.get("text"),
                 "dur": round(next_dur, 3) if next_dur else None}
    return _fp({"visual": sent.get("visual"), "text": sent.get("text"),
                "theme": theme_name, "font": [_file_sig(C.FONT_B), _file_sig(C.FONT_R)],
                "series": meta.get("series", ""), "idx": idx, "total": total,
                "size": [C.W, C.H], "fps": C.FPS, "fx": bool(fx), "fx2": bool(fx2),
                "trans": trans, "dur": round(dur, 3), "renderer": _renderer_sig(), "v": 2})
def probe_ok(p, kind):
    """缓存完整性: 文件存在且 ffprobe 能读出时长 (视频另查视频流)。"""
    p = Path(p)
    if not p.exists() or p.stat().st_size == 0: return False
    try:
        out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
            "format=duration", "-show_entries", "stream=codec_type",
            "-of", "json", str(p)], timeout=30)
        info = json.loads(out)
        if float(info["format"]["duration"]) <= 0: return False
        if kind == "video" and not any(s.get("codec_type") == "video"
                                       for s in info.get("streams", [])): return False
        return True
    except Exception:
        return False
