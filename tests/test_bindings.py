"""Tests for binding rule evaluation, priority overrides, and templates."""

from src.bindings import (
    compute_all_led_states,
    evaluate_binding,
    make_decoupled_warning_binding,
    make_landing_gear_binding,
    make_low_health_binding,
    rule_matches,
)
from src.models import BindingRule, LedBinding, LedMode, LedState, Operator


def test_landing_gear_states():
    b = make_landing_gear_binding("evo_l", 10)

    down = evaluate_binding(b, {"flight.gear": "DEPLOYED"})
    assert down is not None and down.enabled is True and down.mode == LedMode.SOLID

    deploying = evaluate_binding(b, {"flight.gear": "DEPLOYING"})
    assert deploying is not None and deploying.enabled is True and deploying.mode == LedMode.BLINK_SLOW

    retracting = evaluate_binding(b, {"flight.gear": "RETRACTING"})
    assert retracting is not None and retracting.enabled is True and retracting.mode == LedMode.BLINK_FAST

    up = evaluate_binding(b, {"flight.gear": "RETRACTED"})
    assert up is not None and up.enabled is False and up.mode == LedMode.OFF


def test_disabled_binding_returns_none():
    b = make_landing_gear_binding("evo_l", 10)
    b.enabled = False
    assert evaluate_binding(b, {"flight.gear": "DEPLOYED"}) is None


def test_numeric_and_default_rules():
    b = make_low_health_binding("evo_r", 11)
    assert evaluate_binding(b, {"vehicle.health": 0.2}).mode == LedMode.BLINK_FAST
    assert evaluate_binding(b, {"vehicle.health": 0.5}).mode == LedMode.SOLID
    assert evaluate_binding(b, {"vehicle.health": 0.95}) is None


def test_priority_override_same_led():
    normal = make_landing_gear_binding("evo_r", 10, priority=10)
    warning = make_low_health_binding("evo_r", 10, priority=50)
    states = compute_all_led_states(
        [normal, warning],
        {"flight.gear": "DEPLOYED", "vehicle.health": 0.2},
    )
    assert states["evo_r"][10].mode == LedMode.BLINK_FAST
    assert states["evo_r"][10].color1 == "#FF2A2A"

    # When warning doesn't match, normal binding wins
    states_ok = compute_all_led_states(
        [normal, warning],
        {"flight.gear": "DEPLOYED", "vehicle.health": 0.9},
    )
    assert states_ok["evo_r"][10].mode == LedMode.SOLID
    assert states_ok["evo_r"][10].color1 == "#00E65A"


def test_decoupled_warning_bool_operator():
    b = make_decoupled_warning_binding("evo_r", 0)
    assert evaluate_binding(b, {"ifcs.coupled": False}).enabled is True
    assert evaluate_binding(b, {"ifcs.coupled": True}).enabled is False


def test_rule_matches_handles_none_and_bad_numbers():
    assert rule_matches(BindingRule(operator=Operator.EQ, value="X"), None) is False
    assert rule_matches(BindingRule(operator=Operator.DEFAULT), None) is True
    assert rule_matches(BindingRule(operator=Operator.LT, value="not-a-num"), 0.5) is False
    assert rule_matches(BindingRule(operator=Operator.GTE, value=0.5), 0.5) is True


def test_default_fallback_triggers_after_non_matching_rules():
    b = LedBinding(
        binding_id="t1",
        name="Test",
        device_key="dev",
        led_id=0,
        signal_id="flight.gear",
        rules=[
            BindingRule(operator=Operator.DEFAULT, state=LedState(enabled=True, color1="#112233")),
            BindingRule(operator=Operator.EQ, value="DEPLOYED", state=LedState(enabled=True, color1="#00FF00")),
        ],
    )
    assert evaluate_binding(b, {"flight.gear": "DEPLOYED"}).color1 == "#00FF00"
    assert evaluate_binding(b, {"flight.gear": "UNKNOWN"}).color1 == "#112233"
