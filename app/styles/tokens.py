"""app/styles/tokens.py — AnyBar 统一设计令牌（Design Tokens，单一真相源，无 Qt 依赖）

Apple HIG × Hallmark 工艺视觉体系：
- 浅色模式（macOS Sequoia × Ribbon Dawn 温润陶瓷白）：#F5F5F7 -> #FFFFFF -> #ECECEF，1px 极细发丝分割线
- 深色模式（macOS Sequoia Dark × Dusk 烟熏石墨）：#161618 -> #1F1F23 -> #2A2A30，顶部 1px 光学高光边
- 严格同心圆角阶梯：外框 18 -> 卡片 13 -> 子块 9 -> 控件 8 -> 徽章 6 -> 胶囊 999
- Apple 系统信号色板（克制使用，强调色仅作焦点与状态信号，深浅双模式独立推导保证高对比度）
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


# 字体家族栈（优先 Apple SF / PingFang，在 Windows 上平滑回退 Segoe UI Variable 与雅黑）
FONT_UI = (
    "SF Pro Display",
    "SF Pro Text",
    "PingFang SC",
    "Segoe UI Variable Display",
    "Microsoft YaHei UI",
    "Segoe UI",
    "Microsoft YaHei",
)
FONT_TEXT = (
    "SF Pro Text",
    "PingFang SC",
    "Microsoft YaHei UI",
    "Segoe UI Variable Text",
    "Segoe UI",
)
FONT_MONO = (
    "SF Mono",
    "Cascadia Mono",
    "Consolas",
    "Segoe UI",
)

# 严格同心圆角阶梯（逻辑像素，渲染时乘以 screen_scale）
RADIUS = {
    "panel": 18,
    "card": 13,
    "inner": 9,
    "control": 8,
    "badge": 6,
    "pill": 999,
}

# 间距阶梯（逻辑像素）
SPACE = {
    "xxs": 2,
    "xs": 4,
    "sm": 6,
    "md": 10,
    "lg": 14,
    "xl": 18,
}

# 排版字阶（逻辑像素）
TYPE = {
    "display": 28.0,
    "title": 14.5,
    "section": 13.0,
    "body": 12.5,
    "caption": 11.0,
    "micro": 10.0,
}

# 物理动效时序（毫秒，贴近 macOS / iOS 响应曲线）
MOTION = {
    "micro": 120,       # hover 变色 / 按压反馈
    "fast": 155,        # 轻过渡 / 切页
    "standard": 210,    # 滑块滑动 / 视图切换 / 抽屉展开
    "emphasis": 260,    # 数值圆环插值 / 进度条阻尼 / 复选弹跳
    "panel_in": 195,    # 浮窗滑入
    "panel_out": 120,   # 浮窗淡出
    "toast_hold": 2400, # Toast 停留时长
}


def spx(value: float, scale: float, lo: int = 1) -> int:
    """将逻辑像素按 DPI 缩放因子换算为物理整数像素。"""
    return max(lo, int(round(float(value) * float(scale))))


@dataclass(frozen=True)
class ThemeTokens:
    dark: bool

    # 表面阶梯（Elevation）
    canvas: str
    canvas_top: str
    canvas_border: str
    canvas_border_hex: str
    surface: str
    surface_top: str
    surface_elevated: str
    surface_hover: str
    surface_press: str
    surface_sunken: str

    # 边线与分割线
    border: str
    border_subtle: str
    border_strong: str
    divider: str
    divider_rgba: tuple[int, int, int, int]

    # 光学高光与环境阴影（RGBA 元组，供 QPainter 使用）
    rim_top: tuple[int, int, int, int]
    rim_mid: tuple[int, int, int, int]
    rim_bottom: tuple[int, int, int, int]
    shadow_ambient: tuple[int, int, int, int]

    # 文字阶梯
    text: str
    text_secondary: str
    text_muted: str
    text_disabled: str
    text_on_accent: str

    # 主强调色（Apple System Blue）
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_soft: str
    accent_soft_hover: str
    accent_border: str

    # 语义状态色（Apple System Semantic Colors）
    ok: str
    ok_solid: str
    ok_soft: str
    warn: str
    warn_solid: str
    warn_soft: str
    danger: str
    danger_solid: str
    danger_soft: str
    danger_border: str
    info: str
    info_soft: str
    violet: str
    violet_soft: str

    # 进度条 / 圆环底轨
    track: str
    track_alpha: tuple[int, int, int, int]

    # 常驻条液态玻璃（常态 alpha 远大于 28 鼠标命中门槛）
    glass_top: tuple[int, int, int, int]
    glass_bottom: tuple[int, int, int, int]
    glass_rim_top: tuple[int, int, int, int]
    glass_rim_bottom: tuple[int, int, int, int]

    # 菜单与图标
    menu_bg: str
    menu_border: str
    menu_sel: str
    icon: str
    icon_muted: str

    # Win11 DWM 标题栏 COLORREF（0x00BBGGRR）
    titlebar_bgr: int

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)

    def as_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


DARK_TOKENS = ThemeTokens(
    dark=True,

    # Dusk Smoked Glass × macOS Sequoia Dark
    canvas="#161618",
    canvas_top="#1C1C20",
    canvas_border="rgba(255,255,255,28)",
    canvas_border_hex="#2E2E34",
    surface="#1F1F23",
    surface_top="#242429",
    surface_elevated="#2A2A30",
    surface_hover="#33333A",
    surface_press="#3C3C44",
    surface_sunken="#121214",

    border="#303036",
    border_subtle="rgba(255,255,255,15)",
    border_strong="#44444C",
    divider="rgba(255,255,255,16)",
    divider_rgba=(255, 255, 255, 18),

    # Dusk --glass-hi：极克制的顶部 1px 光学反射边，无过度霓虹发光
    rim_top=(255, 255, 255, 40),
    rim_mid=(255, 255, 255, 11),
    rim_bottom=(255, 255, 255, 3),
    shadow_ambient=(0, 0, 0, 56),

    text="#F5F5F7",
    text_secondary="#AEAEB2",
    text_muted="#8E8E93",
    text_disabled="#5A5A60",
    text_on_accent="#FFFFFF",

    accent="#0A84FF",
    accent_hover="#409CFF",
    accent_pressed="#0071E3",
    accent_soft="rgba(10,132,255,30)",
    accent_soft_hover="rgba(10,132,255,48)",
    accent_border="rgba(10,132,255,95)",

    ok="#30D158",
    ok_solid="#30D158",
    ok_soft="rgba(48,209,88,28)",
    warn="#FF9F0A",
    warn_solid="#FF9F0A",
    warn_soft="rgba(255,159,10,28)",
    danger="#FF453A",
    danger_solid="#FF453A",
    danger_soft="rgba(255,69,58,28)",
    danger_border="rgba(255,69,58,82)",
    info="#64D2FF",
    info_soft="rgba(100,210,255,26)",
    violet="#BF5AF2",
    violet_soft="rgba(191,90,242,26)",

    track="#323238",
    track_alpha=(255, 255, 255, 26),

    glass_top=(44, 44, 50, 194),
    glass_bottom=(26, 26, 30, 168),
    glass_rim_top=(255, 255, 255, 70),
    glass_rim_bottom=(255, 255, 255, 16),

    menu_bg="#222226",
    menu_border="#38383F",
    menu_sel="rgba(10,132,255,50)",
    icon="#D8D8DE",
    icon_muted="#8E8E93",

    titlebar_bgr=0x00181616,
)


LIGHT_TOKENS = ThemeTokens(
    dark=False,

    # Ribbon Dawn × macOS Sequoia Light（暖陶瓷底面 + 纯白精密卡面）
    canvas="#F5F5F7",
    canvas_top="#FAF9F7",
    canvas_border="rgba(29,29,31,24)",
    canvas_border_hex="#D8D8DC",
    surface="#FFFFFF",
    surface_top="#FFFFFF",
    surface_elevated="#FBFBFD",
    surface_hover="#EFEFF4",
    surface_press="#E5E5EA",
    surface_sunken="#ECECEF",

    border="#E5E5EA",
    border_subtle="rgba(29,29,31,13)",
    border_strong="#C7C7CC",
    divider="rgba(29,29,31,14)",
    divider_rgba=(29, 29, 31, 16),

    # Ribbon --edge-light：克制顶光 + 极轻环境漫影
    rim_top=(255, 255, 255, 245),
    rim_mid=(255, 255, 255, 110),
    rim_bottom=(29, 29, 31, 14),
    shadow_ambient=(0, 0, 0, 14),

    text="#1D1D1F",
    text_secondary="#48484A",
    text_muted="#86868B",
    text_disabled="#AEAEB2",
    text_on_accent="#FFFFFF",

    accent="#007AFF",
    accent_hover="#006CE0",
    accent_pressed="#005AC1",
    accent_soft="rgba(0,122,255,22)",
    accent_soft_hover="rgba(0,122,255,36)",
    accent_border="rgba(0,122,255,86)",

    ok="#248A3D",
    ok_solid="#34C759",
    ok_soft="rgba(52,199,89,26)",
    warn="#B25000",
    warn_solid="#FF9500",
    warn_soft="rgba(255,149,0,26)",
    danger="#D70015",
    danger_solid="#FF3B30",
    danger_soft="rgba(255,59,48,24)",
    danger_border="rgba(255,59,48,72)",
    info="#0071A4",
    info_soft="rgba(48,176,199,24)",
    violet="#8944AB",
    violet_soft="rgba(175,82,222,24)",

    track="#E5E5EA",
    track_alpha=(29, 29, 31, 22),

    glass_top=(255, 255, 255, 198),
    glass_bottom=(246, 246, 248, 162),
    glass_rim_top=(255, 255, 255, 242),
    glass_rim_bottom=(29, 29, 31, 26),

    menu_bg="#FCFCFD",
    menu_border="#D8D8DC",
    menu_sel="rgba(0,122,255,26)",
    icon="#3A3A3C",
    icon_muted="#86868B",

    titlebar_bgr=0x00F7F5F5,
)


def get_tokens(dark: bool) -> ThemeTokens:
    """获取当前主题模式对应的唯一设计令牌对象。"""
    return DARK_TOKENS if dark else LIGHT_TOKENS


def quota_tier_colors(ratio: float, dark: bool) -> tuple[str, str]:
    """根据剩余比例 (0.0~1.0) 返回统一的 (进度条主色, 数值文字色)。"""
    t = get_tokens(dark)
    if ratio <= 0.20:
        return t.danger_solid, t.danger
    if ratio <= 0.50:
        return t.warn_solid, t.warn
    return t.ok_solid, t.ok


def load_tier_color(ratio: float, dark: bool) -> str:
    """根据负载率 (0.0~1.0，如 CPU/RAM/Disk) 返回语义状态色。"""
    t = get_tokens(dark)
    if ratio > 0.88:
        return t.danger_solid
    if ratio > 0.75:
        return t.warn_solid
    return t.accent
