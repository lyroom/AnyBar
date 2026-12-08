"""app/gui/settings/pages/appearance_page.py — 设置中心「界面与浮窗」页（全局主题 / 开机自启 / 悬浮窗卡片排序）"""

from __future__ import annotations

import copy
import weakref
from typing import Any, Callable

from PySide6.QtCore import QObject, QSize, Qt, Slot
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.core import ai_icons
from app.core import config as config_mod
from app.gui import widgets as ui_parts
from app.platform import autostart
from app.styles import ai_icon_cache, icons, qss_engine, theme, tokens

from ..form_helpers import SettingsFormContext, set_edit_text
from .base import BaseSettingsPage

THEME_MODE_KEYS = ("auto", "light", "dark")
THEME_PRESET_KEYS = tokens.VALID_THEME_PRESETS


class _AiIconSignalBridge(QObject):
    """挂靠在设置弹窗 QObject 树上的弱引用桥接器，避免全局 AiIconService 持有已关闭弹窗引用。"""

    def __init__(self, page: "AppearancePage", parent: QObject) -> None:
        super().__init__(parent)
        self._page_ref = weakref.ref(page)

    @Slot(str)
    def on_icon_ready(self, url: str) -> None:
        page = self._page_ref()
        if page is not None:
            page._on_ai_icon_ready(url)


class AppearancePage(BaseSettingsPage):
    """全局深浅主题、视觉材质预设、Windows 开机自启与悬浮窗卡片拖拽排序/显隐配置页。"""

    page_id = "appearance"
    title = "界面与浮窗"

    def __init__(
        self,
        on_theme_mode_selected: Callable[[str], None],
        on_theme_preset_selected: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__()
        self._on_theme_mode_selected = on_theme_mode_selected
        self._on_theme_preset_selected = on_theme_preset_selected
        self.theme_mode_keys = THEME_MODE_KEYS
        self.theme_preset_keys = THEME_PRESET_KEYS
        self.theme_mode_seg: ui_parts.SlidingSegmentedControl | None = None
        self.theme_preset_seg: ui_parts.SlidingSegmentedControl | None = None
        self.autostart_check: ui_parts.ToggleSwitch | None = None
        self.panel_cards_container: ui_parts.AnimatedReorderContainer | None = None
        self.panel_card_items: list[dict[str, Any]] = []
        self._panel_card_entries: list[dict[str, Any]] = []
        self.ai_link_rows: list[dict[str, Any]] = []
        self._ai_links_box: QVBoxLayout | None = None
        self.ai_enable_all_btn: QPushButton | None = None
        self.ai_disable_all_btn: QPushButton | None = None
        self._bulk_updating_ai_links = False
        self._ai_icon_bridge: _AiIconSignalBridge | None = None

    def build(self, ctx: SettingsFormContext) -> QWidget:
        self._ctx = ctx
        self._panel_card_entries = []
        self.ai_link_rows = []
        m = ctx.metrics
        page, lay = ctx.make_scroll_page()

        # 1. 全局外观与系统启动
        g_global = ui_parts.SettingGroupCard(
            ctx.dark, ctx.scale, title="全局外观与启动", icon_name="theme"
        )

        self.theme_mode_seg = ui_parts.SlidingSegmentedControl(
            ["跟随系统", "浅色", "深色"],
            ctx.dark,
            font=ctx.dialog.font(),
            scale=ctx.scale,
            height_log=32.0,
            min_width_log=228.0,
        )
        g_global.add_setting_row(
            "界面主题",
            [self.theme_mode_seg],
            desc="切换整个软件（常驻条、悬浮窗与设置中心）的深浅色外观",
        )

        self.theme_preset_seg = ui_parts.SlidingSegmentedControl(
            [tokens.THEME_PRESET_LABELS[k] for k in THEME_PRESET_KEYS],
            ctx.dark,
            font=ctx.dialog.font(),
            scale=ctx.scale,
            height_log=32.0,
            min_width_log=276.0,
        )
        g_global.add_setting_row(
            "视觉材质预设",
            [self.theme_preset_seg],
            desc="Apple Sequoia / Hallmark Ribbon / Dusk / Console 四套深浅独立调校色板",
        )

        self.autostart_check = ui_parts.ToggleSwitch("随 Windows 登录自动启动", ctx.dark, ctx.scale)
        g_global.add_setting_row("开机自启动", [self.autostart_check])
        lay.addWidget(g_global)

        # 2. 悬浮窗卡片定制与拖拽排序
        reset_cards_btn = ctx.make_action_btn("恢复默认顺序", "reset")
        reset_cards_btn.setFixedHeight(ctx.px(30))
        reset_cards_btn.clicked.connect(self.reset_to_default)

        g_cards_hdr = ui_parts.SettingGroupCard(
            ctx.dark,
            ctx.scale,
            title="悬浮窗卡片定制与排序",
            icon_name="layers",
            header_right=reset_cards_btn,
        )
        tip_w = ctx.make_tip(
            "开启或关闭右侧开关控制卡片显隐；按住每张卡片左侧 ≡ 抓手上下拖拽即可实时排序。"
        )
        tip_w.setContentsMargins(0, ctx.px(6), 0, ctx.px(2))
        g_cards_hdr.add_row(tip_w, divider=False)
        lay.addWidget(g_cards_hdr)

        self.panel_cards_container = ui_parts.AnimatedReorderContainer(
            row_h=m.panel_row_h,
            spacing=ctx.px(8),
            dark=ctx.dark,
            scale=ctx.scale,
        )
        self.panel_cards_container.orderChanged.connect(self._on_order_changed)
        lay.addWidget(self.panel_cards_container)

        # 3. AI 快捷入口自定义管理
        self.ai_enable_all_btn = ctx.make_action_btn("全部开启")
        self.ai_enable_all_btn.setFixedHeight(ctx.px(30))
        self.ai_enable_all_btn.setToolTip("一键开启列表中的全部 AI 快捷入口")
        self.ai_enable_all_btn.clicked.connect(lambda _c=False: self.set_all_ai_links_enabled(True))

        self.ai_disable_all_btn = ctx.make_action_btn("全部关闭")
        self.ai_disable_all_btn.setFixedHeight(ctx.px(30))
        self.ai_disable_all_btn.setToolTip("一键关闭列表中的全部 AI 快捷入口")
        self.ai_disable_all_btn.clicked.connect(lambda _c=False: self.set_all_ai_links_enabled(False))

        reset_ai_btn = ctx.make_action_btn("恢复默认 AI", "reset")
        reset_ai_btn.setFixedHeight(ctx.px(30))
        reset_ai_btn.clicked.connect(self.reset_ai_links_to_default)

        ai_hdr_actions = QWidget()
        qss_engine.set_transparent(ai_hdr_actions)
        ai_hdr_lay = QHBoxLayout(ai_hdr_actions)
        ai_hdr_lay.setContentsMargins(0, 0, 0, 0)
        ai_hdr_lay.setSpacing(ctx.px(6))
        ai_hdr_lay.addWidget(self.ai_enable_all_btn)
        ai_hdr_lay.addWidget(self.ai_disable_all_btn)
        ai_hdr_lay.addWidget(reset_ai_btn)

        g_ai_hdr = ui_parts.SettingGroupCard(
            ctx.dark,
            ctx.scale,
            title="AI 快捷入口管理",
            icon_name="ai_hub",
            header_right=ai_hdr_actions,
        )
        ai_tip = ctx.make_tip(
            "同时用于任务栏常驻 AI 图标栏与悬浮窗卡片；点击左侧图标按钮可自定义本地图片，点刷新可自动抓取官网图标。"
        )
        ai_tip.setContentsMargins(0, ctx.px(6), 0, ctx.px(2))
        g_ai_hdr.add_row(ai_tip, divider=False)
        lay.addWidget(g_ai_hdr)

        ai_list_host = QWidget()
        self._ai_links_box = QVBoxLayout(ai_list_host)
        self._ai_links_box.setContentsMargins(0, 0, 0, 0)
        self._ai_links_box.setSpacing(ctx.px(6))
        lay.addWidget(ai_list_host)
        lay.addWidget(ctx.make_add_btn("+ 添加自定义 AI 网页", self.add_ai_link_row))
        lay.addStretch(1)
        return page

    def reset_to_default(self) -> None:
        self.panel_card_items = copy.deepcopy(config_mod.DEFAULT_PANEL_CARDS)
        self.refresh_ui()
        if self._ctx is not None:
            self._ctx.schedule_preview()
            self._ctx.show_toast("已恢复默认悬浮窗卡片顺序", "info")

    def refresh_ui(self) -> None:
        if self._ctx is None or self.panel_cards_container is None:
            return
        ctx = self._ctx
        m = ctx.metrics
        container = self.panel_cards_container
        container.clear_cards()

        t = tokens.get_tokens(ctx.dark)
        card_icon_map = {
            "schedule": ("schedule", t.warn_solid),
            "todos": ("todo", t.accent),
            "system": ("cpu", t.info),
            "battery": ("battery", t.ok_solid),
            "quotas": ("spark", t.violet),
            "weather": ("weather", t.info),
            "dev": ("git", t.ok_solid),
            "ai_links": ("ai_hub", t.accent),
        }

        self._panel_card_entries = []
        for item in self.panel_card_items:
            cid = item.get("id", "")
            ic_name, ic_color = card_icon_map.get(cid, ("layers", t.accent))
            name = item.get("name") or cid
            desc = item.get("desc") or ""
            is_on = bool(item.get("enabled", True))

            card, h = ctx.make_row_card(height=m.panel_row_h)
            h.setContentsMargins(ctx.px(10), ctx.px(6), ctx.px(14), ctx.px(6))
            h.setSpacing(ctx.px(10))

            handle = ui_parts.ReorderHandle(card, container, dark=ctx.dark, scale=ctx.scale)
            handle.setFixedSize(m.handle_w, ctx.px(40))
            h.addWidget(handle, 0, Qt.AlignmentFlag.AlignVCenter)

            ic_w = icons.IconWidget(ic_name, ic_color if is_on else t.text_disabled, size=ctx.px(16))
            h.addWidget(ic_w, 0, Qt.AlignmentFlag.AlignVCenter)

            v_text = QVBoxLayout()
            v_text.setContentsMargins(0, 0, 0, 0)
            v_text.setSpacing(ctx.px(2))
            v_text.addStretch(1)

            lbl_title = QLabel(name)
            lbl_title.setFont(theme.ui_font(12.5 * ctx.scale, 600))
            qss_engine.set_role(lbl_title, "primary" if is_on else "muted", polish=False)
            v_text.addWidget(lbl_title)

            if desc:
                lbl_desc = QLabel(desc)
                lbl_desc.setFont(theme.ui_font(11 * ctx.scale, 400))
                qss_engine.set_role(lbl_desc, "muted", polish=False)
                v_text.addWidget(lbl_desc)

            v_text.addStretch(1)
            h.addLayout(v_text, 1)

            sw = ui_parts.ToggleSwitch("", ctx.dark, ctx.scale)
            sw.setChecked(is_on)
            h.addWidget(sw, 0, Qt.AlignmentFlag.AlignVCenter)

            def _bind_toggle(cur_item, cur_title_lbl, cur_ic, active_ic_col):
                def _do_toggle(checked: bool):
                    cur_item["enabled"] = bool(checked)
                    qss_engine.set_role(cur_title_lbl, "primary" if checked else "muted", polish=True)
                    cur_ic.set_color(active_ic_col if checked else t.text_disabled)
                    ctx.schedule_preview()
                return _do_toggle

            sw.toggled.connect(_bind_toggle(item, lbl_title, ic_w, ic_color))
            self._panel_card_entries.append({"item": item, "card": card})
            container.add_card(card)

    def _on_order_changed(self) -> None:
        if self.panel_cards_container is None or not self._panel_card_entries:
            return
        item_of = {e["card"]: e["item"] for e in self._panel_card_entries}
        entry_of = {e["card"]: e for e in self._panel_card_entries}
        ordered_items, ordered_entries = [], []
        for c in self.panel_cards_container.cards():
            if c in item_of:
                ordered_items.append(item_of[c])
                ordered_entries.append(entry_of[c])
        for e in self._panel_card_entries:
            if e not in ordered_entries:
                ordered_items.append(e["item"])
                ordered_entries.append(e)
        self.panel_card_items = ordered_items
        self._panel_card_entries = ordered_entries
        if self._ctx is not None:
            self._ctx.schedule_preview()

    def _refresh_ai_row_icon(self, entry: dict[str, Any]) -> None:
        if self._ctx is None:
            return
        ctx = self._ctx
        btn: QPushButton = entry["icon_btn"]
        link_snap = {
            "id": entry["id"],
            "name": entry["name"].text().strip(),
            "url": entry["url"].text().strip(),
            "icon": entry["icon"],
            "iconPath": entry["iconPath"],
            "color": entry["color"],
        }
        ic_sz = ctx.px(18)
        btn.setIcon(ai_icon_cache.make_ai_qicon(link_snap, size_px=ic_sz, dark=ctx.dark))
        btn.setIconSize(QSize(ic_sz, ic_sz))
        tip_extra = f"\n当前自定义图标：{entry['iconPath']}" if entry["iconPath"] else "\n当前使用网站自动抓取图标"
        btn.setToolTip(f"点击选择本地自定义图标（PNG / ICO / JPG / SVG / WEBP）{tip_extra}")

    def _on_ai_icon_ready(self, _url: str) -> None:
        for entry in list(self.ai_link_rows):
            try:
                self._refresh_ai_row_icon(entry)
            except RuntimeError:
                pass

    def _pick_custom_ai_icon(self, entry: dict[str, Any]) -> None:
        if self._ctx is None:
            return
        ctx = self._ctx
        path, _ = QFileDialog.getOpenFileName(
            ctx.dialog,
            "选择自定义 AI 图标",
            "",
            "图片文件 (*.png *.ico *.jpg *.jpeg *.webp *.svg);;所有文件 (*.*)",
        )
        if not path:
            return
        imported = ai_icons.import_custom_icon(path, link_id=entry["id"] or entry["name"].text().strip())
        if not imported:
            ctx.show_toast("无法识别该图标文件，请选择常见图片格式", "warn")
            return
        entry["iconPath"] = imported
        ai_icon_cache.clear_cache()
        self._refresh_ai_row_icon(entry)
        ctx.schedule_preview()
        ctx.show_toast("已应用自定义图标", "ok")

    def _refetch_ai_icon(self, entry: dict[str, Any]) -> None:
        if self._ctx is None:
            return
        ctx = self._ctx
        url = config_mod.normalize_ai_url(entry["url"].text())
        if not url:
            ctx.show_toast("请先填写有效的网页链接", "warn")
            return
        entry["iconPath"] = ""
        ai_icon_cache.clear_cache()
        self._refresh_ai_row_icon(entry)
        ai_icons.get_ai_icon_service().ensure_links([{"url": url, "iconPath": ""}], force=True)
        ctx.schedule_preview()
        ctx.show_toast("正在重新抓取官网图标...", "info")

    def add_ai_link_row(self, item: dict[str, Any] | None = None) -> dict[str, Any]:
        assert self._ctx is not None and self._ai_links_box is not None
        ctx = self._ctx
        m = ctx.metrics
        t = tokens.get_tokens(ctx.dark)
        data = item if isinstance(item, dict) else {}

        icon_name = str(data.get("icon", "") or "external")
        if icon_name not in icons.ICON_PAINTERS:
            icon_name = "external"
        icon_path = str(data.get("iconPath", "") or "").strip()
        color = str(data.get("color", "") or t.accent)
        link_id = str(data.get("id", "") or "")
        is_on = bool(data.get("enabled", True))

        card, h = ctx.make_row_card()
        h.setContentsMargins(ctx.px(8), ctx.px(6), ctx.px(8), ctx.px(6))
        h.setSpacing(ctx.px(7))

        icon_btn = QPushButton()
        icon_btn.setObjectName("iconToolBtn")
        icon_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        icon_btn.setAutoDefault(False)
        icon_btn.setDefault(False)
        icon_btn.setFixedSize(m.edit_h, m.edit_h)
        h.addWidget(icon_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        name_edit = QLineEdit()
        name_edit.setPlaceholderText("显示名称（如 ChatGPT）")
        name_edit.setFixedWidth(ctx.px(106))
        name_edit.setFixedHeight(m.edit_h)
        set_edit_text(name_edit, str(data.get("name", "") or ""))
        h.addWidget(name_edit, 0, Qt.AlignmentFlag.AlignVCenter)

        url_edit = QLineEdit()
        url_edit.setPlaceholderText("https://...")
        url_edit.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        url_edit.setFixedHeight(m.edit_h)
        set_edit_text(url_edit, str(data.get("url", "") or ""))
        h.addWidget(url_edit, 1, Qt.AlignmentFlag.AlignVCenter)

        fetch_btn = QPushButton()
        fetch_btn.setObjectName("iconToolBtn")
        fetch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        fetch_btn.setAutoDefault(False)
        fetch_btn.setDefault(False)
        fetch_btn.setFixedSize(m.edit_h, m.edit_h)
        fetch_btn.setIcon(icons.make_qicon("refresh", t.text_muted, size=ctx.px(13)))
        fetch_btn.setIconSize(QSize(ctx.px(13), ctx.px(13)))
        fetch_btn.setToolTip("重新自动抓取该网址的官网真实图标（并重置自定义图标）")
        h.addWidget(fetch_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        sw = ui_parts.ToggleSwitch("", ctx.dark, ctx.scale)
        sw.setChecked(is_on)
        h.addWidget(sw, 0, Qt.AlignmentFlag.AlignVCenter)

        entry: dict[str, Any] = {
            "id": link_id,
            "icon": icon_name,
            "iconPath": icon_path,
            "color": color,
            "name": name_edit,
            "url": url_edit,
            "enabled": sw,
            "icon_btn": icon_btn,
            "fetch_btn": fetch_btn,
            "card": card,
        }
        self._refresh_ai_row_icon(entry)

        def _remove_this(_checked: bool = False, e=entry):
            if e in self.ai_link_rows:
                self.ai_link_rows.remove(e)
            if self._ai_links_box is not None:
                self._ai_links_box.removeWidget(e["card"])
            e["card"].deleteLater()
            self._sync_ai_bulk_buttons()
            ctx.schedule_preview()

        trash = ctx.make_del_btn(_remove_this)
        h.addWidget(trash, 0, Qt.AlignmentFlag.AlignVCenter)

        icon_btn.clicked.connect(lambda _c=False, e=entry: self._pick_custom_ai_icon(e))
        fetch_btn.clicked.connect(lambda _c=False, e=entry: self._refetch_ai_icon(e))

        def _on_url_done(e=entry):
            if not e["iconPath"]:
                url = config_mod.normalize_ai_url(e["url"].text())
                if url:
                    ai_icons.get_ai_icon_service().ensure_links([{"url": url, "iconPath": ""}])
            self._refresh_ai_row_icon(e)

        def _on_ai_row_toggled(_checked: bool) -> None:
            if self._bulk_updating_ai_links:
                return
            self._sync_ai_bulk_buttons()
            ctx.schedule_preview()

        url_edit.editingFinished.connect(_on_url_done)
        sw.toggled.connect(_on_ai_row_toggled)
        name_edit.textChanged.connect(ctx.schedule_preview)
        url_edit.textChanged.connect(ctx.schedule_preview)

        self.ai_link_rows.append(entry)
        self._ai_links_box.addWidget(card)
        self._sync_ai_bulk_buttons()
        return entry

    def _sync_ai_bulk_buttons(self) -> None:
        total = len(self.ai_link_rows)
        enabled_cnt = sum(1 for e in self.ai_link_rows if e["enabled"].isChecked())
        if self.ai_enable_all_btn is not None:
            try:
                self.ai_enable_all_btn.setEnabled(total > 0 and enabled_cnt < total)
            except RuntimeError:
                pass
        if self.ai_disable_all_btn is not None:
            try:
                self.ai_disable_all_btn.setEnabled(total > 0 and enabled_cnt > 0)
            except RuntimeError:
                pass

    def set_all_ai_links_enabled(self, enabled: bool) -> None:
        target = bool(enabled)
        if not self.ai_link_rows:
            self._sync_ai_bulk_buttons()
            return
        changed = False
        self._bulk_updating_ai_links = True
        try:
            for entry in self.ai_link_rows:
                sw = entry["enabled"]
                if sw.isChecked() != target:
                    sw.setChecked(target)
                    changed = True
        finally:
            self._bulk_updating_ai_links = False
        self._sync_ai_bulk_buttons()
        if changed and self._ctx is not None:
            self._ctx.schedule_preview()
            self._ctx.show_toast(
                "已全部开启 AI 快捷入口" if target else "已全部关闭 AI 快捷入口",
                "info",
            )

    def _clear_ai_link_rows(self) -> None:
        if self._ai_links_box is None:
            self.ai_link_rows = []
            self._sync_ai_bulk_buttons()
            return
        for entry in list(self.ai_link_rows):
            self._ai_links_box.removeWidget(entry["card"])
            entry["card"].deleteLater()
        self.ai_link_rows = []
        self._sync_ai_bulk_buttons()

    def reset_ai_links_to_default(self) -> None:
        self._clear_ai_link_rows()
        for item in copy.deepcopy(config_mod.DEFAULT_AI_LINKS):
            self.add_ai_link_row(item)
        if self._ctx is not None:
            self._ctx.schedule_preview()
            self._ctx.show_toast("已恢复默认 AI 快捷入口", "info")

    def sync_theme_mode_selection(self, mode: str) -> None:
        if self.theme_mode_seg is not None:
            tm_idx = THEME_MODE_KEYS.index(mode) if mode in THEME_MODE_KEYS else 0
            self.theme_mode_seg.setCurrentIndex(tm_idx, notify=False)

    def sync_theme_preset_selection(self, preset: str) -> None:
        if self.theme_preset_seg is not None:
            tp_idx = THEME_PRESET_KEYS.index(preset) if preset in THEME_PRESET_KEYS else 0
            self.theme_preset_seg.setCurrentIndex(tp_idx, notify=False)

    def load(self, cfg: dict[str, Any]) -> None:
        style = cfg.get("style") or {}
        cur_tm = str(style.get("themeMode", "auto") or "auto")
        self.sync_theme_mode_selection(cur_tm)
        cur_tp = str(style.get("themePreset", "apple") or "apple")
        self.sync_theme_preset_selection(cur_tp)

        if self.autostart_check is not None:
            self.autostart_check.setChecked(autostart.is_enabled())

        panel_cards = cfg.get("panelCards")
        if isinstance(panel_cards, list) and panel_cards:
            self.panel_card_items = copy.deepcopy(panel_cards)
        else:
            self.panel_card_items = copy.deepcopy(config_mod.DEFAULT_PANEL_CARDS)
        self.refresh_ui()

        self._clear_ai_link_rows()
        raw_links = cfg.get("aiLinks")
        links = config_mod.DEFAULT_AI_LINKS if raw_links is None else config_mod.normalize_ai_links(raw_links)
        for item in links:
            self.add_ai_link_row(item)
        svc = ai_icons.get_ai_icon_service()
        if self._ai_icon_bridge is None and self._ctx is not None:
            bridge = _AiIconSignalBridge(self, parent=self._ctx.dialog)
            svc.icon_ready.connect(bridge.on_icon_ready)
            self._ai_icon_bridge = bridge
        svc.ensure_links(links)

    def collect(self, cfg: dict[str, Any]) -> None:
        style = cfg.setdefault("style", {})
        if self.theme_mode_seg is not None:
            tm_idx = self.theme_mode_seg.currentIndex()
            if 0 <= tm_idx < len(THEME_MODE_KEYS):
                style["themeMode"] = THEME_MODE_KEYS[tm_idx]
        if self.theme_preset_seg is not None:
            tp_idx = self.theme_preset_seg.currentIndex()
            if 0 <= tp_idx < len(THEME_PRESET_KEYS):
                style["themePreset"] = THEME_PRESET_KEYS[tp_idx]
        cfg["panelCards"] = copy.deepcopy(self.panel_card_items)
        raw_links = []
        for idx, e in enumerate(self.ai_link_rows):
            url = config_mod.normalize_ai_url(e["url"].text())
            if not url:
                continue
            name = e["name"].text().strip() or f"AI {idx + 1}"
            raw_links.append({
                "id": e["id"] or f"custom_{idx + 1}",
                "name": name,
                "url": url,
                "icon": e["icon"],
                "iconPath": e.get("iconPath", ""),
                "color": e["color"],
                "enabled": e["enabled"].isChecked(),
            })
        cfg["aiLinks"] = raw_links

    def connect_preview(self) -> None:
        if self.theme_mode_seg is not None:
            self.theme_mode_seg.currentChanged.connect(self._handle_seg_changed)
        if self.theme_preset_seg is not None:
            self.theme_preset_seg.currentChanged.connect(self._handle_preset_seg_changed)

    def _handle_seg_changed(self, idx: int) -> None:
        if 0 <= idx < len(THEME_MODE_KEYS):
            self._on_theme_mode_selected(THEME_MODE_KEYS[idx])

    def _handle_preset_seg_changed(self, idx: int) -> None:
        if self._on_theme_preset_selected is not None and 0 <= idx < len(THEME_PRESET_KEYS):
            self._on_theme_preset_selected(THEME_PRESET_KEYS[idx])

    def apply_side_effects(self) -> None:
        if self.autostart_check is None:
            return
        if self.autostart_check.isChecked():
            autostart.enable()
        else:
            autostart.disable()

    def on_scale_changed(self, dark: bool, scale: float) -> None:
        if self.panel_cards_container is not None and self._ctx is not None:
            self.panel_cards_container.set_dark_scale(
                dark, scale, self._ctx.metrics.panel_row_h, self._ctx.px(8)
            )

    def cleanup(self) -> None:
        bridge = self._ai_icon_bridge
        self._ai_icon_bridge = None
        if bridge is not None:
            svc = ai_icons.get_ai_icon_service()
            try:
                svc.icon_ready.disconnect(bridge.on_icon_ready)
            except (RuntimeError, TypeError):
                pass
            try:
                bridge.deleteLater()
            except RuntimeError:
                pass
