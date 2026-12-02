"""app/styles/tokens.py — AnyBar 统一设计令牌（Design Tokens，单一真相源，无 Qt 依赖）

借鉴 Hallmark「材质骨架 × 色板旋钮（Theme × Dial）」体系，提供 4 套深浅独立推导的精密主题预设：
- apple   : macOS Sequoia 温润陶瓷白 / 烟熏石墨 + Apple System Blue
- ribbon  : Hallmark Ribbon 暖米白 Dawn / 午夜蓝黑 Two-in-the-Morning + 阳极铝青绿信号
- dusk    : Hallmark Dusk 浅骨白井面 / 烟熏石板蓝灰 + 淡紫蓝/杏色双信号
- console : Hallmark Console 暖白纸面 / 中性石墨三阶 + 琥珀人因/冷蓝仪器双信号

全部 4×2=8 套色板均满足 WCAG AA/AAA 对比度门禁，并保持严格同心圆角阶梯：
外框 18 -> 卡片 13 -> 子块 9 -> 控件 8 -> 徽章 6 -> 胶囊 999。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


VALID_THEME_PRESETS: tuple[str, ...] = ("apple", "ribbon", "dusk", "console")
THEME_PRESET_LABELS: dict[str, str] = {
    "apple": "Apple",
    "ribbon": "Ribbon",
    "dusk": "Dusk",
    "console": "Console",
}
_ACTIVE_PRESET: str = "apple"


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

# 物理动效时序（毫秒，借鉴 Hallmark 离场时长 = 入场 60%~75% 原则）
MOTION = {
    "micro": 120,       # hover 变色 / 按压反馈
    "fast": 155,        # 轻过渡 / 切页
    "standard": 210,    # 滑块滑动 / 视图切换 / 抽屉展开
    "emphasis": 260,    # 数值圆环插值 / 进度条阻尼 / 复选弹跳
    "panel_in": 195,    # 浮窗滑入
    "panel_out": 120,   # 浮窗淡出（~62% 入场时长，快收更利落）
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

    # 主强调色
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_soft: str
    accent_soft_hover: str
    accent_border: str

    # 语义状态色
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


# ── 预设 1：Apple Sequoia（默认） ────────────────────────────────────────────

DARK_TOKENS = ThemeTokens(
    dark=True,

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

    rim_top=(255, 255, 255, 40),
    rim_mid=(255, 255, 255, 11),
    rim_bottom=(255, 255, 255, 3),
    shadow_ambient=(0, 0, 0, 56),

    text="#F5F5F7",
    text_secondary="#AEAEB2",
    text_muted="#8E8E93",
    text_disabled="#5A5A60",
    text_on_accent="#FFFFFF",

    accent="#0074EB",
    accent_hover="#2E8FF5",
    accent_pressed="#0062CC",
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

    rim_top=(255, 255, 255, 245),
    rim_mid=(255, 255, 255, 110),
    rim_bottom=(29, 29, 31, 14),
    shadow_ambient=(0, 0, 0, 14),

    text="#1D1D1F",
    text_secondary="#48484A",
    text_muted="#6E6E73",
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
    icon_muted="#6E6E73",

    titlebar_bgr=0x00F7F5F5,
)


# ── 预设 2：Hallmark Ribbon（Dawn 暖米白 / Two-in-the-Morning 午夜蓝黑） ─────

RIBBON_LIGHT_TOKENS = ThemeTokens(
    dark=False,

    canvas="#F6F5F0",
    canvas_top="#FAF9F5",
    canvas_border="rgba(32,31,29,24)",
    canvas_border_hex="#DCD9D0",
    surface="#FFFFFF",
    surface_top="#FFFFFF",
    surface_elevated="#FBFBF8",
    surface_hover="#EEEDE6",
    surface_press="#E3E1D8",
    surface_sunken="#ECEAE2",

    border="#E3E0D7",
    border_subtle="rgba(32,31,29,12)",
    border_strong="#C7C3B7",
    divider="rgba(32,31,29,14)",
    divider_rgba=(32, 31, 29, 16),

    rim_top=(255, 255, 255, 248),
    rim_mid=(255, 255, 255, 120),
    rim_bottom=(32, 31, 29, 14),
    shadow_ambient=(32, 30, 24, 15),

    text="#1F1E1C",
    text_secondary="#4B4944",
    text_muted="#716E67",
    text_disabled="#AEABA2",
    text_on_accent="#FFFFFF",

    # Ribbon 青绿阳极铝信号色（oklch 44% 0.075 190）
    accent="#1B767A",
    accent_hover="#146266",
    accent_pressed="#0E5054",
    accent_soft="rgba(27,118,122,24)",
    accent_soft_hover="rgba(27,118,122,38)",
    accent_border="rgba(27,118,122,88)",

    ok="#237F48",
    ok_solid="#2EA85F",
    ok_soft="rgba(46,168,95,24)",
    warn="#A95808",
    warn_solid="#D9822B",
    warn_soft="rgba(217,130,43,26)",
    danger="#C53030",
    danger_solid="#E04848",
    danger_soft="rgba(224,72,72,22)",
    danger_border="rgba(224,72,72,72)",
    info="#1B767A",
    info_soft="rgba(27,118,122,24)",
    violet="#764BA2",
    violet_soft="rgba(118,75,162,22)",

    track="#E3E0D7",
    track_alpha=(32, 31, 29, 22),

    glass_top=(255, 254, 250, 200),
    glass_bottom=(246, 245, 240, 164),
    glass_rim_top=(255, 255, 255, 244),
    glass_rim_bottom=(32, 31, 29, 24),

    menu_bg="#FDFCF9",
    menu_border="#DCD9D0",
    menu_sel="rgba(27,118,122,26)",
    icon="#3B3935",
    icon_muted="#716E67",

    titlebar_bgr=0x00F0F5F6,
)


RIBBON_DARK_TOKENS = ThemeTokens(
    dark=True,

    # two-in-the-morning 午夜蓝黑
    canvas="#11151E",
    canvas_top="#161C28",
    canvas_border="rgba(240,244,255,26)",
    canvas_border_hex="#262F40",
    surface="#19202D",
    surface_top="#1E2636",
    surface_elevated="#242E40",
    surface_hover="#2C374C",
    surface_press="#35425A",
    surface_sunken="#0D1119",

    border="#283244",
    border_subtle="rgba(240,244,255,15)",
    border_strong="#3C4962",
    divider="rgba(240,244,255,16)",
    divider_rgba=(240, 244, 255, 18),

    rim_top=(240, 246, 255, 42),
    rim_mid=(240, 246, 255, 12),
    rim_bottom=(240, 246, 255, 3),
    shadow_ambient=(0, 4, 12, 62),

    text="#F2F4F8",
    text_secondary="#B2BCCF",
    text_muted="#8894AA",
    text_disabled="#556075",
    text_on_accent="#0B191B",

    accent="#4EC8CC",
    accent_hover="#6DD6D9",
    accent_pressed="#36B2B6",
    accent_soft="rgba(78,200,204,28)",
    accent_soft_hover="rgba(78,200,204,46)",
    accent_border="rgba(78,200,204,92)",

    ok="#43D17A",
    ok_solid="#43D17A",
    ok_soft="rgba(67,209,122,28)",
    warn="#F2B254",
    warn_solid="#F2B254",
    warn_soft="rgba(242,178,84,28)",
    danger="#F76868",
    danger_solid="#F76868",
    danger_soft="rgba(247,104,104,28)",
    danger_border="rgba(247,104,104,80)",
    info="#66C7F4",
    info_soft="rgba(102,199,244,26)",
    violet="#B794F4",
    violet_soft="rgba(183,148,244,26)",

    track="#2A3447",
    track_alpha=(240, 246, 255, 26),

    glass_top=(34, 43, 60, 196),
    glass_bottom=(19, 24, 34, 172),
    glass_rim_top=(240, 246, 255, 70),
    glass_rim_bottom=(240, 246, 255, 16),

    menu_bg="#1B2230",
    menu_border="#303C52",
    menu_sel="rgba(78,200,204,46)",
    icon="#D5DCE8",
    icon_muted="#8894AA",

    titlebar_bgr=0x001E1511,
)


# ── 预设 3：Hallmark Dusk（骨白井面 / 烟熏石板玻璃 + Periwinkle/Apricot） ───

DUSK_LIGHT_TOKENS = ThemeTokens(
    dark=False,

    canvas="#F3F2EE",
    canvas_top="#F8F7F4",
    canvas_border="rgba(31,33,48,24)",
    canvas_border_hex="#D9D7D0",
    surface="#FDFCFA",
    surface_top="#FFFFFF",
    surface_elevated="#F7F6F2",
    surface_hover="#ECEAE4",
    surface_press="#E2DFD7",
    surface_sunken="#E9E7E1",

    border="#E2E0D9",
    border_subtle="rgba(31,33,48,13)",
    border_strong="#C6C3B8",
    divider="rgba(31,33,48,14)",
    divider_rgba=(31, 33, 48, 16),

    rim_top=(255, 255, 255, 245),
    rim_mid=(255, 255, 255, 115),
    rim_bottom=(31, 33, 48, 14),
    shadow_ambient=(20, 22, 36, 15),

    text="#1F2130",
    text_secondary="#4B4E62",
    text_muted="#6E7185",
    text_disabled="#A9ACB9",
    text_on_accent="#FFFFFF",

    # Dusk 淡紫蓝 Periwinkle 信号
    accent="#5257D6",
    accent_hover="#4348C2",
    accent_pressed="#363AA8",
    accent_soft="rgba(82,87,214,22)",
    accent_soft_hover="rgba(82,87,214,36)",
    accent_border="rgba(82,87,214,88)",

    ok="#21834C",
    ok_solid="#2DA662",
    ok_soft="rgba(45,166,98,24)",
    warn="#B05B12",
    warn_solid="#DF8A3B",
    warn_soft="rgba(223,138,59,26)",
    danger="#C92E3A",
    danger_solid="#E54854",
    danger_soft="rgba(229,72,84,22)",
    danger_border="rgba(229,72,84,72)",
    info="#2A6FB8",
    info_soft="rgba(42,111,184,24)",
    violet="#7D49C4",
    violet_soft="rgba(125,73,196,24)",

    track="#E2E0D9",
    track_alpha=(31, 33, 48, 22),

    glass_top=(253, 252, 250, 200),
    glass_bottom=(243, 242, 238, 164),
    glass_rim_top=(255, 255, 255, 242),
    glass_rim_bottom=(31, 33, 48, 24),

    menu_bg="#FDFCFA",
    menu_border="#D9D7D0",
    menu_sel="rgba(82,87,214,26)",
    icon="#3B3E52",
    icon_muted="#6E7185",

    titlebar_bgr=0x00EEF2F3,
)


DUSK_DARK_TOKENS = ThemeTokens(
    dark=True,

    # Dusk 烟熏石板玻璃（oklch 17.5% 0.014 268）
    canvas="#171822",
    canvas_top="#1D1F2C",
    canvas_border="rgba(244,243,238,28)",
    canvas_border_hex="#313447",
    surface="#212331",
    surface_top="#272A3A",
    surface_elevated="#2C2F41",
    surface_hover="#35394E",
    surface_press="#3F445C",
    surface_sunken="#12131C",

    border="#323548",
    border_subtle="rgba(244,243,238,15)",
    border_strong="#484C66",
    divider="rgba(244,243,238,16)",
    divider_rgba=(244, 243, 238, 18),

    rim_top=(255, 255, 255, 44),
    rim_mid=(255, 255, 255, 13),
    rim_bottom=(255, 255, 255, 3),
    shadow_ambient=(6, 7, 16, 66),

    text="#F4F3EE",
    text_secondary="#B8BCD0",
    text_muted="#9095AE",
    text_disabled="#5C6078",
    text_on_accent="#141624",

    accent="#959CFF",
    accent_hover="#B0B6FF",
    accent_pressed="#7C84F5",
    accent_soft="rgba(149,156,255,30)",
    accent_soft_hover="rgba(149,156,255,48)",
    accent_border="rgba(149,156,255,96)",

    ok="#45D483",
    ok_solid="#45D483",
    ok_soft="rgba(69,212,131,28)",
    # Dusk Apricot 杏色副信号
    warn="#F2B26B",
    warn_solid="#F2B26B",
    warn_soft="rgba(242,178,107,28)",
    danger="#F76E77",
    danger_solid="#F76E77",
    danger_soft="rgba(247,110,119,28)",
    danger_border="rgba(247,110,119,82)",
    info="#7AC8FF",
    info_soft="rgba(122,200,255,26)",
    violet="#C88CFF",
    violet_soft="rgba(200,140,255,26)",

    track="#33374B",
    track_alpha=(244, 243, 238, 26),

    glass_top=(45, 48, 66, 196),
    glass_bottom=(26, 28, 40, 172),
    glass_rim_top=(255, 255, 255, 72),
    glass_rim_bottom=(255, 255, 255, 16),

    menu_bg="#232636",
    menu_border="#3A3E54",
    menu_sel="rgba(149,156,255,48)",
    icon="#D8DAE8",
    icon_muted="#9095AE",

    titlebar_bgr=0x00221817,
)


# ── 预设 4：Hallmark Console（暖纸 / 中性石墨精密仪器 + 琥珀/冷蓝双信号） ─────

CONSOLE_LIGHT_TOKENS = ThemeTokens(
    dark=False,

    canvas="#F6F5F2",
    canvas_top="#FBFAF8",
    canvas_border="rgba(34,32,30,24)",
    canvas_border_hex="#D9D7D1",
    surface="#FFFFFF",
    surface_top="#FFFFFF",
    surface_elevated="#F9F8F5",
    surface_hover="#EEEDE8",
    surface_press="#E3E1DB",
    surface_sunken="#EBE9E3",

    border="#E3E1DB",
    border_subtle="rgba(34,32,30,13)",
    border_strong="#C5C2B9",
    divider="rgba(34,32,30,15)",
    divider_rgba=(34, 32, 30, 16),

    rim_top=(255, 255, 255, 245),
    rim_mid=(255, 255, 255, 110),
    rim_bottom=(34, 32, 30, 14),
    shadow_ambient=(24, 22, 18, 14),

    text="#21201E",
    text_secondary="#4F4D48",
    text_muted="#706E68",
    text_disabled="#ABA8A0",
    text_on_accent="#FFFFFF",

    # Console 精密人因琥珀信号（浅底深琥珀保证高对比）
    accent="#A65B00",
    accent_hover="#8F4D00",
    accent_pressed="#784000",
    accent_soft="rgba(166,91,0,22)",
    accent_soft_hover="rgba(166,91,0,36)",
    accent_border="rgba(166,91,0,88)",

    ok="#217E46",
    ok_solid="#2DA65E",
    ok_soft="rgba(45,166,94,24)",
    warn="#A65B00",
    warn_solid="#D9831A",
    warn_soft="rgba(217,131,26,26)",
    danger="#C53030",
    danger_solid="#DF4444",
    danger_soft="rgba(223,68,68,22)",
    danger_border="rgba(223,68,68,72)",
    # Console 仪器冷蓝
    info="#1E62B0",
    info_soft="rgba(30,98,176,22)",
    violet="#764BA2",
    violet_soft="rgba(118,75,162,22)",

    track="#E3E1DB",
    track_alpha=(34, 32, 30, 22),

    glass_top=(255, 254, 252, 200),
    glass_bottom=(246, 245, 242, 164),
    glass_rim_top=(255, 255, 255, 242),
    glass_rim_bottom=(34, 32, 30, 24),

    menu_bg="#FDFCFA",
    menu_border="#D9D7D1",
    menu_sel="rgba(166,91,0,24)",
    icon="#3D3B37",
    icon_muted="#706E68",

    titlebar_bgr=0x00F2F5F6,
)


CONSOLE_DARK_TOKENS = ThemeTokens(
    dark=True,

    # Console 中性石墨三阶（oklch 17% / 21% / 13.5%）
    canvas="#181A1E",
    canvas_top="#1D2025",
    canvas_border="rgba(239,241,245,26)",
    canvas_border_hex="#31353E",
    surface="#202329",
    surface_top="#252931",
    surface_elevated="#2A2F38",
    surface_hover="#333944",
    surface_press="#3C4350",
    surface_sunken="#131519",

    border="#313640",
    border_subtle="rgba(239,241,245,15)",
    border_strong="#464D5B",
    divider="rgba(239,241,245,16)",
    divider_rgba=(239, 241, 245, 18),

    rim_top=(255, 255, 255, 36),
    rim_mid=(255, 255, 255, 10),
    rim_bottom=(255, 255, 255, 3),
    shadow_ambient=(0, 0, 0, 58),

    text="#EFF1F5",
    text_secondary="#B5BCC9",
    text_muted="#8D95A5",
    text_disabled="#59606E",
    text_on_accent="#1A150C",

    # Console 琥珀人因主信号 + 冷蓝仪器副信号
    accent="#EBB54A",
    accent_hover="#F5C86B",
    accent_pressed="#D8A035",
    accent_soft="rgba(235,181,74,28)",
    accent_soft_hover="rgba(235,181,74,46)",
    accent_border="rgba(235,181,74,92)",

    ok="#4AD484",
    ok_solid="#4AD484",
    ok_soft="rgba(74,212,132,26)",
    warn="#EBB54A",
    warn_solid="#EBB54A",
    warn_soft="rgba(235,181,74,26)",
    danger="#F46B62",
    danger_solid="#F46B62",
    danger_soft="rgba(244,107,98,26)",
    danger_border="rgba(244,107,98,80)",
    info="#6EA8FF",
    info_soft="rgba(110,168,255,26)",
    violet="#B892F6",
    violet_soft="rgba(184,146,246,26)",

    track="#323742",
    track_alpha=(239, 241, 245, 26),

    glass_top=(42, 46, 54, 194),
    glass_bottom=(24, 27, 32, 170),
    glass_rim_top=(255, 255, 255, 64),
    glass_rim_bottom=(255, 255, 255, 14),

    menu_bg="#22252C",
    menu_border="#383E4A",
    menu_sel="rgba(235,181,74,46)",
    icon="#D4D9E2",
    icon_muted="#8D95A5",

    titlebar_bgr=0x001E1A18,
)


THEME_PRESETS: dict[str, tuple[ThemeTokens, ThemeTokens]] = {
    "apple": (LIGHT_TOKENS, DARK_TOKENS),
    "ribbon": (RIBBON_LIGHT_TOKENS, RIBBON_DARK_TOKENS),
    "dusk": (DUSK_LIGHT_TOKENS, DUSK_DARK_TOKENS),
    "console": (CONSOLE_LIGHT_TOKENS, CONSOLE_DARK_TOKENS),
}


def set_active_preset(preset: str | None) -> str:
    """设置全局生效的主题材质预设（apple / ribbon / dusk / console）。"""
    global _ACTIVE_PRESET
    val = str(preset or "apple").strip().lower()
    _ACTIVE_PRESET = val if val in THEME_PRESETS else "apple"
    return _ACTIVE_PRESET


def get_active_preset() -> str:
    """返回当前全局生效的主题材质预设名。"""
    return _ACTIVE_PRESET


def get_tokens(dark: bool, preset: str | None = None) -> ThemeTokens:
    """获取当前主题模式与材质预设对应的唯一设计令牌对象。"""
    key = str(preset or _ACTIVE_PRESET).strip().lower()
    light_tok, dark_tok = THEME_PRESETS.get(key, THEME_PRESETS["apple"])
    return dark_tok if dark else light_tok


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
