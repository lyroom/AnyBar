"""app/styles/ai_icon_cache.py — AI 真实图标与自定义图标的高清 QPixmap/QIcon 内存缓存与绘制原语

位于 Styles 层，负责将 app.core.ai_icons 解析到的本地位图/SVG 高效渲染到任务栏、悬浮窗与设置中心，
未命中本地缓存时自动回退到 app.styles.icons 矢量图标，确保零闪烁与零帧 I/O。
"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap

from app.core import ai_icons
from app.styles import icons

_PIXMAP_CACHE: dict[tuple[str, int, int], QPixmap] = {}
_ROUNDED_CACHE: dict[tuple[str, int, int, int], QPixmap] = {}
_QICON_CACHE: dict[tuple, QIcon] = {}
# 纯内存文件解析缓存：(url, iconPath) -> (checked_mono, path_or_none, mtime_ns)
# 避免 60 FPS 跑马灯每帧重复执行数十次 NTFS is_file()/stat() 系统调用
_RESOLVED_PATH_CACHE: dict[tuple[str, str], tuple[float, Path | None, int]] = {}
_PATH_CACHE_TTL_SEC = 5.0
_MAX_CACHE_ITEMS = 256


def clear_cache() -> None:
    _PIXMAP_CACHE.clear()
    _ROUNDED_CACHE.clear()
    _QICON_CACHE.clear()
    _RESOLVED_PATH_CACHE.clear()


def _resolve_cached_path(link: dict) -> tuple[Path | None, int]:
    if not isinstance(link, dict):
        return None, 0
    cache_key = (
        str(link.get("url", "") or "").strip(),
        str(link.get("iconPath", "") or "").strip(),
    )
    now = time.monotonic()
    hit = _RESOLVED_PATH_CACHE.get(cache_key)
    if hit is not None and (now - hit[0]) < _PATH_CACHE_TTL_SEC:
        return hit[1], hit[2]

    path = ai_icons.resolve_icon_file(link)
    mtime_ns = 0
    if path is not None:
        try:
            mtime_ns = path.stat().st_mtime_ns
        except OSError:
            path = None
            mtime_ns = 0

    if len(_RESOLVED_PATH_CACHE) >= _MAX_CACHE_ITEMS:
        _RESOLVED_PATH_CACHE.clear()
    _RESOLVED_PATH_CACHE[cache_key] = (now, path, mtime_ns)
    return path, mtime_ns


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


def _load_pixmap_from_resolved(path: Path, mtime_ns: int, size_px: int) -> QPixmap | None:
    px = max(16, int(round(size_px)))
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


def load_ai_pixmap(link: dict, size_px: int) -> QPixmap | None:
    """加载并缓存 AI 入口对应的真实高清图标（自定义 iconPath 优先，其次官网 Favicon 缓存）。"""
    path, mtime_ns = _resolve_cached_path(link)
    if path is None:
        return None
    return _load_pixmap_from_resolved(path, mtime_ns, size_px)


def _get_rounded_pixmap(path: Path, mtime_ns: int, side_px: int, corner_ratio: float) -> QPixmap | None:
    """按目标绘制像素尺寸预烘焙圆角成品位图，避免每帧重复构造 QPainterPath 裁切与缩放。"""
    sz = max(12, int(side_px))
    corner_milli = int(round(max(0.0, min(0.5, float(corner_ratio))) * 1000))
    key = (str(path), mtime_ns, sz, corner_milli)
    cached = _ROUNDED_CACHE.get(key)
    if cached is not None:
        return cached

    src = _load_pixmap_from_resolved(path, mtime_ns, max(24, sz * 2))
    if src is None or src.isNull():
        return None

    out = QPixmap(sz, sz)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    target = QRectF(0.0, 0.0, float(sz), float(sz))
    rad = max(2.0, float(sz) * float(corner_ratio))
    clip = QPainterPath()
    clip.addRoundedRect(target, rad, rad)
    p.setClipPath(clip)
    pw = float(src.width())
    ph = float(src.height())
    if pw > 0 and ph > 0 and abs(pw - ph) > 1.0:
        scale = min(float(sz) / pw, float(sz) / ph)
        dw, dh = pw * scale, ph * scale
        draw_rect = QRectF((float(sz) - dw) / 2.0, (float(sz) - dh) / 2.0, dw, dh)
    else:
        draw_rect = target
    p.drawPixmap(draw_rect, src, QRectF(0.0, 0.0, pw, ph))
    p.end()

    if len(_ROUNDED_CACHE) >= _MAX_CACHE_ITEMS:
        _ROUNDED_CACHE.clear()
    _ROUNDED_CACHE[key] = out
    return out


def paint_ai_link_icon(
    painter: QPainter,
    rect: QRectF,
    link: dict,
    dark: bool,
    corner_ratio: float = 0.24,
) -> bool:
    """在目标矩形内绘制真实高清图标（预烘焙圆角缓存）；若尚无本地真实图标则回退矢量图标。

    返回值表示是否使用了真实位图/SVG（True=真实图标，False=回退矢量图标）。
    """
    side = min(rect.width(), rect.height())
    if side <= 2.0:
        return False
    path, mtime_ns = _resolve_cached_path(link)
    if path is not None:
        side_px = max(12, int(round(side)))
        rounded = _get_rounded_pixmap(path, mtime_ns, side_px, corner_ratio)
        if rounded is not None and not rounded.isNull():
            x0 = rect.x() + (rect.width() - side) / 2.0
            y0 = rect.y() + (rect.height() - side) / 2.0
            painter.drawPixmap(QRectF(x0, y0, side, side), rounded, QRectF(0.0, 0.0, float(rounded.width()), float(rounded.height())))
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
    path, mtime_ns = _resolve_cached_path(link)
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
