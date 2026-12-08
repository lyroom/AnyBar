"""app/gui/taskbar/views/battery_view.py — Apple 环形电量徽章常驻条视图策略

彻底区别于系统硬件/算力套餐的横条遥测风格：
- 每个无线设备渲染为「精致电量进度圆环（内嵌居中品类矢量图标）+ 右侧无衬线百分比」；
- 零长名称截断省略号，支持低电红环呼吸光晕与充电态纯矢量闪电标识；
- 宽度紧凑，与右侧内联 AI 快捷图标坞自然共存。
"""

from __future__ import annotations

import math
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QRadialGradient

from app.styles import icons, theme, tokens

from . import BarViewStrategy, VIEW_BATTERY, VIEW_LABELS

if TYPE_CHECKING:
    from app.gui.taskbar.widget import BarWidget


def _battery_numeric_font(cfg_style: dict, scale: float, h: float) -> QFont:
    """电量数字专用无衬线字体栈，确保百分比数字锐利现代且不受正文衬线字体影响。"""
    s = max(1.0, float(scale or 1.0))
    font_size = max(8, min(16, int(cfg_style.get("fontSize", 10))))
    t_norm = (font_size - 8) / 8.0
    inset_y = max(2.5, 3.0 * s)
    inner_h = max(20.0, float(h) - inset_y * 2.0)
    px = max(11, int(round(inner_h * (0.31 + 0.11 * t_norm))))

    f = QFont()
    f.setFamilies(["Segoe UI Variable Display", "Segoe UI", "Microsoft YaHei UI"])
    f.setPixelSize(px)
    f.setWeight(QFont.Weight.DemiBold if bool(cfg_style.get("bold", True)) else QFont.Weight.Medium)
    return f


def _badge_colors(q: dict, dark: bool) -> tuple[QColor, QColor, QColor, bool, bool]:
    """返回 (ring_color, icon_color, text_color, is_charging, is_urgent)。"""
    t = tokens.get_tokens(dark)
    raw_val = q["ratio"] if q.get("ratio") is not None else q.get("frac", 0.0)
    ratio = max(0.0, min(1.0, float(raw_val)))
    is_charging = bool(q.get("charging", False))
    is_urgent = bool(q.get("low_battery", False)) and not is_charging

    if is_charging:
        ring_c = QColor(t.ok_solid)
        icon_c = QColor(t.ok)
        text_c = QColor(t.ok)
    elif is_urgent:
        ring_c = QColor(t.danger_solid)
        icon_c = QColor(t.danger)
        text_c = QColor(t.danger)
    elif ratio <= 0.50:
        ring_c = QColor(t.warn_solid)
        icon_c = QColor(t.text)
        text_c = QColor(t.text)
    else:
        ring_c = QColor(t.ok_solid)
        icon_c = QColor(t.text)
        text_c = QColor(t.text)
    return ring_c, icon_c, text_c, is_charging, is_urgent


def compute_battery_badges_layout(bar: BarWidget, w: int, h: float):
    """测算环形电量徽章水平布局：圆环(含品类图标) + 百分比(可选矢量闪电) + 细竖线分隔。"""
    devices = list(bar._source_tiles.get("battery") or [])[:4]
    n = len(devices)
    if not n:
        return [], 0.0

    s = max(1.0, float(bar._scale or 1.0))
    f_val = _battery_numeric_font(bar._cfg["style"], s, h)
    fm_val = QFontMetrics(f_val)

    ring_r = max(9.5, min(float(h) * 0.295, 16.5 * s))
    ring_d = ring_r * 2.0
    outer_pad = 12.0 * s
    ring_text_gap = 6.5 * s
    bolt_slot = 10.5 * s
    item_gap = 15.0 * s

    pct_slot_w = float(fm_val.horizontalAdvance("100%"))
    badge_specs = []
    for q in devices:
        pct = int(q.get("percent", round(float(q.get("ratio", 0.0)) * 100)))
        val_txt = f"{max(0, min(100, pct))}%"
        charging = bool(q.get("charging", False))
        tw = float(fm_val.horizontalAdvance(val_txt))
        # 按 "100%" 预留稳定数字槽位，避免电量在 9% <-> 10% 或 99% <-> 100% 变化时触发条宽抖动
        tw_slot = max(tw, pct_slot_w)
        bw = ring_d + ring_text_gap + (bolt_slot if charging else 0.0) + tw_slot + 3.0 * s
        badge_specs.append((q, val_txt, charging, tw_slot, bw))

    total_content = sum(b[4] for b in badge_specs) + item_gap * (n - 1)
    total = total_content + outer_pad * 2.0

    if w > 0:
        avail = max(60.0, float(w) - outer_pad * 2.0)
        if avail < total_content and n > 1:
            excess = total_content - avail
            shrink_gap = min(item_gap - 7.0 * s, excess / max(1, n - 1))
            item_gap_draw = max(7.0 * s, item_gap - shrink_gap)
            total_draw = sum(b[4] for b in badge_specs) + item_gap_draw * (n - 1)
            x = max(outer_pad * 0.5, (float(w) - total_draw) / 2.0)
        else:
            item_gap_draw = item_gap
            x = max(outer_pad, (float(w) - total_content) / 2.0)
    else:
        item_gap_draw = item_gap
        x = outer_pad

    items = []
    for idx, (q, val_txt, charging, tw, bw) in enumerate(badge_specs):
        sep_x = (x + bw + item_gap_draw / 2.0) if idx < n - 1 else None
        items.append(
            {
                "x": x,
                "w": bw,
                "ring_r": ring_r,
                "ring_gap": ring_text_gap,
                "bolt_slot": bolt_slot if charging else 0.0,
                "val_txt": val_txt,
                "val_w": tw,
                "charging": charging,
                "q": q,
                "sep_x": sep_x,
            }
        )
        x += bw + item_gap_draw
    return items, total


class BatteryViewStrategy(BarViewStrategy):
    """Apple 环形电量徽章视图策略（圆环内嵌品类矢量图标 + 右侧大号无衬线百分比）。"""

    view_id = VIEW_BATTERY
    label = VIEW_LABELS[VIEW_BATTERY]

    def is_available(self, bar: BarWidget) -> bool:
        src_cfg = bar._cfg.get("sources") or {}
        return bool(src_cfg.get("battery", {}).get("enabled", True) and bar._source_tiles.get("battery"))

    def desired_width(self, bar: BarWidget, h: float, dpr: float) -> int:
        _, total = compute_battery_badges_layout(bar, 0, h)
        cfg_w = int(bar._cfg["style"].get("width", 330))
        max_w = int(max(cfg_w, 560) * dpr)
        return max(int(88 * dpr), min(int(math.ceil(total)), max_w))

    def paint(self, bar: BarWidget, painter: QPainter, r: QRect) -> None:
        h = float(r.height())
        items, _total = compute_battery_badges_layout(bar, r.width(), h)
        if not items:
            return

        dark = theme.is_system_dark()
        s = max(1.0, float(bar._scale or 1.0))
        f_val = _battery_numeric_font(bar._cfg["style"], s, h)

        track_c = QColor(255, 255, 255, 36) if dark else QColor(15, 23, 42, 28)
        dial_fill = QColor(255, 255, 255, 11) if dark else QColor(15, 23, 42, 9)
        sep_c = QColor(255, 255, 255, 22) if dark else QColor(15, 23, 42, 20)

        pen_w = max(2.0, 2.35 * s)
        cy = h / 2.0
        now_mono = time.monotonic()

        for idx, it in enumerate(items):
            q = it["q"]
            x = float(it["x"])
            ring_r = float(it["ring_r"])
            cx = x + ring_r

            raw_val = q["ratio"] if q.get("ratio") is not None else q.get("frac", 0.0)
            raw_ratio = max(0.0, min(1.0, float(raw_val)))
            ring_key = f"battery:{q.get('device_key') or q.get('id') or idx}"
            ratio = bar._display_ring_ratio(ring_key, raw_ratio)

            ring_c, icon_c, text_c, is_charging, is_urgent = _badge_colors(q, dark)

            # 1. 低电脉冲光晕 / 悬停微光
            if is_urgent:
                pulse = 0.5 + 0.5 * math.sin(now_mono * 3.4)
                halo_r = ring_r + (3.2 + 2.2 * pulse) * s
                halo = QRadialGradient(cx, cy, halo_r)
                halo.setColorAt(0.55, QColor(ring_c.red(), ring_c.green(), ring_c.blue(), int(70 + 60 * pulse)))
                halo.setColorAt(1.0, QColor(ring_c.red(), ring_c.green(), ring_c.blue(), 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(QPointF(cx, cy), halo_r, halo_r)
            elif is_charging or bar._hover_progress > 0.05:
                alpha = int(48 if is_charging else 38 * bar._hover_progress)
                halo_r = ring_r + 2.6 * s
                halo = QRadialGradient(cx, cy, halo_r)
                halo.setColorAt(0.58, QColor(ring_c.red(), ring_c.green(), ring_c.blue(), alpha))
                halo.setColorAt(1.0, QColor(ring_c.red(), ring_c.green(), ring_c.blue(), 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(halo)
                painter.drawEllipse(QPointF(cx, cy), halo_r, halo_r)

            # 2. 精致表盘内底 + 轨道圆环
            arc_r = ring_r - pen_w * 0.5
            arc_rect = QRectF(cx - arc_r, cy - arc_r, arc_r * 2.0, arc_r * 2.0)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dial_fill)
            painter.drawEllipse(QPointF(cx, cy), arc_r, arc_r)

            track_pen = QPen(track_c, pen_w)
            track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(track_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(arc_rect)

            # 3. 电量进度弧（12 点钟起顺时针）
            if ratio > 0.008:
                prog_pen = QPen(ring_c, pen_w)
                prog_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(prog_pen)
                span = int(round(-ratio * 360.0 * 16.0))
                painter.drawArc(arc_rect, 90 * 16, span)

            # 4. 圆环居中品类矢量图标（鼠/耳/键/手柄/蓝牙）
            ic_side = max(10.0, arc_r * 1.18)
            ic_rect = QRectF(cx - ic_side / 2.0, cy - ic_side / 2.0, ic_side, ic_side)
            ic_name = str(q.get("icon_name") or "bluetooth")
            icons.paint_icon(painter, ic_rect, ic_name, icon_c, pen_w=1.55)

            # 5. 右侧百分比（充电态前附纯矢量闪电图标）
            tx = x + ring_r * 2.0 + float(it["ring_gap"])
            bolt_slot = float(it["bolt_slot"])
            if bolt_slot > 0.0:
                b_side = max(9.5, 10.5 * s)
                icons.paint_icon(
                    painter,
                    QRectF(tx - 1.0 * s, cy - b_side / 2.0, b_side, b_side),
                    "bolt",
                    ring_c,
                    pen_w=1.65,
                )
                tx += bolt_slot

            painter.setFont(f_val)
            painter.setPen(text_c)
            painter.drawText(
                QRectF(tx, 0.0, float(it["val_w"]) + 4.0 * s, h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                str(it["val_txt"]),
            )

            # 6. 设备间极细竖分隔线
            if it.get("sep_x") is not None:
                sx = float(it["sep_x"])
                painter.setPen(QPen(sep_c, max(1.0, 1.0 * s)))
                painter.drawLine(QPointF(sx, h * 0.28), QPointF(sx, h * 0.72))
