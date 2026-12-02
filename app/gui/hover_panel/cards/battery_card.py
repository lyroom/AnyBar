"""app/gui/hover_panel/cards/battery_card.py — 无线设备电量悬浮窗卡片（内聚设备行与原位刷新）"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from app.gui import widgets as ui_parts
from app.styles import icons, tokens

from ..primitives import (
    Badge,
    InnerTile,
    SmoothProgressBar,
    TierCard,
    apply_label_color,
    make_card_header,
    make_label,
    make_transparent_widget,
)
from .base import BasePanelCard, PanelCardContext


def _battery_visuals(tile: dict[str, Any], dark: bool) -> tuple[str, str, str]:
    """返回 (progress_bar_color, value_text_color, value_role)。"""
    t = tokens.get_tokens(dark)
    charging = bool(tile.get("charging", False))
    low_battery = bool(tile.get("low_battery", False))
    pct = int(tile.get("percent", round(float(tile.get("ratio", 0.0)) * 100)))
    if charging:
        return t.ok_solid, t.ok, "ok"
    if low_battery:
        return t.danger_solid, t.danger, "danger"
    if pct <= 50:
        return t.warn_solid, t.warn, "warn"
    return t.ok_solid, t.ok, "ok"


class BatteryDeviceRow(InnerTile):
    """单台无线外设紧凑行：左侧品类矢量图标 + 设备名/连接通道 + 右侧等宽电量 + 液态进度条。"""

    def __init__(self, tile: dict[str, Any], dark: bool, scale: float, parent: QWidget | None = None):
        super().__init__(dark=dark, scale=scale, interactive=True, accent_hover=False, parent=parent)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._dark = bool(dark)
        self._scale = float(scale)
        self.device_key = str(tile.get("device_key") or tile.get("id") or "")
        t = tokens.get_tokens(self._dark)
        self.setObjectName("batteryDeviceRow")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        sp = lambda v, lo=1: tokens.spx(v, self._scale, lo=lo)
        v = QVBoxLayout(self)
        v.setContentsMargins(sp(11, 8), sp(8, 5), sp(11, 8), sp(8, 5))
        v.setSpacing(sp(5, 3))

        top = make_transparent_widget()
        th = QHBoxLayout(top)
        th.setContentsMargins(0, 0, 0, 0)
        th.setSpacing(sp(7, 4))

        icon_name = str(tile.get("icon_name") or "bluetooth")
        self.icon_w = icons.IconWidget(icon_name, t.ok_solid, size=sp(15, 13))
        th.addWidget(self.icon_w, 0, Qt.AlignmentFlag.AlignVCenter)

        self.name_lbl = make_label("—", 12 * self._scale, t.text, 700, role="primary")
        self.name_lbl.setMinimumWidth(0)
        th.addWidget(self.name_lbl, 1, Qt.AlignmentFlag.AlignVCenter)

        self.via_lbl = make_label("", 10.5 * self._scale, t.text_muted, 500, role="muted")
        th.addWidget(self.via_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        self.dot = ui_parts.PulseStatusDot(t.danger_solid, self._scale, animated=True)
        self.dot.hide()
        th.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.value_lbl = make_label("—", 12 * self._scale, t.text, 700, mono=True, role="primary")
        self.value_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        th.addWidget(self.value_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        v.addWidget(top)

        self.bar = SmoothProgressBar(self._dark, t.ok_solid, self._scale, height_log=6.0)
        v.addWidget(self.bar)

        self.update_tile(tile, animated=False)

    def update_tile(self, tile: dict[str, Any], animated: bool = True) -> None:
        self.device_key = str(tile.get("device_key") or tile.get("id") or "")
        name = str(tile.get("name") or "无线设备").strip()
        pct = int(tile.get("percent", round(float(tile.get("ratio", 0.0)) * 100)))
        ratio = max(0.0, min(1.0, float(tile.get("ratio", pct / 100.0))))
        charging = bool(tile.get("charging", False))
        low_battery = bool(tile.get("low_battery", False))
        via = str(tile.get("via") or "无线").strip()
        icon_name = str(tile.get("icon_name") or "bluetooth")

        bar_c, val_c, val_role = _battery_visuals(tile, self._dark)
        t = tokens.get_tokens(self._dark)

        self.icon_w.set_icon(icon_name)
        self.icon_w.set_color(bar_c)

        if self.name_lbl.text() != name:
            self.name_lbl.setText(name)

        via_txt = f"充电中 · {via}" if charging else via
        if self.via_lbl.text() != via_txt:
            self.via_lbl.setText(via_txt)
        via_color = t.ok if charging else t.text_muted
        via_role = "ok" if charging else "muted"
        if self.via_lbl.property("_lastColor") != via_color:
            self.via_lbl.setProperty("_lastColor", via_color)
            apply_label_color(self.via_lbl, via_color, role=via_role)

        self.dot.set_color(bar_c)
        self.dot.set_urgent(low_battery)
        self.dot.setVisible(low_battery)

        val_txt = str(tile.get("center_text") or (f"⚡{pct}%" if charging else f"{pct}%"))
        if self.value_lbl.text() != val_txt:
            self.value_lbl.setText(val_txt)
        if self.value_lbl.property("_lastColor") != val_c:
            self.value_lbl.setProperty("_lastColor", val_c)
            apply_label_color(self.value_lbl, val_c, role=val_role)

        self.bar.set_color(bar_c)
        self.bar.set_ratio(ratio, animated=animated)


class BatteryPanelCard(BasePanelCard):
    """无线设备电量卡片：无设备自动隐藏，同设备集合支持原位零闪烁刷新。"""

    card_id = "battery"
    source_ids = ("battery",)

    def __init__(self) -> None:
        self.card: QWidget | None = None
        self.rows: list[BatteryDeviceRow] = []
        self.count_badge: Badge | None = None

    def reset(self) -> None:
        self.card = None
        self.rows = []
        self.count_badge = None

    def build(self, ctx: PanelCardContext) -> QWidget | None:
        src_cfg = ctx.cfg.get("sources") or {}
        if not src_cfg.get("battery", {}).get("enabled", True):
            return None
        batt_tiles = ctx.source_tiles.get("battery") or []
        if not batt_tiles:
            return None

        dark, scale = ctx.dark, ctx.scale
        t = tokens.get_tokens(dark)
        sp = lambda v, lo=1: tokens.spx(v, scale, lo=lo)

        card = TierCard(dark, scale)
        v = QVBoxLayout(card)
        v.setContentsMargins(sp(14, 10), sp(11, 7), sp(14, 10), sp(10, 7))
        v.setSpacing(sp(7, 4))

        has_low = any(bool(x.get("low_battery", False)) for x in batt_tiles)
        head_color = t.danger_solid if has_low else t.ok_solid
        badge_fg = t.danger if has_low else t.ok
        badge_bg = t.danger_soft if has_low else t.ok_soft
        badge_tone = "danger" if has_low else "ok"

        count_badge = Badge(
            f"{len(batt_tiles)} 台在线",
            badge_fg,
            badge_bg,
            scale,
            radius=tokens.RADIUS["badge"],
            weight=600,
            tone=badge_tone,
        )
        v.addWidget(make_card_header("battery", head_color, "无线设备电量", count_badge, dark, scale))

        rows: list[BatteryDeviceRow] = []
        for tile in batt_tiles:
            row = BatteryDeviceRow(tile, dark=dark, scale=scale, parent=card)
            v.addWidget(row)
            rows.append(row)

        self.card = card
        self.rows = rows
        self.count_badge = count_badge
        return card

    def try_update_inplace(self, source_id: str, ctx: PanelCardContext) -> bool:
        if source_id != "battery":
            return False
        if self.card is None or self.card.parent() is None or not self.rows:
            return False
        batt_tiles = ctx.source_tiles.get("battery") or []
        if not batt_tiles or len(batt_tiles) != len(self.rows):
            return False

        old_keys = [r.device_key for r in self.rows]
        new_keys = [str(x.get("device_key") or x.get("id") or "") for x in batt_tiles]
        if old_keys != new_keys:
            return False

        for row, tile in zip(self.rows, batt_tiles):
            row.update_tile(tile, animated=True)
        return True

    def play_entrance(self) -> None:
        for idx, row in enumerate(self.rows):
            row.bar.play_entrance(delay_ms=50 + idx * 55)

    def stop_animations(self) -> None:
        for row in self.rows:
            row.bar.stop_entrance()
