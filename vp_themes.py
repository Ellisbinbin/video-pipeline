"""vp_themes: 主题定义与解析 (Phase3 P1-5, 与渲染逻辑分离)。
旧主题名保持兼容; 项目可用 meta.theme_custom 覆盖任意色值。"""
import re

THEME_KEYS = ("bg", "ink", "muted", "accent", "accent2", "card", "line")
THEMES = {
    "A-浅底学术": dict(bg="#FAF7F0", ink="#1A1A2E", muted="#5A5A6E",
                        accent="#0072B2", accent2="#B25F00", card="#FFFFFF", line="#D8D2C4"),
    "B-深底影院": dict(bg="#12141A", ink="#F2EFE6", muted="#A8A29A",
                        accent="#E8B34B", accent2="#6EC1E4", card="#1D2029", line="#333845"),
    "C-扁平图表": dict(bg="#FFFFFF", ink="#111111", muted="#555555",
                        accent="#0E7C66", accent2="#C0392B", card="#F4F6F5", line="#DDE3E0"),
}
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

def resolve_theme(meta):
    """meta.theme (旧名兼容) + meta.theme_custom 覆盖 -> (主题名, 主题dict)。
    自定义时主题名带 custom 标记, 供缓存指纹区分。"""
    meta = meta or {}
    name = meta.get("theme", "A-浅底学术")
    if name not in THEMES:
        raise ValueError(f"未知主题: {name!r}; 可用: {list(THEMES)} (或用 meta.theme_custom 覆盖色值)")
    theme = dict(THEMES[name])
    custom = meta.get("theme_custom")
    if custom is not None:
        if not isinstance(custom, dict) or not custom:
            raise ValueError("meta.theme_custom 必须是非空对象")
        for k, v in custom.items():
            if k not in THEME_KEYS:
                raise ValueError(f"meta.theme_custom 未知色键: {k!r}; 可用: {list(THEME_KEYS)}")
            if not (isinstance(v, str) and _HEX.match(v)):
                raise ValueError(f"meta.theme_custom.{k} 须为 #RRGGBB: {v!r}")
            theme[k] = v
        name = name + "+custom:" + ",".join(f"{k}={custom[k]}" for k in sorted(custom))
    return name, theme
