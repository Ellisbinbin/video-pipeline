"""Visual Intelligence 统一数据模型 (G1)。

原则: 统一数据结构, 不统一评价标准。各领域 (平面/摄影/视频/动态)
共享 CreativeBrief/Project/Asset/Version/Review 与 Design IR,
但评价规则按领域分开 (见 docs/visual-intelligence/G1_ARCHITECTURE.md)。
所有实体带 schema_version, 可 JSON 导入导出往返。
"""
import json
from dataclasses import asdict, dataclass, field, fields

SCHEMA_VERSION = 1
DOMAINS = ("graphic", "photo", "video", "motion")
VERDICTS = ("pass", "conditional", "fail", "blocked")


def _check(obj, required, enums=None):
    for name in required:
        v = getattr(obj, name)
        if not isinstance(v, str) or not v.strip():
            raise ValueError(f"{type(obj).__name__}.{name} 必填且须为非空字符串")
    if not isinstance(obj.schema_version, int) or isinstance(obj.schema_version, bool):
        raise ValueError("schema_version 须为整数")
    if obj.schema_version != SCHEMA_VERSION:
        raise ValueError(f"schema_version 须为 {SCHEMA_VERSION}, 得 {obj.schema_version}")
    for name, allowed in (enums or {}).items():
        if getattr(obj, name) not in allowed:
            raise ValueError(f"{type(obj).__name__}.{name} 须在 {allowed} 内")


def _from_dict(cls, data):
    if not isinstance(data, dict):
        raise ValueError(f"{cls.__name__} 需要 dict")
    known = {f.name for f in fields(cls)}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"{cls.__name__} 未知字段: {sorted(unknown)}")
    return cls(**data)


def _check_lists(obj, names):
    for name in names:
        v = getattr(obj, name)
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise ValueError(f"{type(obj).__name__}.{name} 须为字符串列表")


class _Entity:
    def to_dict(self):
        return asdict(self)

    def to_json(self):
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_dict(cls, data):
        obj = _from_dict(cls, data)
        obj.validate()
        return obj

    @classmethod
    def from_json(cls, text):
        return cls.from_dict(json.loads(text))


@dataclass
class CreativeBrief(_Entity):
    id: str
    title: str
    domain: str
    purpose: str
    audience: str = ""
    style: str = ""
    constraints: list = field(default_factory=list)
    deliverables: list = field(default_factory=list)
    schema_version: int = SCHEMA_VERSION

    def validate(self):
        _check(self, ["id", "title", "domain", "purpose"], {"domain": DOMAINS})
        _check_lists(self, ["constraints", "deliverables"])
        return self


@dataclass
class Project(_Entity):
    id: str
    name: str
    brief_id: str
    status: str = "draft"
    asset_ids: list = field(default_factory=list)
    version_ids: list = field(default_factory=list)
    created_at: str = ""
    schema_version: int = SCHEMA_VERSION

    def validate(self):
        _check(self, ["id", "name", "brief_id"],
               {"status": ("draft", "active", "archived")})
        _check_lists(self, ["asset_ids", "version_ids"])
        return self


@dataclass
class Asset(_Entity):
    id: str
    kind: str
    uri: str
    source: str = ""       # 来源: 自制/授权库/生成模型名等
    license: str = ""      # 许可: 未知须显式写 unknown, 不得留空冒充
    checksum: str = ""
    schema_version: int = SCHEMA_VERSION

    def validate(self):
        _check(self, ["id", "kind", "uri", "license"],
               {"kind": ("image", "video", "audio", "font", "text", "other")})
        return self


@dataclass
class Version(_Entity):
    id: str
    project_id: str
    label: str
    parent_id: str = ""
    document_ref: str = ""  # DesignDocument id 或文件路径
    note: str = ""
    created_at: str = ""
    schema_version: int = SCHEMA_VERSION

    def validate(self):
        _check(self, ["id", "project_id", "label"])
        return self


@dataclass
class Review(_Entity):
    id: str
    target_id: str         # 被审 Version/Asset/DesignDocument id
    reviewer: str          # 人或模型名; 模型自评不得作为最终裁决
    verdict: str
    findings: list = field(default_factory=list)
    created_at: str = ""
    schema_version: int = SCHEMA_VERSION

    def validate(self):
        _check(self, ["id", "target_id", "reviewer", "verdict"],
               {"verdict": VERDICTS})
        _check_lists(self, ["findings"])
        return self


@dataclass
class Layer(_Entity):
    id: str
    type: str              # text/image/shape/group
    x: float = 0
    y: float = 0
    w: float = 0
    h: float = 0
    z: int = 0
    opacity: float = 1.0
    text: str = ""
    font_family: str = ""
    font_size: float = 0
    font_weight: int = 400
    color: str = ""
    fill: str = ""
    asset_id: str = ""
    parent_id: str = ""    # 父图层 id (须为 group), 空=顶层
    schema_version: int = SCHEMA_VERSION

    def validate(self):
        _check(self, ["id", "type"],
               {"type": ("text", "image", "shape", "group")})
        for name in ("x", "y", "w", "h", "font_size", "opacity"):
            v = getattr(self, name)
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise ValueError(f"Layer.{name} 须为数值")
        if self.w < 0 or self.h < 0:
            raise ValueError("Layer.w/h 尺寸须为正 (0=未指定, 不得为负)")
        if self.font_size < 0:
            raise ValueError("Layer.font_size 须为正")
        if not isinstance(self.z, int) or isinstance(self.z, bool):
            raise ValueError("Layer.z 须为整数")
        if self.parent_id == self.id:
            raise ValueError("Layer.parent_id 不得指向自身")
        if not 0 <= self.opacity <= 1:
            raise ValueError("Layer.opacity 须在 0-1")
        if self.type == "text" and not self.text.strip():
            raise ValueError("Layer.text 文本图层必填")
        if self.type == "image" and not self.asset_id:
            raise ValueError("Layer.asset_id 图片图层必填")
        return self


@dataclass
class DesignDocument(_Entity):
    """Design IR: 可编辑设计中间格式, 渲染为 SVG/HTML/CSS, 不只出 PNG。"""
    id: str
    project_id: str
    canvas: dict = field(default_factory=dict)  # {w,h,unit,background}
    layers: list = field(default_factory=list)  # list[Layer] 或 dict
    schema_version: int = SCHEMA_VERSION

    def validate(self):
        _check(self, ["id", "project_id"])
        if not isinstance(self.canvas, dict):
            raise ValueError("DesignDocument.canvas 须为 dict")
        for k in ("w", "h"):
            if not isinstance(self.canvas.get(k), (int, float)) or self.canvas[k] <= 0:
                raise ValueError(f"DesignDocument.canvas.{k} 须为正数")
        if not isinstance(self.canvas, dict):
            raise ValueError("DesignDocument.canvas 须为 dict")
        layers = [l if isinstance(l, Layer) else Layer.from_dict(l)
                  for l in self.layers]
        by_id = {}
        for layer in layers:
            layer.validate()
            if layer.id in by_id:
                raise ValueError(f"图层 id 重复: {layer.id}")
            by_id[layer.id] = layer
        for layer in layers:
            if layer.parent_id:
                parent = by_id.get(layer.parent_id)
                if parent is None:
                    raise ValueError(f"图层 {layer.id} 父引用不存在: {layer.parent_id}")
                if parent.type != "group":
                    raise ValueError(f"图层 {layer.id} 父图层须为 group")
            seen, cur = set(), layer
            while cur.parent_id:
                if cur.parent_id in seen:
                    raise ValueError(f"图层父子引用成环: {layer.id}")
                seen.add(cur.parent_id)
                cur = by_id[cur.parent_id]
        return self

    @classmethod
    def from_dict(cls, data):
        data = dict(data)
        data["layers"] = [Layer.from_dict(x) if isinstance(x, dict) else x
                          for x in data.get("layers", [])]
        return super().from_dict(data)


@dataclass
class KnowledgeCard(_Entity):
    id: str
    title: str
    domain: str            # graphic/photo/video/motion/common
    principle: str
    applies_when: str
    check: str             # 检查方法
    defects: list = field(default_factory=list)
    fixes: list = field(default_factory=list)
    exceptions: str = ""
    tags: list = field(default_factory=list)
    source: dict = field(default_factory=dict)  # {type, note} 来源类型, 不编造出处
    rule_type: str = "advisory"        # hard客观错误/advisory专业建议/style风格选择
    objective_condition: str = ""      # hard必填: 可客观判定的触发条件
    applicability: str = ""            # hard必填: 适用范围
    exception_conditions: str = ""     # hard必填: 例外条件 (无例外须明说)
    content_status: str = "draft"      # draft/reviewed/approved
    source_status: str = "unverified"  # unverified/partial/verified
    schema_version: int = SCHEMA_VERSION

    def validate(self):
        _check(self, ["id", "title", "domain", "principle", "applies_when", "check"],
               {"domain": DOMAINS + ("common",),
                "content_status": ("draft", "reviewed", "approved"),
                "source_status": ("unverified", "partial", "verified"),
                "rule_type": ("hard", "advisory", "style")})
        _check_lists(self, ["defects", "fixes", "tags"])
        if not isinstance(self.source, dict):
            raise ValueError("KnowledgeCard.source 须为 dict")
        if not self.source.get("type"):
            raise ValueError("KnowledgeCard.source.type 必填 (来源类型)")
        if self.rule_type == "hard":
            for name in ("objective_condition", "applicability", "exception_conditions"):
                v = getattr(self, name)
                if not isinstance(v, str) or not v.strip():
                    raise ValueError(f"KnowledgeCard.{name} hard 卡必填")
        if self.source_status in ("partial", "verified"):
            refs = self.source.get("refs")
            if not isinstance(refs, list) or not refs or not all(
                    isinstance(r, str) and r.strip() for r in refs):
                raise ValueError("KnowledgeCard.source.refs partial/verified 须列具体来源")
        return self
