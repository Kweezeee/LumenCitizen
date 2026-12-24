"""Catalog of Star Citizen Telemetry API (sc.game.telemetry.v1) signals."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class SignalType(str, Enum):
    BOOL = "bool"
    ENUM = "enum"
    FLOAT = "float"


@dataclass(frozen=True)
class SignalSpec:
    signal_id: str
    label: str
    category: str
    signal_type: SignalType
    description: str
    default_value: Any
    enum_values: tuple[str, ...] = ()
    min_value: float = 0.0
    max_value: float = 1.0
    unit: str = ""


DEPLOYMENT_STATES: tuple[str, ...] = (
    "RETRACTED",
    "DEPLOYING",
    "DEPLOYED",
    "RETRACTING",
)

MASTER_MODES: tuple[str, ...] = (
    "SCM",
    "NAVIGATION",
    "STEALTH",
)

SIGNAL_CATALOG: tuple[SignalSpec, ...] = (
    # --- Flight & Mechanical State ---
    SignalSpec(
        signal_id="flight.gear",
        label="Landing Gear",
        category="Flight & Gear",
        signal_type=SignalType.ENUM,
        description="Landing gear deployment state (vehicle.state.flight.state.gear).",
        default_value="RETRACTED",
        enum_values=DEPLOYMENT_STATES,
    ),
    SignalSpec(
        signal_id="flight.vtol",
        label="VTOL Mode",
        category="Flight & Gear",
        signal_type=SignalType.ENUM,
        description="VTOL thruster rotation state (vehicle.state.flight.state.vtol).",
        default_value="RETRACTED",
        enum_values=DEPLOYMENT_STATES,
    ),
    SignalSpec(
        signal_id="flight.is_landed",
        label="Ship Landed",
        category="Flight & Gear",
        signal_type=SignalType.BOOL,
        description="True when the vehicle is resting on a surface.",
        default_value=False,
    ),
    SignalSpec(
        signal_id="vehicle.lights_enabled",
        label="Ship Exterior Lights",
        category="Flight & Gear",
        signal_type=SignalType.BOOL,
        description="True when exterior headlights are turned on.",
        default_value=False,
    ),
    # --- IFCS Flight Assists ---
    SignalSpec(
        signal_id="ifcs.coupled",
        label="IFCS Coupled Mode",
        category="IFCS Assists",
        signal_type=SignalType.BOOL,
        description="True when flight model is Coupled; False when Decoupled.",
        default_value=True,
    ),
    SignalSpec(
        signal_id="ifcs.cruise_mode",
        label="Cruise Control",
        category="IFCS Assists",
        signal_type=SignalType.BOOL,
        description="True when Cruise Control is active.",
        default_value=False,
    ),
    SignalSpec(
        signal_id="ifcs.speed_limiter",
        label="Speed Limiter",
        category="IFCS Assists",
        signal_type=SignalType.BOOL,
        description="True when the Speed Limiter is active.",
        default_value=True,
    ),
    SignalSpec(
        signal_id="ifcs.g_safe",
        label="G-Safe Limiter",
        category="IFCS Assists",
        signal_type=SignalType.BOOL,
        description="True when G-Safe is active.",
        default_value=True,
    ),
    SignalSpec(
        signal_id="ifcs.esp",
        label="ESP (Precision Aim)",
        category="IFCS Assists",
        signal_type=SignalType.BOOL,
        description="True when Enhanced Stick Precision (ESP) is active.",
        default_value=True,
    ),
    SignalSpec(
        signal_id="ifcs.gravity_compensation",
        label="Gravity Compensation",
        category="IFCS Assists",
        signal_type=SignalType.BOOL,
        description="True when atmospheric/planetary gravity compensation is active.",
        default_value=True,
    ),
    SignalSpec(
        signal_id="ifcs.proximity_assist",
        label="Proximity Assist",
        category="IFCS Assists",
        signal_type=SignalType.BOOL,
        description="True when collision proximity assist is active.",
        default_value=True,
    ),
    SignalSpec(
        signal_id="ifcs.proximity_assist_landing",
        label="Proximity Assist (Landing)",
        category="IFCS Assists",
        signal_type=SignalType.BOOL,
        description="True when landing-gear proximity assist is active.",
        default_value=False,
    ),
    # --- Power Systems ---
    SignalSpec(
        signal_id="power.powerplants",
        label="Powerplants On",
        category="Ship Power",
        signal_type=SignalType.BOOL,
        description="Power toggle state for vehicle powerplants.",
        default_value=True,
    ),
    SignalSpec(
        signal_id="power.engines",
        label="Engines On",
        category="Ship Power",
        signal_type=SignalType.BOOL,
        description="Power toggle state for main engines / thrusters.",
        default_value=True,
    ),
    SignalSpec(
        signal_id="power.weapons",
        label="Weapons Power On",
        category="Ship Power",
        signal_type=SignalType.BOOL,
        description="Power toggle state for ship weapon systems.",
        default_value=True,
    ),
    SignalSpec(
        signal_id="power.coolers",
        label="Coolers On",
        category="Ship Power",
        signal_type=SignalType.BOOL,
        description="Power toggle state for ship coolers.",
        default_value=True,
    ),
    SignalSpec(
        signal_id="power.life_support",
        label="Life Support On",
        category="Ship Power",
        signal_type=SignalType.BOOL,
        description="Power toggle state for life support.",
        default_value=True,
    ),
    # --- Master Mode & Weapons ---
    SignalSpec(
        signal_id="vehicle.master_mode",
        label="Master Mode",
        category="Modes & Weapons",
        signal_type=SignalType.ENUM,
        description="Active ship master mode (SCM / NAVIGATION / STEALTH).",
        default_value="SCM",
        enum_values=MASTER_MODES,
    ),
    SignalSpec(
        signal_id="weapons.gimbals_locked",
        label="Gimbals Locked",
        category="Modes & Weapons",
        signal_type=SignalType.BOOL,
        description="True when ship weapon gimbals are locked forward.",
        default_value=False,
    ),
    SignalSpec(
        signal_id="weapons.staggered_fire",
        label="Staggered Fire",
        category="Modes & Weapons",
        signal_type=SignalType.BOOL,
        description="True when staggered weapon firing mode is active.",
        default_value=False,
    ),
    # --- Health & Status ---
    SignalSpec(
        signal_id="vehicle.in_vehicle",
        label="Pilot Seated in Ship",
        category="Status & Health",
        signal_type=SignalType.BOOL,
        description="True while telemetry includes a VehicleFrame.",
        default_value=True,
    ),
    SignalSpec(
        signal_id="vehicle.health",
        label="Hull Health Ratio",
        category="Status & Health",
        signal_type=SignalType.FLOAT,
        description="Overall vehicle health ratio from 0.0 (destroyed) to 1.0 (100%).",
        default_value=1.0,
        min_value=0.0,
        max_value=1.0,
        unit="%",
    ),
)

SIGNAL_BY_ID: dict[str, SignalSpec] = {s.signal_id: s for s in SIGNAL_CATALOG}


def default_snapshot() -> dict[str, Any]:
    """Return a clean baseline snapshot populated with all default signal values."""
    return {s.signal_id: s.default_value for s in SIGNAL_CATALOG}


def signals_by_category() -> dict[str, list[SignalSpec]]:
    grouped: dict[str, list[SignalSpec]] = {}
    for spec in SIGNAL_CATALOG:
        grouped.setdefault(spec.category, []).append(spec)
    return grouped


def format_signal_value(signal_id: str, value: Any) -> str:
    spec = SIGNAL_BY_ID.get(signal_id)
    if value is None:
        return "—"
    if spec and spec.signal_type == SignalType.FLOAT:
        try:
            num = float(value)
            if spec.unit == "%":
                return f"{num * 100:.0f}%"
            return f"{num:.2f}{spec.unit}"
        except (TypeError, ValueError):
            return str(value)
    if isinstance(value, bool):
        return "ON" if value else "OFF"
    return str(value)
