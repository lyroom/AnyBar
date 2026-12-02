"""app/gui/taskbar/views/ai_view.py — 任务栏常驻 AI 真实图标坞与独立「AI 快捷」视图策略"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from app.core import config as config_mod
from app.styles import ai_icon_cache, theme

from . import VIEW_AI, VIEW_LABELS, BarViewStrategy

if TYPE_CHECKING:
    from app.gui.taskbar.widget import BarWidget


def active_ai_links(cfg: dict) -> list[dict]:
    """返回当前配置中已启用的合法 AI 快捷入口列表。"""
    raw = (cfg or {}).get("aiLinks")
    links = config_mod.DEFAULT_AI_LINKS if raw is None else config_mod.normalize_ai_links(raw)
    return [item for item in links if item.get("enabled", True)]


def ai_dock_metrics(count: int, h: float, scale: float, with_divider: bool = True) -> dict[str, float]:
    """测算任务栏 AI 真实图标坞的槽位尺寸、间距与总像素宽度。"""
    n = max(0, int(count))
    s = max(1.0, float(scale or 1.0))
    if n == 0:
        return {"slot": 0.0, "gap": 0.0, "pad_left": 0.0, "pad_right": 0.0, "total_w": 0.0}
    slot = max(20.0, min(float(h) - 8.0 * s, 26.0 * s))
    gap = max(3.0, 4.0 * s)
    pad_left = (12.0 if with_divider else 8.0) * s
    pad_right = 8.0 * s
    total_w = pad_left + n * slot + max(0, n - 1) * gap + pad_right
    return {
        "slot": slot,
        "gap": gap,
        "pad_left": pad_left,
        "pad_right": pad_right,
        "total_w": total_w,
    }


def paint_ai_dock(
    painter: QPainter,
    dock_rect: QRect,
    links: list[dict],
    dark: bool,
    scale: float,
    hovered_idx: int = -1,
    with_divider: bool = True,
) -> list[tuple[QRectF, dict]]:
    """在指定矩形内绘制一排可点击的真实 AI 图标，返回 [(slot_rect, link_dict), ...] 点击热区。"""
    if not links or dock_rect.width() <= 8 or dock_rect.height() <= 8:
        return []

    s = max(1.0, float(scale or 1.0))
    m = ai_dock_metrics(len(links), float(dock_rect.height()), s, with_divider=with_divider)
    slot = m["slot"]
    gap = m["gap"]
    pad_left = m["pad_left"]
    pad_right = m["pad_right"]

    # 若空间偏窄，自动按可用宽度裁剪可完整容纳的图标数量，绝不互相重叠；加 1px 容差防高 DPI 浮点舍入误裁
    avail_for_slots = max(0.0, float(dock_rect.width()) - pad_left - pad_right)
    max_fit = int((avail_for_slots + gap + 1.0) // (slot + gap)) if (slot + gap) > 0 else 0
    if max_fit == 0 and links and float(dock_rect.width()) >= slot:
        max_fit = 1
    visible_links = links[: max(0, max_fit)]
    if not visible_links:
        return []

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    if with_divider:
        div_x = float(dock_rect.left()) + 4.0 * s
        div_h = float(dock_rect.height()) * 0.48
        div_y = float(dock_rect.top()) + (float(dock_rect.height()) - div_h) / 2.0
        div_col = QColor(255, 255, 255, 36) if dark else QColor(15, 23, 42, 28)
        painter.setPen(QPen(div_col, max(1.0, 1.0 * s)))
        painter.drawLine(int(round(div_x)), int(round(div_y)), int(round(div_x)), int(round(div_y + div_h)))

    used_w = len(visible_links) * slot + max(0, len(visible_links) - 1) * gap
    if with_divider:
        start_x = float(dock_rect.left()) + pad_left
    else:
        start_x = float(dock_rect.left()) + max(pad_left, (float(dock_rect.width()) - used_w) / 2.0)
    cy = float(dock_rect.top()) + float(dock_rect.height()) / 2.0

    hitboxes: list[tuple[QRectF, dict]] = []
    rad = max(4.0, slot * 0.27)
    for idx, item in enumerate(visible_links):
        sx = start_x + idx * (slot + gap)
        slot_rect = QRectF(sx, cy - slot / 2.0, slot, slot)
        is_hov = idx == hovered_idx

        if is_hov:
            hov_bg = QColor(255, 255, 255, 36) if dark else QColor(37, 99, 235, 24)
            hov_bd = QColor(255, 255, 255, 68) if dark else QColor(37, 99, 235, 72)
            painter.setPen(QPen(hov_bd, 1.0))
            painter.setBrush(hov_bg)
            painter.drawRoundedRect(slot_rect, rad, rad)
        else:
            # 极淡中性底托，确保黑白或高饱和真实 Logo 在深浅任务栏上均清晰锐利
            idle_bg = QColor(255, 255, 255, 16) if dark else QColor(255, 255, 255, 175)
            idle_bd = QColor(255, 255, 255, 24) if dark else QColor(15, 23, 42, 18)
            painter.setPen(QPen(idle_bd, 0.8))
            painter.setBrush(idle_bg)
            painter.drawRoundedRect(slot_rect.adjusted(0.8, 0.8, -0.8, -0.8), max(3.5, rad - 0.8), max(3.5, rad - 0.8))

        pad = slot * (0.12 if is_hov else 0.16)
        icon_rect = slot_rect.adjusted(pad, pad, -pad, -pad)
        ai_icon_cache.paint_ai_link_icon(painter, icon_rect, item, dark=dark, corner_ratio=0.22)
        hitboxes.append((slot_rect, item))

    painter.restore()
    return hitboxes


class AiLinksViewStrategy(BarViewStrategy):
    """纯 AI 快捷图标常驻视图策略：整条仅显示一排真实高清 AI 图标，单击直达网页。"""

    view_id = VIEW_AI
    label = VIEW_LABELS[VIEW_AI]

    def is_available(self, bar: BarWidget) -> bool:
        return bool(active_ai_links(bar._cfg))

    def desired_width(self, bar: BarWidget, h: float, dpr: float) -> int:
        links = active_ai_links(bar._cfg)
        m = ai_dock_metrics(len(links), h, dpr, with_divider=False)
        return max(int(80 * dpr), int(math.ceil(m["total_w"])))

    def paint(self, bar: BarWidget, painter: QPainter, r: QRect) -> None:
        links = active_ai_links(bar._cfg)
        dark = theme.is_system_dark()
        bar._ai_hitboxes = paint_ai_dock(
            painter,
            r,
            links,
            dark=dark,
            scale=bar._scale,
            hovered_idx=getattr(bar, "_hovered_ai_idx", -1),
            with_divider=False,
        )
