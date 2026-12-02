"""app/styles/ai_icon_cache.py — AI 真实图标与自定义图标的高清 QPixmap/QIcon 内存缓存与绘制原语

位于 Styles 层，负责将 app.core.ai_icons 解析到的本地位图/SVG 高效渲染到任务栏、悬浮窗与设置中心，
未命中本地缓存时自动回退到 app.styles.icons 矢量图标，确保零闪烁与零帧 I/O。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap

from app.core import ai_icons
from app.styles import icons

_PIXMAP_CACHE: dict[tuple[str, int, int], QPixmap] = {}
_QICON_CACHE: dict[tuple, QIcon] = {}
_MAX_CACHE_ITEMS = 256


def clear_cache() -> None:
    _PIXMAP_CACHE.clear()
    _QICON_CACHE.clear()


def _render_svg_pixmap(path: Path, px: int) -> QPixmap | None:
    try:
        from PySide6.QtSvg import QSvgRenderer

        renderer = QSvgRenderer(str(path))
        if not renderer.isValid():
            return None
        pm = QPixmap(px, px)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(p, QRectF(0.0, 0.0, float(px), float(px)))
        p.end()
        return pm
    except Exception:
        return None


def load_ai_pixmap(link: dict, size_px: int) -> QPixmap | None:
    """加载并缓存 AI 入口对应的真实高清图标（自定义 iconPath 优先，其次官网 Favicon 缓存）。"""
    path = ai_icons.resolve_icon_file(link)
    if path is None:
        return None
    px = max(16, int(round(size_px)))
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        return None

    key = (str(path), mtime_ns, px)
    cached = _PIXMAP_CACHE.get(key)
    if cached is not None:
        return cached

    if path.suffix.lower() == ".svg":
        pm = _render_svg_pixmap(path, px)
    else:
        raw = QPixmap(str(path))
        if raw.isNull():
            return None
        pm = raw.scaled(
            px,
            px,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    if pm is None or pm.isNull():
        return None
    if len(_PIXMAP_CACHE) >= _MAX_CACHE_ITEMS:
        _PIXMAP_CACHE.clear()
    _PIXMAP_CACHE[key] = pm
    return pm


def paint_ai_link_icon(
    painter: QPainter,
    rect: QRectF,
    link: dict,
    dark: bool,
    corner_ratio: float = 0.24,
) -> bool:
    """在目标矩形内绘制真实高清图标（圆角裁切平滑缩放）；若尚无本地真实图标则回退矢量图标。

    返回值表示是否使用了真实位图/SVG（True=真实图标，False=回退矢量图标）。
    """
    side = min(rect.width(), rect.height())
    if side <= 2.0:
        return False
    px = max(24, int(round(side * 2.0)))
    pm = load_ai_pixmap(link, px)
    if pm is not None and not pm.isNull():
        x0 = rect.x() + (rect.width() - side) / 2.0
        y0 = rect.y() + (rect.height() - side) / 2.0
        target = QRectF(x0, y0, side, side)
        rad = max(2.0, side * corner_ratio)
        clip = QPainterPath()
        clip.addRoundedRect(target, rad, rad)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setClipPath(clip)
        # 居中按纵横比放入目标正方形，避免非 1:1 图标被拉伸变形
        pw = float(pm.width())
        ph = float(pm.height())
        if pw > 0 and ph > 0 and abs(pw - ph) > 1.0:
            scale = min(side / pw, side / ph)
            dw, dh = pw * scale, ph * scale
            draw_rect = QRectF(
                target.x() + (side - dw) / 2.0,
                target.y() + (side - dh) / 2.0,
                dw,
                dh,
            )
        else:
            draw_rect = target
        painter.drawPixmap(draw_rect, pm, QRectF(0.0, 0.0, pw, ph))
        painter.restore()
        return True

    # 离线或尚未抓取完成时优雅回退到内置矢量图标
    icon_name = str(link.get("icon", "") or "external")
    if icon_name not in icons.ICON_PAINTERS:
        icon_name = "external"
    brand = QColor(str(link.get("color", "") or "#3B82F6"))
    if not brand.isValid():
        brand = QColor("#3B82F6")
    if dark and brand.lightness() < 150:
        brand = brand.lighter(128)
    icons.paint_icon(painter, rect, icon_name, brand, pen_w=1.65)
    return False


def make_ai_qicon(link: dict, size_px: int = 20, dark: bool = False) -> QIcon:
    """生成用于设置页预览按钮与菜单的高清 2x QIcon（真实图标优先，矢量兜底，带内存缓存）。"""
    sz = max(14, int(round(size_px)))
    path = ai_icons.resolve_icon_file(link)
    mtime_ns = 0
    if path is not None:
        try:
            mtime_ns = path.stat().st_mtime_ns
        except OSError:
            path = None
    key = (
        str(path) if path is not None else "",
        mtime_ns,
        str(link.get("icon", "")),
        str(link.get("color", "")),
        sz,
        bool(dark),
    )
    cached = _QICON_CACHE.get(key)
    if cached is not None:
        return cached
    pm = QPixmap(sz * 2, sz * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    paint_ai_link_icon(p, QRectF(0.0, 0.0, float(sz), float(sz)), link, dark=dark)
    p.end()
    ic = QIcon(pm)
    if len(_QICON_CACHE) >= _MAX_CACHE_ITEMS:
        _QICON_CACHE.clear()
    _QICON_CACHE[key] = ic
    return ic
