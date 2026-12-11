"""tests/test_source_service.py — SourceService 调度算法单元测试。"""

import pytest

from app.core.source_service import compute_due_sources


def test_compute_due_sources():
    now = 1000.0
    schedules = {
        # 1. 已到期：上次运行是 900，间隔 60 -> 900+60 <= 1000
        "s1": {"enabled": True, "interval_sec": 60, "last_run_ts": 900.0},
        # 2. 未到期：上次运行是 980，间隔 60 -> 980+60 > 1000
        "s2": {"enabled": True, "interval_sec": 60, "last_run_ts": 980.0},
        # 3. 禁用中：即使时间已经超时，也不触发
        "s3": {"enabled": False, "interval_sec": 10, "last_run_ts": 900.0},
        # 4. 首次运行：last_run_ts 为 0
        "s4": {"enabled": True, "interval_sec": 30, "last_run_ts": 0.0},
    }

    due = compute_due_sources(schedules, now)
    assert "s1" in due
    assert "s2" not in due
    assert "s3" not in due
    assert "s4" in due


def test_compute_due_sources_min_interval():
    now = 100.0
    # 间隔为 0 时钳制为最小 1 秒
    schedules = {
        "fast": {"enabled": True, "interval_sec": 0, "last_run_ts": 99.5},
    }
    # 仅过了 0.5s，应当不到期
    due = compute_due_sources(schedules, now)
    assert "fast" not in due

    # 过了 1.1s，应当到期
    due_later = compute_due_sources(schedules, now + 0.6)
    assert "fast" in due_later


def test_source_service_replay_states(qapp, monkeypatch):
    from app.core.source_service import SourceService
    from app.core import config

    monkeypatch.setattr(SourceService, "_run_source_async", lambda self, reg: None)
    cfg = config.load_config()
    service = SourceService(cfg)
    try:
        received = []
        service.updated.connect(lambda s: received.append(s["source"]))

        service.replay_states()
        assert "system" in received
    finally:
        service.shutdown()


def test_source_service_shutdown(qapp, monkeypatch):
    from app.core.source_service import SourceService
    from app.core import config

    monkeypatch.setattr(SourceService, "_run_source_async", lambda self, reg: None)
    cfg = config.load_config()
    service = SourceService(cfg)
    assert service._scheduler_timer.isActive()
    service.shutdown()
    assert not service._scheduler_timer.isActive()
    assert service._disposed is True

    # 处置后安全 emit 不再发出信号
    emitted = []
    service.updated.connect(lambda s: emitted.append(s))
    service._safe_emit({"test": 1})
    assert len(emitted) == 0


def test_source_service_periodic_local_runs_async(qapp, monkeypatch):
    """dev 源及 system 的周期性刷新必须走后台线程，防止阻塞主线程跑马灯。"""
    import threading
    from app.core.source_service import SourceService
    from app.core import config

    sync_calls = []
    async_calls = []
    orig_sync = SourceService._run_source_sync

    def spy_sync(self, reg):
        sync_calls.append(reg.info.id)
        return orig_sync(self, reg)

    def spy_async(self, reg):
        async_calls.append((reg.info.id, threading.current_thread().name))
        with self._lock:
            self._busy_sources.discard(reg.info.id)

    monkeypatch.setattr(SourceService, "_run_source_sync", spy_sync)
    monkeypatch.setattr(SourceService, "_run_source_async", spy_async)

    cfg = config.load_config()
    service = SourceService(cfg)
    try:
        # 仅 system 首帧允许同步预热，dev 绝不阻塞主线程
        assert sync_calls == ["system"]

        # 后续周期再次触发 system/dev 刷新均应走异步线程
        service.refresh("system")
        service.refresh("dev")
        import time
        deadline = time.time() + 2.0
        while time.time() < deadline and not ({sid for sid, _ in async_calls} >= {"system", "dev"}):
            time.sleep(0.02)
        assert sync_calls == ["system"]
        assert any(sid == "system" for sid, _ in async_calls)
        assert any(sid == "dev" for sid, _ in async_calls)
    finally:
        service.shutdown()


def test_compute_due_sources_background_idle_throttle():
    """未在展示中的高频本地/设备源自动降频（首次拉取不降频），进入展示态立刻按原间隔调度。"""
    now = 1000.0
    schedules = {
        "system": {"enabled": True, "interval_sec": 2, "last_run_ts": 996.0},
        "battery": {"enabled": True, "interval_sec": 30, "last_run_ts": 950.0},
        "first_sys": {"enabled": True, "interval_sec": 2, "last_run_ts": 0.0},
    }
    # 两者均不在 active_sources：system 仅过 4s(<10s)、battery 仅过 50s(<120s)，均不应触发
    due_idle = compute_due_sources(schedules, now, active_sources=set())
    assert "system" not in due_idle
    assert "battery" not in due_idle
    assert "first_sys" in due_idle

    # 经过 12s 后 system 到期，battery 仍未满 120s
    due_later = compute_due_sources(schedules, 1008.0, active_sources=set())
    assert "system" in due_later
    assert "battery" not in due_later

    # 当两者进入展示态，按原始 2s/30s 间隔均已到期
    due_active = compute_due_sources(schedules, now, active_sources={"system", "battery"})
    assert "system" in due_active
    assert "battery" in due_active


def test_source_service_suspend_resume_and_pool_reuse(qapp, monkeypatch):
    """全屏挂起停表、恢复重启，且周期异步刷新复用 anybar-src 线程池而非反复创建新线程。"""
    import threading
    import time
    from app.core import config
    from app.core.source_service import SourceService

    seen_threads: list[str] = []

    def spy_async(self, reg):
        seen_threads.append(threading.current_thread().name)
        with self._lock:
            self._busy_sources.discard(reg.info.id)

    monkeypatch.setattr(SourceService, "_run_source_async", spy_async)
    cfg = config.load_config()
    service = SourceService(cfg)
    try:
        assert service._scheduler_timer.isActive() is True
        service.set_suspended(True)
        assert service._scheduler_timer.isActive() is False
        service.set_suspended(False)
        assert service._scheduler_timer.isActive() is True

        for _ in range(5):
            service.refresh("system")
            deadline = time.time() + 2.0
            while time.time() < deadline and "system" in service._busy_sources:
                time.sleep(0.01)

        assert len(seen_threads) >= 5
        assert all(name.startswith("anybar-src") for name in seen_threads)
    finally:
        service.shutdown()
