"""Tests for settings & profile JSON persistence and controller diff-writing."""

from pathlib import Path

from src.models import AppSettings, LedHardwareType, LedMode, LedSpec, LedState
from src.storage import (
    build_default_dual_evo_profile,
    delete_profile,
    export_profile,
    import_profile,
    list_profiles,
    load_profile,
    load_settings,
    save_profile,
    save_settings,
)
from src.vkb_backend import SimulatedVkbBackend


def test_settings_roundtrip(tmp_path: Path):
    cfg = tmp_path / "cfg.json"
    orig = AppSettings(
        sc_host="127.0.0.1",
        sc_port=2942,
        sc_passphrase="secret",
        simulate_telemetry=False,
        update_rate_hz=15,
    )
    save_settings(orig, cfg)
    loaded = load_settings(cfg)
    assert loaded == orig


def test_settings_handles_corrupt_json(tmp_path: Path):
    cfg = tmp_path / "bad.json"
    cfg.write_text("{not valid json", encoding="utf-8")
    assert load_settings(cfg).sc_port == 2942


def test_profile_save_load_export_import_delete(tmp_path: Path):
    prof_dir = tmp_path / "profiles"
    prof = build_default_dual_evo_profile()
    prof.custom_leds["sim_gladiator_evo_l"] = [
        LedSpec(led_id=12, name="SEM Gear", hw_type=LedHardwareType.BICOLOR_RG, group="SEM")
    ]
    save_profile(prof, prof_dir)

    assert "Default Dual EVO" in list_profiles(prof_dir)
    loaded = load_profile("Default Dual EVO", prof_dir)
    assert len(loaded.bindings) == len(prof.bindings)
    assert loaded.custom_leds["sim_gladiator_evo_l"][0].led_id == 12

    exported = tmp_path / "export.json"
    export_profile(loaded, exported)
    imported = import_profile(exported, prof_dir)
    assert imported.name == loaded.name

    assert delete_profile("Default Dual EVO", prof_dir) is True


def test_simulated_backend_diffs_identical_writes():
    backend = SimulatedVkbBackend()
    state = {10: LedState(enabled=True, mode=LedMode.SOLID, color1="#00E65A")}
    backend.apply_led_states("sim_gladiator_evo_l", state)
    backend.apply_led_states("sim_gladiator_evo_l", dict(state))
    assert backend.write_count == 1

    backend.apply_led_states("sim_gladiator_evo_l", {10: LedState.off()})
    assert backend.write_count == 2
