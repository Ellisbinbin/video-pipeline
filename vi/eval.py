"""检索评测: eval/cases.yaml 逐例跑 search(), 算命中率。非审美判定评测。"""
from pathlib import Path
import yaml
from .knowledge import load_cards, search

CASES = Path(__file__).resolve().parent.parent / "eval" / "cases.yaml"

def run_eval(cases_path=None, cards=None):
    data = yaml.safe_load(Path(cases_path or CASES).read_text(encoding="utf-8"))
    cards = cards if cards is not None else load_cards()
    by_id = {c.id: c for c in cards}
    rows = []
    for case in data["cases"]:
        got = {c.id for c in search(cards, domain=case.get("domain"), query=case.get("query"))}
        expect = set(case["expect_cards"])
        hit = expect <= got
        rule_ok = all(by_id[i].rule_type == case["expect_rule_type"] for i in expect if i in by_id) \
            if len(expect) == 1 else None  # 多卡期望时判定类型不单一, 不计
        rows.append({**case, "got": sorted(got), "hit": hit, "rule_ok": rule_ok})
    n = len(rows)
    hits = sum(r["hit"] for r in rows)
    rule_rows = [r for r in rows if r["rule_ok"] is not None]
    return {"total": n, "hits": hits, "hit_rate": hits / n if n else 0,
            "rule_total": len(rule_rows),
            "rule_hits": sum(r["rule_ok"] for r in rule_rows),
            "rows": rows}

def report_md(res):
    lines = [f"案例 {res['total']}, 检索命中 {res['hits']}, 命中率 {res['hit_rate']:.0%}; "
             f"判定类型一致 {res['rule_hits']}/{res['rule_total']} (单卡期望案例)。", "",
             "| id | kind | 场景 | 期望卡 | 命中 |", "|---|---|---|---|---|"]
    for r in res["rows"]:
        lines.append(f"| {r['id']} | {r['kind']} | {r['scene']} | {','.join(r['expect_cards'])} | {'✓' if r['hit'] else '✗'} |")
    return "\n".join(lines)

# --- 语义评测 (G2 整改 R5): CJK 二元组分词 + TF-IDF 重叠打分 ---
# 问题为同义改写且不含期望卡标签原词; 如实报告 top1/top3 命中, 不刷分。
import math, re
from collections import Counter

SEMANTIC_CASES = Path(__file__).resolve().parent.parent / "eval" / "semantic_cases.yaml"

def tokenize(text):
    text = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", " ", text)
    toks = []
    for seg in text.split():
        if re.fullmatch(r"[0-9a-zA-Z]+", seg):
            toks.append(seg.lower())
        else:  # CJK 串切二元组 (单字串保留单字)
            toks += [seg[i:i+2] for i in range(len(seg) - 1)] or [seg]
    return toks

def _card_text(c):
    return " ".join([c.title, c.principle, c.applies_when, c.check,
                     " ".join(c.defects), " ".join(c.fixes), c.exceptions])

def semantic_rank(cards, query):
    """返回 [(card_id, score)] 按 TF-IDF 余弦降序。卡文本不含 tags, 防标签泄漏。"""
    docs = [Counter(tokenize(_card_text(c))) for c in cards]
    df = Counter()
    for d in docs:
        df.update(d.keys())
    n = len(docs)
    idf = {t: math.log((n + 1) / (df[t] + 1)) + 1 for t in df}
    q = Counter(tokenize(query))
    qv = {t: c * idf.get(t, math.log(n + 1) + 1) for t, c in q.items()}
    qn = math.sqrt(sum(v * v for v in qv.values())) or 1.0
    scored = []
    for c, d in zip(cards, docs):
        dot = sum(qv[t] * d.get(t, 0) * idf.get(t, 0) for t in qv)
        dn = math.sqrt(sum((cnt * idf[t]) ** 2 for t, cnt in d.items())) or 1.0
        scored.append((c.id, dot / (qn * dn)))
    return sorted(scored, key=lambda x: -x[1])

def run_semantic_eval(cases_path=None, cards=None):
    data = yaml.safe_load(Path(cases_path or SEMANTIC_CASES).read_text(encoding="utf-8"))
    cards = cards if cards is not None else load_cards()
    rows = []
    for case in data["cases"]:
        ranked = semantic_rank(cards, case["query"])
        top = [cid for cid, _ in ranked]
        expect = set(case["expect_cards"])
        rows.append({**case, "top3": top[:3],
                     "top1_hit": bool(expect & set(top[:1])),
                     "top3_hit": bool(expect & set(top[:3]))})
    n = len(rows)
    return {"total": n,
            "top1_hits": sum(r["top1_hit"] for r in rows),
            "top3_hits": sum(r["top3_hit"] for r in rows),
            "top1_rate": sum(r["top1_hit"] for r in rows) / n if n else 0,
            "top3_rate": sum(r["top3_hit"] for r in rows) / n if n else 0,
            "rows": rows}

def semantic_report_md(res):
    lines = [f"语义案例 {res['total']}, top1 命中 {res['top1_hits']} ({res['top1_rate']:.0%}), "
             f"top3 命中 {res['top3_hits']} ({res['top3_rate']:.0%})。", "",
             "| id | 问题 | 期望卡 | top3 | top1 |", "|---|---|---|---|---|"]
    for r in res["rows"]:
        lines.append(f"| {r['id']} | {r['query']} | {','.join(r['expect_cards'])} "
                     f"| {','.join(r['top3'])} | {'✓' if r['top1_hit'] else '✗'} |")
    return "\n".join(lines)

def failure_analysis(res):
    """F5 失败分类: 近义竞争=top1错但top3含期望; 错误命中=top3亦无期望;
    无答案误命中=期望为空仍返回top1 (现集无此类题, 机制无阈值必然返回)。"""
    cats = {"近义竞争": [], "错误命中": [], "无答案误命中": []}
    for r in res["rows"]:
        if not r["expect_cards"]:
            cats["无答案误命中"].append(r["id"])
        elif not r["top1_hit"] and r["top3_hit"]:
            cats["近义竞争"].append(r["id"])
        elif not r["top3_hit"]:
            cats["错误命中"].append(r["id"])
    return cats

def failure_report_md(res):
    cats = failure_analysis(res)
    lines = ["", "失败分析 (F5):", "", "| 类别 | 题数 | 题号 |", "|---|---|---|"]
    for k, ids in cats.items():
        lines.append(f"| {k} | {len(ids)} | {','.join(ids) or '—'} |")
    return "\n".join(lines)

if __name__ == "__main__":
    import sys
    if "--semantic" in sys.argv:
        r = run_semantic_eval(); print(semantic_report_md(r)); print(failure_report_md(r))
    else:
        print(report_md(run_eval()))

