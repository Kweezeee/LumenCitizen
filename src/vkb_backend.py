"""VKB Joystick LED hardware backend with native HID feature report 0x59 support and simulation."""

from __future__ import annotations

import logging
import os
import re
import struct
import threading
import time
from abc import ABC, abstractmethod
from enum import IntEnum
from typing import Callable, Iterable, Sequence

from .models import DeviceInfo, LedColorMode, LedHardwareType, LedMode, LedSpec, LedState
from .vkb_catalog import (
    VKB_VENDOR_ID,
    build_device_key,
    default_dual_evo_devices,
    match_preset,
    quantize_color_for_hardware,
    rgb_to_vkb_tuple,
)

logger = logging.getLogger(__name__)

# VKB USB HID Feature Report protocol constants (supported across VID 0x231D controllers)
LED_CONFIG_COUNT = 12
LED_REPORT_ID = 0x59
LED_REPORT_LEN = 129
LED_SET_OP_CODE = bytes.fromhex("59a50a")

_COL_SUFFIX_RE = re.compile(r"&col\d+", re.IGNORECASE)


class VkbColorMode(IntEnum):
    COLOR1 = 0
    COLOR2 = 1
    COLOR1_OVER_2 = 2
    COLOR2_OVER_1 = 3
    COLOR1_PLUS_2 = 4


class VkbLedMode(IntEnum):
    OFF = 0
    CONSTANT = 1
    SLOW_BLINK = 2
    FAST_BLINK = 3
    ULTRA_BLINK = 4


def _map_mode_to_vkb(mode: LedMode) -> VkbLedMode:
    return {
        LedMode.OFF: VkbLedMode.OFF,
        LedMode.SOLID: VkbLedMode.CONSTANT,
        LedMode.BLINK_SLOW: VkbLedMode.SLOW_BLINK,
        LedMode.BLINK_FAST: VkbLedMode.FAST_BLINK,
        LedMode.BLINK_VERY_FAST: VkbLedMode.ULTRA_BLINK,
        LedMode.PULSE: VkbLedMode.SLOW_BLINK,
    }.get(mode, VkbLedMode.CONSTANT)


def _map_color_mode_to_vkb(color_mode: LedColorMode) -> VkbColorMode:
    return {
        LedColorMode.COLOR1: VkbColorMode.COLOR1,
        LedColorMode.COLOR2: VkbColorMode.COLOR2,
        LedColorMode.ALTERNATE: VkbColorMode.COLOR1_PLUS_2,
    }.get(color_mode, VkbColorMode.COLOR1)


def encode_led_config(
    led_id: int,
    color1_hex: str,
    color2_hex: str = "#000000",
    led_mode: VkbLedMode = VkbLedMode.CONSTANT,
    color_mode: VkbColorMode = VkbColorMode.COLOR1,
) -> bytes:
    """Encode a single VKB LED configuration into its 4-byte wire format.

    Layout:
      byte 0:    LED ID (0..255)
      bytes 1-3: little-endian 24-bit packed 3-bit fields (MSB->LSB):
                 clm (3), lem (3), b2 (3), g2 (3), r2 (3), b1 (3), g1 (3), r1 (3)
    """
    r1, g1, b1 = rgb_to_vkb_tuple(color1_hex)
    r2, g2, b2 = rgb_to_vkb_tuple(color2_hex)
    val24 = (
        ((int(color_mode) & 0x7) << 21)
        | ((int(led_mode) & 0x7) << 18)
        | ((b2 & 0x7) << 15)
        | ((g2 & 0x7) << 12)
        | ((r2 & 0x7) << 9)
        | ((b1 & 0x7) << 6)
        | ((g1 & 0x7) << 3)
        | (r1 & 0x7)
    )
    return bytes([int(led_id) & 0xFF]) + val24.to_bytes(3, "little")


def led_conf_checksum(num_configs: int, payload: bytes) -> bytes:
    """Compute the 16-bit little-endian checksum used by VKB's LED feature report."""

    def _crc_byte(chk: int, byte_val: int) -> int:
        chk ^= byte_val
        for _ in range(8):
            lsb = chk & 1
            chk >>= 1
            if lsb:
                chk ^= 0xA001
        return chk

    chk = 0xFFFF
    count = (num_configs + 1) * 3
    for i in range(count):
        chk = _crc_byte(chk, payload[i])
    return struct.pack("<H", chk)


def build_led_report(encoded_configs: Sequence[bytes], nonce: bytes | None = None) -> bytes:
    """Build a 129-byte HID Feature Report (ID 0x59) for up to 12 VKB LED configs."""
    if len(encoded_configs) > LED_CONFIG_COUNT:
        raise ValueError(f"VKB supports at most {LED_CONFIG_COUNT} LED configs per report.")
    for cfg in encoded_configs:
        if len(cfg) != 4:
            raise ValueError("Each encoded VKB LED config must be exactly 4 bytes.")

    num_configs = len(encoded_configs)
    rand_prefix = nonce if nonce is not None else os.urandom(2)
    if len(rand_prefix) != 2:
        raise ValueError("nonce must be exactly 2 bytes.")

    body = rand_prefix + struct.pack(">B", num_configs) + b"".join(encoded_configs)
    checksum = led_conf_checksum(num_configs, body)
    cmd = LED_SET_OP_CODE + checksum + body
    return cmd + b"\x00" * (LED_REPORT_LEN - len(cmd))


def parse_led_report(raw: bytes) -> list[bytes]:
    """Parse raw 4-byte LED config entries from a VKB 0x59 feature report response."""
    if len(raw) < 8 or raw[:3] != LED_SET_OP_CODE:
        return []
    num_configs = int(raw[7])
    configs: list[bytes] = []
    offset = 8
    for _ in range(num_configs):
        if offset + 4 > len(raw):
            break
        configs.append(bytes(raw[offset : offset + 4]))
        offset += 4
    return configs


def chunk_led_configs(encoded_configs: Sequence[bytes], size: int = LED_CONFIG_COUNT) -> list[list[bytes]]:
    """Split LED configs into batches of at most ``size`` entries for VKB HID reports."""
    if size <= 0:
        raise ValueError("Chunk size must be positive.")
    return [list(encoded_configs[i : i + size]) for i in range(0, len(encoded_configs), size)]


def _normalize_interface_group_key(pid: int, serial: str, path: str, product: str) -> tuple[int, str]:
    """Group multiple HID collections belonging to the same physical VKB device.

    On Windows, a single joystick exposes multiple paths differing only by ``&col01``,
    ``&col02``, etc. Stripping the collection suffix keeps two identical sticks with
    empty serial numbers distinct while merging each stick's own collections.
    """
    if serial.strip():
        return (pid, f"ser:{serial.strip()}")
    if path:
        # Remove the trailing GUID / collection identifier so collections merge together
        cleaned = _COL_SUFFIX_RE.sub("", path.lower())
        parts = cleaned.split("#")
        if len(parts) >= 3:
            return (pid, f"path:{'#'.join(parts[:3])}")
        return (pid, f"path:{cleaned}")
    return (pid, f"name:{product.strip().lower()}")


def _sort_hid_candidates(entries: Iterable[dict]) -> list[dict]:
    """Prioritize vendor-defined HID interfaces (usage_page >= 0xFF00) for report 0x59."""
    return sorted(
        entries,
        key=lambda e: (
            0 if int(e.get("usage_page") or 0) >= 0xFF00 else 1,
            int(e.get("interface_number") if e.get("interface_number") is not None else 99),
        ),
    )


def _decode_hid_path(raw_path: object) -> str:
    if isinstance(raw_path, bytes):
        return raw_path.decode("utf-8", errors="ignore")
    return str(raw_path or "")


class VkbBackend(ABC):
    """Abstract interface for discovering VKB devices and applying LED states."""

    @abstractmethod
    def discover_devices(self) -> list[DeviceInfo]:
        """Return currently available VKB devices."""

    @abstractmethod
    def apply_led_states(self, device_key: str, states: dict[int, LedState]) -> None:
        """Apply desired LED states for a device. Implementations should diff internally."""

    @abstractmethod
    def get_current_states(self, device_key: str) -> dict[int, LedState]:
        """Return last applied LED states for visual preview."""

    @abstractmethod
    def flash_led(self, device_key: str, led_id: int, duration_s: float = 1.6) -> None:
        """Temporarily flash an LED so the user can identify which physical light it is."""

    @abstractmethod
    def close(self, restore_original: bool = True) -> None:
        """Release hardware handles and optionally restore original LED configs."""

    @property
    @abstractmethod
    def is_simulated(self) -> bool:
        """Whether this backend runs purely in software."""

    @property
    def backend_note(self) -> str:
        return ""


class SimulatedVkbBackend(VkbBackend):
    """In-memory VKB hardware simulator for testing & offline binding setup."""

    def __init__(self, devices: list[DeviceInfo] | None = None) -> None:
        self._devices: list[DeviceInfo] = list(devices) if devices is not None else default_dual_evo_devices()
        self._states: dict[str, dict[int, LedState]] = {}
        self._lock = threading.Lock()
        self.write_count = 0

    @property
    def is_simulated(self) -> bool:
        return True

    @property
    def backend_note(self) -> str:
        return "Simulated VKB Hardware (changes preview in the app without touching USB devices)."

    def discover_devices(self) -> list[DeviceInfo]:
        with self._lock:
            return list(self._devices)

    def add_device(self, device: DeviceInfo) -> None:
        with self._lock:
            self._devices.append(device)

    def remove_device(self, device_key: str) -> None:
        with self._lock:
            self._devices = [d for d in self._devices if d.device_key != device_key]
            self._states.pop(device_key, None)

    def apply_led_states(self, device_key: str, states: dict[int, LedState]) -> None:
        with self._lock:
            prev = self._states.get(device_key, {})
            if prev == states:
                return
            self._states[device_key] = dict(states)
            self.write_count += 1

    def get_current_states(self, device_key: str) -> dict[int, LedState]:
        with self._lock:
            return dict(self._states.get(device_key, {}))

    def flash_led(self, device_key: str, led_id: int, duration_s: float = 1.6) -> None:
        with self._lock:
            prev = self._states.get(device_key, {}).get(led_id, LedState.off())
            updated = dict(self._states.get(device_key, {}))
            updated[led_id] = LedState(
                enabled=True,
                mode=LedMode.BLINK_FAST,
                color1="#00E5FF",
                color2="#FFFFFF",
                color_mode=LedColorMode.COLOR1,
            )
            self._states[device_key] = updated

        def _restore() -> None:
            time.sleep(duration_s)
            with self._lock:
                cur = dict(self._states.get(device_key, {}))
                cur[led_id] = prev
                self._states[device_key] = cur

        threading.Thread(target=_restore, daemon=True).start()

    def close(self, restore_original: bool = True) -> None:
        if restore_original:
            with self._lock:
                self._states.clear()


def _try_import_hid():
    try:
        import hid  # type: ignore[import-not-found]
        return hid
    except Exception:
        return None


class RealVkbBackend(VkbBackend):
    """Real USB HID VKB controller using hidapi and VKB Feature Report 0x59."""

    def __init__(self, on_error: Callable[[str], None] | None = None, hid_module=None) -> None:
        self._hid = hid_module if hid_module is not None else _try_import_hid()
        self._on_error = on_error
        self._devices: dict[str, DeviceInfo] = {}
        self._interface_paths: dict[str, list[bytes | str]] = {}
        self._active_path: dict[str, bytes | str] = {}
        self._original_configs: dict[str, list[bytes]] = {}
        self._applied_states: dict[str, dict[int, LedState]] = {}
        self._missing_hid_warned = False
        self._lock = threading.Lock()

    @property
    def is_simulated(self) -> bool:
        return False

    @property
    def can_write_hardware(self) -> bool:
        return self._hid is not None

    @property
    def backend_note(self) -> str:
        if self._hid is not None:
            return "Live VKB HID control active via built-in Feature Report 0x59 driver (hidapi)."
        return (
            "hidapi is not installed. Run setup.ps1 or switch to "
            "Simulated Hardware mode to preview LEDs."
        )

    def _emit_error(self, message: str) -> None:
        logger.warning(message)
        if self._on_error is not None:
            self._on_error(message)

    def discover_devices(self) -> list[DeviceInfo]:
        if self._hid is None:
            if not self._missing_hid_warned:
                self._missing_hid_warned = True
                self._emit_error("hidapi is not installed; cannot discover physical VKB devices.")
            return []

        found: list[DeviceInfo] = []
        iface_map: dict[str, list[bytes | str]] = {}
        existing_keys: list[str] = []

        try:
            entries = list(self._hid.enumerate(VKB_VENDOR_ID, 0) or [])
        except Exception as exc:
            self._emit_error(f"hidapi discovery error: {exc}")
            return []

        grouped: dict[tuple[int, str], list[dict]] = {}
        for entry in entries:
            pid = int(entry.get("product_id", 0))
            serial = str(entry.get("serial_number") or "")
            product = str(entry.get("product_string") or f"VKB Device {pid:04X}")
            path_str = _decode_hid_path(entry.get("path", b""))
            group_key = _normalize_interface_group_key(pid, serial, path_str, product)
            grouped.setdefault(group_key, []).append(entry)

        for group_entries in grouped.values():
            candidates = _sort_hid_candidates(group_entries)
            primary = candidates[0]
            pid = int(primary.get("product_id", 0))
            serial = str(primary.get("serial_number") or "")
            product = str(primary.get("product_string") or f"VKB Device {pid:04X}")
            primary_path_str = _decode_hid_path(primary.get("path", b""))

            preset = match_preset(pid, product)
            dev_key = build_device_key(preset.model_id, pid, serial, primary_path_str, existing_keys)
            existing_keys.append(dev_key)

            raw_paths = [e.get("path") for e in candidates if e.get("path") is not None]
            iface_map[dev_key] = raw_paths

            found.append(
                DeviceInfo(
                    device_key=dev_key,
                    model_id=preset.model_id,
                    display_name=product if product else preset.display_name,
                    vendor_id=VKB_VENDOR_ID,
                    product_id=pid,
                    serial=serial,
                    path=primary_path_str,
                    simulated=False,
                    leds=list(preset.leds),
                )
            )

            # Best-effort snapshot of currently set LEDs so we can restore on exit
            if dev_key not in self._original_configs:
                self._snapshot_original_config(dev_key, raw_paths)

        with self._lock:
            self._devices = {d.device_key: d for d in found}
            self._interface_paths = iface_map
        return found

    def _snapshot_original_config(self, device_key: str, paths: Sequence[bytes | str]) -> None:
        if self._hid is None or not hasattr(self._hid, "device"):
            return
        for raw_path in paths:
            dev = None
            try:
                dev = self._hid.device()
                dev.open_path(raw_path)
                data = bytes(dev.get_feature_report(LED_REPORT_ID, LED_REPORT_LEN) or b"")
                if data[:3] == LED_SET_OP_CODE:
                    self._active_path[device_key] = raw_path
                    self._original_configs[device_key] = parse_led_report(data)
                    return
            except Exception as exc:
                logger.debug("Feature report 0x59 read skipped on %s: %s", device_key, exc)
            finally:
                if dev is not None:
                    try:
                        dev.close()
                    except Exception:
                        pass

    def apply_led_states(self, device_key: str, states: dict[int, LedState]) -> None:
        with self._lock:
            prev = self._applied_states.get(device_key, {})
            if prev == states:
                return
            self._applied_states[device_key] = dict(states)
            dev_info = self._devices.get(device_key)
            paths = list(self._interface_paths.get(device_key, []))
            preferred = self._active_path.get(device_key)

        if self._hid is None:
            if not self._missing_hid_warned:
                self._missing_hid_warned = True
                self._emit_error("Live VKB LED writes require hidapi, which is not available.")
            return

        if dev_info is None or not paths or not states:
            return

        encoded: list[bytes] = []
        for led_id, state in states.items():
            spec: LedSpec | None = dev_info.get_led(led_id)
            hw_type = spec.hw_type if spec else LedHardwareType.RGB
            effective_hex1 = quantize_color_for_hardware(
                state.color1 if state.enabled else "#000000",
                hw_type,
            )
            effective_hex2 = quantize_color_for_hardware(
                state.color2 if state.enabled else "#000000",
                hw_type,
            )
            encoded.append(
                encode_led_config(
                    led_id=led_id,
                    color1_hex=effective_hex1,
                    color2_hex=effective_hex2,
                    led_mode=_map_mode_to_vkb(state.mode if state.enabled else LedMode.OFF),
                    color_mode=_map_color_mode_to_vkb(state.color_mode),
                )
            )

        ordered_paths = [preferred] + [p for p in paths if p != preferred] if preferred in paths else paths
        if not self._send_encoded_configs(device_key, ordered_paths, encoded):
            self._emit_error(
                f"Failed writing LED report 0x59 to {dev_info.display_name}. "
                "Make sure VKBDevCfg is closed and the device is connected directly."
            )

    def _send_encoded_configs(
        self,
        device_key: str,
        paths: Sequence[bytes | str],
        encoded_configs: Sequence[bytes],
    ) -> bool:
        if self._hid is None or not encoded_configs:
            return False

        reports = [build_led_report(batch) for batch in chunk_led_configs(encoded_configs)]
        for raw_path in paths:
            dev = None
            try:
                dev = self._hid.device()
                dev.open_path(raw_path)
                for report in reports:
                    written = dev.send_feature_report(report)
                    if isinstance(written, int) and written < 0:
                        raise OSError(f"send_feature_report returned {written}")
                with self._lock:
                    self._active_path[device_key] = raw_path
                return True
            except Exception as exc:
                logger.debug("HID write failed on interface for %s: %s", device_key, exc)
            finally:
                if dev is not None:
                    try:
                        dev.close()
                    except Exception:
                        pass
        return False

    def get_current_states(self, device_key: str) -> dict[int, LedState]:
        with self._lock:
            return dict(self._applied_states.get(device_key, {}))

    def flash_led(self, device_key: str, led_id: int, duration_s: float = 1.6) -> None:
        if self._hid is None:
            self._emit_error(
                "Cannot flash physical LED: hidapi is not available. "
                "Use Simulated Hardware mode to preview."
            )
            return

        with self._lock:
            prev_map = dict(self._applied_states.get(device_key, {}))
            prev_state = prev_map.get(led_id, LedState.off())
            flash_map = dict(prev_map)
            flash_map[led_id] = LedState(
                enabled=True,
                mode=LedMode.BLINK_FAST,
                color1="#00E5FF",
                color2="#FFFFFF",
                color_mode=LedColorMode.COLOR1,
            )
        self.apply_led_states(device_key, flash_map)

        def _restore() -> None:
            time.sleep(duration_s)
            with self._lock:
                cur_map = dict(self._applied_states.get(device_key, {}))
            cur_map[led_id] = prev_state
            self.apply_led_states(device_key, cur_map)

        threading.Thread(target=_restore, daemon=True).start()

    def close(self, restore_original: bool = True) -> None:
        if restore_original and self._hid is not None:
            with self._lock:
                items = list(self._original_configs.items())
                paths_by_key = dict(self._interface_paths)
                active_by_key = dict(self._active_path)
            for dev_key, orig_cfg in items:
                if not orig_cfg:
                    continue
                paths = list(paths_by_key.get(dev_key, []))
                pref = active_by_key.get(dev_key)
                ordered = [pref] + [p for p in paths if p != pref] if pref in paths else paths
                if ordered:
                    self._send_encoded_configs(dev_key, ordered, orig_cfg)
        with self._lock:
            self._active_path.clear()
