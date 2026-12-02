"""app/core/sources/battery_source.py — 无线外设电量数据源（纯内置 Win32 异步采集）

注册 id="battery"、kind="io"（由 SourceService 在后台守护线程执行，绝不阻塞任务栏 40 FPS 渲染）。
采集蓝牙键鼠耳机、罗技 HID++ 2.0、Sony DualSense/DS4、Xbox 手柄与标准 HID 电池设备，
转换为 AnyBar 标准 Tile 供悬浮窗卡片、任务栏「设备电量」视图与双列胶囊消费。
"""

from __future__ import annotations

from typing import Any, Iterable

from app.core.tiles import make_tile
from app.platform.battery_probe import WirelessDevice, poll_wireless_devices

from . import SourceInfo, register

DEFAULT_LOW_BATTERY_THRESHOLD = 20

# 设备品类 → icons.py 矢量图标名映射
DEVICE_KIND_ICONS = {
    "mouse": "mouse",
    "keyboard": "keyboard",
    "headset": "headset",
    "gamepad": "gamepad",
    "phone": "bluetooth",
    "other": "bluetooth",
}


def clamp_low_threshold(raw: Any) -> int:
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_LOW_BATTERY_THRESHOLD
    return max(5, min(50, val))


def battery_color(percent: int, charging: bool = False, low_threshold: int = DEFAULT_LOW_BATTERY_THRESHOLD) -> str:
    """根据电量百分比与充电状态返回语义色（充电翡翠绿、低电红、中电橙、高电绿）。"""
    if charging:
        return "#10B981"
    if percent <= low_threshold:
        return "#FF3B30"
    if percent <= 50:
        return "#FF9500"
    return "#34C759"


def device_icon_name(kind: str) -> str:
    return DEVICE_KIND_ICONS.get(str(kind or "").lower(), "bluetooth")


def devices_to_tiles(
    devices: Iterable[WirelessDevice],
    low_threshold: int = DEFAULT_LOW_BATTERY_THRESHOLD,
) -> list[dict[str, Any]]:
    """将 WirelessDevice 列表归一化为 AnyBar 标准 Tile 列表。"""
    thresh = clamp_low_threshold(low_threshold)
    tiles: list[dict[str, Any]] = []
    for dev in devices:
        if not dev.connected or dev.percent < 0:
            continue
        pct = max(0, min(100, int(dev.percent)))
        ratio = pct / 100.0
        is_low = (not dev.charging) and (pct <= thresh)
        col = battery_color(pct, charging=dev.charging, low_threshold=thresh)
        center_txt = f"⚡{pct}%" if dev.charging else f"{pct}%"
        via_txt = dev.via or "无线"
        sub_txt = f"⚡ 充电中 · {via_txt}" if dev.charging else via_txt

        tiles.append(
            make_tile(
                id=f"battery:{dev.key}",
                source="battery",
                name=dev.name,
                ratio=ratio,
                center_text=center_txt,
                sub_text=sub_txt,
                color=col,
                kind="battery",
                status="warn" if is_low else "ok",
                device_key=dev.key,
                device_kind=dev.kind,
                icon_name=device_icon_name(dev.kind),
                percent=pct,
                charging=bool(dev.charging),
                via=via_txt,
                driver=dev.driver,
                low_battery=is_low,
            )
        )
    return tiles


@register(
    SourceInfo(
        id="battery",
        title="无线设备电量监控 (蓝牙 / 罗技 / 手柄)",
        description="纯原生零依赖采集蓝牙键鼠耳机、罗技 HID++ 2.0、Xbox 与 PS 手柄实时电量及充电状态",
        kind="io",
        default_interval_sec=30,
        min_interval_sec=5,
        needs_credentials=False,
    )
)
def fetch_battery_tiles(cfg: dict[str, Any], timeout: float = 4.0) -> list[dict[str, Any]]:
    """后台守护线程执行无线设备探测并产出标准电量 Tile 列表。"""
    src_cfg = (cfg.get("sources") or {}).get("battery") or {}
    low_threshold = clamp_low_threshold(src_cfg.get("lowBatteryThreshold", DEFAULT_LOW_BATTERY_THRESHOLD))
    ignore_keywords = src_cfg.get("ignoreKeywords", "")
    devices = poll_wireless_devices(ignore_keywords=ignore_keywords, timeout=timeout)
    return devices_to_tiles(devices, low_threshold=low_threshold)
