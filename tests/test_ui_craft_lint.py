"""tests/test_ui_craft_lint.py — 借鉴 Hallmark sloplint 的桌面版自动化 UI 工艺门禁测试

覆盖四类确定性视觉守卫：
1. Floor（对比度硬底线）：全量 4 套材质预设 × 深浅双色 = 8 套色板的 WCAG 2.1 对比度校验；
2. Craft（微交互与聚焦防抖）：校验输入框 focus 边框宽度恒定、浮窗离场快于入场、玻璃命中 alpha >= 28；
3. Reflex（反硬编码色值）：守卫 app/gui/ 核心控件不回流未令牌化的硬编码色值；
4. Multi-Preset（配置/切换/回滚/渲染）：校验 themePreset 读写、QSS 零告警、实时切换与取消回滚。
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, qInstallMessageHandler
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QDialog

from app.core import config as config_mod
from app.gui.hover_panel import HoverPanel
from app.gui.settings import SettingsDialog
from app.gui.taskbar.widget import BarWidget
from app.styles import qss_engine, theme, tokens

REPO_ROOT = Path(__file__).resolve().parent.parent


def _srgb_channel(v: int) -> float:
    c = float(v) / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def _relative_luminance(hex_color: str) -> float:
    c = QColor(hex_color)
    assert c.isValid(), f"非法颜色值: {hex_color}"
    return 0.2126 * _srgb_channel(c.red()) + 0.7152 * _srgb_channel(c.green()) + 0.0722 * _srgb_channel(c.blue())


def _contrast_ratio(fg: str, bg: str) -> float:
    l1 = _relative_luminance(fg)
    l2 = _relative_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _render_widget(w, width: int, height: int) -> QImage:
    w.resize(width, height)
    img = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    w.render(img)
    return img


class TestWcagContrastFloor:
    """Floor 门禁：4 套预设 × 深浅双色 = 8 套色板全部满足 WCAG 对比度与 Win32 命中红线。"""

    @pytest.mark.parametrize("preset", tokens.VALID_THEME_PRESETS)
    @pytest.mark.parametrize("dark", [False, True])
    def test_palette_wcag_contrast_and_hit_test_floor(self, preset: str, dark: bool):
        t = tokens.get_tokens(dark, preset=preset)
        tag = f"{preset}/{'dark' if dark else 'light'}"

        # 正文主文字：严格达到 WCAG AAA (>= 7.0:1)
        assert _contrast_ratio(t.text, t.canvas) >= 7.0, f"{tag} text/canvas 对比度不足"
        assert _contrast_ratio(t.text, t.surface) >= 7.0, f"{tag} text/surface 对比度不足"

        # 次级正文：严格达到 WCAG AA (>= 4.5:1)
        assert _contrast_ratio(t.text_secondary, t.canvas) >= 4.5, f"{tag} text_secondary/canvas 对比度不足"
        assert _contrast_ratio(t.text_secondary, t.surface) >= 4.5, f"{tag} text_secondary/surface 对比度不足"

        # 辅助标注：清晰可读 (>= 3.8:1)
        assert _contrast_ratio(t.text_muted, t.surface) >= 3.8, f"{tag} text_muted/surface 对比度不足"

        # 主强调色与按钮文字对比度
        assert _contrast_ratio(t.accent, t.surface) >= 3.5, f"{tag} accent/surface 对比度不足"
        assert _contrast_ratio(t.text_on_accent, t.accent) >= 4.0, f"{tag} text_on_accent/accent 对比度不足"

        # 语义状态文字色在卡面上的可读性
        for role_name in ("ok", "warn", "danger"):
            col = getattr(t, role_name)
            assert _contrast_ratio(col, t.surface) >= 3.5, f"{tag} {role_name}/surface 对比度不足"

        # Win32 任务栏常驻条鼠标命中红线（alpha >= 28）
        assert t.glass_top[3] >= 28, f"{tag} glass_top alpha 低于 Win32 命中阈值"
        assert t.glass_bottom[3] >= 28, f"{tag} glass_bottom alpha 低于 Win32 命中阈值"


class TestHallmarkCraftRules:
    """Hallmark 工艺守卫：聚焦防抖、快收慢出动效节奏、反散落硬编码色值。"""

    def test_exit_motion_faster_than_enter(self):
        m = tokens.MOTION
        assert m["panel_out"] <= m["panel_in"] * 0.75, "浮窗离场动效应快于入场（60%~75%）"

    def test_focus_border_width_no_jitter(self):
        settings_css = qss_engine.compile_qss("settings", dark=True, scale=1.0, extra={
            "combo_arrow_clause": "", "cb_ind": 18, "cb_corner": 6, "check_img": "",
        })
        hover_css = qss_engine.compile_qss("hover_panel", dark=True, scale=1.0)
        # Hallmark Gate 39a：输入框 focus 态不改变边框宽度（避免 1px -> 1.5px 抖动）
        focus_blocks = re.findall(r":focus\s*\{[^}]*\}", settings_css + "\n" + hover_css)
        assert focus_blocks, "应存在 :focus 规则"
        for blk in focus_blocks:
            assert "1.5px" not in blk, f":focus 规则不应改变边框宽度引发微跳: {blk}"

    def test_no_legacy_hardcoded_hex_in_gui_widgets(self):
        # 允许存在合理业务色/纯白高光球/用户色板预览的显式白名单文件
        allowlist = {
            "app/gui/hover_panel/cards/weather_card.py",
            "app/gui/settings/pages/bar_style_page.py",
            "app/gui/widgets/controls.py",
            "app/gui/widgets/scroll_label.py",
            "app/gui/taskbar/views/shared_painters.py",
        }
        hex_re = re.compile(r"#[0-9A-Fa-f]{6}\b")
        offenders: dict[str, list[str]] = {}
        for py in (REPO_ROOT / "app" / "gui").rglob("*.py"):
            rel = py.relative_to(REPO_ROOT).as_posix()
            if rel in allowlist:
                continue
            hits = sorted(set(hex_re.findall(py.read_text(encoding="utf-8"))))
            if hits:
                offenders[rel] = hits
        assert offenders == {}, f"发现未走 tokens 的硬编码色值: {offenders}"


class TestMultiPresetConfigAndLiveSwitch:
    """多主题预设配置持久化、QSS 零告警、实时预览切换与取消回滚。"""

    def test_theme_preset_config_default_persist_and_fallback(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config_mod, "CONFIG_DIR", tmp_path)
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")

        cfg = config_mod.load_config()
        assert cfg["style"]["themePreset"] == "apple"

        for preset in tokens.VALID_THEME_PRESETS:
            (tmp_path / "config.json").write_text(
                json.dumps({"style": {"themePreset": preset}}),
                encoding="utf-8",
            )
            assert config_mod.load_config()["style"]["themePreset"] == preset

        (tmp_path / "config.json").write_text(
            json.dumps({"style": {"themePreset": "unknown_theme"}}),
            encoding="utf-8",
        )
        assert config_mod.load_config()["style"]["themePreset"] == "apple"

    @pytest.mark.parametrize("preset", tokens.VALID_THEME_PRESETS)
    @pytest.mark.parametrize("dark", [False, True])
    def test_all_presets_compile_qss_cleanly_and_render(self, qapp, preset: str, dark: bool, monkeypatch):
        prev_preset = theme.get_theme_preset()
        prev_mode = theme.get_theme_mode()
        warnings: list[str] = []

        def _handler(_mode, _ctx, msg):
            if "parse stylesheet" in msg.lower() or "unknown property" in msg.lower():
                warnings.append(msg)

        prev_handler = qInstallMessageHandler(_handler)
        try:
            theme.set_theme_preset(preset)
            theme.set_theme_mode("dark" if dark else "light")
            monkeypatch.setattr(theme, "is_system_dark", lambda: dark)

            dlg = QDialog()
            dlg.setStyleSheet(theme.settings_qss(dark, 18, 1.25))
            dlg.setStyleSheet(theme.dialog_qss(dark, 1.25))
            dlg.setStyleSheet(theme.hover_panel_qss(dark, 1.25))
            dlg.setStyleSheet(theme.menu_qss(dark, 1.25))
            dlg.deleteLater()

            cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
            cfg["style"]["themePreset"] = preset
            cfg["style"]["themeMode"] = "dark" if dark else "light"

            bar = BarWidget(cfg)
            assert not _render_widget(bar, 320, 44).isNull()
            bar.suspend_animations()
            bar.deleteLater()

            panel = HoverPanel()
            panel._cfg = cfg
            panel._build_shell()
            panel._render()
            assert not _render_widget(panel, 408, 520).isNull()
            panel.close_now()
            panel.deleteLater()
            QApplication.processEvents()
        finally:
            qInstallMessageHandler(prev_handler)
            theme.set_theme_preset(prev_preset)
            theme.set_theme_mode(prev_mode)

        assert warnings == [], f"{preset}/{dark} QSS 解析告警: {warnings}"

    def test_settings_dialog_preset_live_switch_and_cancel_rollback(self, qapp):
        prev_preset = theme.get_theme_preset()
        prev_mode = theme.get_theme_mode()
        try:
            cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
            cfg["style"]["themeMode"] = "dark"
            cfg["style"]["themePreset"] = "apple"
            seen_presets: list[str] = []

            dlg = SettingsDialog(
                None,
                cfg,
                preview_callback=lambda c: seen_presets.append(c["style"].get("themePreset", "")),
                initial_tab=3,
            )
            assert dlg._theme_preset_seg is not None
            assert dlg._theme_preset_seg.currentIndex() == 0

            # 切换至 Ribbon（索引 1）和 Dusk（索引 2），实时生效并渲染正常
            dlg._theme_preset_seg.setCurrentIndex(1, notify=True)
            assert theme.get_theme_preset() == "ribbon"
            assert seen_presets[-1] == "ribbon"
            assert not _render_widget(dlg, 860, 680).isNull()

            dlg._theme_preset_seg.setCurrentIndex(2, notify=True)
            assert theme.get_theme_preset() == "dusk"
            assert seen_presets[-1] == "dusk"
            assert not _render_widget(dlg, 860, 680).isNull()

            # 点击取消后，全局预设与预览回调必须回滚至快照 "apple"
            dlg._on_cancel()
            assert theme.get_theme_preset() == "apple"
            assert seen_presets[-1] == "apple"
            dlg.deleteLater()
        finally:
            theme.set_theme_preset(prev_preset)
            theme.set_theme_mode(prev_mode)
