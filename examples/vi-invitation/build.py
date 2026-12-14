"""中文电子请帖示例 (G3): 一份简报 → 3 个方向 DesignDocument → SVG/HTML + 检查。

运行: python3 examples/vi-invitation/build.py
产物: design-{a,b,c}.json (可编辑源) / .svg / .html, report.json
含局部修改演示: 改方向 A 日期图层, 验证其余图层逐字段不变。
"""
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from vi.checks import check_document, hard_issues
from vi.render import render_html, render_svg
from vi.schemas import DesignDocument, Layer

HERE = Path(__file__).resolve().parent
BRIEF = {  # 示例简报 (虚构人物)
    "names": "林小满 & 陈一舟", "date": "2026年12月24日 星期四 16:30",
    "venue": "东方市 · 海边礼堂", "note": "诚邀您见证我们的婚礼",
}
REQUIRED = [BRIEF["names"], BRIEF["date"], BRIEF["venue"]]
SERIF = "'Noto Serif SC', serif"
SANS = "'Noto Sans SC', sans-serif"


def T(id, x, y, text, size, color, font=SERIF, weight=400, z=2):
    return Layer(id=id, type="text", x=x, y=y, text=text, font_size=size,
                 color=color, font_family=font, font_weight=weight, z=z)


def S(id, x, y, w, h, fill, kind="", z=1):
    return Layer(id=id, type="shape", x=x, y=y, w=w, h=h, fill=fill, text=kind, z=z)


def direction_a():  # 极简编辑: 奶白底, 大留白, 细线, 左对齐网格
    return DesignDocument(id="inv-a", project_id="vi-invitation",
        canvas={"w": 750, "h": 1334, "background": "#faf7f2"}, layers=[
            S("rule-top", 80, 180, 590, 2, "#b08d57"),
            T("kicker", 80, 220, "WEDDING INVITATION", 22, "#6f5f4a", SANS),
            T("names", 80, 420, BRIEF["names"], 64, "#2b2620", weight=700),
            T("note", 80, 540, BRIEF["note"], 28, "#5c5347"),
            T("date", 80, 760, BRIEF["date"], 32, "#2b2620"),
            T("venue", 80, 830, BRIEF["venue"], 28, "#5c5347"),
            S("rule-bottom", 80, 1080, 590, 2, "#b08d57"),
        ])


def direction_b():  # 时尚杂志: 深墨底, 超大刊头, 金色点缀, 非对称
    return DesignDocument(id="inv-b", project_id="vi-invitation",
        canvas={"w": 750, "h": 1334, "background": "#1c1a17"}, layers=[
            T("masthead", 60, 90, "LOVE", 150, "#f3ead9", weight=700),
            S("gold-bar", 60, 300, 180, 10, "#c9a45c"),
            T("names", 60, 560, BRIEF["names"], 58, "#f3ead9", weight=700),
            T("note", 60, 660, BRIEF["note"], 26, "#d8cbb2"),
            T("date", 60, 980, BRIEF["date"], 34, "#c9a45c", SANS, 700),
            T("venue", 60, 1050, BRIEF["venue"], 28, "#d8cbb2"),
        ])


def direction_c():  # 水彩暖调: 暖粉底, 椭圆色块, 居中排版
    return DesignDocument(id="inv-c", project_id="vi-invitation",
        canvas={"w": 750, "h": 1334, "background": "#f7e8e0"}, layers=[
            S("blob-1", 430, 60, 280, 280, "#eec9b8", "ellipse"),
            S("blob-2", 40, 980, 240, 240, "#e3d3c2", "ellipse"),
            T("kicker", 250, 300, "婚礼邀请", 30, "#9a6a52"),
            T("names", 130, 460, BRIEF["names"], 60, "#6b4232", weight=700),
            T("note", 190, 580, BRIEF["note"], 28, "#7d5546"),
            T("date", 150, 800, BRIEF["date"], 32, "#6b4232"),
            T("venue", 230, 880, BRIEF["venue"], 28, "#7d5546"),
        ])


def main():
    report = {"brief": BRIEF, "directions": {}}
    for key, doc in (("a", direction_a()), ("b", direction_b()), ("c", direction_c())):
        issues = check_document(doc, REQUIRED)
        (HERE / f"design-{key}.json").write_text(doc.to_json(), encoding="utf-8")
        (HERE / f"design-{key}.svg").write_text(render_svg(doc), encoding="utf-8")
        (HERE / f"design-{key}.html").write_text(render_html(doc, title="电子请帖"), encoding="utf-8")
        report["directions"][key] = {"issues": issues, "hard": len(hard_issues(issues))}
    # 局部修改演示: 只改方向 A 的 date 图层
    before = direction_a()
    after = copy.deepcopy(before)
    for layer in after.layers:
        if layer.id == "date":
            layer.text = "2026年12月25日 星期五 16:30"
    changed = [a.id for a, b in zip(before.layers, after.layers) if a.to_dict() != b.to_dict()]
    report["local_edit"] = {"changed_layers": changed,
                            "others_unchanged": changed == ["date"],
                            "issues_after": check_document(after, [BRIEF["names"], BRIEF["venue"]])}
    (HERE / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
