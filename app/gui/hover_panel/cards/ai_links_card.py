"""app/gui/hover_panel/cards/ai_links_card.py — AI 快捷入口卡片（真实高清图标 + 一键直达）"""

from __future__ import annotations

import weakref

from PySide6.QtCore import QObject, QRectF, Qt, QUrl, Slot
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import QGridLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from app.core import ai_icons
from app.core import config as config_mod
from app.styles import ai_icon_cache, tokens

from ..primitives import (
    InnerTile,
    TierCard,
    make_card_header,
    make_ghost_link,
    make_label,
    make_transparent_widget,
)
from .base import BasePanelCard, PanelCardContext


def open_ai_url(url: str) -> bool:
    """使用系统默认浏览器安全打开 http/https AI 网页。"""
    clean = config_mod.normalize_ai_url(url)
    if not clean:
        return False
    return bool(QDesktopServices.openUrl(QUrl(clean)))


class AiIconBadge(QWidget):
    """AI 图标徽章：优先渲染官网真实高清图标或用户自定义图标，未缓存时优雅回退矢量图标。"""

    def __init__(
        self,
        link: dict,
        dark: bool,
        scale: float,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._link = dict(link)
        fallback_accent = tokens.get_tokens(dark).accent
        brand_color = str(self._link.get("color", "") or fallback_accent)
        self._brand = QColor(brand_color) if QColor(brand_color).isValid() else QColor(fallback_accent)
        self._dark = bool(dark)
        self._scale = max(1.0, float(scale))
        sz = tokens.spx(32, self._scale, lo=26)
        self.setFixedSize(sz, sz)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.8, 0.8, -0.8, -0.8)
        rad = float(tokens.spx(9, self._scale, lo=6))

        has_real = ai_icons.resolve_icon_file(self._link) is not None
        if has_real:
            # 真实品牌图标使用 Apple 中性柔和底托，避免与多彩 Logo 串色
            bg = QColor(255, 255, 255, 20 if self._dark else 242)
            bd = QColor(255, 255, 255, 32) if self._dark else QColor(29, 29, 31, 20)
            p.setPen(QPen(bd, 1.0))
            p.setBrush(bg)
            p.drawRoundedRect(r, rad, rad)
            ic_pad = r.width() * 0.14
            ic_rect = r.adjusted(ic_pad, ic_pad, -ic_pad, -ic_pad)
            ai_icon_cache.paint_ai_link_icon(p, ic_rect, self._link, dark=self._dark, corner_ratio=0.22)
        else:
            bg = QColor(self._brand)
            bg.setAlpha(38 if self._dark else 22)
            bd = QColor(self._brand)
            bd.setAlpha(86 if self._dark else 58)
            p.setPen(QPen(bd, 1.0))
            p.setBrush(bg)
            p.drawRoundedRect(r, rad, rad)
            ic_pad = r.width() * 0.22
            ic_rect = r.adjusted(ic_pad, ic_pad, -ic_pad, -ic_pad)
            ai_icon_cache.paint_ai_link_icon(p, ic_rect, self._link, dark=self._dark)
        p.end()


class AiLinkTile(InnerTile):
    """单个 AI 网页快捷瓷砖：液态玻璃悬浮提亮 + 点击即用默认浏览器直达。"""

    def __init__(
        self,
        link: dict,
        dark: bool,
        scale: float,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(dark, scale, interactive=True, accent_hover=True, parent=parent)
        self.link_data = dict(link)
        t = tokens.get_tokens(dark)
        sp = lambda v, lo=1: tokens.spx(v, scale, lo=lo)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(f"{self.link_data['name']}\n{self.link_data['url']}")

        v = QVBoxLayout(self)
        v.setContentsMargins(sp(6, 4), sp(9, 6), sp(6, 4), sp(8, 5))
        v.setSpacing(sp(6, 4))
        v.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.badge = AiIconBadge(self.link_data, dark=dark, scale=scale, parent=self)
        v.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignHCenter)

        name_lbl = make_label(
            str(self.link_data.get("name", "")),
            11 * scale,
            t.text,
            600,
            role="primary",
        )
        name_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        v.addWidget(name_lbl, 0, Qt.AlignmentFlag.AlignHCenter)


class _CardIconSignalBridge(QObject):
    """挂靠在卡片 QWidget 上的弱引用桥接器，卡片重绘重建或浮窗销毁时自动断开全局信号。"""

    def __init__(self, card_ctrl: "AiLinksPanelCard", parent: QObject) -> None:
        super().__init__(parent)
        self._card_ref = weakref.ref(card_ctrl)

    @Slot(str)
    def on_icon_ready(self, url: str) -> None:
        ctrl = self._card_ref()
        if ctrl is not None:
            ctrl._on_icon_ready(url)


class AiLinksPanelCard(BasePanelCard):
    """AI 快捷入口卡片控制器：展示已启用的 AI 网页真实图标网格，支持单击直达与一键全开。"""

    card_id = "ai_links"

    def __init__(self) -> None:
        self.card: QWidget | None = None
        self.tiles: list[AiLinkTile] = []
        self.open_all_btn: QPushButton | None = None
        self._icon_bridge: _CardIconSignalBridge | None = None

    def reset(self) -> None:
        bridge = self._icon_bridge
        self._icon_bridge = None
        if bridge is not None:
            svc = ai_icons.get_ai_icon_service()
            try:
                svc.icon_ready.disconnect(bridge.on_icon_ready)
            except (RuntimeError, TypeError):
                pass
        self.card = None
        self.tiles = []
        self.open_all_btn = None

    def _on_icon_ready(self, _url: str) -> None:
        if self.card is None or self.card.parent() is None:
            return
        for tile in self.tiles:
            try:
                tile.badge.update()
            except RuntimeError:
                pass

    @staticmethod
    def _active_links(cfg: dict) -> list[dict]:
        raw = cfg.get("aiLinks")
        if raw is None:
            links = config_mod.DEFAULT_AI_LINKS
        else:
            links = config_mod.normalize_ai_links(raw)
        return [item for item in links if item.get("enabled", True)]

    def build(self, ctx: PanelCardContext) -> QWidget | None:
        active_links = self._active_links(ctx.cfg)
        if not active_links:
            return None

        dark, scale = ctx.dark, ctx.scale
        t = tokens.get_tokens(dark)
        sp = lambda v, lo=1: tokens.spx(v, scale, lo=lo)

        card = TierCard(dark, scale)
        svc = ai_icons.get_ai_icon_service()
        bridge = _CardIconSignalBridge(self, parent=card)
        svc.icon_ready.connect(bridge.on_icon_ready)
        self._icon_bridge = bridge
        svc.ensure_links(active_links)
        v = QVBoxLayout(card)
        v.setContentsMargins(sp(14, 10), sp(10, 7), sp(14, 10), sp(11, 8))
        v.setSpacing(sp(8, 5))

        open_all_btn: QPushButton | None = None
        if len(active_links) > 1:
            open_all_btn = make_ghost_link("一键全开 ↗", scale, weight=600, hover_tone="accent", px=10.5)
            open_all_btn.setToolTip(f"使用默认浏览器依次打开全部 {len(active_links)} 个 AI 网页")

            def _open_all(_checked: bool = False, urls=[item["url"] for item in active_links], panel=ctx.panel):
                for u in urls:
                    open_ai_url(u)
                panel.close_now()

            open_all_btn.clicked.connect(_open_all)

        v.addWidget(make_card_header("ai_hub", t.accent, "AI 快捷入口", open_all_btn, dark, scale))

        grid_box = make_transparent_widget(card)
        grid = QGridLayout(grid_box)
        grid.setContentsMargins(0, sp(1, 1), 0, 0)
        grid.setHorizontalSpacing(sp(7, 5))
        grid.setVerticalSpacing(sp(7, 5))

        cols = 3 if len(active_links) >= 3 else len(active_links)
        for c in range(cols):
            grid.setColumnStretch(c, 1)

        tiles: list[AiLinkTile] = []
        for idx, item in enumerate(active_links):
            tile = AiLinkTile(item, dark, scale, parent=grid_box)

            def _open_one(url=item["url"], panel=ctx.panel):
                open_ai_url(url)
                panel.close_now()

            tile.clicked.connect(_open_one)
            grid.addWidget(tile, idx // cols, idx % cols)
            tiles.append(tile)

        v.addWidget(grid_box)

        self.card = card
        self.tiles = tiles
        self.open_all_btn = open_all_btn
        return card
