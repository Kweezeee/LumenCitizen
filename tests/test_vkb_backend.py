"""Tests for native VKB HID Feature Report 0x59 encoding, chunking, and backend discovery."""

from __future__ import annotations

import pytest

from src.models import LedMode, LedState
from src.vkb_backend import (
    LED_CONFIG_COUNT,
    LED_REPORT_ID,
    LED_REPORT_LEN,
    LED_SET_OP_CODE,
    RealVkbBackend,
    VkbColorMode,
    VkbLedMode,
    build_led_report,
    chunk_led_configs,
    encode_led_config,
    parse_led_report,
)


class _FakeHidDevice:
    def __init__(self, reports_by_path: dict[bytes, bytes], fail_paths: set[bytes] | None = None) -> None:
        self._reports_by_path = reports_by_path
        self._fail_paths = fail_paths or set()
        self._path: bytes | None = None
        self.sent: list[tuple[bytes, bytes]] = []

    def open_path(self, path: bytes) -> None:
        self._path = path

    def get_feature_report(self, report_id: int, length: int) -> list[int]:
        assert report_id == LED_REPORT_ID
        assert self._path is not None
        if self._path in self._fail_paths:
            raise OSError("interface does not support 0x59")
        data = self._reports_by_path.get(self._path, b"")
        return list(data[:length])

    def send_feature_report(self, data: bytes) -> int:
        assert self._path is not None
        if self._path in self._fail_paths:
            raise OSError("write rejected on this collection")
        self.sent.append((self._path, bytes(data)))
        return len(data)

    def close(self) -> None:
        self._path = None


class _FakeHidModule:
    def __init__(self, entries: list[dict], fail_paths: set[bytes] | None = None) -> None:
        self._entries = entries
        self._fail_paths = fail_paths or set()
        self.created: list[_FakeHidDevice] = []
        self.reports_by_path: dict[bytes, bytes] = {}

    def enumerate(self, vendor_id: int, product_id: int = 0) -> list[dict]:
        assert vendor_id == 0x231D
        return list(self._entries)

    def device(self) -> _FakeHidDevice:
        d = _FakeHidDevice(self.reports_by_path, self._fail_paths)
        self.created.append(d)
        return d


def test_encode_led_config_matches_known_vkb_wire_bytes():
    # Verified byte-for-byte against VKB Feature Report 0x59 format
    assert encode_led_config(0, "#FF0000", "#000000", VkbLedMode.CONSTANT, VkbColorMode.COLOR1).hex() == "00070004"
    assert encode_led_config(10, "#00FF00", "#000000", VkbLedMode.CONSTANT, VkbColorMode.COLOR1).hex() == "0a380004"
    assert (
        encode_led_config(11, "#FF9900", "#0000FF", VkbLedMode.FAST_BLINK, VkbColorMode.COLOR1_OVER_2).hex()
        == "0b27804f"
    )
    assert encode_led_config(1, "#000000", "#000000", VkbLedMode.OFF, VkbColorMode.COLOR1).hex() == "01000000"


def test_build_and_parse_led_report_roundtrip():
    cfg1 = encode_led_config(10, "#00E65A", "#000000", VkbLedMode.CONSTANT, VkbColorMode.COLOR1)
    cfg2 = encode_led_config(0, "#FF2A2A", "#000000", VkbLedMode.SLOW_BLINK, VkbColorMode.COLOR1)
    report = build_led_report([cfg1, cfg2], nonce=b"\x12\x34")

    assert len(report) == LED_REPORT_LEN
    assert report[:3] == LED_SET_OP_CODE
    assert report[5:7] == b"\x12\x34"
    assert report[7] == 2
    assert parse_led_report(report) == [cfg1, cfg2]


def test_build_led_report_rejects_over_limit_and_bad_config():
    cfg = encode_led_config(0, "#FFFFFF")
    with pytest.raises(ValueError):
        build_led_report([cfg] * (LED_CONFIG_COUNT + 1))
    with pytest.raises(ValueError):
        build_led_report([b"\x01\x02"])


def test_chunk_led_configs_splits_large_batches():
    items = [encode_led_config(i, "#00FF00") for i in range(15)]
    chunks = chunk_led_configs(items)
    assert len(chunks) == 2
    assert len(chunks[0]) == 12
    assert len(chunks[1]) == 3


def test_real_backend_groups_collections_prefers_vendor_interface_and_distinguishes_dual_sticks():
    stick_a_joy = rb"\\?\hid#vid_231d&pid_0200&mi_00&col01#7&aaa#guid"
    stick_a_cfg = rb"\\?\hid#vid_231d&pid_0200&mi_00&col02#7&aaa#guid"
    stick_b_cfg = rb"\\?\hid#vid_231d&pid_0200&mi_00&col02#7&bbb#guid"

    fake_hid = _FakeHidModule(
        entries=[
            {
                "product_id": 0x0200,
                "serial_number": "",
                "product_string": "VKBsim Gladiator EVO R",
                "usage_page": 0x0001,
                "interface_number": 0,
                "path": stick_a_joy,
            },
            {
                "product_id": 0x0200,
                "serial_number": "",
                "product_string": "VKBsim Gladiator EVO R",
                "usage_page": 0xFF00,
                "interface_number": 1,
                "path": stick_a_cfg,
            },
            {
                "product_id": 0x0200,
                "serial_number": "",
                "product_string": "VKBsim Gladiator EVO R",
                "usage_page": 0xFF00,
                "interface_number": 1,
                "path": stick_b_cfg,
            },
        ],
        fail_paths={stick_a_joy},
    )
    orig_cfg = encode_led_config(10, "#FFFFFF")
    fake_hid.reports_by_path[stick_a_cfg] = build_led_report([orig_cfg], nonce=b"\x01\x02")

    errors: list[str] = []
    backend = RealVkbBackend(on_error=errors.append, hid_module=fake_hid)
    devs = backend.discover_devices()

    assert len(devs) == 2
    assert devs[0].device_key != devs[1].device_key

    # Apply LED state to stick A — diffs identical subsequent calls
    state = {10: LedState(enabled=True, mode=LedMode.SOLID, color1="#00E65A")}
    backend.apply_led_states(devs[0].device_key, state)
    backend.apply_led_states(devs[0].device_key, dict(state))
    assert not errors

    sent_records = [item for d in fake_hid.created for item in d.sent]
    assert len(sent_records) == 1
    assert sent_records[0][0] == stick_a_cfg
    assert len(sent_records[0][1]) == LED_REPORT_LEN

    # Closing with restore_original restores stick A's snapshotted config
    backend.close(restore_original=True)
    sent_after_close = [item for d in fake_hid.created for item in d.sent]
    assert len(sent_after_close) == 2
    assert parse_led_report(sent_after_close[1][1]) == [orig_cfg]
