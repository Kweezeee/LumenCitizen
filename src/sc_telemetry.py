"""Star Citizen Telemetry API gRPC client and built-in simulator."""

from __future__ import annotations

import importlib
import logging
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .telemetry_signals import default_snapshot

logger = logging.getLogger(__name__)

PROTO_OUTPUT_DIR = Path(__file__).resolve().parent / "sc_proto"


def _candidate_proto_dirs() -> list[Path]:
    """Search external sc_proto folder beside the .exe first, then bundled/source path."""
    dirs: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        dirs.append(exe_dir / "sc_proto")
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            dirs.append(Path(meipass) / "src" / "sc_proto")
    dirs.append(PROTO_OUTPUT_DIR)
    return dirs


def _nested_get(obj: Any, *attrs: str, default: Any = None) -> Any:
    cur = obj
    for attr in attrs:
        if cur is None or not hasattr(cur, attr):
            return default
        cur = getattr(cur, attr)
    return cur


def _enum_name(msg: Any, field_name: str, raw_val: Any) -> str | None:
    """Resolve a protobuf enum integer to its symbolic name (stripping verbose prefixes)."""
    if raw_val is None:
        return None
    if isinstance(raw_val, str):
        text = raw_val
    else:
        try:
            descriptor = msg.DESCRIPTOR.fields_by_name.get(field_name)
            if descriptor is not None and descriptor.enum_type is not None:
                val_desc = descriptor.enum_type.values_by_number.get(int(raw_val))
                text = val_desc.name if val_desc is not None else str(raw_val)
            else:
                text = str(raw_val)
        except Exception:
            text = str(raw_val)

    upper = text.upper()
    for token in ("DEPLOYING", "RETRACTING", "DEPLOYED", "RETRACTED", "NAVIGATION", "STEALTH", "SCM"):
        if token in upper:
            return token
    return upper


def _availability_active(obj: Any) -> bool | None:
    """Extract Availability.active (or .enabled fallback) from VehicleFlightSettings."""
    if obj is None:
        return None
    if isinstance(obj, bool):
        return obj
    if hasattr(obj, "active"):
        return bool(getattr(obj, "active"))
    if hasattr(obj, "enabled"):
        return bool(getattr(obj, "enabled"))
    return None


def extract_snapshot_from_response(response: Any) -> dict[str, Any]:
    """Extract normalized signal values from a sc.game.telemetry.v1.TelemetryStreamResponse.

    Uses defensive attribute lookup so minor patch changes between Star Citizen builds
    never crash the controller.
    """
    snap = default_snapshot()

    vehicle_frame = _nested_get(response, "vehicle")
    has_vehicle = False
    if vehicle_frame is not None:
        if hasattr(response, "HasField"):
            try:
                has_vehicle = bool(response.HasField("vehicle"))
            except ValueError:
                has_vehicle = True
        else:
            has_vehicle = True

    snap["vehicle.in_vehicle"] = has_vehicle
    if not has_vehicle:
        snap["vehicle.name"] = "On Foot / Menu"
        return snap

    state = _nested_get(vehicle_frame, "state")
    if state is not None:
        name = _nested_get(state, "name") or _nested_get(state, "class_name")
        if name:
            snap["vehicle.name"] = str(name)
        lights = _nested_get(state, "lights_enabled")
        if lights is not None:
            snap["vehicle.lights_enabled"] = bool(lights)
        health = _nested_get(state, "health")
        if health is not None:
            snap["vehicle.health"] = max(0.0, min(1.0, float(health)))

        # Master mode
        mm = _nested_get(state, "master_mode")
        if mm is not None:
            mm_raw = _nested_get(mm, "mode")
            if mm_raw is None:
                mm_raw = mm
            mm_name = _enum_name(mm if hasattr(mm, "DESCRIPTOR") else state, "mode", mm_raw)
            if mm_name:
                snap["vehicle.master_mode"] = mm_name

        # Power states
        power = _nested_get(state, "power")
        if power is not None:
            for field_name in ("powerplants", "engines", "weapons", "coolers", "life_support"):
                val = _nested_get(power, field_name)
                if val is not None:
                    snap[f"power.{field_name}"] = bool(val)

        # Flight state & settings
        flight = _nested_get(state, "flight")
        f_state = _nested_get(flight, "state")
        if f_state is not None:
            landed = _nested_get(f_state, "is_landed")
            if landed is not None:
                snap["flight.is_landed"] = bool(landed)

            gear_raw = _nested_get(f_state, "gear")
            if gear_raw is not None:
                gear_name = _enum_name(f_state, "gear", gear_raw)
                if gear_name:
                    snap["flight.gear"] = gear_name

            vtol_raw = _nested_get(f_state, "vtol")
            if vtol_raw is not None:
                vtol_name = _enum_name(f_state, "vtol", vtol_raw)
                if vtol_name:
                    snap["flight.vtol"] = vtol_name

        f_settings = _nested_get(flight, "settings") or _nested_get(f_state, "settings")
        if f_settings is not None:
            settings_map = (
                ("ifcs_coupled", "ifcs.coupled"),
                ("ifcs_cruise_mode", "ifcs.cruise_mode"),
                ("ifcs_speed_limiter", "ifcs.speed_limiter"),
                ("ifcs_g_safe", "ifcs.g_safe"),
                ("ifcs_esp", "ifcs.esp"),
                ("ifcs_gravity_compensation", "ifcs.gravity_compensation"),
                ("ifcs_proximity_assist", "ifcs.proximity_assist"),
                ("ifcs_proximity_assist_landing", "ifcs.proximity_assist_landing"),
            )
            for attr_name, signal_id in settings_map:
                active = _availability_active(_nested_get(f_settings, attr_name))
                if active is not None:
                    snap[signal_id] = active

    # Weapons frame
    weapons_frame = _nested_get(response, "weapons")
    w_settings = _nested_get(weapons_frame, "settings")
    if w_settings is not None:
        gimbals = _nested_get(w_settings, "gimbals_locked")
        if gimbals is not None:
            snap["weapons.gimbals_locked"] = bool(gimbals)
        staggered = _nested_get(w_settings, "staggered_fire")
        if staggered is not None:
            snap["weapons.staggered_fire"] = bool(staggered)

    return snap


def detect_compiled_proto_modules() -> tuple[Any | None, Any | None, str]:
    """Locate compiled Star Citizen telemetry protobuf stubs in sc_proto/."""
    checked: list[str] = []
    for proto_dir in _candidate_proto_dirs():
        if not proto_dir.exists():
            continue
        checked.append(str(proto_dir))
        proto_dir_str = str(proto_dir)
        if proto_dir_str not in sys.path:
            sys.path.insert(0, proto_dir_str)

        grpc_files = sorted(proto_dir.rglob("*_pb2_grpc.py"))
        for grpc_file in grpc_files:
            rel = grpc_file.relative_to(proto_dir)
            grpc_mod_name = ".".join(rel.with_suffix("").parts)
            pb2_mod_name = grpc_mod_name[: -len("_grpc")]
            try:
                pb2_mod = importlib.import_module(pb2_mod_name)
                grpc_mod = importlib.import_module(grpc_mod_name)
                if hasattr(grpc_mod, "GameTelemetryServiceStub"):
                    return pb2_mod, grpc_mod, f"Loaded {grpc_mod_name} from {proto_dir}"
            except Exception as exc:
                logger.debug("Failed importing candidate proto module %s: %s", grpc_mod_name, exc)

    if not checked:
        return (
            None,
            None,
            "No sc_proto/ folder found. Drop compiled Star Citizen .proto stubs into sc_proto/ "
            "beside the .exe (or run scripts/compile_proto.ps1).",
        )
    return (
        None,
        None,
        "No compiled GameTelemetryServiceStub found in sc_proto/. "
        "Run scripts/compile_proto.ps1 with Star Citizen's .proto files.",
    )


class TelemetryClient:
    """Connects to Star Citizen's local gRPC Telemetry API (default 127.0.0.1:2942)."""

    def __init__(
        self,
        on_snapshot: Callable[[dict[str, Any]], None],
        on_status: Callable[[str, str], None],
    ) -> None:
        """
        on_status(state, message) where state is one of:
            "disconnected", "connecting", "connected", "error", "simulator"
        """
        self._on_snapshot = on_snapshot
        self._on_status = on_status
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._channel: Any = None

    def start(self, host: str, port: int, passphrase: str) -> None:
        self.stop()
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run,
            args=(host, port, passphrase),
            daemon=True,
            name="SC-Telemetry-gRPC",
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._channel is not None:
            try:
                self._channel.close()
            except Exception:
                pass
            self._channel = None
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None

    def _run(self, host: str, port: int, passphrase: str) -> None:
        try:
            import grpc  # type: ignore[import-not-found]
        except ImportError:
            self._on_status(
                "error",
                "grpcio is not installed. Run setup.ps1 or enable Telemetry Simulator.",
            )
            return

        pb2_mod, grpc_mod, proto_msg = detect_compiled_proto_modules()
        if pb2_mod is None or grpc_mod is None:
            self._on_status("error", proto_msg)
            return

        req_cls = getattr(pb2_mod, "TelemetryStreamRequest", None)
        stub_cls = getattr(grpc_mod, "GameTelemetryServiceStub", None)
        if req_cls is None or stub_cls is None:
            self._on_status("error", "Compiled proto missing TelemetryStreamRequest or GameTelemetryServiceStub.")
            return

        target = f"{host}:{port}"
        metadata = [("authorization", f"Bearer {passphrase}")] if passphrase else []

        while not self._stop_event.is_set():
            self._on_status("connecting", f"Connecting to Star Citizen at {target}…")
            try:
                channel = grpc.insecure_channel(target)
                self._channel = channel
                stub = stub_cls(channel)
                stream = stub.TelemetryStream(req_cls(), metadata=metadata)
                connected_notified = False
                for response in stream:
                    if self._stop_event.is_set():
                        break
                    if not connected_notified:
                        self._on_status("connected", f"Live stream from {target}")
                        connected_notified = True
                    snap = extract_snapshot_from_response(response)
                    self._on_snapshot(snap)
            except Exception as exc:
                if self._stop_event.is_set():
                    break
                code = ""
                if hasattr(exc, "code"):
                    try:
                        code = str(exc.code())
                    except Exception:
                        code = ""
                if "UNAUTHENTICATED" in code:
                    self._on_status(
                        "error",
                        "Authentication failed (UNAUTHENTICATED). Check your Star Citizen telemetry passphrase in Settings.",
                    )
                    # Don't hammer with an invalid passphrase
                    self._stop_event.wait(5.0)
                else:
                    self._on_status(
                        "connecting",
                        f"Waiting for Star Citizen telemetry at {target} ({code or exc})",
                    )
                    self._stop_event.wait(2.5)
            finally:
                if self._channel is not None:
                    try:
                        self._channel.close()
                    except Exception:
                        pass
                    self._channel = None

        self._on_status("disconnected", "Disconnected")


class TelemetrySimulator:
    """Local interactive telemetry state with realistic animated gear/VTOL transitions."""

    def __init__(self, on_snapshot: Callable[[dict[str, Any]], None]) -> None:
        self._on_snapshot = on_snapshot
        self._state: dict[str, Any] = default_snapshot()
        self._state["vehicle.name"] = "Simulated — Drake Cutlass Black"
        self._lock = threading.Lock()

    def get_snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def emit(self) -> None:
        self._on_snapshot(self.get_snapshot())

    def set_value(self, signal_id: str, value: Any) -> None:
        with self._lock:
            self._state[signal_id] = value
            snap = dict(self._state)
        self._on_snapshot(snap)

    def toggle_deployment(self, signal_id: str, transition_seconds: float = 1.4) -> None:
        """Animate RETRACTED -> DEPLOYING -> DEPLOYED (or reverse)."""
        with self._lock:
            current = self._state.get(signal_id, "RETRACTED")
            if current in ("RETRACTED", "RETRACTING"):
                mid_state, final_state = "DEPLOYING", "DEPLOYED"
            else:
                mid_state, final_state = "RETRACTING", "RETRACTED"
            self._state[signal_id] = mid_state
            snap = dict(self._state)
        self._on_snapshot(snap)

        def _finish() -> None:
            time.sleep(transition_seconds)
            with self._lock:
                # Only finalize if the user hasn't toggled again mid-transition
                if self._state.get(signal_id) == mid_state:
                    self._state[signal_id] = final_state
                    done_snap = dict(self._state)
                else:
                    return
            self._on_snapshot(done_snap)

        threading.Thread(target=_finish, daemon=True).start()
