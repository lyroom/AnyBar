"""多显示器全屏判定与任务栏自动隐藏判定单元测试（无 GUI 依赖）。"""

from app.platform import win32_utils


class _FakeUser32:
    """模拟 Win32 GetClassNameW / GetWindowLongW 的轻量桩对象。"""

    def __init__(self, class_name: str = "Chrome_WidgetWin_1", ex_style: int = 0):
        self.class_name = class_name
        self.ex_style = ex_style

    def GetClassNameW(self, _hwnd, buf, _size):
        buf.value = self.class_name
        return len(self.class_name)

    def GetWindowLongW(self, _hwnd, _idx):
        return self.ex_style


def test_rect_covers_monitor_primary_fullscreen():
    mon = (0, 0, 3200, 2000)
    assert win32_utils.rect_covers_monitor((0, 0, 3200, 2000), mon) is True
    assert win32_utils.rect_covers_monitor((-8, -8, 3208, 2008), mon) is True
    assert win32_utils.rect_covers_monitor((0, 0, 3201, 2000), mon) is True


def test_rect_covers_monitor_primary_maximized_not_fullscreen():
    mon = (0, 0, 3200, 2000)
    # 主屏有底部任务栏时，最大化窗口底边为工作区底边 + 8px 隐形边框，仍小于 2000
    assert win32_utils.rect_covers_monitor((-8, -8, 3208, 1924), mon) is False


def test_rect_covers_monitor_secondary_display_never_false_positive():
    primary = (0, 0, 3200, 2000)
    # 右侧更大外接 4K 屏上的最大化窗口与全屏窗口
    assert win32_utils.rect_covers_monitor((3192, -8, 7048, 2120), primary) is False
    assert win32_utils.rect_covers_monitor((3200, 0, 7040, 2160), primary) is False
    # 左侧外接屏
    assert win32_utils.rect_covers_monitor((-3848, -8, 8, 2120), primary) is False
    assert win32_utils.rect_covers_monitor((-3840, 0, 0, 2160), primary) is False
    # 上方 / 下方外接屏
    assert win32_utils.rect_covers_monitor((-8, -2168, 3848, 8), primary) is False
    assert win32_utils.rect_covers_monitor((-8, 1992, 3848, 4168), primary) is False
    # 跨双屏但只遮挡主屏一半
    assert win32_utils.rect_covers_monitor((1600, 0, 5440, 2000), primary) is False


def test_rect_covers_monitor_spanning_both_screens():
    primary = (0, 0, 1920, 1080)
    # 真正横跨两块屏幕的全屏窗口，确实覆盖主屏任务栏
    assert win32_utils.rect_covers_monitor((-1920, 0, 1920, 1080), primary) is True
    assert win32_utils.rect_covers_monitor((0, 0, 3840, 1080), primary) is True


def test_is_fullscreen_active_ignores_second_monitor_window(monkeypatch):
    primary = (0, 0, 1920, 1080)
    fake_u32 = _FakeUser32("Chrome_WidgetWin_1", 0)
    monkeypatch.setattr(win32_utils, "user32", fake_u32)
    monkeypatch.setattr(win32_utils, "get_foreground_window", lambda: 12345)
    # 外接 2K/4K 副屏上的最大化窗口（宽高都大于主屏 1920x1080）
    monkeypatch.setattr(win32_utils, "get_rect", lambda _hwnd: (1912, -8, 4488, 1408))

    # 传入主屏矩形：准确识别窗口位于副屏，不误判为主屏全屏
    assert win32_utils.is_fullscreen_active(1920, 1080, monitor_rect=primary) is False


def test_is_fullscreen_active_detects_primary_fullscreen(monkeypatch):
    primary = (0, 0, 1920, 1080)
    fake_u32 = _FakeUser32("UnityWndClass", 0)
    monkeypatch.setattr(win32_utils, "user32", fake_u32)
    monkeypatch.setattr(win32_utils, "get_foreground_window", lambda: 12345)
    monkeypatch.setattr(win32_utils, "get_rect", lambda _hwnd: (0, 0, 1920, 1080))

    assert win32_utils.is_fullscreen_active(1920, 1080, monitor_rect=primary) is True


def test_is_fullscreen_active_excludes_secondary_tray_and_toolwindow(monkeypatch):
    primary = (0, 0, 1920, 1080)
    monkeypatch.setattr(win32_utils, "get_foreground_window", lambda: 12345)
    monkeypatch.setattr(win32_utils, "get_rect", lambda _hwnd: (0, 0, 1920, 1080))

    monkeypatch.setattr(win32_utils, "user32", _FakeUser32("Shell_SecondaryTrayWnd", 0))
    assert win32_utils.is_fullscreen_active(1920, 1080, monitor_rect=primary) is False

    monkeypatch.setattr(
        win32_utils, "user32", _FakeUser32("WeTypeCandidate", win32_utils.WS_EX_TOOLWINDOW)
    )
    assert win32_utils.is_fullscreen_active(1920, 1080, monitor_rect=primary) is False


def test_taskbar_auto_hidden_respects_monitor_rect():
    # 原点在 (0, 0) 的主屏
    mon0 = (0, 0, 3200, 2000)
    assert win32_utils.taskbar_auto_hidden((0, 1916, 3200, 2000), 3200, 2000, monitor_rect=mon0) is False
    assert win32_utils.taskbar_auto_hidden((0, 1998, 3200, 2082), 3200, 2000, monitor_rect=mon0) is True

    # 正偏移显示器 (1920, 0, 3840, 1080)
    mon_right = (1920, 0, 3840, 1080)
    assert win32_utils.taskbar_auto_hidden((1920, 1032, 3840, 1080), 1920, 1080, monitor_rect=mon_right) is False
    assert win32_utils.taskbar_auto_hidden((1920, 1078, 3840, 1126), 1920, 1080, monitor_rect=mon_right) is True

    # 负偏移显示器 (-1920, 0, 0, 1080)
    mon_left = (-1920, 0, 0, 1080)
    assert win32_utils.taskbar_auto_hidden((-1920, 1032, 0, 1080), 1920, 1080, monitor_rect=mon_left) is False
    assert win32_utils.taskbar_auto_hidden((-1920, -46, 0, 2), 1920, 1080, monitor_rect=mon_left) is True
