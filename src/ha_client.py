"""Non-blocking Home Assistant REST client with strict label-based entity filtering."""

from __future__ import annotations

import json
import logging
import queue
import re
import threading
from dataclasses import dataclass
from typing import Any, Callable

from .models import HomeAssistantConfig, HomeAssistantMapping

logger = logging.getLogger(__name__)

_THRESHOLD_RE = re.compile(r"^(<=|>=|!=|==|<|>)\s*(-?\d+(?:\.\d+)?)$")
_MAX_QUEUE_SIZE = 64


def _try_import_requests():
    try:
        import requests  # type: ignore[import-not-found]
        return requests
    except Exception:
        return None


def build_label_template(label: str) -> str:
    """Build a safely escaped Jinja2 template calling label_entities(label) | to_json."""
    return f"{{{{ label_entities({json.dumps(label)}) | to_json }}}}"


def parse_label_entities_response(raw_text: str) -> tuple[list[str], list[str]]:
    """Parse /api/template response text and keep ONLY light.* and scene.* entities."""
    cleaned = raw_text.strip()
    if not cleaned:
        return [], []
    parsed = json.loads(cleaned)
    if not isinstance(parsed, list):
        return [], []

    lights: set[str] = set()
    scenes: set[str] = set()
    for item in parsed:
        if not isinstance(item, str):
            continue
        entity_id = item.strip()
        if entity_id.startswith("light."):
            lights.add(entity_id)
        elif entity_id.startswith("scene."):
            scenes.add(entity_id)

    return sorted(lights), sorted(scenes)


def mapping_matches(mapping: HomeAssistantMapping, value: Any) -> bool:
    """Evaluate a HomeAssistantMapping condition against a telemetry signal value."""
    if not mapping.enabled:
        return False
    target = mapping.match
    if target is None or (isinstance(target, str) and target.strip().lower() in ("*", "default", "any")):
        return True
    if value is None:
        return False

    if isinstance(target, bool):
        return bool(value) is target

    if isinstance(target, str):
        match_obj = _THRESHOLD_RE.match(target.strip())
        if match_obj:
            op, num_str = match_obj.groups()
            try:
                num_val = float(value)
                threshold = float(num_str)
            except (TypeError, ValueError):
                return False
            if op == "<":
                return num_val < threshold
            if op == "<=":
                return num_val <= threshold
            if op == ">":
                return num_val > threshold
            if op == ">=":
                return num_val >= threshold
            if op == "==":
                return num_val == threshold
            if op == "!=":
                return num_val != threshold
        if isinstance(value, bool):
            lowered = target.strip().lower()
            if lowered in ("true", "on", "yes", "1"):
                return value is True
            if lowered in ("false", "off", "no", "0"):
                return value is False
            return False
        return str(value).strip().upper() == target.strip().upper()

    if isinstance(target, (int, float)) and not isinstance(value, bool):
        try:
            return float(value) == float(target)
        except (TypeError, ValueError):
            return False

    return str(value).strip().upper() == str(target).strip().upper()


def action_signature(mapping: HomeAssistantMapping) -> tuple[Any, ...]:
    """Hashable signature representing the exact HA service call for debouncing."""
    return (
        mapping.service,
        tuple(mapping.rgb_color) if mapping.rgb_color is not None else None,
        mapping.brightness_pct,
        mapping.transition,
        mapping.scene,
    )


def find_matching_mapping(
    mappings: list[HomeAssistantMapping],
    signal_id: str,
    value: Any,
) -> HomeAssistantMapping | None:
    """Find the highest-priority enabled mapping matching (signal_id, value)."""
    candidates = [m for m in mappings if m.enabled and m.signal_id == signal_id]
    # Higher priority first, preserving config order on ties
    candidates.sort(key=lambda m: m.priority, reverse=True)
    default_match: HomeAssistantMapping | None = None
    for mapping in candidates:
        if isinstance(mapping.match, str) and mapping.match.strip().lower() in ("*", "default", "any"):
            if default_match is None:
                default_match = mapping
            continue
        if mapping_matches(mapping, value):
            return mapping
    return default_match


@dataclass(frozen=True)
class _WorkItem:
    kind: str  # "refresh" | "action" | "test" | "stop"
    mapping: HomeAssistantMapping | None = None
    reason: str = ""


class HomeAssistantClient:
    """Background-threaded Home Assistant client strictly scoped to a single HA label."""

    def __init__(
        self,
        config: HomeAssistantConfig,
        on_entities_changed: Callable[[list[str], list[str]], None] | None = None,
        on_status: Callable[[str, str], None] | None = None,
        on_action_dispatched: Callable[[str, str], None] | None = None,
        requests_module: Any = None,
    ) -> None:
        self._config = config
        self._on_entities_changed = on_entities_changed
        self._on_status = on_status
        self._on_action_dispatched = on_action_dispatched
        self._requests = requests_module if requests_module is not None else _try_import_requests()

        self._lock = threading.Lock()
        self._lights: list[str] = []
        self._scenes: list[str] = []
        self._status_state = "disabled"
        self._status_message = "Home Assistant disabled"

        # Strict debounce cache: signal_id -> last action_signature sent
        self._last_signal_action: dict[str, tuple[Any, ...] | None] = {}
        self._last_dispatched_summary = "None yet"

        self._queue: queue.Queue[_WorkItem] = queue.Queue(maxsize=_MAX_QUEUE_SIZE)
        self._worker: threading.Thread | None = None
        self._running = False

    # ------------------------------------------------------------ Lifecycle

    def start(self) -> None:
        """Start the background worker thread and trigger initial label discovery."""
        if self._running:
            return
        self._running = True
        self._worker = threading.Thread(
            target=self._worker_loop,
            daemon=True,
            name="HA-Client-Worker",
        )
        self._worker.start()

        cfg = self.get_config()
        if not cfg.enabled:
            self._set_status("disabled", "Home Assistant integration disabled")
        elif not cfg.url or not cfg.token:
            self._set_status(
                "unconfigured",
                "Set Home Assistant URL and Long-Lived Access Token in the Home Assistant tab.",
            )
        else:
            self.refresh_entities_async()

    def stop(self) -> None:
        """Stop the background worker cleanly without blocking shutdown."""
        if not self._running:
            return
        self._running = False
        try:
            self._queue.put_nowait(_WorkItem(kind="stop"))
        except queue.Full:
            pass
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=1.5)
        self._worker = None

    def update_config(self, config: HomeAssistantConfig, refresh: bool = True) -> None:
        """Update config thread-safely, reset debounce cache, and optionally rediscover entities."""
        with self._lock:
            self._config = config
            self._last_signal_action.clear()
        if not config.enabled:
            with self._lock:
                self._lights = []
                self._scenes = []
            self._notify_entities()
            self._set_status("disabled", "Home Assistant integration disabled")
            return
        if not config.url or not config.token:
            self._set_status(
                "unconfigured",
                "Set Home Assistant URL and Long-Lived Access Token in the Home Assistant tab.",
            )
            return
        if refresh and self._running:
            self.refresh_entities_async()

    def get_config(self) -> HomeAssistantConfig:
        with self._lock:
            return self._config

    def get_discovered_entities(self) -> tuple[list[str], list[str]]:
        with self._lock:
            return list(self._lights), list(self._scenes)

    @property
    def status_state(self) -> str:
        with self._lock:
            return self._status_state

    @property
    def status_message(self) -> str:
        with self._lock:
            return self._status_message

    @property
    def last_dispatched_summary(self) -> str:
        with self._lock:
            return self._last_dispatched_summary

    # ------------------------------------------------------------ Public async hooks

    def refresh_entities_async(self) -> None:
        """Queue label-filtered entity discovery on the background worker."""
        self._enqueue(_WorkItem(kind="refresh"))

    def test_lights_async(self) -> None:
        """Queue a harmless test pulse to all discovered labeled light.* entities."""
        self._enqueue(_WorkItem(kind="test"))

    def reset_debounce(self) -> None:
        """Clear cached per-signal states so the next telemetry change re-dispatches."""
        with self._lock:
            self._last_signal_action.clear()

    def handle_snapshot(self, snapshot: dict[str, Any]) -> list[HomeAssistantMapping]:
        """Evaluate telemetry snapshot and enqueue HA calls ONLY on state/action changes.

        Returns the list of mappings newly enqueued (useful for unit tests & diagnostics).
        """
        cfg = self.get_config()
        if not cfg.enabled or not cfg.url or not cfg.token:
            return []

        signal_ids = {m.signal_id for m in cfg.mappings if m.enabled and m.signal_id}
        triggered: list[HomeAssistantMapping] = []

        with self._lock:
            for signal_id in sorted(signal_ids):
                if signal_id not in snapshot:
                    continue
                val = snapshot[signal_id]
                matched = find_matching_mapping(cfg.mappings, signal_id, val)
                new_sig = action_signature(matched) if matched is not None else None
                had_prev = signal_id in self._last_signal_action
                prev_sig = self._last_signal_action.get(signal_id)

                if not had_prev:
                    # Record initial baseline without blasting lights on app startup
                    self._last_signal_action[signal_id] = new_sig
                    continue

                if new_sig == prev_sig:
                    continue

                self._last_signal_action[signal_id] = new_sig
                if matched is not None:
                    triggered.append(matched)

        if triggered:
            # If multiple signals transitioned in the same tick, send highest-priority last
            # so it becomes the final visible light state without losing distinct alerts.
            triggered.sort(key=lambda m: m.priority)
            for mapping in triggered:
                label = mapping.name or f"{mapping.signal_id} -> {mapping.service}"
                self._enqueue(_WorkItem(kind="action", mapping=mapping, reason=label))

        return triggered

    # ------------------------------------------------------------ Synchronous HTTP calls

    def refresh_entities(self) -> tuple[list[str], list[str]]:
        """Call POST /api/template with label_entities(label) | to_json and filter results."""
        cfg = self.get_config()
        if not cfg.enabled:
            self._set_status("disabled", "Home Assistant integration disabled")
            return [], []
        if not cfg.url or not cfg.token:
            self._set_status(
                "unconfigured",
                "Missing Home Assistant URL or Long-Lived Access Token.",
            )
            return [], []
        if self._requests is None:
            self._set_status(
                "error",
                "Package 'requests' is not installed. Run setup.ps1 to enable Home Assistant.",
            )
            return [], []

        endpoint = f"{cfg.url.rstrip('/')}/api/template"
        headers = {
            "Authorization": f"Bearer {cfg.token}",
            "Content-Type": "application/json",
        }
        payload = {"template": build_label_template(cfg.label)}

        try:
            resp = self._requests.post(
                endpoint,
                headers=headers,
                json=payload,
                timeout=cfg.timeout_seconds,
            )
            resp.raise_for_status()
            lights, scenes = parse_label_entities_response(resp.text)
        except Exception as exc:
            logger.warning("Home Assistant entity discovery failed: %s", exc)
            self._set_status("error", f"Discovery failed: {exc}")
            return self.get_discovered_entities()

        with self._lock:
            self._lights = lights
            self._scenes = scenes

        logger.info(
            "Home Assistant label '%s' discovered %d light(s) and %d scene(s): lights=%s scenes=%s",
            cfg.label,
            len(lights),
            len(scenes),
            lights,
            scenes,
        )
        self._notify_entities()
        total = len(lights) + len(scenes)
        if total == 0:
            self._set_status(
                "warning",
                f"Connected, but no light.* or scene.* entities have label '{cfg.label}'.",
            )
        else:
            self._set_status(
                "ready",
                f"Ready ({len(lights)} lights, {len(scenes)} scenes with label '{cfg.label}')",
            )
        return lights, scenes

    def execute_mapping(self, mapping: HomeAssistantMapping, reason: str = "") -> bool:
        """Send a single HA service call strictly scoped to discovered labeled entities."""
        cfg = self.get_config()
        if not cfg.enabled or not cfg.url or not cfg.token or self._requests is None:
            return False

        lights, scenes = self.get_discovered_entities()
        service = mapping.service.strip().lower()
        if mapping.scene and service != "scene.turn_on":
            service = "scene.turn_on"

        if service == "scene.turn_on":
            scene_id = mapping.scene.strip()
            if not scene_id or scene_id not in scenes:
                logger.warning(
                    "Refusing to activate scene '%s' — not in discovered label '%s' scenes: %s",
                    scene_id,
                    cfg.label,
                    scenes,
                )
                return False
            api_path = "/api/services/scene/turn_on"
            payload: dict[str, Any] = {"entity_id": scene_id}
            if mapping.transition is not None:
                payload["transition"] = float(mapping.transition)
        elif service in ("light.turn_on", "light.turn_off"):
            if not lights:
                logger.info("Skipping HA %s — no labeled light.* entities discovered.", service)
                return False
            api_path = f"/api/services/light/{'turn_on' if service == 'light.turn_on' else 'turn_off'}"
            payload = {"entity_id": list(lights)}
            if service == "light.turn_on":
                if mapping.rgb_color is not None:
                    payload["rgb_color"] = [int(c) for c in mapping.rgb_color[:3]]
                if mapping.brightness_pct is not None:
                    payload["brightness_pct"] = max(0, min(100, int(mapping.brightness_pct)))
            if mapping.transition is not None:
                payload["transition"] = float(mapping.transition)
        else:
            logger.warning("Unsupported Home Assistant service '%s'; skipping.", service)
            return False

        endpoint = f"{cfg.url.rstrip('/')}{api_path}"
        headers = {
            "Authorization": f"Bearer {cfg.token}",
            "Content-Type": "application/json",
        }
        try:
            resp = self._requests.post(
                endpoint,
                headers=headers,
                json=payload,
                timeout=cfg.timeout_seconds,
            )
            resp.raise_for_status()
        except Exception as exc:
            logger.warning("Home Assistant service call %s failed: %s", api_path, exc)
            self._set_status("error", f"Service call failed: {exc}")
            return False

        summary = reason or mapping.name or service
        with self._lock:
            self._last_dispatched_summary = summary
        if self._on_action_dispatched:
            self._on_action_dispatched(summary, service)
        logger.debug("Dispatched HA %s (%s) to %s", service, summary, payload.get("entity_id"))
        return True

    def test_lights(self) -> bool:
        """Turn on discovered labeled lights in cyan as a quick verification test."""
        cfg = self.get_config()
        if not cfg.enabled or not cfg.url or not cfg.token:
            self._set_status(
                "unconfigured",
                "Enable Home Assistant and set URL + Token before testing lights.",
            )
            return False

        lights, _scenes = self.get_discovered_entities()
        if not lights:
            lights, _scenes = self.refresh_entities()
        if not lights:
            return False

        test_mapping = HomeAssistantMapping(
            signal_id="test",
            name="Test Home Assistant Lights",
            service="light.turn_on",
            rgb_color=[0, 229, 255],
            brightness_pct=80,
            transition=0.5,
        )
        ok = self.execute_mapping(test_mapping, reason="Test Home Assistant Lights (Cyan 80%)")
        if ok:
            self._set_status("ready", f"Test sent to {len(lights)} light(s) with label '{cfg.label}'")
        return ok

    # ------------------------------------------------------------ Internals

    def _enqueue(self, item: _WorkItem) -> None:
        try:
            self._queue.put_nowait(item)
        except queue.Full:
            # Drop stale action rather than stalling telemetry / VKB LED thread
            logger.warning("Home Assistant queue full; dropping %s item.", item.kind)

    def _worker_loop(self) -> None:
        while self._running:
            try:
                item = self._queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                if item.kind == "stop":
                    break
                if item.kind == "refresh":
                    self.refresh_entities()
                elif item.kind == "test":
                    self.test_lights()
                elif item.kind == "action" and item.mapping is not None:
                    self.execute_mapping(item.mapping, reason=item.reason)
            except Exception as exc:
                # Final safety net: worker thread must never crash silently
                logger.warning("Unhandled Home Assistant worker error: %s", exc)
                self._set_status("error", f"Worker error: {exc}")

    def _set_status(self, state: str, message: str) -> None:
        with self._lock:
            self._status_state = state
            self._status_message = message
        if self._on_status:
            self._on_status(state, message)

    def _notify_entities(self) -> None:
        if self._on_entities_changed:
            lights, scenes = self.get_discovered_entities()
            self._on_entities_changed(lights, scenes)
