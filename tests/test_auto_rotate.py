"""tests/test_auto_rotate.py — 任务栏视图自动切换配置、纯逻辑算法、状态机、右键菜单与设置页综合测试。"""

from __future__ import annotations

import copy
import json

import pytest
from PySide6.QtWidgets import QApplication

from app.core import config as config_mod
from app.gui.settings import SettingsDialog
from app.gui.taskbar.menu_builder import BarContextMenuBuilder
from app.gui.taskbar.widget import BarWidget


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_full_cfg(**style_overrides) -> dict:
    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    cfg["style"].update(style_overrides)
    return cfg


def _make_populated_bar(cfg: dict) -> BarWidget:
    bar = BarWidget(cfg)
    bar.set_source_tiles(
        "system",
        [{"id": "cpu", "name": "CPU", "center_text": "24%", "frac": 0.24}],
    )
    bar.set_source_tiles(
        "weather",
        [
            {
                "id": "weather",
                "name": "上海",
                "center_text": "22°",
                "sub_text": "晴",
                "weather_info": {"city": "上海", "condition": "晴", "kind": "sunny", "is_day": True},
            }
        ],
    )
    return bar


class TestAutoRotateConfig:
    def test_defaults_loaded(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")
        cfg = config_mod.load_config()
        st = cfg["style"]
        assert st["autoRotate"] is False
        assert st["autoRotateSec"] == 10
        assert st["autoRotatePauseOnHover"] is True
        assert [x["id"] for x in st["autoRotateViews"]] == [
            "schedule",
            "system",
            "battery",
            "weather",
            "quota",
            "ai",
        ]
        assert [x["enabled"] for x in st["autoRotateViews"]] == [True, True, True, True, True, False]

    def test_interval_clamped_and_invalid_fallback(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.json"
        monkeypatch.setattr(config_mod, "CONFIG_FILE", cfg_file)

        cfg_file.write_text(json.dumps({"style": {"autoRotateSec": 1}}), encoding="utf-8")
        assert config_mod.load_config()["style"]["autoRotateSec"] == 3

        cfg_file.write_text(json.dumps({"style": {"autoRotateSec": 999}}), encoding="utf-8")
        assert config_mod.load_config()["style"]["autoRotateSec"] == 300

        cfg_file.write_text(json.dumps({"style": {"autoRotateSec": "bad"}}), encoding="utf-8")
        assert config_mod.load_config()["style"]["autoRotateSec"] == 10

    def test_custom_views_order_migration_and_completion(self, tmp_path, monkeypatch):
        cfg_file = tmp_path / "config.json"
        monkeypatch.setattr(config_mod, "CONFIG_FILE", cfg_file)
        cfg_file.write_text(
            json.dumps(
                {
                    "style": {
                        "autoRotate": True,
                        "autoRotateSec": 15,
                        "autoRotatePauseOnHover": False,
                        "autoRotateViews": [
                            {"id": "tiles", "enabled": True},
                            {"id": "system", "enabled": True},
                            {"id": "unknown_view", "enabled": True},
                            {"id": "quota", "enabled": False},  # 重复于 tiles 应被去重
                            {"id": "schedule", "enabled": False},
                        ],
                    }
                }
            ),
            encoding="utf-8",
        )
        cfg = config_mod.load_config()
        st = cfg["style"]
        assert st["autoRotate"] is True
        assert st["autoRotateSec"] == 15
        assert st["autoRotatePauseOnHover"] is False
        assert st["autoRotateViews"] == [
            {"id": "quota", "enabled": True},
            {"id": "system", "enabled": True},
            {"id": "schedule", "enabled": False},
            {"id": "battery", "enabled": True},
            {"id": "weather", "enabled": True},
            {"id": "ai", "enabled": False},
        ]

    def test_save_and_load_roundtrip(self, tmp_path, monkeypatch):
        monkeypatch.setattr(config_mod, "CONFIG_DIR", tmp_path)
        monkeypatch.setattr(config_mod, "CONFIG_FILE", tmp_path / "config.json")
        cfg = config_mod.load_config()
        cfg["style"]["autoRotate"] = True
        cfg["style"]["autoRotateSec"] = 25
        cfg["style"]["autoRotatePauseOnHover"] = False
        cfg["style"]["autoRotateViews"] = [
            {"id": "quota", "enabled": True},
            {"id": "system", "enabled": True},
            {"id": "battery", "enabled": True},
            {"id": "weather", "enabled": False},
            {"id": "schedule", "enabled": True},
            {"id": "ai", "enabled": True},
        ]
        config_mod.save_config(cfg)
        loaded = config_mod.load_config()
        assert loaded["style"]["autoRotate"] is True
        assert loaded["style"]["autoRotateSec"] == 25
        assert loaded["style"]["autoRotatePauseOnHover"] is False
        assert loaded["style"]["autoRotateViews"] == cfg["style"]["autoRotateViews"]


class TestResolveNextRotateView:
    def test_cycles_in_custom_order_and_skips_unavailable(self):
        order = [
            {"id": "quota", "enabled": True},
            {"id": "weather", "enabled": True},  # 故意不在 available 中，应跳过
            {"id": "system", "enabled": True},
            {"id": "schedule", "enabled": False},  # 禁用，应跳过
            {"id": "ai", "enabled": True},
        ]
        avail = ["schedule", "system", "quota", "ai"]
        assert config_mod.resolve_next_rotate_view("quota", avail, order) == "system"
        assert config_mod.resolve_next_rotate_view("system", avail, order) == "ai"
        assert config_mod.resolve_next_rotate_view("ai", avail, order) == "quota"

    def test_enters_first_active_when_current_not_in_queue(self):
        order = [
            {"id": "quota", "enabled": True},
            {"id": "system", "enabled": True},
            {"id": "schedule", "enabled": False},
        ]
        avail = ["schedule", "system", "quota"]
        assert config_mod.resolve_next_rotate_view("schedule", avail, order) == "quota"

    def test_single_available_view_behavior(self):
        order = [
            {"id": "quota", "enabled": True},
            {"id": "weather", "enabled": True},
            {"id": "schedule", "enabled": False},
            {"id": "system", "enabled": False},
            {"id": "ai", "enabled": False},
        ]
        # 仅 quota 可用：若当前已是 quota 则无需切换，否则切入 quota
        assert config_mod.resolve_next_rotate_view("quota", ["schedule", "quota"], order) is None
        assert config_mod.resolve_next_rotate_view("schedule", ["schedule", "quota"], order) == "quota"

    def test_no_enabled_or_no_available_returns_none(self):
        all_off = [{"id": vid, "enabled": False} for vid in config_mod.BAR_VIEW_IDS]
        assert config_mod.resolve_next_rotate_view("schedule", ["schedule", "quota"], all_off) is None
        assert config_mod.resolve_next_rotate_view("schedule", [], config_mod.DEFAULT_BAR_ROTATE_VIEWS) is None


class TestBarAutoRotateEngine:
    def test_auto_rotate_switches_without_writing_disk(self, qapp, monkeypatch):
        saved = []
        monkeypatch.setattr(config_mod, "save_config", lambda c: saved.append(copy.deepcopy(c)))

        cfg = _make_full_cfg(
            barView="quota",
            autoRotate=True,
            autoRotateSec=10,
            autoRotateViews=[
                {"id": "quota", "enabled": True},
                {"id": "system", "enabled": True},
                {"id": "schedule", "enabled": False},
                {"id": "weather", "enabled": False},
                {"id": "ai", "enabled": False},
            ],
        )
        bar = _make_populated_bar(cfg)
        try:
            assert bar.current_view() == "quota"
            assert bar._auto_rotate_timer.isActive()
            assert bar._auto_rotate_timer.interval() == 10_000

            bar._on_auto_rotate_timeout()
            assert bar.current_view() == "system"
            assert saved == [], "自动轮播切换视图不应触发 save_config 写盘"

            bar._on_auto_rotate_timeout()
            assert bar.current_view() == "quota"
            assert saved == []

            # 手动切换视图应写盘并保持定时器运行
            bar.toggle_view(target_view="system")
            assert bar.current_view() == "system"
            assert len(saved) == 1
            assert bar._auto_rotate_timer.isActive()
        finally:
            bar.stop_timers()
            bar.deleteLater()

    def test_pause_conditions_and_resume(self, qapp, monkeypatch):
        monkeypatch.setattr(config_mod, "save_config", lambda _c: None)
        cfg = _make_full_cfg(barView="schedule", autoRotate=True, autoRotateSec=10, autoRotatePauseOnHover=True)
        bar = _make_populated_bar(cfg)
        try:
            assert bar._auto_rotate_timer.isActive()

            # 1. 悬停暂停
            bar.set_hover(True)
            assert not bar._auto_rotate_timer.isActive()
            bar._on_auto_rotate_timeout()
            assert bar.current_view() == "schedule"
            bar.set_hover(False)
            assert bar._auto_rotate_timer.isActive()

            # 关闭悬停暂停时，悬停不停止定时器
            bar.set_auto_rotate_pause_on_hover(False)
            bar.set_hover(True)
            assert bar._auto_rotate_timer.isActive()
            bar.set_hover(False)

            # 2. 浮窗可见暂停
            bar.set_panel_visible(True)
            assert not bar._auto_rotate_timer.isActive()
            bar.set_panel_visible(False)
            assert bar._auto_rotate_timer.isActive()

            # 3. 右键菜单打开暂停
            bar.set_menu_open(True)
            assert not bar._auto_rotate_timer.isActive()
            bar.set_menu_open(False)
            assert bar._auto_rotate_timer.isActive()

            # 4. 专注模式暂停
            bar.toggle_focus(30)
            assert not bar._auto_rotate_timer.isActive()
            bar.toggle_focus(30)
            assert bar._auto_rotate_timer.isActive()

            # 5. 全屏/动画挂起暂停
            bar.suspend_animations()
            assert not bar._auto_rotate_timer.isActive()
            bar.resume_animations()
            assert bar._auto_rotate_timer.isActive()

            # 6. 微型双列胶囊折叠态暂停
            cfg["style"]["displayMode"] = "capsule"
            bar.set_capsule_collapsed(True)
            assert not bar._auto_rotate_timer.isActive()
            bar.set_capsule_collapsed(False)
            assert bar._auto_rotate_timer.isActive()
        finally:
            bar.stop_timers()
            bar.deleteLater()


class TestAutoRotateUiIntegration:
    def test_context_menu_controls_and_settings_jump(self, qapp, monkeypatch):
        saved = []
        monkeypatch.setattr(config_mod, "save_config", lambda c: saved.append(copy.deepcopy(c)))
        cfg = _make_full_cfg(barView="schedule", autoRotate=False, autoRotateSec=10)
        bar = _make_populated_bar(cfg)
        jumped_tabs = []
        bar.request_settings_page.connect(lambda idx: jumped_tabs.append(idx))

        try:
            menu = BarContextMenuBuilder(bar).build()
            view_act = next(a for a in menu.actions() if a.menu() and "常驻视图" in a.text())
            view_menu = view_act.menu()
            texts = [a.text() for a in view_menu.actions() if not a.isSeparator()]

            assert any("自动切换视图" in t for t in texts)
            assert any("切换间隔" in t for t in texts)
            assert any("参与自动切换视图" in t for t in texts)
            assert any("悬停时暂停自动切换" in t for t in texts)
            assert any("自定义顺序与更多设置" in t for t in texts)

            # 触发开启自动切换
            act_auto = next(a for a in view_menu.actions() if "自动切换视图" in a.text())
            act_auto.trigger()
            assert cfg["style"]["autoRotate"] is True
            assert bar._auto_rotate_timer.isActive()

            # 触发切换间隔为 30 秒
            act_interval_menu = next(a for a in view_menu.actions() if "切换间隔" in a.text()).menu()
            act_30s = next(a for a in act_interval_menu.actions() if a.text() == "30 秒")
            act_30s.trigger()
            assert cfg["style"]["autoRotateSec"] == 30
            assert bar._auto_rotate_timer.interval() == 30_000

            # 触发勾选 AI 快捷视图参与轮播
            act_views_menu = next(a for a in view_menu.actions() if "参与自动切换视图" in a.text()).menu()
            act_ai = next(a for a in act_views_menu.actions() if "AI 快捷" in a.text())
            act_ai.trigger()
            ai_entry = next(x for x in cfg["style"]["autoRotateViews"] if x["id"] == "ai")
            assert ai_entry["enabled"] is True

            # 触发直达设置中心「任务栏条」页（index=2）
            act_more = next(a for a in view_menu.actions() if "自定义顺序与更多设置" in a.text())
            act_more.trigger()
            assert jumped_tabs == [2]
            assert len(saved) >= 3
            menu.deleteLater()

            # 开启后再重建菜单，标题应回显当前自动切换间隔
            menu2 = BarContextMenuBuilder(bar).build()
            view_act2 = next(a for a in menu2.actions() if a.menu() and "常驻视图" in a.text())
            assert "自动 30s" in view_act2.text()
            menu2.deleteLater()
        finally:
            bar.stop_timers()
            bar.deleteLater()

    def test_settings_dialog_initial_tab_and_collect_and_cancel(self, qapp):
        cfg = _make_full_cfg(barView="system", autoRotate=False, autoRotateSec=10)
        previews = []
        dlg = SettingsDialog(
            None,
            cfg,
            preview_callback=lambda c: previews.append(copy.deepcopy(c)),
            initial_tab=2,
        )
        try:
            assert dlg._seg.currentIndex() == 2
            assert dlg._stack.currentIndex() == 2
            assert dlg._auto_rotate_check.isChecked() is False
            assert dlg._auto_rotate_sec_spin.value() == 10
            assert dlg._auto_rotate_hover_check.isChecked() is True

            dlg._auto_rotate_check.setChecked(True)
            dlg._auto_rotate_sec_spin.setValue(12)
            dlg._auto_rotate_hover_check.setChecked(False)
            # 模拟调整顺序与开关
            dlg._bar_style_page.rotate_view_items = [
                {"id": "quota", "enabled": True},
                {"id": "system", "enabled": True},
                {"id": "battery", "enabled": True},
                {"id": "schedule", "enabled": False},
                {"id": "weather", "enabled": True},
                {"id": "ai", "enabled": True},
            ]

            dlg._collect_config()
            out = dlg.get_config()
            assert out["style"]["barView"] == "system"
            assert out["style"]["autoRotate"] is True
            assert out["style"]["autoRotateSec"] == 12
            assert out["style"]["autoRotatePauseOnHover"] is False
            assert [x["id"] for x in out["style"]["autoRotateViews"]] == [
                "quota",
                "system",
                "battery",
                "schedule",
                "weather",
                "ai",
            ]

            # 取消时应完整回滚快照
            dlg._on_cancel()
            assert previews[-1]["style"]["autoRotate"] is False
            assert previews[-1]["style"]["autoRotateSec"] == 10
            assert previews[-1]["style"]["autoRotatePauseOnHover"] is True
        finally:
            dlg.deleteLater()
