"""五模块接口契约 (G1-04): 函数签名 + 版本 + 实现状态。

模块间只经契约通信。未实现模块的入口显式抛 NotImplementedError,
不得静默返回假结果冒充能力 (导演层/素材链路同此纪律)。
"""
from dataclasses import dataclass

CONTRACT_VERSION = 1


@dataclass(frozen=True)
class Contract:
    module: str
    version: int
    input: str    # 输入类型说明
    output: str   # 输出类型说明
    implemented: bool
    entry: str    # 入口函数名


CONTRACTS = {
    c.module: c for c in [
        Contract("vision_understanding", CONTRACT_VERSION,
                 "Asset", "结构化观察 dict (OCR/布局/构图/光影)", False,
                 "understand"),
        Contract("knowledge_retrieval", CONTRACT_VERSION,
                 "domain/tags/query", "list[KnowledgeCard]", True,
                 "retrieve_knowledge"),
        Contract("creative_planning", CONTRACT_VERSION,
                 "CreativeBrief", "list[DesignDocument] 草案", False,
                 "plan_designs"),
        Contract("production_adapter", CONTRACT_VERSION,
                 "DesignDocument", "Asset (渲染产物)", False,
                 "render"),
        Contract("quality_review", CONTRACT_VERSION,
                 "Version + DesignDocument", "Review", False,
                 "review"),
    ]
}


def _not_implemented(module):
    raise NotImplementedError(
        f"{module} 契约 v{CONTRACT_VERSION} 已定义, 实现未落地")


def understand(asset):
    """视觉理解: Asset -> 结构化观察。未实现 (Phase 3+)。"""
    _not_implemented("vision_understanding")


def retrieve_knowledge(domain=None, tags=None, query=None, cards=None):
    """知识检索: 领域/标签/关键词 -> list[KnowledgeCard]。已实现。"""
    from .knowledge import load_cards, search
    return search(cards if cards is not None else load_cards(),
                  domain=domain, tags=tags, query=query)


def plan_designs(brief):
    """创作规划: CreativeBrief -> list[DesignDocument]。未实现 (Phase 2)。"""
    _not_implemented("creative_planning")


def render(document):
    """生产适配: DesignDocument -> Asset。未实现 (Phase 2)。"""
    _not_implemented("production_adapter")


def review(version, document=None):
    """质量审核: Version -> Review。未实现 (检查器 Phase 2+)。"""
    _not_implemented("quality_review")
