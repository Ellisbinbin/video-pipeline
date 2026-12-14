"""偏好学习 (Phase 6): 记录用户二选一选择 -> 维度权重。

三态纪律 (样本数 n): n<3 insufficient 明示无数据、返回 None 不瞎推;
3<=n<10 provisional 给初步倾向但标明低置信; n>=10 supported 才算
有依据的推荐。权重用 Laplace 平滑的胜率, 样本数与置信 (与次名差距)
一并报出。领域隔离: 选择按 domain 分开统计 (如 graphic/video),
一领域的偏好不推导另一领域。记录落盘 JSON, 可审计可删除。
"""
import json
import time
from pathlib import Path

MIN_SAMPLES = 3       # insufficient 上限 (不含)
SUPPORTED_SAMPLES = 10  # supported 下限


class PreferenceStore:
    def __init__(self, path):
        self.path = Path(path)
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.data = {"version": 1, "choices": []}

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2),
                             encoding="utf-8")

    def record(self, dimension, chosen, rejected, context="", ts=None,
               domain="general"):
        """记录一次二选一: 在 domain 领域的 dimension 维度选了 chosen。"""
        if chosen == rejected:
            raise ValueError("chosen 与 rejected 不能相同")
        self.data["choices"].append({
            "domain": domain, "dimension": dimension, "chosen": chosen,
            "rejected": rejected, "context": context,
            "ts": ts if ts is not None else time.time()})
        self._save()

    def _scoped(self, dimension, domain):
        # 旧记录无 domain 字段, 归 general
        return [c for c in self.data["choices"]
                if c["dimension"] == dimension
                and c.get("domain", "general") == domain]

    def _tally(self, dimension, domain="general"):
        wins, losses = {}, {}
        for c in self._scoped(dimension, domain):
            wins[c["chosen"]] = wins.get(c["chosen"], 0) + 1
            losses[c["rejected"]] = losses.get(c["rejected"], 0) + 1
        return wins, losses

    def weights(self, dimension, domain="general"):
        """{option: {weight, wins, losses}}, weight = 平滑胜率 (w+1)/(w+l+2)。"""
        wins, losses = self._tally(dimension, domain)
        out = {}
        for opt in set(wins) | set(losses):
            w, l = wins.get(opt, 0), losses.get(opt, 0)
            out[opt] = {"weight": round((w + 1) / (w + l + 2), 3),
                        "wins": w, "losses": l}
        return out

    def samples(self, dimension, domain="general"):
        return len(self._scoped(dimension, domain))

    def recommend(self, dimension, options, domain="general"):
        """在 options 中推荐。三态: insufficient/provisional/supported。"""
        n = self.samples(dimension, domain)
        if n < MIN_SAMPLES:
            return {"status": "insufficient", "recommendation": None,
                    "samples": n, "domain": domain,
                    "message": f"{domain}/{dimension} 仅 {n} 条选择记录"
                               f"(<{MIN_SAMPLES}), 无足够数据, 不做推荐"}
        w = self.weights(dimension, domain)
        ranked = sorted(options, key=lambda o: w.get(o, {}).get("weight", 0.5),
                        reverse=True)
        top = ranked[0]
        top_w = w.get(top, {}).get("weight", 0.5)
        second_w = w.get(ranked[1], {}).get("weight", 0.5) if len(ranked) > 1 else 0.5
        status = "supported" if n >= SUPPORTED_SAMPLES else "provisional"
        return {"status": status, "recommendation": top, "samples": n,
                "domain": domain, "weight": top_w,
                "margin": round(top_w - second_w, 3),
                "message": ("样本充足, 推荐有依据" if status == "supported"
                            else f"仅 {n} 条样本, 初步倾向, 置信度低"),
                "weights": {o: w.get(o, {"weight": 0.5, "wins": 0, "losses": 0})
                            for o in options}}

    def summary(self):
        out = {}
        for c in self.data["choices"]:
            domain = c.get("domain", "general")
            dim = c["dimension"]
            out.setdefault(domain, {})[dim] = {
                "samples": self.samples(dim, domain),
                "weights": self.weights(dim, domain)}
        return out
