"""app.gui.hover_panel.cards — 悬浮窗 8 大高内聚业务卡片模块。"""

from .ai_links_card import AiIconBadge, AiLinksPanelCard, AiLinkTile, open_ai_url
from .base import BasePanelCard, PanelCardContext
from .battery_card import BatteryDeviceRow, BatteryPanelCard
from .dev_card import DevPanelCard
from .music_card import MusicPanelCard
from .quota_card import QuotaPanelCard, QuotaTile, collect_quotas_data
from .schedule_card import DayList, HeaderSection, SchedulePanelCard, format_remain_text
from .system_card import SystemPanelCard
from .todo_card import AppleCheckCircle, TodoPanelCard, TodoRow
from .weather_card import (
    TempRangeBar,
    WeatherAtmosphereCard,
    WeatherGlyphWidget,
    WeatherPanelCard,
    weather_atmosphere_palette,
)

__all__ = [
    "AiIconBadge",
    "AiLinkTile",
    "AiLinksPanelCard",
    "AppleCheckCircle",
    "BasePanelCard",
    "BatteryDeviceRow",
    "BatteryPanelCard",
    "DayList",
    "DevPanelCard",
    "HeaderSection",
    "MusicPanelCard",
    "PanelCardContext",
    "QuotaPanelCard",
    "QuotaTile",
    "SchedulePanelCard",
    "SystemPanelCard",
    "TempRangeBar",
    "TodoPanelCard",
    "TodoRow",
    "WeatherAtmosphereCard",
    "WeatherGlyphWidget",
    "WeatherPanelCard",
    "collect_quotas_data",
    "format_remain_text",
    "open_ai_url",
    "weather_atmosphere_palette",
]
