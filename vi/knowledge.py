"""知识卡加载与检索: 按领域/标签/关键词。卡片为 YAML, 一卡一文件。"""
from pathlib import Path

import yaml

from .schemas import KnowledgeCard

DEFAULT_DIR = Path(__file__).resolve().parent.parent / "knowledge" / "cards"


def load_cards(directory=None):
    cards = []
    for path in sorted(Path(directory or DEFAULT_DIR).glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        try:
            cards.append(KnowledgeCard.from_dict(data))
        except (ValueError, TypeError) as e:
            raise ValueError(f"{path.name}: {e}") from e
    ids = [c.id for c in cards]
    if len(ids) != len(set(ids)):
        raise ValueError("知识卡 id 重复")
    return cards


def search(cards, domain=None, tags=None, query=None):
    """domain 含 common 卡; tags 任一命中; query 子串匹配标题/原理/标签。"""
    out = []
    for c in cards:
        if domain and c.domain not in (domain, "common"):
            continue
        if tags and not set(tags) & set(c.tags):
            continue
        if query and query not in c.title + c.principle + " ".join(c.tags):
            continue
        out.append(c)
    return out
