"""tests/test_stability_and_leaks.py — 长时间运行稳定性、任务栏重启自愈与内存泄漏回归测试。"""

from __future__ import annotations

import copy
import gc
import logging
import weakref

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

from app.core import ai_icons
from app.core import config as config_mod
from app.gui.hover_panel import HoverPanel
from app.gui.settings import SettingsDialog
from app.gui.taskbar import window as window_mod
from app.gui.taskbar.views import VIEW_BATTERY, VIEW_SYSTEM
from app.gui.taskbar.widget import BarWidget
from app.gui.widgets.scroll_label import ScrollLabel
from app.platform import win32_utils
from app.styles import qss_engine


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


def _flush_qt_gc(app: QApplication, *targets) -> None:
    """仅对当前测试创建的目标 QObject 定向派发 DeferredDelete，避免触发前序测试遗留桩对象的析构。"""
    for obj in targets:
        if obj is not None:
            try:
                QCoreApplication.sendPostedEvents(obj, QEvent.Type.DeferredDelete)
            except RuntimeError:
                pass
    app.processEvents()
    gc.collect()


class _FakeWin32Env:
    """可控的 Win32 任务栏与句柄仿真环境，用于精确回归 explorer 重启、死区与重绘。"""

    def __init__(self) -> None:
        self.taskbar_hwnd = 0x1000
        self.taskbar_pid = 1001
        self.taskbar_rect = (0, 1916, 3200, 2000)
        self.tray_hwnd = 0x1001
        self.tray_rect = (2806, 1916, 3200, 2000)
        self.rebar_hwnd = 0x1002
        self.rebar_rect = (0, 1916, 1200, 2000)
        self.monitor_info = (0, 0, 3200, 2000, 0, 0, 3200, 1916)
        self.dpi = 192  # 200% DPI (dpr=2.0)
        self.fullscreen = False
        self.autohide = False
        self.fg_class = "Chrome_WidgetWin_1"
        self.fg_hwnd = 0x9999
        self.fg_rect = (0, 0, 3200, 2000)

        self.valid_hwnds: set[int] = {self.taskbar_hwnd}
        self.parents: dict[int, int] = {}
        self.rects: dict[int, tuple[int, int, int, int] | None] = {}
        self.next_host_hwnd = 0x2000

        self.invalidate_calls: list[tuple[int, object]] = []
        self.install_hook_calls: list[int] = []
        self.destroyed_hosts: list[int] = []
        self.detached_hwnds: list[int] = []

    def patch(self, monkeypatch) -> None:
        env = self

        class _FakeUser32:
            def GetWindowLongW(self, _hwnd, _idx):
                return 0

            def SetWindowLongW(self, _hwnd, _idx, _val):
                return 0

            def SetParent(self, child, parent):
                old = env.parents.get(int(child), 0)
                env.parents[int(child)] = int(parent or 0)
                return old

        monkeypatch.setattr(win32_utils, "user32", _FakeUser32())
        monkeypatch.setattr(win32_utils, "get_system_dpi", lambda: env.dpi)
        monkeypatch.setattr(win32_utils, "find_taskbar", lambda: env.taskbar_hwnd)
        monkeypatch.setattr(win32_utils, "get_taskbar_process_id", lambda: env.taskbar_pid)
        monkeypatch.setattr(win32_utils, "find_tray_notify", lambda tb=None: env.tray_hwnd)
        monkeypatch.setattr(
            win32_utils,
            "find_window_by_class",
            lambda tb, cls: env.rebar_hwnd if cls == "ReBarWindow32" else 0,
        )

        def _get_rect(hwnd):
            h = int(hwnd or 0)
            if h == env.taskbar_hwnd:
                return env.taskbar_rect
            if h == env.tray_hwnd:
                return env.tray_rect
            if h == env.rebar_hwnd:
                return env.rebar_rect
            if h == env.fg_hwnd:
                return env.fg_rect
            return env.rects.get(h)

        monkeypatch.setattr(win32_utils, "get_rect", _get_rect)
        monkeypatch.setattr(win32_utils, "get_monitor_info", lambda _tb: env.monitor_info)
        monkeypatch.setattr(
            win32_utils, "is_fullscreen_active", lambda *_a, **_kw: env.fullscreen
        )
        monkeypatch.setattr(
            win32_utils, "taskbar_auto_hidden", lambda *_a, **_kw: env.autohide
        )
        monkeypatch.setattr(win32_utils, "get_foreground_window", lambda: env.fg_hwnd)
        monkeypatch.setattr(win32_utils, "get_foreground_class", lambda: env.fg_class)
        monkeypatch.setattr(win32_utils, "get_taskbar_edge", lambda _tb, _mon: "bottom")
        monkeypatch.setattr(
            win32_utils, "is_window_valid", lambda h: int(h or 0) in env.valid_hwnds
        )
        monkeypatch.setattr(
            win32_utils, "get_parent", lambda h: env.parents.get(int(h or 0), 0)
        )

        def _create_host(tb, *_geom):
            h = env.next_host_hwnd
            env.next_host_hwnd += 1
            env.valid_hwnds.add(h)
            env.parents[h] = int(tb)
            return h

        monkeypatch.setattr(win32_utils, "create_taskbar_host", _create_host)
        monkeypatch.setattr(win32_utils, "move_host_window", lambda *_a: None)
        monkeypatch.setattr(
            win32_utils,
            "destroy_host_window",
            lambda h: (env.destroyed_hosts.append(int(h)), env.valid_hwnds.discard(int(h))),
        )
        monkeypatch.setattr(
            win32_utils,
            "detach_from_host",
            lambda h: (env.detached_hwnds.append(int(h)), env.parents.pop(int(h), None)),
        )
        monkeypatch.setattr(win32_utils, "set_topmost_flag_child", lambda _h: None)
        monkeypatch.setattr(win32_utils, "set_topmost_flag", lambda _h: None)
        monkeypatch.setattr(win32_utils, "swp_frame_changed", lambda _h: None)
        monkeypatch.setattr(
            win32_utils,
            "invalidate_taskbar",
            lambda tb=None, dirty_rect_screen=None: env.invalidate_calls.append(
                (int(tb or 0), dirty_rect_screen)
            ),
        )
        monkeypatch.setattr(
            win32_utils,
            "install_winevent_hook",
            lambda _cb: (env.install_hook_calls.append(env.taskbar_pid), True)[1],
        )
        monkeypatch.setattr(win32_utils, "uninstall_winevent_hook", lambda: None)
        monkeypatch.setattr(win32_utils, "find_icon_right_edge_uia", lambda *_a: 1500)
        monkeypatch.setattr(win32_utils, "sample_taskbar_bg_color", lambda _r: None)


def _make_fake_taskbar_window(qapp, monkeypatch, env: _FakeWin32Env):
    env.patch(monkeypatch)
    monkeypatch.setattr(config_mod, "load_uia_cache", lambda: 1500)
    monkeypatch.setattr(config_mod, "save_uia_cache", lambda _v: None)

    # 跳过 __init__ 内的真实后台数据源与真实玻璃 DWM API 调用，仅保留 TaskbarWindow 定位与嵌入逻辑
    from app.platform import glass

    monkeypatch.setattr(glass, "round_corners", lambda _h: None)

    cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
    cfg["sources"]["system"]["enabled"] = False
    cfg["sources"]["weather"]["enabled"] = False
    cfg["sources"]["battery"]["enabled"] = False
    cfg["sources"]["dev"]["enabled"] = False
    cfg["sources"]["quota"]["enabled"] = False

    win = window_mod.TaskbarWindow(cfg)
    # 停掉定时器和后台轮询，由测试确定性驱动 reposition()
    win._reposition_timer.stop()
    win._topmost_timer.stop()
    win._idle_gc_timer.stop()
    win._bar.stop_timers()
    win._source_service.shutdown()
    # 将当前 Qt hwnd 登记到仿真环境并同步初始矩形
    hwnd = int(win.winId())
    win._hwnd = hwnd
    env.valid_hwnds.add(hwnd)
    g = win.geometry()
    env.rects[hwnd] = (g.x(), g.y(), g.x() + g.width(), g.y() + g.height())
    return win


class TestTaskbarRecoveryAndRedrawStorm:
    """验证 explorer.exe 重启自愈、死区右锚定判定、非法托盘拦截与 HIDE 日志去重。"""

    def test_deadzone_absorbs_small_right_anchored_jitter(self, qapp, monkeypatch):
        env = _FakeWin32Env()
        win = _make_fake_taskbar_window(qapp, monkeypatch, env)
        try:
            win._try_embed_taskbar()
            assert win._embedded is True
            win.reposition(force=True)
            hwnd = int(win.winId())
            g = win.geometry()
            env.rects[hwnd] = (g.x(), g.y(), g.x() + g.width(), g.y() + g.height())
            env.invalidate_calls.clear()

            # 宽度微小波动 6px（小于 dead_zone = 8 * 2.0 = 16px），右缘仍锚定 -> 命中死区，不触发 MOVE/重绘
            win._desired_w = g.width() + 6
            win.reposition(force=False)
            assert env.invalidate_calls == []
            assert win.geometry().width() == g.width()
        finally:
            win.shutdown()
            win._panel.deleteLater()
            win.deleteLater()
            _flush_qt_gc(qapp, win._panel, win)

    def test_deadzone_with_missing_native_rect_embedded_no_move_loop(self, qapp, monkeypatch):
        env = _FakeWin32Env()
        win = _make_fake_taskbar_window(qapp, monkeypatch, env)
        try:
            win._try_embed_taskbar()
            win.reposition(force=True)
            hwnd = int(win.winId())
            # 模拟 GetWindowRect 暂时返回 None，但 Qt 几何与屏幕坐标一致
            env.rects[hwnd] = None
            env.invalidate_calls.clear()

            win.reposition(force=False)
            assert env.invalidate_calls == [], "embedded 且 native=None 时不应因 y 坐标误算陷入 MOVE 死循环"
        finally:
            win.shutdown()
            win._panel.deleteLater()
            win.deleteLater()
            _flush_qt_gc(qapp, win._panel, win)

    def test_explorer_restart_heals_host_rehooks_and_stops_move_storm(self, qapp, monkeypatch):
        env = _FakeWin32Env()
        win = _make_fake_taskbar_window(qapp, monkeypatch, env)
        try:
            win._try_embed_taskbar()
            old_host = win._host_hwnd
            old_hwnd = int(win.winId())
            assert win._embedded is True
            assert win._embedded_taskbar == 0x1000
            env.install_hook_calls.clear()
            env.invalidate_calls.clear()

            # 模拟 explorer.exe 崩溃重启：新 Shell_TrayWnd + 新 PID，旧 Host 与旧子窗口句柄被系统连带销毁
            env.valid_hwnds.discard(0x1000)
            env.valid_hwnds.discard(old_host)
            env.valid_hwnds.discard(old_hwnd)
            env.rects[old_hwnd] = None
            env.taskbar_hwnd = 0x3000
            env.taskbar_pid = 2002
            env.valid_hwnds.add(0x3000)

            recreated_hwnds = []
            orig_recreate = win._recreate_native_window

            def _wrapped_recreate():
                nh = orig_recreate()
                env.valid_hwnds.add(nh)
                g = win.geometry()
                env.rects[nh] = (g.x(), g.y(), g.x() + g.width(), g.y() + g.height())
                recreated_hwnds.append(nh)
                return nh

            monkeypatch.setattr(win, "_recreate_native_window", _wrapped_recreate)
            # 清空重嵌冷却时间戳，确保立即触发重嵌
            win._last_reembed_ts = 0.0
            win.reposition(force=False)

            assert env.install_hook_calls == [2002], "explorer 重启后必须重新绑定新 PID 的 WinEvent 钩子"
            assert len(recreated_hwnds) == 1, "原生句柄被旧 explorer 连带销毁时应重建有效句柄"
            assert win._embedded is True
            assert win._embedded_taskbar == 0x3000
            assert win._host_hwnd != old_host
            assert env.parents.get(win._host_hwnd) == 0x3000

            # 恢复后同步最新 native rect，后续 reposition 应稳定命中死区，零重绘风暴
            cur_hwnd = int(win.winId())
            g = win.geometry()
            env.rects[cur_hwnd] = (g.x(), g.y(), g.x() + g.width(), g.y() + g.height())
            env.invalidate_calls.clear()
            for _ in range(5):
                win.reposition(force=False)
            assert env.invalidate_calls == []
        finally:
            win.shutdown()
            win._panel.deleteLater()
            win.deleteLater()
            _flush_qt_gc(qapp, win._panel, win)

    def test_invalid_tray_rect_during_explorer_restart_is_skipped(self, qapp, monkeypatch):
        env = _FakeWin32Env()
        win = _make_fake_taskbar_window(qapp, monkeypatch, env)
        try:
            win.reposition(force=True)
            before_geo = win.geometry()
            env.invalidate_calls.clear()

            # 模拟 explorer 启动过渡期 TrayNotifyWnd 返回全零矩形 (0,0,0,0)
            env.tray_rect = (0, 0, 0, 0)
            win.reposition(force=True)

            assert win.geometry() == before_geo
            assert win.geometry().x() >= 0
            assert env.invalidate_calls == []
        finally:
            win.shutdown()
            win._panel.deleteLater()
            win.deleteLater()
            _flush_qt_gc(qapp, win._panel, win)

    def test_hide_log_deduplicates_repeated_fullscreen_ticks(self, qapp, monkeypatch, caplog):
        env = _FakeWin32Env()
        win = _make_fake_taskbar_window(qapp, monkeypatch, env)
        try:
            env.fullscreen = True
            with caplog.at_level(logging.INFO, logger="anybar.reposition"):
                for _ in range(5):
                    win.reposition(force=False)
            hide_infos = [
                r for r in caplog.records
                if r.levelno == logging.INFO and r.getMessage().startswith("HIDE ")
            ]
            assert len(hide_infos) == 1, f"连续全屏态 HIDE INFO 日志应只打一次，实际 {len(hide_infos)} 次"
        finally:
            win.shutdown()
            win._panel.deleteLater()
            win.deleteLater()
            _flush_qt_gc(qapp, win._panel, win)

    def test_localized_invalidate_taskbar_passes_client_rect(self, monkeypatch):
        calls = []

        class _FakeU32:
            def IsWindow(self, _h):
                return 1

            def RedrawWindow(self, hwnd, lprc, hrgn, flags):
                calls.append((int(hwnd), lprc is not None, int(flags)))
                return 1

        monkeypatch.setattr(win32_utils, "user32", _FakeU32())
        monkeypatch.setattr(win32_utils, "get_rect", lambda _h: (0, 1916, 3200, 2000))

        win32_utils.invalidate_taskbar(0x1000, dirty_rect_screen=(2100, 1918, 2800, 1998))
        assert len(calls) == 1
        assert calls[0][0] == 0x1000
        assert calls[0][1] is True, "传入 dirty_rect_screen 时应仅失效任务栏局部脏区而非整条任务栏"

    def test_uia_ps_fallback_uses_or_condition(self):
        assert "OrCondition" in win32_utils._UIA_PS
        assert "TrueCondition" not in win32_utils._UIA_PS


class TestWidthStabilityAndSignalDedup:
    """验证系统/电量百分比位数跳变不引发条宽震荡，以及 set_source_tiles 不重复发信号。"""

    def test_system_and_battery_widths_stable_across_digit_changes(self, qapp):
        cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
        cfg["style"]["barView"] = VIEW_SYSTEM
        bar = BarWidget(cfg)
        try:
            bar.set_source_tiles(
                "system",
                [
                    {"id": "cpu", "name": "CPU", "center_text": "8%", "frac": 0.08},
                    {"id": "mem", "name": "内存", "center_text": "9%", "frac": 0.09},
                ],
            )
            w_one_digit = bar.desired_width()

            bar.set_source_tiles(
                "system",
                [
                    {"id": "cpu", "name": "CPU", "center_text": "12%", "frac": 0.12},
                    {"id": "mem", "name": "内存", "center_text": "64%", "frac": 0.64},
                ],
            )
            w_two_digit = bar.desired_width()

            bar.set_source_tiles(
                "system",
                [
                    {"id": "cpu", "name": "CPU", "center_text": "100%", "frac": 1.0},
                    {"id": "mem", "name": "内存", "center_text": "100%", "frac": 1.0},
                ],
            )
            w_three_digit = bar.desired_width()
            assert w_one_digit == w_two_digit == w_three_digit

            # 电量视图同样对 9% / 45% / 100% 保持条宽恒定
            cfg["style"]["barView"] = VIEW_BATTERY
            bar.set_config(cfg)
            bar.set_source_tiles(
                "battery",
                [{"device_key": "m1", "name": "Mouse", "percent": 9, "ratio": 0.09, "charging": False, "icon_name": "mouse"}],
            )
            bw1 = bar.desired_width()
            bar.set_source_tiles(
                "battery",
                [{"device_key": "m1", "name": "Mouse", "percent": 45, "ratio": 0.45, "charging": False, "icon_name": "mouse"}],
            )
            bw2 = bar.desired_width()
            bar.set_source_tiles(
                "battery",
                [{"device_key": "m1", "name": "Mouse", "percent": 100, "ratio": 1.0, "charging": False, "icon_name": "mouse"}],
            )
            bw3 = bar.desired_width()
            assert bw1 == bw2 == bw3
        finally:
            bar.stop_timers()
            bar.deleteLater()
            _flush_qt_gc(qapp, bar)

    def test_set_source_tiles_does_not_emit_duplicate_width_signal(self, qapp):
        cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
        cfg["style"]["barView"] = VIEW_SYSTEM
        bar = BarWidget(cfg)
        try:
            bar.set_source_tiles(
                "system",
                [{"id": "cpu", "name": "CPU", "center_text": "20%", "frac": 0.20}],
            )
            emitted: list[int] = []
            bar.content_width_changed.connect(emitted.append)

            # 同宽度数据刷新 3 次，不应触发任何冗余宽度变更信号
            for pct in (21, 9, 88):
                bar.set_source_tiles(
                    "system",
                    [{"id": "cpu", "name": "CPU", "center_text": f"{pct}%", "frac": pct / 100.0}],
                )
            assert emitted == []
        finally:
            bar.stop_timers()
            bar.deleteLater()
            _flush_qt_gc(qapp, bar)


class TestMemoryAndCacheLeakGuards:
    """验证设置弹窗、悬浮窗 AI 卡片、环形动画字典、QSS 缓存与 ScrollLabel 定时器均无泄漏。"""

    def test_settings_dialog_garbage_collected_after_close(self, qapp, monkeypatch):
        svc = ai_icons.get_ai_icon_service()
        monkeypatch.setattr(svc, "ensure_links", lambda *_a, **_kw: None)

        cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
        dlg = SettingsDialog(None, cfg)
        dlg_ref = weakref.ref(dlg)
        page_ref = weakref.ref(dlg._appearance_page)

        dlg.done(0)
        dlg.deleteLater()
        _flush_qt_gc(qapp, dlg)
        del dlg
        gc.collect()

        assert dlg_ref() is None, "关闭后的 SettingsDialog 被强引用钉死，发生内存泄漏"
        assert page_ref() is None, "关闭后的 AppearancePage 未随弹窗回收"
        # 触发全局图标信号不应报错或复活已关闭弹窗
        svc.icon_ready.emit("https://chatgpt.com")

    def test_settings_dialog_gc_even_without_done_call(self, qapp, monkeypatch):
        svc = ai_icons.get_ai_icon_service()
        monkeypatch.setattr(svc, "ensure_links", lambda *_a, **_kw: None)

        cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
        dlg = SettingsDialog(None, cfg)
        dlg_ref = weakref.ref(dlg)
        page_ref = weakref.ref(dlg._appearance_page)

        dlg.deleteLater()
        _flush_qt_gc(qapp, dlg)
        del dlg
        gc.collect()

        assert dlg_ref() is None
        assert page_ref() is None
        svc.icon_ready.emit("https://claude.ai")

    def test_hover_panel_ai_links_card_no_singleton_leak(self, qapp, monkeypatch):
        svc = ai_icons.get_ai_icon_service()
        monkeypatch.setattr(svc, "ensure_links", lambda *_a, **_kw: None)

        cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
        cfg["panelCards"] = [{"id": "ai_links", "enabled": True}]
        panel = HoverPanel()
        panel._cfg = cfg
        panel._build_shell()
        panel._render()

        panel_ref = weakref.ref(panel)
        panel.close_now()
        panel.deleteLater()
        _flush_qt_gc(qapp, panel)
        del panel
        gc.collect()

        assert panel_ref() is None, "HoverPanel 被 AiLinksPanelCard 的全局信号连接钉死"
        svc.icon_ready.emit("https://gemini.google.com")

    def test_ring_state_pruning_and_qss_cache_bound(self, qapp):
        cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
        bar = BarWidget(cfg)
        try:
            for i in range(100):
                bar._display_ring_ratio(f"battery:dev_{i}", 0.5)
            assert len(bar._ring_targets) <= 64
            assert len(bar._ring_display) <= 64

            # 热拔出旧设备后，对应键立即被清理
            bar.set_source_tiles(
                "battery",
                [{"device_key": "keep_me", "name": "Mouse", "percent": 80, "ratio": 0.8}],
            )
            bar._display_ring_ratio("battery:keep_me", 0.8)
            bar._display_ring_ratio("battery:unplugged_dev", 0.4)
            bar.set_source_tiles(
                "battery",
                [{"device_key": "keep_me", "name": "Mouse", "percent": 79, "ratio": 0.79}],
            )
            assert "battery:keep_me" in bar._ring_targets
            assert "battery:unplugged_dev" not in bar._ring_targets
        finally:
            bar.stop_timers()
            bar.deleteLater()
            _flush_qt_gc(qapp, bar)

        # QSS 编译缓存严格有界
        qss_engine.clear_cache()
        try:
            for i in range(qss_engine._MAX_COMPILED_CACHE + 20):
                qss_engine.compile_qss("common", dark=True, scale=1.0 + i * 0.001)
            assert len(qss_engine._COMPILED_CACHE) <= qss_engine._MAX_COMPILED_CACHE
        finally:
            qss_engine.clear_cache()

    def test_scroll_label_timer_lifecycle(self, qapp):
        lbl = ScrollLabel()
        try:
            lbl.resize(120, 28)
            assert lbl._timer.isActive() is False

            # 短文本不溢出 -> 显示时也不起 16ms 定时器
            lbl.set_text("短文本")
            lbl.show()
            assert lbl._timer.isActive() is False

            # 长文本溢出 -> 启动滚动定时器
            lbl.set_text("这是一段非常长用于测试自动溢出滚动定时器生命周期的文本内容" * 3)
            assert lbl._timer.isActive() is True

            # 暂停 -> 停表；恢复 -> 启表
            lbl.set_paused(True)
            assert lbl._timer.isActive() is False
            lbl.set_paused(False)
            assert lbl._timer.isActive() is True

            # 隐藏 -> 立即停表，禁止后台空转
            lbl.hide()
            assert lbl._timer.isActive() is False
        finally:
            lbl.close()
            lbl.deleteLater()
            _flush_qt_gc(qapp, lbl)

    def test_hover_panel_popup_never_flashes_stray_toplevel_widgets(self, qapp, monkeypatch):
        """回归守卫：卡片构建期间不得在 addWidget 挂载父节点前调用 setVisible(True)/show()，避免桌面闪现小弹窗。"""
        from PySide6.QtCore import QObject, QRect
        from PySide6.QtWidgets import QWidget

        svc = ai_icons.get_ai_icon_service()
        monkeypatch.setattr(svc, "ensure_links", lambda *_a, **_kw: None)

        stray_popups: list[tuple[str, str]] = []

        class _ShowWatcher(QObject):
            def eventFilter(self, obj, ev):
                if ev.type() == QEvent.Type.Show and isinstance(obj, QWidget) and obj.isWindow():
                    if not isinstance(obj, HoverPanel):
                        stray_popups.append((type(obj).__name__, obj.objectName()))
                return False

        watcher = _ShowWatcher()
        qapp.installEventFilter(watcher)
        panel = HoverPanel()
        try:
            cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
            panel._source_tiles["system"] = [
                {"id": "system:cpu", "name": "CPU", "ratio": 0.2, "center_text": "20%", "sub_text": "8核",
                 "net_up_str": "1 KB/s", "net_down_str": "2 KB/s"},
            ]
            panel._source_tiles["battery"] = [
                {"device_key": "m1", "name": "Mouse", "percent": 15, "ratio": 0.15,
                 "charging": False, "low_battery": True, "via": "Bluetooth", "icon_name": "mouse"}
            ]
            panel._source_tiles["dev"] = [
                {"id": "git:branch", "branch": "main", "dirty_count": 2, "repo_path": "E:/RepoA"},
                {"id": "git:branch:1", "branch": "dev", "dirty_count": 0, "repo_path": "E:/RepoB"},
            ]
            panel.popup(cfg, QRect(2200, 1919, 400, 78))
            qapp.processEvents()
            panel._data_version += 1
            panel.popup(cfg, QRect(2200, 1919, 400, 78))
            qapp.processEvents()
            assert stray_popups == [], f"悬浮窗渲染期间出现未挂载父节点的临时顶层弹窗: {stray_popups}"
        finally:
            qapp.removeEventFilter(watcher)
            panel.close_now()
            panel.deleteLater()
            _flush_qt_gc(qapp, panel)

    def test_bar_widget_stops_tick_timer_when_idle_and_wakes_on_demand(self, qapp, monkeypatch):
        """回归守卫：无任何动画与待机倒计时时 _tick_timer 须真正停表（0 Hz），有交互/数据变化时立刻唤醒。"""
        import time
        from app.gui.taskbar.widget import BarWidget, IDLE_TICK_MS, TICK_MS

        svc = ai_icons.get_ai_icon_service()
        monkeypatch.setattr(svc, "ensure_links", lambda *_a, **_kw: None)

        cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
        cfg["style"]["barView"] = "system"
        cfg["todos"] = [{"time": "10:00", "title": "超长待办文本用于测试跑马灯间歇停留期不能误停定时器" * 2, "done": False}]

        bar = BarWidget(cfg)
        try:
            bar._swp_frame = lambda _now: None
            bar.repaint = lambda: None
            bar.set_source_tiles("system", [
                {"id": "system:cpu", "name": "CPU", "ratio": 0.25, "center_text": "25%", "sub_text": "8核", "color": "#0A84FF"},
            ])
            # 1. 静态 system 视图且所有过渡动画收敛 -> 应自动停表（0 Hz）
            bar._hover = False
            bar._hover_progress = 0.0
            bar._view_anim_progress = 1.0
            bar._hover_sheen = 2.0
            bar._ring_targets.clear()
            bar._ring_display.clear()
            bar._last_ts = time.monotonic() - 0.02
            bar._tick()
            assert bar._tick_timer.interval() == IDLE_TICK_MS
            assert bar._tick_timer.isActive() is False

            # 2. 鼠标悬停应立刻唤醒回 60 FPS
            bar.set_hover(True)
            assert bar._tick_timer.isActive() is True
            assert bar._tick_timer.interval() == TICK_MS

            # 3. 收敛回静止停表后，圆环目标变化也必须能自动唤醒
            bar._hover = False
            bar._hover_progress = 0.0
            bar._hover_sheen = 2.0
            bar._last_ts = time.monotonic() - 0.02
            bar._tick()
            assert bar._tick_timer.isActive() is False

            bar._ring_display["sys:cpu"] = 0.25
            bar._display_ring_ratio("sys:cpu", 0.72)
            assert bar._tick_timer.isActive() is True
            assert bar._tick_timer.interval() == TICK_MS

            # 4. 跑马灯处于 _rest_until 间歇停留期时不得停表，需保持 IDLE_TICK_MS 等待唤醒滚动
            bar._cfg["style"]["barView"] = "schedule"
            bar._invalidate_view_cache()
            bar._ring_targets.clear()
            bar._ring_display.clear()
            bar._hover_sheen = 2.0
            bar._view_anim_progress = 1.0
            bar.resize(220, 44)
            bar._cached_avail_sig = None
            bar._rest_until = time.monotonic() + 5.0
            bar._last_ts = time.monotonic() - 0.02
            bar._tick()
            assert bar._tick_timer.isActive() is True
            assert bar._tick_timer.interval() == IDLE_TICK_MS
        finally:
            bar.stop_timers()
            bar.deleteLater()
            _flush_qt_gc(qapp, bar)

    def test_uia_cache_only_writes_when_adopted_value_changes(self, qapp, monkeypatch):
        """回归守卫：UIA 兜底探测命中相同边界值或未确认单次抖动时不得重复写盘 uia_cache.json。"""
        env = _FakeWin32Env()
        win = _make_fake_taskbar_window(qapp, monkeypatch, env)
        saved_vals: list[int] = []
        monkeypatch.setattr(config_mod, "save_uia_cache", lambda v: saved_vals.append(int(v)))

        # 用同步提交替代复用后台池，保证断言确定性
        monkeypatch.setattr(win, "_submit_bg", lambda fn: (fn(), True)[1])
        probe_val = [1500]
        monkeypatch.setattr(win32_utils, "find_icon_right_edge_uia", lambda *_a: probe_val[0])

        try:
            # 1. 返回与已缓存值完全相同的 1500 -> 不应写盘
            win._last_uia_time = 0.0
            win.reposition()
            assert saved_vals == []

            # 2. 小于阈值（1500 -> 1508）的小幅波动 -> 不采纳也不写盘
            probe_val[0] = 1508
            win._last_uia_time = 0.0
            win.reposition()
            assert saved_vals == []
            assert win._uia_icon_right == 1500

            # 3. 首次大幅变化（1500 -> 1620）仅进入 pending 防抖 -> 不提前污染磁盘缓存
            probe_val[0] = 1620
            win._last_uia_time = 0.0
            win.reposition()
            assert saved_vals == []
            assert win._uia_icon_right == 1500

            # 4. 第二次确认（1620）正式采纳 -> 仅落盘 1 次
            win._last_uia_time = 0.0
            win.reposition()
            assert saved_vals == [1620]
            assert win._uia_icon_right == 1620

            # 5. 再次空闲兜底读到同样 1620 -> 去重不重复写盘
            win._last_uia_time = 0.0
            win.reposition()
            assert saved_vals == [1620]
        finally:
            win.shutdown()
            win.deleteLater()
            _flush_qt_gc(qapp, win)

    def test_bar_widget_ignores_unrelated_background_source_refresh(self, qapp, monkeypatch):
        """回归守卫：处于日程视图时，后台 system 源后续推送不得触发无效 refresh_content 或唤醒停表定时器。"""
        import time
        from app.gui.taskbar.widget import BarWidget

        svc = ai_icons.get_ai_icon_service()
        monkeypatch.setattr(svc, "ensure_links", lambda *_a, **_kw: None)

        cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
        cfg["style"]["barView"] = "schedule"
        cfg["todos"] = [{"time": "10:00", "title": "短待办", "done": False}]

        bar = BarWidget(cfg)
        try:
            bar._swp_frame = lambda _now: None
            bar.repaint = lambda: None
            # 首次注入 system 数据建立初始可用性
            sample_tiles = [
                {"id": "system:cpu", "name": "CPU", "ratio": 0.2, "center_text": "20%", "sub_text": "8核", "color": "#0A84FF"},
            ]
            bar.set_source_tiles("system", sample_tiles)

            # 收敛至静止停表状态
            bar.resize(360, 44)
            bar._hover = False
            bar._hover_progress = 0.0
            bar._view_anim_progress = 1.0
            bar._hover_sheen = 2.0
            bar._ring_targets.clear()
            bar._ring_display.clear()
            bar._rest_until = 0.0
            bar._last_ts = time.monotonic() - 0.02
            bar._tick()
            assert bar._tick_timer.isActive() is False

            refresh_calls = [0]
            orig_refresh = bar.refresh_content
            monkeypatch.setattr(bar, "refresh_content", lambda: (refresh_calls.__setitem__(0, refresh_calls[0] + 1), orig_refresh()))

            # 后续推送 system 数据（当前在 schedule 视图）-> 不刷新、不唤醒定时器
            bar.set_source_tiles("system", [
                {"id": "system:cpu", "name": "CPU", "ratio": 0.35, "center_text": "35%", "sub_text": "8核", "color": "#0A84FF"},
            ])
            assert refresh_calls[0] == 0
            assert bar._tick_timer.isActive() is False
        finally:
            bar.stop_timers()
            bar.deleteLater()
            _flush_qt_gc(qapp, bar)
