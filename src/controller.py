"""Coordinates telemetry updates, binding evaluation, and throttled VKB LED writes."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import replace
from typing import Any, Callable

from .bindings import compute_all_led_states
from .ha_client import HomeAssistantClient
from .models import AppSettings, DeviceInfo, HomeAssistantConfig, LedSpec, LedState, Profile
from .sc_discovery import discover_passphrase
from .sc_telemetry import TelemetryClient, TelemetrySimulator
from .telemetry_signals import default_snapshot
from .vkb_backend import RealVkbBackend, SimulatedVkbBackend, VkbBackend
from .vkb_catalog import default_dual_evo_devices, make_simulated_device

logger = logging.getLogger(__name__)


class AppController:
    """Thread-safe coordinator between Star Citizen telemetry, bindings, and VKB LEDs."""

    def __init__(
        self,
        settings: AppSettings,
        profile: Profile,
        on_snapshot: Callable[[dict[str, Any]], None] | None = None,
        on_led_states: Callable[[dict[str, dict[int, LedState]]], None] | None = None,
        on_status: Callable[[str, str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_devices_changed: Callable[[list[DeviceInfo]], None] | None = None,
        on_ha_status: Callable[[str, str], None] | None = None,
        on_ha_entities: Callable[[list[str], list[str]], None] | None = None,
        on_ha_action: Callable[[str, str], None] | None = None,
        ha_client: HomeAssistantClient | None = None,
    ) -> None:
        self.settings = settings
        self.profile = profile

        self._on_snapshot = on_snapshot
        self._on_led_states = on_led_states
        self._on_status = on_status
        self._on_error = on_error
        self._on_devices_changed = on_devices_changed

        self._lock = threading.Lock()
        self._latest_snapshot: dict[str, Any] = default_snapshot()
        self._latest_led_states: dict[str, dict[int, LedState]] = {}
        self._last_dispatch_time = 0.0
        self._dirty = False

        self._backend: VkbBackend = self._create_backend(settings.simulate_hardware)
        self._devices: list[DeviceInfo] = []
        self._sim_devices: list[DeviceInfo] = default_dual_evo_devices()

        self._telemetry_client = TelemetryClient(
            on_snapshot=self._handle_snapshot,
            on_status=self._handle_status,
            passphrase_provider=discover_passphrase,
        )
        self.ha_client = ha_client or HomeAssistantClient(
            config=settings.home_assistant,
            on_entities_changed=on_ha_entities,
            on_status=on_ha_status,
            on_action_dispatched=on_ha_action,
        )
        self.simulator = TelemetrySimulator(on_snapshot=self._handle_snapshot)
        self._status_state = "simulator" if settings.simulate_telemetry else "waiting"
        self._status_message = (
            "Telemetry Simulator active"
            if settings.simulate_telemetry
            else f"Waiting for Star Citizen at {settings.sc_host}:{settings.sc_port}"
        )

        self._stop_event = threading.Event()
        self._dispatch_thread: threading.Thread | None = None

    def _create_backend(self, simulate: bool) -> VkbBackend:
        if simulate:
            return SimulatedVkbBackend(devices=list(getattr(self, "_sim_devices", default_dual_evo_devices())))
        return RealVkbBackend(on_error=self._emit_error)

    def _emit_error(self, msg: str) -> None:
        logger.warning(msg)
        if self._on_error:
            self._on_error(msg)

    def _handle_status(self, state: str, message: str) -> None:
        self._status_state = state
        self._status_message = message
        if self._on_status:
            self._on_status(state, message)

    def _handle_snapshot(self, snapshot: dict[str, Any]) -> None:
        with self._lock:
            self._latest_snapshot = snapshot
            self._dirty = True
        if self._on_snapshot:
            self._on_snapshot(snapshot)

    def start(self) -> None:
        self.rescan_devices()
        self._stop_event.clear()
        self._dispatch_thread = threading.Thread(
            target=self._dispatch_loop,
            daemon=True,
            name="VKB-LED-Dispatch",
        )
        self._dispatch_thread.start()
        self.ha_client.start()
        self.restart_telemetry()

    def stop(self) -> None:
        self._stop_event.set()
        self._telemetry_client.stop()
        if self._dispatch_thread and self._dispatch_thread.is_alive():
            self._dispatch_thread.join(timeout=1.5)
        self.ha_client.stop()
        self._backend.close(restore_original=self.settings.restore_leds_on_exit)

    def update_ha_config(self, config: HomeAssistantConfig, refresh: bool = True) -> None:
        self.settings.home_assistant = config
        self.ha_client.update_config(config, refresh=refresh)

    def refresh_ha_entities(self) -> None:
        self.ha_client.refresh_entities_async()

    def test_ha_lights(self) -> None:
        self.ha_client.test_lights_async()

    def restart_telemetry(self) -> None:
        self._telemetry_client.stop()
        if self.settings.simulate_telemetry:
            self._handle_status("simulator", "Telemetry Simulator active")
            self.simulator.emit()
        else:
            self._telemetry_client.start(
                host=self.settings.sc_host,
                port=self.settings.sc_port,
                passphrase=self.settings.sc_passphrase,
            )

    def set_hardware_simulation(self, simulate: bool) -> None:
        if simulate == self._backend.is_simulated:
            return
        self._backend.close(restore_original=self.settings.restore_leds_on_exit)
        self.settings.simulate_hardware = simulate
        self._backend = self._create_backend(simulate)
        self.rescan_devices()
        self.force_reevaluate()

    def rescan_devices(self) -> list[DeviceInfo]:
        devices = self._backend.discover_devices()
        # Merge custom LED specs from the active profile without mutating cached DeviceInfo objects
        merged: list[DeviceInfo] = []
        for dev in devices:
            preset_leds = list(dev.leds)
            custom_list = self.profile.custom_leds.get(dev.device_key, [])
            if custom_list:
                by_id = {spec.led_id: spec for spec in preset_leds}
                for spec in custom_list:
                    by_id[spec.led_id] = spec
                final_leds = [by_id[k] for k in sorted(by_id.keys())]
            else:
                final_leds = preset_leds
            merged.append(replace(dev, leds=final_leds))
        with self._lock:
            self._devices = merged
        if self._on_devices_changed:
            self._on_devices_changed(merged)
        return merged

    def add_virtual_device(self, model_id: str) -> DeviceInfo:
        """Add a virtual VKB device preset for offline configuration / preview."""
        existing = [d.device_key for d in self._devices]
        idx = 1
        candidate = make_simulated_device(model_id)
        while candidate.device_key in existing:
            idx += 1
            candidate = make_simulated_device(model_id, suffix=str(idx))
        self._sim_devices.append(candidate)
        if isinstance(self._backend, SimulatedVkbBackend):
            self._backend.add_device(candidate)
            return self._refresh_after_device_add(candidate)
        with self._lock:
            self._devices.append(candidate)
            snapshot_devices = list(self._devices)
        if self._on_devices_changed:
            self._on_devices_changed(snapshot_devices)
        return candidate

    def _refresh_after_device_add(self, dev: DeviceInfo) -> DeviceInfo:
        self.rescan_devices()
        self.force_reevaluate()
        return dev

    def add_or_update_custom_led(self, device_key: str, spec: LedSpec) -> None:
        custom_list = self.profile.custom_leds.setdefault(device_key, [])
        custom_list = [s for s in custom_list if s.led_id != spec.led_id]
        custom_list.append(spec)
        custom_list.sort(key=lambda s: s.led_id)
        self.profile.custom_leds[device_key] = custom_list
        self.rescan_devices()
        self.force_reevaluate()

    def remove_custom_led(self, device_key: str, led_id: int) -> None:
        if device_key in self.profile.custom_leds:
            remaining = [
                s for s in self.profile.custom_leds[device_key] if s.led_id != led_id
            ]
            if remaining:
                self.profile.custom_leds[device_key] = remaining
            else:
                del self.profile.custom_leds[device_key]
        self.rescan_devices()
        self.force_reevaluate()

    def set_profile(self, profile: Profile) -> None:
        with self._lock:
            self.profile = profile
            self._dirty = True
        self.rescan_devices()
        self.force_reevaluate()

    def force_reevaluate(self) -> None:
        with self._lock:
            self._dirty = True
        self._evaluate_and_dispatch(force=True)

    def flash_led(self, device_key: str, led_id: int, duration_s: float = 1.6) -> None:
        self._backend.flash_led(device_key, led_id, duration_s=duration_s)

    def get_devices(self) -> list[DeviceInfo]:
        with self._lock:
            return list(self._devices)

    def get_latest_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._latest_snapshot)

    def get_latest_led_states(self) -> dict[str, dict[int, LedState]]:
        with self._lock:
            return {k: dict(v) for k, v in self._latest_led_states.items()}

    @property
    def backend_note(self) -> str:
        return self._backend.backend_note

    @property
    def is_hardware_simulated(self) -> bool:
        return self._backend.is_simulated

    @property
    def status_state(self) -> str:
        return self._status_state

    @property
    def status_message(self) -> str:
        return self._status_message

    def _dispatch_loop(self) -> None:
        while not self._stop_event.is_set():
            interval = 1.0 / max(1, self.settings.update_rate_hz)
            now = time.monotonic()
            with self._lock:
                should_run = self._dirty and (now - self._last_dispatch_time >= interval)
            if should_run:
                self._evaluate_and_dispatch()
            self._stop_event.wait(0.03)

    def _evaluate_and_dispatch(self, force: bool = False) -> None:
        with self._lock:
            if not self._dirty and not force:
                return
            self._dirty = False
            self._last_dispatch_time = time.monotonic()
            snapshot = dict(self._latest_snapshot)
            bindings = list(self.profile.bindings)
            devices = list(self._devices)

        computed = compute_all_led_states(bindings, snapshot)

        # Ensure every bound LED on every known device gets an explicit OFF if no longer active
        previous = self.get_latest_led_states()
        all_device_keys = {d.device_key for d in devices} | set(computed.keys()) | set(previous.keys())
        for dev_key in all_device_keys:
            dev_states = dict(computed.get(dev_key, {}))
            # Clear any previously active LED that is no longer targeted
            for prev_led_id in previous.get(dev_key, {}):
                if prev_led_id not in dev_states:
                    dev_states[prev_led_id] = LedState.off()
            computed[dev_key] = dev_states
            self._backend.apply_led_states(dev_key, dev_states)

        with self._lock:
            self._latest_led_states = computed

        if self._on_led_states:
            self._on_led_states(computed)

        # Dispatch Home Assistant state-change actions on background worker (strictly debounced)
        try:
            self.ha_client.handle_snapshot(snapshot)
        except Exception as exc:
            logger.warning("Home Assistant dispatch error (VKB LEDs unaffected): %s", exc)
