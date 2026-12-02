"""app/platform/battery_probe.py — Windows 纯原生无线外设电量探测模块（零第三方依赖）

采用纯 Python + Win32 ctypes 实现，显式声明 64 位句柄与参数签名，不依赖任何外部程序或第三方包：
1. Windows 蓝牙标准属性（SetupAPI：DEVPKEY_Bluetooth_Battery，覆盖 HFP 耳机/音箱 + BLE GATT 键鼠手柄）
2. Logitech HID++ 2.0 公开协议（VID 0x046D：Unifying / Bolt / Lightspeed，支持 0x1004/0x1000/0x1001 与充电态）
3. Sony DualSense / DualShock 4 公开 HID 输入报告（VID 0x054C：USB/蓝牙电量与充电态）
4. Xbox XInput 无线手柄及耳麦（xinput1_4.dll / xinput1_3.dll）
5. 标准 HID 电池类（GUID_DEVINTERFACE_BATTERY + IOCTL_BATTERY_QUERY_*，支持充电态）

所有 HID 读写使用 FILE_FLAG_OVERLAPPED + 有界超时（取消未完成 IO 后才释放缓冲），避免休眠接收器阻塞。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import re
import time
from typing import Iterable, Sequence

from app.core.logger import get_logger

_logger = get_logger("anybar.battery", "battery.log")

# ==================== 常量与 Win32 结构体定义 ====================

INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
ERROR_IO_PENDING = 997
WAIT_OBJECT_0 = 0x00000000

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
FILE_SHARE_DELETE = 0x00000004
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x00000080
FILE_FLAG_OVERLAPPED = 0x40000000

DIGCF_PRESENT = 0x00000002
DIGCF_ALLCLASSES = 0x00000004
DIGCF_DEVICEINTERFACE = 0x00000010

DEVPROP_TYPE_BYTE = 0x00000003
DEVPROP_TYPE_UINT32 = 0x00000007
DEVPROP_TYPE_GUID = 0x0000000D
DEVPROP_TYPE_BOOLEAN = 0x00000011
DEVPROP_TYPE_STRING = 0x00000012
DEVPROP_TYPE_STRING_LIST = 0x00002012

# Battery Class IOCTL
IOCTL_BATTERY_QUERY_TAG = 0x00294040
IOCTL_BATTERY_QUERY_INFORMATION = 0x00294044
IOCTL_BATTERY_QUERY_STATUS = 0x0029404C
BATTERY_INFORMATION_LEVEL = 0
BATTERY_CHARGING = 0x00000004

# XInput 常量
BATTERY_DEVTYPE_GAMEPAD = 0x00
BATTERY_DEVTYPE_HEADSET = 0x01
BATTERY_TYPE_DISCONNECTED = 0x00
BATTERY_TYPE_WIRED = 0x01
BATTERY_TYPE_ALKALINE = 0x02
BATTERY_TYPE_NIMH = 0x03
BATTERY_TYPE_UNKNOWN = 0xFF
BATTERY_LEVEL_EMPTY = 0x00
BATTERY_LEVEL_LOW = 0x01
BATTERY_LEVEL_MEDIUM = 0x02
BATTERY_LEVEL_FULL = 0x03

# Logitech HID++ 2.0 公开协议常量
LOGITECH_VID = 0x046D
HIDPP_REPORT_SHORT = 0x10
HIDPP_REPORT_LONG = 0x11
HIDPP_SW_ID = 0x0B
HIDPP_FEAT_DEVICE_NAME = 0x0005
HIDPP_FEAT_BATTERY_STATUS = 0x1000
HIDPP_FEAT_BATTERY_VOLTAGE = 0x1001
HIDPP_FEAT_UNIFIED_BATTERY = 0x1004

# 锂电池标准电压→电量查表（毫伏，降序，用于 HID++ 0x1001）
_LIION_MV_TABLE = (
    (4186, 100),
    (4067, 90),
    (3989, 80),
    (3922, 70),
    (3859, 60),
    (3811, 50),
    (3778, 40),
    (3751, 30),
    (3717, 20),
    (3671, 10),
    (3610, 5),
    (3500, 0),
)

# Sony PlayStation 公开 VID/PID
SONY_VID = 0x054C
SONY_DUALSENSE_PIDS = {
    0x0CE6: "DualSense",
    0x0DF2: "DualSense Edge",
}
SONY_DS4_PIDS = {
    0x05C4: "DualShock 4",
    0x09CC: "DualShock 4",
    0x0BA0: "DualShock 4",
}

_DRIVER_PRIORITY = {
    "logitech_hidpp": 0,
    "playstation": 1,
    "xinput": 2,
    "hid_battery": 3,
    "bluetooth": 4,
}

_BT_SERVICE_SUFFIXES = (
    " Hands-Free AG Audio",
    " Hands-Free AG",
    " Hands-Free Audio",
    " Hands-Free",
    " Avrcp Transport",
    " Avrcp 传输",
    " Stereo",
    " Audio Gateway",
    " LE",
)

_NULL_CONTAINER_GUID = "{00000000-0000-0000-0000-000000000000}"


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def to_str(self) -> str:
        d4 = bytes(self.Data4)
        return (
            f"{{{self.Data1:08x}-{self.Data2:04x}-{self.Data3:04x}-"
            f"{d4[0]:02x}{d4[1]:02x}-{d4[2]:02x}{d4[3]:02x}{d4[4]:02x}{d4[5]:02x}{d4[6]:02x}{d4[7]:02x}}}"
        )


def _make_guid(d1: int, d2: int, d3: int, d4: Sequence[int]) -> GUID:
    return GUID(d1, d2, d3, (ctypes.c_ubyte * 8)(*d4))


class DEVPROPKEY(ctypes.Structure):
    _fields_ = [
        ("fmtid", GUID),
        ("pid", wintypes.ULONG),
    ]


def _make_propkey(d1: int, d2: int, d3: int, d4: Sequence[int], pid: int) -> DEVPROPKEY:
    return DEVPROPKEY(_make_guid(d1, d2, d3, d4), pid)


# 标准 Windows DEVPKEY 常量（公开微软 devpkey.h 定义）
DEVPKEY_DEVICE_DEVICEDESC = _make_propkey(
    0xA45C254E, 0xDF1C, 0x4EFD, (0x80, 0x20, 0x67, 0xD1, 0x46, 0xA8, 0x50, 0xE0), 2
)
DEVPKEY_DEVICE_FRIENDLYNAME = _make_propkey(
    0xA45C254E, 0xDF1C, 0x4EFD, (0x80, 0x20, 0x67, 0xD1, 0x46, 0xA8, 0x50, 0xE0), 14
)
DEVPKEY_DEVICE_CONTAINERID = _make_propkey(
    0x8C7ED206, 0x3F8A, 0x4827, (0xB3, 0xAB, 0xAE, 0x9E, 0x1F, 0xAE, 0xFC, 0x6C), 2
)
DEVPKEY_DEVICECONTAINER_CATEGORY = _make_propkey(
    0x78C34FC8, 0x104A, 0x4ACA, (0x9E, 0xA4, 0x52, 0x4D, 0x52, 0x99, 0x6E, 0x57), 90
)
DEVPKEY_BLUETOOTH_BATTERY = _make_propkey(
    0x104EA319, 0x6EE2, 0x4701, (0xBD, 0x47, 0x8D, 0xDB, 0xF4, 0x25, 0xBB, 0xE5), 2
)
DEVPKEY_DEVICE_IS_CONNECTED = _make_propkey(
    0x83DA6326, 0x97A6, 0x4088, (0x94, 0x53, 0xA1, 0x92, 0x3F, 0x57, 0x3B, 0x29), 15
)
DEVPKEY_BLUETOOTH_CLASS_OF_DEVICE = _make_propkey(
    0x2BD67D8B, 0x8BEB, 0x48D5, (0x87, 0xE0, 0x6C, 0xDA, 0x34, 0x28, 0x04, 0x0A), 10
)
GUID_DEVINTERFACE_BATTERY = _make_guid(
    0x72631E54, 0x78A4, 0x11D0, (0xBC, 0xF7, 0x00, 0xAA, 0x00, 0xB7, 0xB3, 0x2A)
)


class SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("ClassGuid", GUID),
        ("DevInst", wintypes.DWORD),
        ("Reserved", ctypes.c_size_t),
    ]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_size_t),
    ]


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT),
    ]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT),
        ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT),
        ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.USHORT),
        ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT),
        ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT),
        ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT),
        ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT),
        ("NumberFeatureDataIndices", wintypes.USHORT),
    ]


class OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_size_t),
        ("InternalHigh", ctypes.c_size_t),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", wintypes.WORD),
        ("bLeftTrigger", wintypes.BYTE),
        ("bRightTrigger", wintypes.BYTE),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]


class XINPUT_STATE(ctypes.Structure):
    _fields_ = [
        ("dwPacketNumber", wintypes.DWORD),
        ("Gamepad", XINPUT_GAMEPAD),
    ]


class XINPUT_BATTERY_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BatteryType", wintypes.BYTE),
        ("BatteryLevel", wintypes.BYTE),
    ]


class BATTERY_QUERY_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BatteryTag", wintypes.ULONG),
        ("InformationLevel", ctypes.c_int),
        ("AtRate", wintypes.LONG),
    ]


class BATTERY_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("Capabilities", wintypes.ULONG),
        ("Technology", wintypes.BYTE),
        ("Reserved", wintypes.BYTE * 3),
        ("Chemistry", wintypes.BYTE * 4),
        ("DesignedCapacity", wintypes.ULONG),
        ("FullChargedCapacity", wintypes.ULONG),
        ("DefaultAlert1", wintypes.ULONG),
        ("DefaultAlert2", wintypes.ULONG),
        ("CriticalBias", wintypes.ULONG),
        ("CycleCount", wintypes.ULONG),
    ]


class BATTERY_WAIT_STATUS(ctypes.Structure):
    _fields_ = [
        ("BatteryTag", wintypes.ULONG),
        ("Timeout", wintypes.ULONG),
        ("PowerState", wintypes.ULONG),
        ("LowCapacity", wintypes.ULONG),
        ("HighCapacity", wintypes.ULONG),
    ]


class BATTERY_STATUS(ctypes.Structure):
    _fields_ = [
        ("PowerState", wintypes.ULONG),
        ("Capacity", wintypes.ULONG),
        ("Voltage", wintypes.ULONG),
        ("Rate", wintypes.LONG),
    ]


# ==================== Win32 DLL 延迟加载与显式签名 ====================

_WIN_APIS: dict[str, object] | None = None


def _get_win_apis() -> dict[str, object]:
    global _WIN_APIS
    if _WIN_APIS is not None:
        return _WIN_APIS

    kernel32 = ctypes.WinDLL("kernel32.dll", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateEventW.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetOverlappedResult.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(OVERLAPPED),
        ctypes.POINTER(wintypes.DWORD),
        wintypes.BOOL,
    ]
    kernel32.GetOverlappedResult.restype = wintypes.BOOL
    kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(OVERLAPPED)]
    kernel32.CancelIoEx.restype = wintypes.BOOL
    kernel32.ReadFile.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(OVERLAPPED),
    ]
    kernel32.ReadFile.restype = wintypes.BOOL
    kernel32.WriteFile.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(OVERLAPPED),
    ]
    kernel32.WriteFile.restype = wintypes.BOOL
    kernel32.DeviceIoControl.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    kernel32.DeviceIoControl.restype = wintypes.BOOL

    setupapi = ctypes.WinDLL("setupapi.dll", use_last_error=True)
    setupapi.SetupDiGetClassDevsW.argtypes = [
        ctypes.POINTER(GUID),
        wintypes.LPCWSTR,
        wintypes.HWND,
        wintypes.DWORD,
    ]
    setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL
    setupapi.SetupDiEnumDeviceInfo.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(SP_DEVINFO_DATA),
    ]
    setupapi.SetupDiEnumDeviceInfo.restype = wintypes.BOOL
    setupapi.SetupDiGetDevicePropertyW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(SP_DEVINFO_DATA),
        ctypes.POINTER(DEVPROPKEY),
        ctypes.POINTER(wintypes.ULONG),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.DWORD,
    ]
    setupapi.SetupDiGetDevicePropertyW.restype = wintypes.BOOL
    setupapi.SetupDiGetDeviceInstanceIdW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(SP_DEVINFO_DATA),
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    setupapi.SetupDiGetDeviceInstanceIdW.restype = wintypes.BOOL
    setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(GUID),
        wintypes.DWORD,
        ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
    ]
    setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
    setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL

    hid = ctypes.WinDLL("hid.dll", use_last_error=True)
    hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
    hid.HidD_GetHidGuid.restype = None
    hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
    hid.HidD_GetAttributes.restype = wintypes.BOOL
    hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
    hid.HidD_GetPreparsedData.restype = wintypes.BOOL
    hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
    hid.HidD_FreePreparsedData.restype = wintypes.BOOL
    hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
    hid.HidP_GetCaps.restype = wintypes.LONG
    hid.HidD_GetProductString.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
    hid.HidD_GetProductString.restype = wintypes.BOOL
    hid.HidD_GetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
    hid.HidD_GetFeature.restype = wintypes.BOOL
    hid.HidD_FlushQueue.argtypes = [wintypes.HANDLE]
    hid.HidD_FlushQueue.restype = wintypes.BOOL

    xinput = None
    for dll_name in ("xinput1_4.dll", "xinput1_3.dll"):
        try:
            xi = ctypes.WinDLL(dll_name, use_last_error=True)
            xi.XInputGetState.argtypes = [wintypes.DWORD, ctypes.POINTER(XINPUT_STATE)]
            xi.XInputGetState.restype = wintypes.DWORD
            xi.XInputGetBatteryInformation.argtypes = [
                wintypes.DWORD,
                wintypes.BYTE,
                ctypes.POINTER(XINPUT_BATTERY_INFORMATION),
            ]
            xi.XInputGetBatteryInformation.restype = wintypes.DWORD
            xinput = xi
            break
        except OSError:
            continue

    _WIN_APIS = {
        "kernel32": kernel32,
        "setupapi": setupapi,
        "hid": hid,
        "xinput": xinput,
    }
    return _WIN_APIS


# ==================== 数据模型与纯逻辑辅助函数 ====================


@dataclass(frozen=True)
class WirelessDevice:
    """标准化的无线外设电量快照。"""

    key: str
    name: str
    kind: str  # "mouse" | "keyboard" | "headset" | "gamepad" | "phone" | "other"
    percent: int  # 0..100
    charging: bool = False
    via: str = ""
    connected: bool = True
    driver: str = ""
    container_id: str = ""


@dataclass(frozen=True)
class HidCollectionInfo:
    """HID 顶层集合描述。"""

    path: str
    vid: int
    pid: int
    usage_page: int
    usage: int
    input_len: int
    output_len: int
    feature_len: int
    product_name: str = ""
    container_id: str = ""


def clamp_percent(value: int | float) -> int:
    return max(0, min(100, int(round(float(value)))))


def strip_bt_service_suffix(name: str) -> str:
    """清理蓝牙音频/传输子服务附加后缀（如 Hands-Free AG / Stereo）。"""
    s = str(name or "").strip()
    changed = True
    while changed and s:
        changed = False
        low = s.lower()
        for suf in _BT_SERVICE_SUFFIXES:
            if len(s) > len(suf) and low.endswith(suf.lower()):
                s = s[: -len(suf)].strip(" -")
                changed = True
                break
    return s


def kind_from_class_of_device(cod: int) -> str:
    """按蓝牙 Class of Device (CoD) 规范推断设备品类。"""
    if cod <= 0:
        return "other"
    major = (cod >> 8) & 0x1F
    minor = (cod >> 2) & 0x3F
    if major == 0x02:
        return "phone"
    if major == 0x04:
        return "headset"
    if major == 0x05:
        if (minor & 0x0F) in (0x01, 0x02):
            return "gamepad"
        hi = minor >> 4
        if hi == 1:
            return "keyboard"
        if hi == 2:
            return "mouse"
        if hi == 3:
            return "keyboard"
    return "other"


def kind_from_category(category: str) -> str:
    """按 Windows DeviceContainer.Category 字符串推断品类。"""
    c = str(category or "").strip()
    if not c:
        return "other"
    if c == "Communication.Phone" or c.startswith("Communication.Phone."):
        return "phone"
    if c == "Input.Mouse":
        return "mouse"
    if c == "Input.Keyboard":
        return "keyboard"
    if c == "Input.Gaming":
        return "gamepad"
    if c.startswith("Communication.Headset") or c in ("Audio.Headphones", "Audio.Speaker"):
        return "headset"
    return "other"


def guess_device_kind(name: str, fallback: str = "other") -> str:
    """结合设备名称关键词做启发式品类识别（兜底修正 LE 复合设备）。"""
    if fallback and fallback != "other":
        return fallback
    low = str(name or "").lower()
    if not low:
        return "other"
    if any(k in low for k in ("mouse", "鼠标", "gpw", "superlight", "mx master", "mx anywhere", "viper", "deathadder", "basilisk", "trackball", "magic mouse")):
        return "mouse"
    if any(k in low for k in ("keyboard", "键盘", "keychron", "nuphy", "hhkb", "mx keys", "magic keyboard", "k380", "k580", "f75", "f87", "f99")):
        return "keyboard"
    if any(k in low for k in ("headset", "headphone", "earbud", "airpods", "freebuds", "freeclip", "buds", "pods", "wh-1000", "wf-1000", "bose", "qc", "耳机", "音箱", "speaker", "beats", "arctis", "barracuda", "blackshark")):
        return "headset"
    if any(k in low for k in ("controller", "gamepad", "dualsense", "dualshock", "xbox", "joy-con", "pro controller", "手柄", "8bitdo", "flydigi", "gamesir")):
        return "gamepad"
    if any(k in low for k in ("iphone", "mate", "pura", "galaxy", "pixel", "xiaomi", "redmi", "oppo", "vivo", "oneplus", "phone", "手机")):
        return "phone"
    return "other"


def interpolate_liion_mv(mv: int) -> int:
    """将标准单节锂电池电压（毫伏）线性插值为 0–100% 电量。"""
    if mv <= 0:
        return -1
    if mv >= _LIION_MV_TABLE[0][0]:
        return 100
    if mv <= _LIION_MV_TABLE[-1][0]:
        return 0
    for idx in range(len(_LIION_MV_TABLE) - 1):
        hi_mv, hi_pct = _LIION_MV_TABLE[idx]
        lo_mv, lo_pct = _LIION_MV_TABLE[idx + 1]
        if lo_mv <= mv <= hi_mv:
            frac = (mv - lo_mv) / max(1, hi_mv - lo_mv)
            return clamp_percent(lo_pct + frac * (hi_pct - lo_pct))
    return 0


def parse_hidpp_unified_battery(params: Sequence[int]) -> tuple[int, bool] | None:
    """解析 Logitech HID++ 2.0 Feature 0x1004 (Unified Battery) 返回参数。

    params[0] = state_of_charge (0..100, 0xFF 未知)
    params[1] = battery_level_flags (bit0=crit, bit1=low, bit2=good, bit3=full)
    params[2] = charging_status (0=discharging, 1=recharging, 2=almost_full, 3=full, 4=slow)
    """
    if len(params) < 3:
        return None
    soc = int(params[0])
    flags = int(params[1])
    status = int(params[2])
    charging = status in (1, 2, 4)
    if 0 <= soc <= 100:
        return soc, charging
    if status == 3 or (flags & 0x08):
        return 100, False
    if flags & 0x04:
        return 50, charging
    if flags & 0x02:
        return 20, charging
    if flags & 0x01:
        return 5, charging
    return None


def parse_hidpp_battery_status(params: Sequence[int]) -> tuple[int, bool] | None:
    """解析 Logitech HID++ 2.0 Feature 0x1000 (Battery Level Status) 返回参数。

    params[0] = discharge_level (0..100)
    params[2] = status (0=discharging, 1=recharging, 2=almost_full, 3=full, 4=slow)
    """
    if len(params) < 3:
        return None
    pct = int(params[0])
    status = int(params[2])
    if not (0 <= pct <= 100):
        return None
    charging = status in (1, 2, 4)
    if status == 3 and pct == 0:
        pct = 100
    return pct, charging


def parse_hidpp_battery_voltage(params: Sequence[int]) -> tuple[int, bool] | None:
    """解析 Logitech HID++ 2.0 Feature 0x1001 (Battery Voltage) 返回参数。

    params[0..1] = big-endian voltage in mV
    params[2] = flags (bit7=charging, bit6=fast_charge, bit5=slow_charge, bit4=full)
    """
    if len(params) < 3:
        return None
    mv = (int(params[0]) << 8) | int(params[1])
    flags = int(params[2])
    pct = interpolate_liion_mv(mv)
    if pct < 0:
        return None
    charging = bool(flags & 0x80) and not bool(flags & 0x10)
    return pct, charging


def parse_dualsense_battery_byte(status_byte: int) -> tuple[int, bool]:
    """解析 Sony DualSense / DualSense Edge 公开输入报告电池字节。

    高 4 位：0=放电, 1=充电中, 2=已充满
    低 4 位：0..10 档位（按 Linux hid-playstation 换算为 min(100, level * 10 + 5)）
    """
    charge_state = (int(status_byte) >> 4) & 0x0F
    level = int(status_byte) & 0x0F
    if charge_state == 0x02:
        return 100, False
    pct = min(100, level * 10 + 5)
    charging = charge_state == 0x01
    return pct, charging


def parse_ds4_battery_byte(status_byte: int) -> tuple[int, bool]:
    """解析 Sony DualShock 4 公开输入报告电池字节（USB offset 30 / BT offset 32）。

    bit 4: 外接供电/线缆连接标志；低 4 位: 电量档位。
    """
    cable = bool((int(status_byte) >> 4) & 0x01)
    level = int(status_byte) & 0x0F
    if cable:
        if level >= 10:
            return 100, False
        return min(100, level * 10 + 5), True
    return min(100, level * 10 + 5), False


def xinput_level_to_percent(level: int) -> int:
    """将 XInput 四档电量常量转换为代表百分比。"""
    return {
        BATTERY_LEVEL_EMPTY: 5,
        BATTERY_LEVEL_LOW: 25,
        BATTERY_LEVEL_MEDIUM: 65,
        BATTERY_LEVEL_FULL: 100,
    }.get(int(level), 50)


def normalize_device_name_key(name: str) -> str:
    """用于跨通道去重的规范化名称键。"""
    return re.sub(r"[\s\-_]+", "", strip_bt_service_suffix(name).lower())


def parse_ignore_keywords(raw: str | Sequence[str] | None) -> list[str]:
    """解析逗号/分号/换行分隔的设备忽略关键词。"""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple, set)):
        parts = [str(x) for x in raw]
    else:
        parts = re.split(r"[,;，；\n]+", str(raw))
    return [p.strip().lower() for p in parts if p.strip()]


def filter_devices(
    devices: Iterable[WirelessDevice],
    ignore_keywords: str | Sequence[str] | None = None,
) -> list[WirelessDevice]:
    """按用户配置的关键词过滤设备列表（大小写不敏感子串匹配）。"""
    kws = parse_ignore_keywords(ignore_keywords)
    out: list[WirelessDevice] = []
    for dev in devices:
        if not dev.connected or dev.percent < 0:
            continue
        low_name = dev.name.lower()
        if kws and any(k in low_name for k in kws):
            continue
        out.append(dev)
    return out


def sort_devices(devices: Iterable[WirelessDevice]) -> list[WirelessDevice]:
    """低电优先排序：未充电且电量越低越靠前，其次充电中设备，最后按名称稳定排序。"""
    return sorted(
        devices,
        key=lambda d: (1 if d.charging else 0, d.percent if d.percent >= 0 else 999, d.name.lower()),
    )


def _valid_container_id(cid: str) -> str:
    c = str(cid or "").strip().lower()
    if not c or c == _NULL_CONTAINER_GUID:
        return ""
    return c


def _names_refer_same_device(name_a: str, name_b: str) -> bool:
    ka = normalize_device_name_key(name_a)
    kb = normalize_device_name_key(name_b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    shorter, longer = (ka, kb) if len(ka) <= len(kb) else (kb, ka)
    return len(shorter) >= 5 and shorter in longer


def merge_and_dedupe_devices(devices: Iterable[WirelessDevice]) -> list[WirelessDevice]:
    """按驱动优先级合并去重（同一物理设备优先保留专有驱动的精确电量与充电态）。

    去重维度：
    1. 相同 Windows Device ContainerId（精确匹配蓝牙 + HID++ / PlayStation 同一物理硬件）
    2. 相同 key
    3. 不同驱动间规范化名称相等或包含（如 "MX Master 3" 与 "Wireless Mouse MX Master 3"）
    若蓝牙通道提供了更简洁的展示名称，则沿用该友好名称，同时保留专有驱动的电量与充电态。
    """
    ordered = sorted(
        devices,
        key=lambda d: (_DRIVER_PRIORITY.get(d.driver, 99), d.name.lower()),
    )
    kept: list[WirelessDevice] = []
    for dev in ordered:
        if not dev.connected or dev.percent < 0:
            continue
        dev_cid = _valid_container_id(dev.container_id)
        dup_idx: int | None = None
        for idx, existing in enumerate(kept):
            ex_cid = _valid_container_id(existing.container_id)
            if dev.key == existing.key:
                dup_idx = idx
                break
            if dev_cid and ex_cid and dev_cid == ex_cid:
                dup_idx = idx
                break
            if _names_refer_same_device(dev.name, existing.name):
                if dev.driver != existing.driver or dev.kind == existing.kind:
                    dup_idx = idx
                    break
        if dup_idx is not None:
            # 若低优先级通道（如系统蓝牙设置名）提供了更简短干净的名称，则替换过长的厂商描述符名
            ex = kept[dup_idx]
            if dev.driver == "bluetooth" and dev.name and len(dev.name) < len(ex.name):
                if normalize_device_name_key(dev.name) in normalize_device_name_key(ex.name):
                    kept[dup_idx] = WirelessDevice(
                        key=ex.key,
                        name=dev.name,
                        kind=ex.kind if ex.kind != "other" else dev.kind,
                        percent=ex.percent,
                        charging=ex.charging,
                        via=ex.via,
                        connected=ex.connected,
                        driver=ex.driver,
                        container_id=ex.container_id or dev.container_id,
                    )
            continue
        kept.append(dev)
    return sort_devices(kept)


# ==================== SetupAPI 通用属性读取辅助 ====================


def _setupdi_get_prop(
    setupapi,
    hdevinfo: int,
    devinfo: SP_DEVINFO_DATA,
    propkey: DEVPROPKEY,
) -> tuple[int, bytes] | None:
    prop_type = wintypes.ULONG(0)
    req_size = wintypes.DWORD(0)
    setupapi.SetupDiGetDevicePropertyW(
        hdevinfo,
        ctypes.byref(devinfo),
        ctypes.byref(propkey),
        ctypes.byref(prop_type),
        None,
        0,
        ctypes.byref(req_size),
        0,
    )
    if req_size.value == 0:
        return None
    buf = ctypes.create_string_buffer(req_size.value)
    ok = setupapi.SetupDiGetDevicePropertyW(
        hdevinfo,
        ctypes.byref(devinfo),
        ctypes.byref(propkey),
        ctypes.byref(prop_type),
        buf,
        req_size.value,
        ctypes.byref(req_size),
        0,
    )
    if not ok:
        return None
    return int(prop_type.value), buf.raw[: req_size.value]


def _prop_str(setupapi, hdevinfo: int, devinfo: SP_DEVINFO_DATA, propkey: DEVPROPKEY) -> str:
    res = _setupdi_get_prop(setupapi, hdevinfo, devinfo, propkey)
    if not res:
        return ""
    ptype, raw = res
    if ptype in (DEVPROP_TYPE_STRING, DEVPROP_TYPE_STRING_LIST):
        text = raw.decode("utf-16-le", errors="ignore")
        return text.split("\x00", 1)[0].strip()
    return ""


def _prop_byte(setupapi, hdevinfo: int, devinfo: SP_DEVINFO_DATA, propkey: DEVPROPKEY) -> int | None:
    res = _setupdi_get_prop(setupapi, hdevinfo, devinfo, propkey)
    if not res:
        return None
    ptype, raw = res
    if ptype == DEVPROP_TYPE_BYTE and len(raw) >= 1:
        return int(raw[0])
    if ptype == DEVPROP_TYPE_UINT32 and len(raw) >= 4:
        return int.from_bytes(raw[:4], "little")
    return None


def _prop_bool(setupapi, hdevinfo: int, devinfo: SP_DEVINFO_DATA, propkey: DEVPROPKEY) -> bool | None:
    res = _setupdi_get_prop(setupapi, hdevinfo, devinfo, propkey)
    if not res:
        return None
    ptype, raw = res
    if ptype == DEVPROP_TYPE_BOOLEAN and len(raw) >= 1:
        return raw[0] != 0
    return None


def _prop_uint32(setupapi, hdevinfo: int, devinfo: SP_DEVINFO_DATA, propkey: DEVPROPKEY) -> int:
    res = _setupdi_get_prop(setupapi, hdevinfo, devinfo, propkey)
    if not res:
        return 0
    ptype, raw = res
    if ptype == DEVPROP_TYPE_UINT32 and len(raw) >= 4:
        return int.from_bytes(raw[:4], "little")
    return 0


def _prop_guid(setupapi, hdevinfo: int, devinfo: SP_DEVINFO_DATA, propkey: DEVPROPKEY) -> str:
    res = _setupdi_get_prop(setupapi, hdevinfo, devinfo, propkey)
    if not res:
        return ""
    ptype, raw = res
    if ptype == DEVPROP_TYPE_GUID and len(raw) >= ctypes.sizeof(GUID):
        g = GUID.from_buffer_copy(raw[: ctypes.sizeof(GUID)])
        return g.to_str()
    return ""


def _get_instance_id(setupapi, hdevinfo: int, devinfo: SP_DEVINFO_DATA) -> str:
    buf = ctypes.create_unicode_buffer(512)
    req = wintypes.DWORD(0)
    if setupapi.SetupDiGetDeviceInstanceIdW(hdevinfo, ctypes.byref(devinfo), buf, len(buf), ctypes.byref(req)):
        return buf.value
    return ""


def _enum_interface_paths_with_container(setupapi, class_guid: GUID) -> list[tuple[str, str]]:
    hdev = setupapi.SetupDiGetClassDevsW(
        ctypes.byref(class_guid),
        None,
        None,
        DIGCF_PRESENT | DIGCF_DEVICEINTERFACE,
    )
    if not hdev or hdev == INVALID_HANDLE_VALUE:
        return []
    out: list[tuple[str, str]] = []
    detail_cb = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
    try:
        idx = 0
        while True:
            ifd = SP_DEVICE_INTERFACE_DATA()
            ifd.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
            if not setupapi.SetupDiEnumDeviceInterfaces(
                hdev, None, ctypes.byref(class_guid), idx, ctypes.byref(ifd)
            ):
                break
            idx += 1
            need = wintypes.DWORD(0)
            setupapi.SetupDiGetDeviceInterfaceDetailW(
                hdev, ctypes.byref(ifd), None, 0, ctypes.byref(need), None
            )
            if need.value <= 4:
                continue
            buf = ctypes.create_string_buffer(need.value)
            ctypes.memmove(buf, ctypes.byref(wintypes.DWORD(detail_cb)), 4)
            dd = SP_DEVINFO_DATA()
            dd.cbSize = ctypes.sizeof(SP_DEVINFO_DATA)
            if setupapi.SetupDiGetDeviceInterfaceDetailW(
                hdev, ctypes.byref(ifd), buf, need.value, None, ctypes.byref(dd)
            ):
                path = buf.raw[4:].decode("utf-16-le", errors="ignore").split("\x00", 1)[0]
                cid = _valid_container_id(_prop_guid(setupapi, hdev, dd, DEVPKEY_DEVICE_CONTAINERID))
                if path:
                    out.append((path, cid))
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdev)
    return out


def _enum_interface_paths(setupapi, class_guid: GUID) -> list[str]:
    return [p for p, _cid in _enum_interface_paths_with_container(setupapi, class_guid)]


# ==================== 通道 1：Windows 蓝牙标准设备属性 ====================


def probe_bluetooth_devices() -> list[WirelessDevice]:
    """读取 Windows SetupAPI 中所有已连接蓝牙设备的标准电量属性（HFP + BLE GATT 0x180F）。"""
    apis = _get_win_apis()
    setupapi = apis["setupapi"]

    # 按 ContainerId 聚合同一物理设备的不同服务节点（如 HFP 节点带电量、主节点带 CoD 与名称）
    containers: dict[str, dict] = {}
    for enumerator in ("BTHENUM", "BTHLE", "BTHLEDEVICE"):
        hdev = setupapi.SetupDiGetClassDevsW(
            None,
            enumerator,
            None,
            DIGCF_ALLCLASSES | DIGCF_PRESENT,
        )
        if not hdev or hdev == INVALID_HANDLE_VALUE:
            continue
        try:
            idx = 0
            while True:
                dd = SP_DEVINFO_DATA()
                dd.cbSize = ctypes.sizeof(SP_DEVINFO_DATA)
                if not setupapi.SetupDiEnumDeviceInfo(hdev, idx, ctypes.byref(dd)):
                    break
                idx += 1

                cid = _prop_guid(setupapi, hdev, dd, DEVPKEY_DEVICE_CONTAINERID)
                inst = _get_instance_id(setupapi, hdev, dd)
                group_key = cid or inst
                if not group_key:
                    continue

                entry = containers.setdefault(
                    group_key,
                    {
                        "name": "",
                        "name_prio": 0,
                        "battery": -1,
                        "connected": None,
                        "root_connected": None,
                        "cod": 0,
                        "category": "",
                        "via": "Bluetooth",
                        "container_id": _valid_container_id(cid),
                    },
                )

                is_root_dev = "\\DEV_" in inst.upper()
                batt = _prop_byte(setupapi, hdev, dd, DEVPKEY_BLUETOOTH_BATTERY)
                if batt is not None and 0 <= batt <= 100:
                    entry["battery"] = batt

                conn = _prop_bool(setupapi, hdev, dd, DEVPKEY_DEVICE_IS_CONNECTED)
                if is_root_dev and conn is not None:
                    entry["root_connected"] = conn
                if conn is True:
                    entry["connected"] = True
                elif conn is False and entry["connected"] is None:
                    entry["connected"] = False

                cod = _prop_uint32(setupapi, hdev, dd, DEVPKEY_BLUETOOTH_CLASS_OF_DEVICE)
                if cod and not entry["cod"]:
                    entry["cod"] = cod

                cat = _prop_str(setupapi, hdev, dd, DEVPKEY_DEVICECONTAINER_CATEGORY)
                if cat and not entry["category"]:
                    entry["category"] = cat

                fname = strip_bt_service_suffix(_prop_str(setupapi, hdev, dd, DEVPKEY_DEVICE_FRIENDLYNAME))
                desc = strip_bt_service_suffix(_prop_str(setupapi, hdev, dd, DEVPKEY_DEVICE_DEVICEDESC))

                # 名称优先级：主设备节点(\DEV_) FriendlyName(4) > 其它服务节点 FriendlyName(3) > 非泛化 DeviceDesc(1)
                cand_name, cand_prio = "", 0
                if fname:
                    low_fn = fname.lower()
                    if is_root_dev:
                        cand_name, cand_prio = fname, 4
                    elif not low_fn.startswith(("蓝牙链接上的标准串行", "standard serial over bluetooth")):
                        cand_name, cand_prio = fname, 3
                    else:
                        cand_name, cand_prio = fname, 2
                elif desc:
                    low_d = desc.lower()
                    if not low_d.startswith(("bluetooth", "generic", "microsoft", "蓝牙", "服务发现")):
                        cand_name, cand_prio = desc, 1

                if cand_name and cand_prio > int(entry["name_prio"]):
                    entry["name"] = cand_name
                    entry["name_prio"] = cand_prio
        finally:
            setupapi.SetupDiDestroyDeviceInfoList(hdev)

    devices: list[WirelessDevice] = []
    for group_key, info in containers.items():
        pct = int(info["battery"])
        if pct < 0 or pct > 100:
            continue
        is_conn = info["root_connected"] if info["root_connected"] is not None else info["connected"]
        if is_conn is False:
            continue
        name = str(info["name"] or "").strip() or "蓝牙设备"
        kind = kind_from_class_of_device(int(info["cod"]))
        if kind == "other":
            kind = kind_from_category(str(info["category"]))
        kind = guess_device_kind(name, fallback=kind)
        devices.append(
            WirelessDevice(
                key=f"bt:{group_key.strip('{}').lower()}",
                name=name,
                kind=kind,
                percent=pct,
                charging=False,
                via="Bluetooth",
                connected=True,
                driver="bluetooth",
                container_id=str(info.get("container_id") or ""),
            )
        )
    return devices


# ==================== HID 底层 Overlapped 读写辅助 ====================


def _enum_hid_collections(vid_filter: set[int] | None = None) -> list[HidCollectionInfo]:
    apis = _get_win_apis()
    kernel32 = apis["kernel32"]
    setupapi = apis["setupapi"]
    hid = apis["hid"]

    hid_guid = GUID()
    hid.HidD_GetHidGuid(ctypes.byref(hid_guid))
    items = _enum_interface_paths_with_container(setupapi, hid_guid)

    out: list[HidCollectionInfo] = []
    for path, container_id in items:
        low_path = path.lower()
        if vid_filter is not None:
            if not any(
                (f"vid_{v:04x}" in low_path or f"vid&02{v:04x}" in low_path or f"vid&01{v:04x}" in low_path)
                for v in vid_filter
            ):
                continue

        h = kernel32.CreateFileW(
            path,
            0,
            FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
            None,
            OPEN_EXISTING,
            0,
            None,
        )
        if not h or h == INVALID_HANDLE_VALUE:
            continue
        try:
            attrs = HIDD_ATTRIBUTES()
            attrs.Size = ctypes.sizeof(HIDD_ATTRIBUTES)
            if not hid.HidD_GetAttributes(h, ctypes.byref(attrs)):
                continue
            if vid_filter is not None and attrs.VendorID not in vid_filter:
                continue

            pp = ctypes.c_void_p()
            caps = HIDP_CAPS()
            if hid.HidD_GetPreparsedData(h, ctypes.byref(pp)) and pp:
                try:
                    hid.HidP_GetCaps(pp, ctypes.byref(caps))
                finally:
                    hid.HidD_FreePreparsedData(pp)

            name_buf = ctypes.create_unicode_buffer(128)
            prod_name = ""
            if hid.HidD_GetProductString(h, name_buf, ctypes.sizeof(name_buf)):
                prod_name = name_buf.value.strip()

            out.append(
                HidCollectionInfo(
                    path=path,
                    vid=int(attrs.VendorID),
                    pid=int(attrs.ProductID),
                    usage_page=int(caps.UsagePage),
                    usage=int(caps.Usage),
                    input_len=int(caps.InputReportByteLength),
                    output_len=int(caps.OutputReportByteLength),
                    feature_len=int(caps.FeatureReportByteLength),
                    product_name=prod_name,
                    container_id=container_id,
                )
            )
        finally:
            kernel32.CloseHandle(h)
    return out


class _OverlappedHidDevice:
    """带超时保护与安全取消机制的 Win32 Overlapped HID 句柄封装。"""

    def __init__(self, path: str, access: int = GENERIC_READ | GENERIC_WRITE):
        self._apis = _get_win_apis()
        self._k32 = self._apis["kernel32"]
        self._hid = self._apis["hid"]
        self.handle = self._k32.CreateFileW(
            path,
            access,
            FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
            None,
            OPEN_EXISTING,
            FILE_FLAG_OVERLAPPED,
            None,
        )

    @property
    def ok(self) -> bool:
        return bool(self.handle) and self.handle != INVALID_HANDLE_VALUE

    def close(self) -> None:
        if self.ok:
            self._k32.CloseHandle(self.handle)
            self.handle = INVALID_HANDLE_VALUE

    def __enter__(self) -> "_OverlappedHidDevice":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def flush(self) -> None:
        if self.ok:
            self._hid.HidD_FlushQueue(self.handle)

    def write(self, data: bytes, timeout_ms: int = 300) -> bool:
        if not self.ok:
            return False
        ev = self._k32.CreateEventW(None, True, False, None)
        if not ev:
            return False
        try:
            ov = OVERLAPPED()
            ov.hEvent = ev
            buf = ctypes.create_string_buffer(data, len(data))
            written = wintypes.DWORD(0)
            res = self._k32.WriteFile(self.handle, buf, len(data), ctypes.byref(written), ctypes.byref(ov))
            if res:
                return True
            if ctypes.get_last_error() != ERROR_IO_PENDING:
                return False
            wait = self._k32.WaitForSingleObject(ev, timeout_ms)
            if wait == WAIT_OBJECT_0:
                return bool(self._k32.GetOverlappedResult(self.handle, ctypes.byref(ov), ctypes.byref(written), False))
            self._k32.CancelIoEx(self.handle, ctypes.byref(ov))
            self._k32.GetOverlappedResult(self.handle, ctypes.byref(ov), ctypes.byref(written), True)
            return False
        finally:
            self._k32.CloseHandle(ev)

    def read(self, length: int, timeout_ms: int = 300) -> bytes | None:
        if not self.ok or length <= 0:
            return None
        ev = self._k32.CreateEventW(None, True, False, None)
        if not ev:
            return None
        try:
            ov = OVERLAPPED()
            ov.hEvent = ev
            buf = ctypes.create_string_buffer(length)
            nread = wintypes.DWORD(0)
            res = self._k32.ReadFile(self.handle, buf, length, ctypes.byref(nread), ctypes.byref(ov))
            if res:
                return buf.raw[: nread.value]
            if ctypes.get_last_error() != ERROR_IO_PENDING:
                return None
            wait = self._k32.WaitForSingleObject(ev, timeout_ms)
            if wait == WAIT_OBJECT_0:
                if self._k32.GetOverlappedResult(self.handle, ctypes.byref(ov), ctypes.byref(nread), False):
                    return buf.raw[: nread.value]
                return None
            self._k32.CancelIoEx(self.handle, ctypes.byref(ov))
            self._k32.GetOverlappedResult(self.handle, ctypes.byref(ov), ctypes.byref(nread), True)
            return None
        finally:
            self._k32.CloseHandle(ev)

    def get_feature(self, report_id: int, length: int) -> bytes | None:
        if not self.ok or length <= 0:
            return None
        buf = ctypes.create_string_buffer(length)
        buf[0] = bytes([report_id & 0xFF])
        if self._hid.HidD_GetFeature(self.handle, buf, length):
            return buf.raw[:length]
        return None


# ==================== 通道 2：Logitech HID++ 2.0 公开协议 ====================


def _hidpp_call(
    dev: _OverlappedHidDevice,
    report_len: int,
    report_id: int,
    dev_idx: int,
    feature_idx: int,
    fn_id: int,
    params: Sequence[int] = (),
    timeout_ms: int = 350,
) -> bytes | None:
    msg = bytearray(report_len)
    msg[0] = report_id
    msg[1] = dev_idx & 0xFF
    msg[2] = feature_idx & 0xFF
    msg[3] = ((fn_id & 0x0F) << 4) | HIDPP_SW_ID
    for i, val in enumerate(params):
        if 4 + i < report_len:
            msg[4 + i] = val & 0xFF

    if not dev.write(bytes(msg), timeout_ms=timeout_ms):
        return None

    deadline = time.monotonic() + (timeout_ms / 1000.0)
    while True:
        rem_ms = int((deadline - time.monotonic()) * 1000)
        if rem_ms <= 0:
            return None
        reply = dev.read(report_len, timeout_ms=min(rem_ms, 80))
        if not reply or len(reply) < 7:
            continue
        if reply[0] not in (HIDPP_REPORT_SHORT, HIDPP_REPORT_LONG):
            continue
        if reply[1] != (dev_idx & 0xFF):
            continue
        if reply[2] == (feature_idx & 0xFF) and reply[3] == msg[3]:
            return reply[4:]
        if reply[2] in (0xFF, 0x8F) and reply[3] == (feature_idx & 0xFF):
            return None


def _hidpp_find_feature(
    dev: _OverlappedHidDevice,
    report_len: int,
    report_id: int,
    dev_idx: int,
    feature_id: int,
    timeout_ms: int = 300,
) -> int:
    reply = _hidpp_call(
        dev,
        report_len,
        report_id,
        dev_idx,
        0x00,
        0x00,
        ((feature_id >> 8) & 0xFF, feature_id & 0xFF),
        timeout_ms=timeout_ms,
    )
    if not reply or reply[0] == 0:
        return 0
    return int(reply[0])


def _hidpp_read_device_name(
    dev: _OverlappedHidDevice,
    report_len: int,
    report_id: int,
    dev_idx: int,
    fallback: str,
) -> str:
    feat_idx = _hidpp_find_feature(dev, report_len, report_id, dev_idx, HIDPP_FEAT_DEVICE_NAME, timeout_ms=250)
    if not feat_idx:
        return fallback
    len_reply = _hidpp_call(dev, report_len, report_id, dev_idx, feat_idx, 0x00, (), timeout_ms=250)
    if not len_reply or len_reply[0] == 0:
        return fallback
    total_len = min(48, int(len_reply[0]))
    chunks = bytearray()
    offset = 0
    while offset < total_len:
        part = _hidpp_call(dev, report_len, report_id, dev_idx, feat_idx, 0x01, (offset,), timeout_ms=250)
        if not part:
            break
        take = min(total_len - offset, len(part))
        chunks.extend(part[:take])
        offset += take
    name = chunks.decode("utf-8", errors="ignore").strip("\x00 ").strip()
    return name or fallback


def probe_logitech_hidpp_devices(timeout_ms: int = 350) -> list[WirelessDevice]:
    """按 Logitech HID++ 2.0 公开协议探测 Unifying / Bolt / Lightspeed 无线键鼠电量与充电态。"""
    colls = _enum_hid_collections(vid_filter={LOGITECH_VID})
    if not colls:
        return []

    # 按 (vid, pid) 选择最合适的 HID++ 通道（优先 20 字节长报告）
    grouped: dict[tuple[int, int], HidCollectionInfo] = {}
    for c in colls:
        if c.usage_page < 0xFF00:
            continue
        is_long = c.output_len == 20 and c.input_len == 20
        is_short = c.output_len == 7 and c.input_len == 7
        if not (is_long or is_short):
            continue
        key = (c.vid, c.pid)
        prev = grouped.get(key)
        if prev is None or (is_long and prev.output_len != 20):
            grouped[key] = c

    devices: list[WirelessDevice] = []
    for (vid, pid), coll in grouped.items():
        report_id = HIDPP_REPORT_LONG if coll.output_len == 20 else HIDPP_REPORT_SHORT
        report_len = coll.output_len
        with _OverlappedHidDevice(coll.path) as dev:
            if not dev.ok:
                continue
            dev.flush()

            # 0xFF 为直连/蓝牙设备，1..6 为 Unifying/Bolt/Lightspeed 接收器配对槽位
            # 先查 0xFF（如果直连本身支持电池特性则直接取用），否则继续扫描槽位 1..6
            candidate_indices = (0xFF, 1, 2, 3, 4, 5, 6)
            for dev_idx in candidate_indices:
                # Ping (Root feature 0x0000, fn 1) 快速判断该槽位是否有活跃 HID++ 2.0 设备
                ping = _hidpp_call(dev, report_len, report_id, dev_idx, 0x00, 0x01, (0, 0, 0x5A), timeout_ms=160)
                if not ping or len(ping) < 3 or ping[2] != 0x5A or ping[0] < 2:
                    continue

                batt_result: tuple[int, bool] | None = None
                for feat_id, fn_id, parser in (
                    (HIDPP_FEAT_UNIFIED_BATTERY, 0x01, parse_hidpp_unified_battery),
                    (HIDPP_FEAT_BATTERY_STATUS, 0x00, parse_hidpp_battery_status),
                    (HIDPP_FEAT_BATTERY_VOLTAGE, 0x00, parse_hidpp_battery_voltage),
                ):
                    fidx = _hidpp_find_feature(dev, report_len, report_id, dev_idx, feat_id, timeout_ms=timeout_ms)
                    if not fidx:
                        continue
                    rep = _hidpp_call(dev, report_len, report_id, dev_idx, fidx, fn_id, (), timeout_ms=timeout_ms)
                    if rep:
                        parsed = parser(rep)
                        if parsed is not None:
                            batt_result = parsed
                            break

                if batt_result is None:
                    continue

                pct, charging = batt_result
                fallback_name = coll.product_name or f"Logitech {pid:04X}"
                name = _hidpp_read_device_name(dev, report_len, report_id, dev_idx, fallback_name)
                kind = guess_device_kind(name, fallback="mouse")
                via = "Logitech 2.4G" if dev_idx != 0xFF else ("Bluetooth" if "bthle" in coll.path.lower() or "vid&02" in coll.path.lower() else "Logitech")
                devices.append(
                    WirelessDevice(
                        key=f"hidpp:{vid:04x}:{pid:04x}:{dev_idx}",
                        name=name,
                        kind=kind,
                        percent=clamp_percent(pct),
                        charging=charging,
                        via=via,
                        connected=True,
                        driver="logitech_hidpp",
                        container_id=coll.container_id,
                    )
                )
                if dev_idx == 0xFF:
                    break
    return devices


# ==================== 通道 3：Sony DualSense / DualShock 4 公开 HID ====================


def probe_playstation_devices(timeout_ms: int = 300) -> list[WirelessDevice]:
    """按公开 HID 输入报告规范读取 Sony DualSense / DualShock 4 电量与充电状态。"""
    colls = _enum_hid_collections(vid_filter={SONY_VID})
    if not colls:
        return []

    devices: list[WirelessDevice] = []
    seen_paths: set[str] = set()
    for idx, c in enumerate(colls):
        if c.pid not in SONY_DUALSENSE_PIDS and c.pid not in SONY_DS4_PIDS:
            continue
        # 仅匹配标准手柄集合 (UsagePage 0x01, Usage 0x05 GamePad)
        if c.usage_page != 0x01 or c.usage != 0x05:
            continue
        if c.path in seen_paths or c.input_len < 64:
            continue
        seen_paths.add(c.path)

        is_dualsense = c.pid in SONY_DUALSENSE_PIDS
        default_name = SONY_DUALSENSE_PIDS.get(c.pid) or SONY_DS4_PIDS.get(c.pid) or "PlayStation Controller"
        is_bt = c.input_len >= 78

        with _OverlappedHidDevice(c.path, access=GENERIC_READ | GENERIC_WRITE) as dev:
            if not dev.ok:
                continue
            # 蓝牙模式下先读只读校准 Feature Report 以启用含电量字节的完整输入报告
            if is_bt:
                if is_dualsense and c.feature_len >= 41:
                    dev.get_feature(0x05, c.feature_len)
                elif (not is_dualsense) and c.feature_len >= 37:
                    dev.get_feature(0x02, c.feature_len)

            dev.flush()
            report = dev.read(c.input_len, timeout_ms=timeout_ms)
            if not report:
                continue

            parsed: tuple[int, bool] | None = None
            if is_dualsense:
                if report[0] == 0x01 and len(report) > 53:
                    parsed = parse_dualsense_battery_byte(report[53])
                elif report[0] == 0x31 and len(report) > 54:
                    parsed = parse_dualsense_battery_byte(report[54])
            else:
                if report[0] == 0x01 and len(report) > 30:
                    parsed = parse_ds4_battery_byte(report[30])
                elif report[0] == 0x11 and len(report) > 32:
                    parsed = parse_ds4_battery_byte(report[32])

            if parsed is None:
                continue
            pct, charging = parsed
            name = c.product_name or default_name
            devices.append(
                WirelessDevice(
                    key=f"ps:{c.vid:04x}:{c.pid:04x}:{idx}",
                    name=name,
                    kind="gamepad",
                    percent=clamp_percent(pct),
                    charging=charging,
                    via="Bluetooth" if is_bt else "USB",
                    connected=True,
                    driver="playstation",
                    container_id=c.container_id,
                )
            )
    return devices


# ==================== 通道 4：Xbox XInput 手柄与耳麦 ====================


def probe_xinput_devices() -> list[WirelessDevice]:
    """通过 Windows 原生 xinput1_4.dll / xinput1_3.dll 读取 Xbox 无线手柄与接入耳麦电量。"""
    apis = _get_win_apis()
    xinput = apis.get("xinput")
    if xinput is None:
        return []

    devices: list[WirelessDevice] = []
    for slot in range(4):
        st = XINPUT_STATE()
        if xinput.XInputGetState(slot, ctypes.byref(st)) != 0:
            continue

        for dev_type, suffix, kind in (
            (BATTERY_DEVTYPE_GAMEPAD, "", "gamepad"),
            (BATTERY_DEVTYPE_HEADSET, " 耳麦", "headset"),
        ):
            bi = XINPUT_BATTERY_INFORMATION()
            if xinput.XInputGetBatteryInformation(slot, dev_type, ctypes.byref(bi)) != 0:
                continue
            if bi.BatteryType in (BATTERY_TYPE_DISCONNECTED, BATTERY_TYPE_WIRED, BATTERY_TYPE_UNKNOWN):
                continue
            pct = xinput_level_to_percent(bi.BatteryLevel)
            label = f"Xbox 手柄 #{slot + 1}{suffix}" if slot > 0 else f"Xbox 手柄{suffix}"
            devices.append(
                WirelessDevice(
                    key=f"xinput:{slot}:{dev_type}",
                    name=label,
                    kind=kind,
                    percent=pct,
                    charging=False,
                    via="Xbox Wireless",
                    connected=True,
                    driver="xinput",
                )
            )
    return devices


# ==================== 通道 5：标准 HID 电池类 IOCTL ====================


def probe_hid_battery_devices() -> list[WirelessDevice]:
    """枚举非 ACPI 的 HID 标准电池设备接口（GUID_DEVINTERFACE_BATTERY）并查询电量与充电态。"""
    apis = _get_win_apis()
    kernel32 = apis["kernel32"]
    setupapi = apis["setupapi"]

    paths = _enum_interface_paths(setupapi, GUID_DEVINTERFACE_BATTERY)
    devices: list[WirelessDevice] = []
    for idx, path in enumerate(paths):
        low = path.lower()
        # 跳过本机笔记本自带 ACPI 电池，仅读取 HID/USB 外设电池
        if "acpi#" in low or "hid#" not in low:
            continue

        h = kernel32.CreateFileW(
            path,
            GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL,
            None,
        )
        if not h or h == INVALID_HANDLE_VALUE:
            continue
        try:
            tag_in = wintypes.ULONG(0)
            tag_out = wintypes.ULONG(0)
            ret_bytes = wintypes.DWORD(0)
            if not kernel32.DeviceIoControl(
                h,
                IOCTL_BATTERY_QUERY_TAG,
                ctypes.byref(tag_in),
                ctypes.sizeof(tag_in),
                ctypes.byref(tag_out),
                ctypes.sizeof(tag_out),
                ctypes.byref(ret_bytes),
                None,
            ) or tag_out.value == 0:
                continue

            qinfo = BATTERY_QUERY_INFORMATION(tag_out.value, BATTERY_INFORMATION_LEVEL, 0)
            binfo = BATTERY_INFORMATION()
            if not kernel32.DeviceIoControl(
                h,
                IOCTL_BATTERY_QUERY_INFORMATION,
                ctypes.byref(qinfo),
                ctypes.sizeof(qinfo),
                ctypes.byref(binfo),
                ctypes.sizeof(binfo),
                ctypes.byref(ret_bytes),
                None,
            ):
                continue

            wait_st = BATTERY_WAIT_STATUS(tag_out.value, 0, 0, 0, 0)
            bst = BATTERY_STATUS()
            if not kernel32.DeviceIoControl(
                h,
                IOCTL_BATTERY_QUERY_STATUS,
                ctypes.byref(wait_st),
                ctypes.sizeof(wait_st),
                ctypes.byref(bst),
                ctypes.sizeof(bst),
                ctypes.byref(ret_bytes),
                None,
            ):
                continue

            full_cap = int(binfo.FullChargedCapacity)
            rem_cap = int(bst.Capacity)
            if full_cap <= 0 or full_cap == 0xFFFFFFFF or rem_cap == 0xFFFFFFFF:
                continue
            pct = clamp_percent((rem_cap * 100.0) / full_cap)
            charging = bool(int(bst.PowerState) & BATTERY_CHARGING)
            m = re.search(r"vid_([0-9a-f]{4})&pid_([0-9a-f]{4})", low)
            dev_key = f"hidbatt:{m.group(1)}:{m.group(2)}" if m else f"hidbatt:{idx}"
            name = f"无线外设 ({m.group(1).upper()}:{m.group(2).upper()})" if m else f"无线外设 #{idx + 1}"
            devices.append(
                WirelessDevice(
                    key=dev_key,
                    name=name,
                    kind="other",
                    percent=pct,
                    charging=charging,
                    via="HID Battery",
                    connected=True,
                    driver="hid_battery",
                )
            )
        finally:
            kernel32.CloseHandle(h)
    return devices


# ==================== 统一轮询入口 ====================


def poll_wireless_devices(
    ignore_keywords: str | Sequence[str] | None = None,
    timeout: float = 3.0,
) -> list[WirelessDevice]:
    """串行执行全部内置轻量探针，去重、过滤并按低电优先排序返回。"""
    hid_timeout_ms = max(150, min(600, int(timeout * 150)))
    raw: list[WirelessDevice] = []
    probes = (
        ("bluetooth", probe_bluetooth_devices),
        ("logitech_hidpp", lambda: probe_logitech_hidpp_devices(timeout_ms=hid_timeout_ms)),
        ("playstation", lambda: probe_playstation_devices(timeout_ms=hid_timeout_ms)),
        ("xinput", probe_xinput_devices),
        ("hid_battery", probe_hid_battery_devices),
    )
    for label, fn in probes:
        try:
            found = fn()
            if found:
                raw.extend(found)
        except Exception as err:
            _logger.debug("battery probe [%s] failed: %s", label, err)

    merged = merge_and_dedupe_devices(raw)
    return filter_devices(merged, ignore_keywords=ignore_keywords)
