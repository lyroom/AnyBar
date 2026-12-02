"""tests/test_battery_probe.py — 无线外设电量底层协议解析、去重合并、过滤与排序单元测试"""

from __future__ import annotations

from app.platform import battery_probe as bp


class TestBluetoothHelpers:
    def test_strip_bt_service_suffix(self):
        assert bp.strip_bt_service_suffix("WH-1000XM5 Hands-Free AG Audio") == "WH-1000XM5"
        assert bp.strip_bt_service_suffix("FreeBuds Pro 3 Stereo") == "FreeBuds Pro 3"
        assert bp.strip_bt_service_suffix("HUAWEI FreeClip 2 Avrcp 传输") == "HUAWEI FreeClip 2"
        assert bp.strip_bt_service_suffix("MX Master 3") == "MX Master 3"

    def test_kind_from_cod_and_category(self):
        # Major 0x04 -> Audio/Headset
        assert bp.kind_from_class_of_device(0x240404) == "headset"
        # Major 0x05, Minor Mouse (0x20 << 2 = 0x80)
        assert bp.kind_from_class_of_device(0x000580) == "mouse"
        # Major 0x05, Minor Keyboard (0x10 << 2 = 0x40)
        assert bp.kind_from_class_of_device(0x000540) == "keyboard"
        # Major 0x05, Minor Gamepad (0x02 << 2 = 0x08)
        assert bp.kind_from_class_of_device(0x000508) == "gamepad"
        # Major 0x02 -> Phone
        assert bp.kind_from_class_of_device(0x5A020C) == "phone"

        assert bp.kind_from_category("Input.Mouse") == "mouse"
        assert bp.kind_from_category("Input.Keyboard") == "keyboard"
        assert bp.kind_from_category("Input.Gaming") == "gamepad"
        assert bp.kind_from_category("Audio.Headphones") == "headset"
        assert bp.kind_from_category("Communication.Phone") == "phone"

    def test_guess_device_kind_fallback(self):
        assert bp.guess_device_kind("MX Master 3") == "mouse"
        assert bp.guess_device_kind("Keychron Q1 Pro") == "keyboard"
        assert bp.guess_device_kind("HUAWEI FreeBuds Pro 4") == "headset"
        assert bp.guess_device_kind("DualSense Wireless Controller") == "gamepad"
        assert bp.guess_device_kind("Unknown Gadget", fallback="mouse") == "mouse"


class TestHidppAndPlayStationParsers:
    def test_parse_hidpp_unified_battery(self):
        assert bp.parse_hidpp_unified_battery([82, 0x04, 0]) == (82, False)
        assert bp.parse_hidpp_unified_battery([45, 0x04, 1]) == (45, True)
        assert bp.parse_hidpp_unified_battery([100, 0x08, 3]) == (100, False)
        assert bp.parse_hidpp_unified_battery([0xFF, 0x02, 0]) == (20, False)
        assert bp.parse_hidpp_unified_battery([10]) is None

    def test_parse_hidpp_battery_status(self):
        assert bp.parse_hidpp_battery_status([70, 50, 0]) == (70, False)
        assert bp.parse_hidpp_battery_status([35, 30, 1]) == (35, True)
        assert bp.parse_hidpp_battery_status([0, 0, 3]) == (100, False)
        assert bp.parse_hidpp_battery_status([200, 0, 0]) is None

    def test_parse_hidpp_battery_voltage(self):
        # 4186 mV = 0x105A -> 100%, discharging
        assert bp.parse_hidpp_battery_voltage([0x10, 0x5A, 0x00]) == (100, False)
        # 3811 mV = 0x0EE3 -> 50%, charging bit7 set
        assert bp.parse_hidpp_battery_voltage([0x0E, 0xE3, 0x80]) == (50, True)
        # Full flag (bit4) overrides charging
        assert bp.parse_hidpp_battery_voltage([0x10, 0x5A, 0x90]) == (100, False)
        assert bp.parse_hidpp_battery_voltage([0x00, 0x00, 0x00]) is None

    def test_parse_dualsense_battery_byte(self):
        # Discharging level 7 -> 75%
        assert bp.parse_dualsense_battery_byte(0x07) == (75, False)
        # Charging level 4 -> 45%, charging=True
        assert bp.parse_dualsense_battery_byte(0x14) == (45, True)
        # Full (high nibble 2) -> 100%, charging=False
        assert bp.parse_dualsense_battery_byte(0x28) == (100, False)

    def test_parse_ds4_battery_byte(self):
        # Unplugged level 6 -> 65%, charging=False
        assert bp.parse_ds4_battery_byte(0x06) == (65, False)
        # Cable plugged level 5 -> 55%, charging=True
        assert bp.parse_ds4_battery_byte(0x15) == (55, True)
        # Cable plugged full level 10 -> 100%, charging=False
        assert bp.parse_ds4_battery_byte(0x1A) == (100, False)

    def test_xinput_level_to_percent(self):
        assert bp.xinput_level_to_percent(bp.BATTERY_LEVEL_EMPTY) == 5
        assert bp.xinput_level_to_percent(bp.BATTERY_LEVEL_LOW) == 25
        assert bp.xinput_level_to_percent(bp.BATTERY_LEVEL_MEDIUM) == 65
        assert bp.xinput_level_to_percent(bp.BATTERY_LEVEL_FULL) == 100


class TestMergeFilterSort:
    def test_merge_prefers_higher_priority_driver_and_sorts_low_first(self):
        devs = [
            bp.WirelessDevice("bt:1", "MX Master 3", "mouse", 80, False, "Bluetooth", True, "bluetooth"),
            bp.WirelessDevice("hidpp:046d:b023:255", "MX Master 3", "mouse", 78, True, "Logitech", True, "logitech_hidpp"),
            bp.WirelessDevice("bt:2", "FreeBuds Pro", "headset", 15, False, "Bluetooth", True, "bluetooth"),
            bp.WirelessDevice("bt:3", "Keychron K2", "keyboard", 60, False, "Bluetooth", True, "bluetooth"),
        ]
        merged = bp.merge_and_dedupe_devices(devs)
        assert [d.name for d in merged] == ["FreeBuds Pro", "Keychron K2", "MX Master 3"]
        # MX Master 3 保留了 logitech_hidpp 的充电态与精准电量
        assert merged[-1].driver == "logitech_hidpp"
        assert merged[-1].charging is True
        assert merged[-1].percent == 78

    def test_merge_dedupes_same_container_and_prefers_clean_bt_name(self):
        cid = "{1c6e040b-ae63-5e78-a9c6-9fd132449939}"
        devs = [
            bp.WirelessDevice("bt:1c6e040b", "MX Master 3", "mouse", 100, False, "Bluetooth", True, "bluetooth", cid),
            bp.WirelessDevice(
                "hidpp:046d:b023:255",
                "Wireless Mouse MX Master 3",
                "mouse",
                95,
                True,
                "Bluetooth",
                True,
                "logitech_hidpp",
                cid,
            ),
        ]
        merged = bp.merge_and_dedupe_devices(devs)
        assert len(merged) == 1
        assert merged[0].name == "MX Master 3"
        assert merged[0].driver == "logitech_hidpp"
        assert merged[0].charging is True
        assert merged[0].percent == 95

    def test_merge_dedupes_name_containment_without_container_id(self):
        devs = [
            bp.WirelessDevice("bt:1", "MX Master 3", "mouse", 100, False, "Bluetooth", True, "bluetooth"),
            bp.WirelessDevice("hidpp:1", "Wireless Mouse MX Master 3", "mouse", 100, False, "Logitech", True, "logitech_hidpp"),
        ]
        merged = bp.merge_and_dedupe_devices(devs)
        assert len(merged) == 1
        assert merged[0].name == "MX Master 3"

    def test_filter_ignore_keywords(self):
        devs = [
            bp.WirelessDevice("bt:1", "MX Master 3", "mouse", 50, False, "Bluetooth", True, "bluetooth"),
            bp.WirelessDevice("bt:2", "iPhone 16 Pro", "phone", 90, False, "Bluetooth", True, "bluetooth"),
            bp.WirelessDevice("bt:3", "Private COM", "headset", 100, False, "Bluetooth", True, "bluetooth"),
        ]
        filtered = bp.filter_devices(devs, "iphone, private")
        assert [d.name for d in filtered] == ["MX Master 3"]

    def test_poll_wireless_devices_isolates_probe_errors(self, monkeypatch):
        def _boom(*_a, **_kw):
            raise RuntimeError("mock probe fail")

        monkeypatch.setattr(bp, "probe_bluetooth_devices", _boom)
        monkeypatch.setattr(bp, "probe_logitech_hidpp_devices", lambda timeout_ms=350: [
            bp.WirelessDevice("hidpp:1", "G Pro X", "mouse", 18, False, "Logitech 2.4G", True, "logitech_hidpp")
        ])
        monkeypatch.setattr(bp, "probe_playstation_devices", lambda timeout_ms=350: [])
        monkeypatch.setattr(bp, "probe_xinput_devices", lambda: [])
        monkeypatch.setattr(bp, "probe_hid_battery_devices", lambda: [])

        res = bp.poll_wireless_devices()
        assert len(res) == 1
        assert res[0].name == "G Pro X"
        assert res[0].percent == 18
