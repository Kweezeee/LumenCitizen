"""Rule evaluation engine and ready-made LED binding templates."""

from __future__ import annotations

import uuid
from typing import Any

from .models import (
    BindingRule,
    LedBinding,
    LedColorMode,
    LedMode,
    LedState,
    Operator,
)


def new_binding_id() -> str:
    return uuid.uuid4().hex[:10]


def rule_matches(rule: BindingRule, value: Any) -> bool:
    """Evaluate a single BindingRule against a telemetry signal value."""
    op = rule.operator
    if op == Operator.DEFAULT:
        return True
    if value is None:
        return False
    if op == Operator.IS_TRUE:
        return bool(value) is True
    if op == Operator.IS_FALSE:
        return bool(value) is False
    if op == Operator.EQ:
        if isinstance(value, bool):
            return value == _coerce_bool(rule.value)
        if isinstance(value, (int, float)) and not isinstance(rule.value, bool):
            try:
                return float(value) == float(rule.value)
            except (TypeError, ValueError):
                return False
        return str(value).upper() == str(rule.value).upper()
    if op == Operator.NEQ:
        if isinstance(value, bool):
            return value != _coerce_bool(rule.value)
        return str(value).upper() != str(rule.value).upper()

    try:
        num_val = float(value)
        num_target = float(rule.value)
    except (TypeError, ValueError):
        return False

    if op == Operator.GT:
        return num_val > num_target
    if op == Operator.GTE:
        return num_val >= num_target
    if op == Operator.LT:
        return num_val < num_target
    if op == Operator.LTE:
        return num_val <= num_target
    return False


def _coerce_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("true", "1", "on", "yes")


def evaluate_binding(binding: LedBinding, snapshot: dict[str, Any]) -> LedState | None:
    """Return the winning LedState for a binding, or None if disabled or no rule matches."""
    if not binding.enabled:
        return None
    if binding.signal_id not in snapshot:
        return None
    value = snapshot[binding.signal_id]
    default_rule: BindingRule | None = None
    for rule in binding.rules:
        if rule.operator == Operator.DEFAULT:
            if default_rule is None:
                default_rule = rule
            continue
        if rule_matches(rule, value):
            return rule.state
    if default_rule is not None:
        return default_rule.state
    return None


def compute_all_led_states(
    bindings: list[LedBinding],
    snapshot: dict[str, Any],
) -> dict[str, dict[int, LedState]]:
    """Compute final per-device, per-LED states across all bindings (higher priority wins).

    Returns {device_key: {led_id: LedState}}.
    """
    winners: dict[tuple[str, int], tuple[int, LedState]] = {}
    for binding in bindings:
        if not binding.enabled:
            continue
        state = evaluate_binding(binding, snapshot)
        if state is None:
            continue
        slot = (binding.device_key, binding.led_id)
        existing = winners.get(slot)
        if existing is None or binding.priority >= existing[0]:
            winners[slot] = (binding.priority, state)

    result: dict[str, dict[int, LedState]] = {}
    for (dev_key, led_id), (_, state) in winners.items():
        result.setdefault(dev_key, {})[led_id] = state
    return result


# --- Ready-made binding templates for quick setup ---

def make_landing_gear_binding(
    device_key: str,
    led_id: int,
    device_label: str = "",
    priority: int = 20,
) -> LedBinding:
    return LedBinding(
        binding_id=new_binding_id(),
        name="Landing Gear Indicator",
        device_key=device_key,
        led_id=led_id,
        signal_id="flight.gear",
        priority=priority,
        device_label=device_label,
        rules=[
            BindingRule(
                operator=Operator.EQ,
                value="DEPLOYED",
                label="Gear Down -> Solid Green",
                state=LedState(enabled=True, mode=LedMode.SOLID, color1="#00E65A"),
            ),
            BindingRule(
                operator=Operator.EQ,
                value="DEPLOYING",
                label="Deploying -> Blink Amber",
                state=LedState(enabled=True, mode=LedMode.BLINK_SLOW, color1="#FFAA00"),
            ),
            BindingRule(
                operator=Operator.EQ,
                value="RETRACTING",
                label="Retracting -> Fast Blink Amber",
                state=LedState(enabled=True, mode=LedMode.BLINK_FAST, color1="#FFAA00"),
            ),
            BindingRule(
                operator=Operator.EQ,
                value="RETRACTED",
                label="Gear Up -> Off",
                state=LedState.off(),
            ),
        ],
    )


def make_vtol_binding(
    device_key: str,
    led_id: int,
    device_label: str = "",
    priority: int = 15,
) -> LedBinding:
    return LedBinding(
        binding_id=new_binding_id(),
        name="VTOL Thrusters",
        device_key=device_key,
        led_id=led_id,
        signal_id="flight.vtol",
        priority=priority,
        device_label=device_label,
        rules=[
            BindingRule(
                operator=Operator.EQ,
                value="DEPLOYED",
                label="VTOL On -> Solid Cyan",
                state=LedState(enabled=True, mode=LedMode.SOLID, color1="#00E5FF"),
            ),
            BindingRule(
                operator=Operator.EQ,
                value="DEPLOYING",
                label="Rotating -> Blink Cyan",
                state=LedState(enabled=True, mode=LedMode.BLINK_SLOW, color1="#00E5FF"),
            ),
            BindingRule(
                operator=Operator.EQ,
                value="RETRACTING",
                label="Stowing -> Blink Blue",
                state=LedState(enabled=True, mode=LedMode.BLINK_SLOW, color1="#2A8CFF"),
            ),
            BindingRule(
                operator=Operator.DEFAULT,
                value=None,
                label="VTOL Off -> Off",
                state=LedState.off(),
            ),
        ],
    )


def make_lights_binding(
    device_key: str,
    led_id: int,
    device_label: str = "",
    priority: int = 10,
) -> LedBinding:
    return LedBinding(
        binding_id=new_binding_id(),
        name="Exterior Ship Lights",
        device_key=device_key,
        led_id=led_id,
        signal_id="vehicle.lights_enabled",
        priority=priority,
        device_label=device_label,
        rules=[
            BindingRule(
                operator=Operator.IS_TRUE,
                label="Lights On -> Solid White",
                state=LedState(enabled=True, mode=LedMode.SOLID, color1="#F8FAFC"),
            ),
            BindingRule(
                operator=Operator.IS_FALSE,
                label="Lights Off -> Off",
                state=LedState.off(),
            ),
        ],
    )


def make_decoupled_warning_binding(
    device_key: str,
    led_id: int,
    device_label: str = "",
    priority: int = 18,
) -> LedBinding:
    return LedBinding(
        binding_id=new_binding_id(),
        name="Decoupled Flight Alert",
        device_key=device_key,
        led_id=led_id,
        signal_id="ifcs.coupled",
        priority=priority,
        device_label=device_label,
        rules=[
            BindingRule(
                operator=Operator.IS_FALSE,
                label="Decoupled -> Blink Red",
                state=LedState(
                    enabled=True,
                    mode=LedMode.BLINK_SLOW,
                    color1="#FF2A2A",
                    color_mode=LedColorMode.COLOR1,
                ),
            ),
            BindingRule(
                operator=Operator.IS_TRUE,
                label="Coupled -> Off",
                state=LedState.off(),
            ),
        ],
    )


def make_cruise_binding(
    device_key: str,
    led_id: int,
    device_label: str = "",
    priority: int = 12,
) -> LedBinding:
    return LedBinding(
        binding_id=new_binding_id(),
        name="Cruise Control Active",
        device_key=device_key,
        led_id=led_id,
        signal_id="ifcs.cruise_mode",
        priority=priority,
        device_label=device_label,
        rules=[
            BindingRule(
                operator=Operator.IS_TRUE,
                label="Cruise On -> Solid Blue",
                state=LedState(enabled=True, mode=LedMode.SOLID, color1="#2A8CFF"),
            ),
            BindingRule(
                operator=Operator.IS_FALSE,
                label="Cruise Off -> Off",
                state=LedState.off(),
            ),
        ],
    )


def make_master_mode_binding(
    device_key: str,
    led_id: int,
    device_label: str = "",
    priority: int = 5,
) -> LedBinding:
    return LedBinding(
        binding_id=new_binding_id(),
        name="Master Mode Color",
        device_key=device_key,
        led_id=led_id,
        signal_id="vehicle.master_mode",
        priority=priority,
        device_label=device_label,
        rules=[
            BindingRule(
                operator=Operator.EQ,
                value="SCM",
                label="SCM -> Red",
                state=LedState(enabled=True, mode=LedMode.SOLID, color1="#FF2A2A"),
            ),
            BindingRule(
                operator=Operator.EQ,
                value="NAVIGATION",
                label="NAV -> Blue",
                state=LedState(enabled=True, mode=LedMode.SOLID, color1="#2A8CFF"),
            ),
            BindingRule(
                operator=Operator.EQ,
                value="STEALTH",
                label="Stealth -> Magenta",
                state=LedState(enabled=True, mode=LedMode.SOLID, color1="#CC33FF"),
            ),
        ],
    )


def make_low_health_binding(
    device_key: str,
    led_id: int,
    device_label: str = "",
    priority: int = 50,
) -> LedBinding:
    return LedBinding(
        binding_id=new_binding_id(),
        name="Low Hull Health Warning",
        device_key=device_key,
        led_id=led_id,
        signal_id="vehicle.health",
        priority=priority,
        device_label=device_label,
        rules=[
            BindingRule(
                operator=Operator.LT,
                value=0.35,
                label="Below 35% -> Fast Blink Red",
                state=LedState(enabled=True, mode=LedMode.BLINK_FAST, color1="#FF2A2A"),
            ),
            BindingRule(
                operator=Operator.LT,
                value=0.65,
                label="Below 65% -> Amber",
                state=LedState(enabled=True, mode=LedMode.SOLID, color1="#FFAA00"),
            ),
        ],
    )


def make_speed_limiter_binding(
    device_key: str,
    led_id: int,
    device_label: str = "",
    priority: int = 8,
) -> LedBinding:
    return LedBinding(
        binding_id=new_binding_id(),
        name="Speed Limiter Active",
        device_key=device_key,
        led_id=led_id,
        signal_id="ifcs.speed_limiter",
        priority=priority,
        device_label=device_label,
        rules=[
            BindingRule(
                operator=Operator.IS_TRUE,
                label="Limiter On -> Solid Amber",
                state=LedState(enabled=True, mode=LedMode.SOLID, color1="#FFAA00"),
            ),
            BindingRule(
                operator=Operator.IS_FALSE,
                label="Limiter Off -> Off",
                state=LedState.off(),
            ),
        ],
    )


TEMPLATE_FACTORIES = {
    "Landing Gear (Green / Blink Amber / Off)": make_landing_gear_binding,
    "VTOL Thrusters (Cyan / Off)": make_vtol_binding,
    "Exterior Ship Lights (White / Off)": make_lights_binding,
    "Decoupled Warning (Blink Red)": make_decoupled_warning_binding,
    "Cruise Control (Blue / Off)": make_cruise_binding,
    "Speed Limiter (Amber / Off)": make_speed_limiter_binding,
    "Master Mode (SCM Red / NAV Blue / Stealth)": make_master_mode_binding,
    "Low Hull Health Alert (<35% Blink Red)": make_low_health_binding,
}
