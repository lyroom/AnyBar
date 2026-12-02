"""tests/test_battery_source.py — 无线电量数据源、悬浮窗卡片、任务栏视图与双列胶囊集成测试"""

from __future__ import annotations

import copy
import sys

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

from app.core import config as config_mod
from app.core import sources
from app.core.sources import battery_source
from app.gui.hover_panel import HoverPanel
from app.gui.settings import SettingsDialog
from app.gui.taskbar.views import VIEW_BATTERY
from app.gui.taskbar.widget import BarWidget
from app.platform.battery_probe import WirelessDevice


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    return app


def test_battery_source_registered_as_async_io():
    reg = sources.get_source("battery")
    assert reg is not None
    assert reg.info.kind == "io"
    assert reg.info.default_interval_sec == 30
    assert reg.info.min_interval_sec == 5


def test_devices_to_tiles_semantics():
    devs = [
        WirelessDevice("bt:1", "GPW", "mouse", 15, False, "Bluetooth", True, "bluetooth"),
        WirelessDevice("ps:1", "DualSense", "gamepad", 18, True, "USB", True, "playstation"),
        WirelessDevice("bt:2", "FreeBuds", "headset", 85, False, "Bluetooth", True, "bluetooth"),
    ]
    tiles = battery_source.devices_to_tiles(devs, low_threshold=20)
    assert len(tiles) == 3

    # 未充电 15% <= 20% -> 低电红
    assert tiles[0]["low_battery"] is True
    assert tiles[0]["color"] == "#FF3B30"
    assert tiles[0]["center_text"] == "15%"
    assert tiles[0]["icon_name"] == "mouse"

    # 充电中 18% -> 不触发低电告警，翡翠绿 + 闪电
    assert tiles[1]["low_battery"] is False
    assert tiles[1]["color"] == "#10B981"
    assert tiles[1]["center_text"] == "⚡18%"
    assert tiles[1]["icon_name"] == "gamepad"

    # 高电量 85% -> 绿色
    assert tiles[2]["low_battery"] is False
    assert tiles[2]["color"] == "#34C759"
    assert tiles[2]["icon_name"] == "headset"


def test_fetch_battery_tiles_respects_cfg(monkeypatch):
    monkeypatch.setattr(
        battery_source,
        "poll_wireless_devices",
        lambda ignore_keywords="", timeout=4.0: [
            WirelessDevice("bt:1", "MX Master 3", "mouse", 25, False, "Bluetooth", True, "bluetooth")
        ],
    )
    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    cfg["sources"]["battery"]["lowBatteryThreshold"] = 30
    tiles = battery_source.fetch_battery_tiles(cfg)
    assert len(tiles) == 1
    assert tiles[0]["low_battery"] is True


def test_battery_panel_card_autohide_render_and_inplace_update(qapp, monkeypatch):
    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    cfg["panelCards"] = [{"id": "battery", "enabled": True}]
    panel = HoverPanel()
    panel._cfg = cfg
    panel._build_shell()

    # 1. 无设备时自动隐藏
    panel._source_tiles["battery"] = []
    panel._render()
    assert panel._battery_card is None

    # 2. 有设备时正确渲染
    t1 = battery_source.devices_to_tiles(
        [
            WirelessDevice("bt:1", "MX Master 3", "mouse", 18, False, "Bluetooth", True, "bluetooth"),
            WirelessDevice("bt:2", "WH-1000XM5", "headset", 86, True, "Bluetooth", True, "bluetooth"),
        ]
    )
    panel._source_tiles["battery"] = t1
    panel._render()
    assert panel._battery_card is not None
    assert len(panel._battery_rows) == 2
    assert panel._battery_rows[0].value_lbl.text() == "18%"
    assert panel._battery_rows[1].value_lbl.text() == "⚡86%"

    # 3. 同批设备数值变化走原位刷新，不触发整窗 _render
    panel.setVisible(True)
    render_called = [False]
    monkeypatch.setattr(panel, "_render", lambda: render_called.__setitem__(0, True))
    t2 = battery_source.devices_to_tiles(
        [
            WirelessDevice("bt:1", "MX Master 3", "mouse", 42, True, "Bluetooth", True, "bluetooth"),
            WirelessDevice("bt:2", "WH-1000XM5", "headset", 90, True, "Bluetooth", True, "bluetooth"),
        ]
    )
    panel.set_source_tiles("battery", t2)
    assert render_called[0] is False
    assert panel._battery_rows[0].value_lbl.text() == "⚡42%"
    assert panel._battery_rows[1].value_lbl.text() == "⚡90%"
    panel.hide()


def test_panel_height_does_not_collapse_when_async_source_arrives_while_visible(qapp):
    """回归验证：悬浮窗可见期间收到异步新卡片数据重绘时，高度不得坍塌为 180*scale 保底值。"""
    from PySide6.QtCore import QRect
    from app.core.sources import system_source

    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    cfg["panelCards"] = [
        {"id": "system", "enabled": True},
        {"id": "battery", "enabled": True},
        {"id": "ai_links", "enabled": True},
    ]
    panel = HoverPanel()
    panel._source_tiles["system"] = system_source.fetch_system_tiles(cfg)

    anchor = QRect(1200, 960, 360, 48)
    panel.popup(cfg, anchor)
    h_initial = panel.height()
    assert h_initial > 300

    # 悬浮窗已显示且正在弹入动画期间，异步到达 battery 数据触发 _atomic_rerender_and_fit
    panel.set_source_tiles(
        "battery",
        battery_source.devices_to_tiles(
            [
                WirelessDevice("bt:1", "HUAWEI FreeClip 2", "headset", 90, False, "Bluetooth", True, "bluetooth"),
                WirelessDevice("hidpp:1", "MX Master 3", "mouse", 100, False, "Bluetooth", True, "logitech_hidpp"),
            ]
        ),
    )
    assert panel.height() > h_initial

    # 隐藏淡出期间重新 popup 应取消淡出并恢复满不透明度
    panel.hide()
    assert panel._hiding is True
    panel.popup(cfg, anchor)
    assert panel._hiding is False
    assert panel.windowOpacity() == 1.0
    assert panel.height() > h_initial
    panel.close_now()
    panel.deleteLater()
    qapp.processEvents()


def test_bar_widget_battery_view_and_capsule_paint(qapp):
    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    bar = BarWidget(cfg)
    assert VIEW_BATTERY not in bar.available_views()

    tiles = battery_source.devices_to_tiles(
        [
            WirelessDevice("bt:1", "GPW", "mouse", 16, False, "Logitech 2.4G", True, "logitech_hidpp"),
            WirelessDevice("bt:2", "XM5", "headset", 82, True, "Bluetooth", True, "bluetooth"),
        ]
    )
    bar.set_source_tiles("battery", tiles)
    assert VIEW_BATTERY in bar.available_views()

    bar.toggle_view(target_view=VIEW_BATTERY, persist=False)
    assert bar.is_battery_view() is True
    assert bar.is_tiles_view() is False
    assert bar._has_urgent_quota() is True

    # 离屏绘制任务栏设备电量视图，确保无异常
    bar.resize(max(260, bar.desired_width()), 44)
    pm = QPixmap(bar.size())
    pm.fill(Qt.GlobalColor.transparent)
    bar.render(pm)

    # 切换至双列胶囊模式并使用 battery 槽位离屏绘制
    cfg["style"]["displayMode"] = "capsule"
    cfg["style"]["capsuleLeft"] = "battery"
    cfg["style"]["capsuleRight"] = "cpu"
    bar.set_config(cfg)
    bar.set_capsule_collapsed(True)
    bar.resize(128, 44)
    pm2 = QPixmap(bar.size())
    pm2.fill(Qt.GlobalColor.transparent)
    bar.render(pm2)


def test_settings_dialog_battery_fields_roundtrip(qapp):
    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    cfg["sources"]["battery"]["lowBatteryThreshold"] = 25
    cfg["sources"]["battery"]["ignoreKeywords"] = "iPhone, Speaker"
    cfg["style"]["capsuleLeft"] = "battery"
    dlg = SettingsDialog(None, cfg)

    bw = dlg._source_widgets["battery"]
    assert bw["lowBatteryThreshold"].value() == 25
    assert bw["ignoreKeywords"].text() == "iPhone, Speaker"
    assert dlg._capsule_left_combo.currentData() == "battery"

    bw["lowBatteryThreshold"].setValue(15)
    bw["ignoreKeywords"].setText("Private COM")
    dlg._collect_config()
    assert dlg._cfg["sources"]["battery"]["lowBatteryThreshold"] == 15
    assert dlg._cfg["sources"]["battery"]["ignoreKeywords"] == "Private COM"
    dlg.deleteLater()
