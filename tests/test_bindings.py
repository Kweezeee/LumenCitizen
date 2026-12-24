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


def test_binding_editor_restricts_base_and_hat_led_colors(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QComboBox, QPushButton
    from src.ui.dialogs import BindingEditorDialog
    from src.vkb_catalog import default_dual_evo_devices

    _app = QApplication.instance() or QApplication([])
    devices = default_dual_evo_devices()
    dlg = BindingEditorDialog(devices=devices, default_device_key=devices[0].device_key)

    # Switch to Base LED #0 (BICOLOR_RB) -> Red/Blue combo only, no color picker
    idx_base = dlg.led_combo.findData(0)
    assert idx_base >= 0
    dlg.led_combo.setCurrentIndex(idx_base)
    w_base = dlg.rules_table.cellWidget(1, 4)
    assert isinstance(w_base, QComboBox)
    assert [w_base.itemText(i) for i in range(w_base.count())] == ["Red", "Blue"]
    built_base = dlg.build_binding()
    assert built_base.rules[0].state.enabled is False
    assert built_base.rules[0].state.color1 == "#000000"
    assert built_base.rules[1].state.color1 in ("#FF2A2A", "#2A8CFF")

    # Switch to Grip Hat LED #11 (MONO_RED) -> Red only combo, no color picker
    idx_hat = dlg.led_combo.findData(11)
    assert idx_hat >= 0
    dlg.led_combo.setCurrentIndex(idx_hat)
    w_hat = dlg.rules_table.cellWidget(1, 4)
    assert isinstance(w_hat, QComboBox)
    assert [w_hat.itemText(i) for i in range(w_hat.count())] == ["Red"]
    built_hat = dlg.build_binding()
    assert built_hat.rules[0].state.enabled is False
    assert built_hat.rules[0].state.color1 == "#000000"
    assert built_hat.rules[1].state.color1 == "#FF2A2A"

    # Switch to Grip Center LED #10 (RGB) -> full color picker button
    idx_rgb = dlg.led_combo.findData(10)
    assert idx_rgb >= 0
    dlg.led_combo.setCurrentIndex(idx_rgb)
    w_rgb = dlg.rules_table.cellWidget(1, 4)
    assert isinstance(w_rgb, QPushButton)


def test_controller_add_and_remove_custom_led():
    from src.controller import AppController
    from src.models import AppSettings, LedHardwareType, LedSpec
    from src.storage import build_default_dual_evo_profile

    ctrl = AppController(
        settings=AppSettings(simulate_hardware=True, simulate_telemetry=True),
        profile=build_default_dual_evo_profile(),
    )
    ctrl.rescan_devices()
    dev_key = ctrl.get_devices()[0].device_key

    spec = LedSpec(led_id=15, name="SEM Custom", hw_type=LedHardwareType.BICOLOR_RG, group="Custom")
    ctrl.add_or_update_custom_led(dev_key, spec)
    assert ctrl.get_devices()[0].get_led(15) is not None
    assert dev_key in ctrl.profile.custom_leds

    ctrl.remove_custom_led(dev_key, 15)
    assert ctrl.get_devices()[0].get_led(15) is None
    assert dev_key not in ctrl.profile.custom_leds
