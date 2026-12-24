"""Tests for VKB device catalog, PID matching, dual-stick disambiguation, and color mapping."""

from src.models import LedHardwareType
from src.vkb_catalog import (
    MODEL_PRESETS,
    allowed_colors_for_hardware,
    build_device_key,
    default_dual_evo_devices,
    match_preset,
    quantize_color_for_hardware,
    rgb_to_vkb_tuple,
)


def test_known_vkb_models_match():
    assert match_preset(0x0200).model_id == "gladiator_evo_r"
    assert match_preset(0x0201).model_id == "gladiator_evo_l"
    assert match_preset(0x0126).model_id == "gunfighter_scg_r"
    assert match_preset(0x0127).model_id == "gunfighter_scg_l"
    assert match_preset(0x012E).model_id == "stecs"
    assert match_preset(0x2230).model_id == "gnx_sem"
    assert match_preset(0x2232).model_id == "gnx_thq"
    assert match_preset(0x2234).model_id == "gnx_fsm_ga"


def test_unknown_pid_falls_back_by_name_or_generic():
    assert match_preset(0x9999, "VKB STECS Standard").model_id == "stecs"
    assert match_preset(0x9999, "VKB Gladiator NXT EVO Omni Left").model_id == "gladiator_evo_l"
    assert match_preset(0x9999, "Mystery Controller").model_id == "generic_vkb"


def test_all_presets_have_leds():
    for preset in MODEL_PRESETS:
        assert len(preset.leds) >= 3


def test_dual_evo_devices_have_distinct_keys():
    devs = default_dual_evo_devices()
    assert len(devs) == 2
    assert devs[0].device_key != devs[1].device_key


def test_build_device_key_disambiguates_identical_sticks():
    k1 = build_device_key("gladiator_evo_r", 0x0200, "", "usb://path1", [])
    k2 = build_device_key("gladiator_evo_r", 0x0200, "", "usb://path2", [k1])
    k3 = build_device_key("gladiator_evo_r", 0x0200, "", "usb://path1", [k1, k2])
    assert len({k1, k2, k3}) == 3


def test_color_quantization_for_vkb_hardware_types():
    assert quantize_color_for_hardware("#000000", LedHardwareType.RGB) == "#000000"
    assert quantize_color_for_hardware("#00FF00", LedHardwareType.MONO_RED) == "#FF2A2A"
    assert quantize_color_for_hardware("#00FF44", LedHardwareType.BICOLOR_RG) == "#00E65A"
    assert quantize_color_for_hardware("#FFCC00", LedHardwareType.BICOLOR_RG) == "#FFAA00"
    assert quantize_color_for_hardware("#0044FF", LedHardwareType.BICOLOR_RB) == "#2A8CFF"
    assert quantize_color_for_hardware("#FF1122", LedHardwareType.BICOLOR_RB) == "#FF2A2A"
    # Base RB LED strictly maps to Red or Blue (no magenta)
    assert quantize_color_for_hardware("#CC33FF", LedHardwareType.BICOLOR_RB) == "#2A8CFF"
    assert quantize_color_for_hardware("#FF00CC", LedHardwareType.BICOLOR_RB) == "#FF2A2A"
    assert quantize_color_for_hardware("#12ABEF", LedHardwareType.RGB) == "#12ABEF"


def test_allowed_colors_for_hardware():
    assert allowed_colors_for_hardware(LedHardwareType.BICOLOR_RB) == (
        ("Red", "#FF2A2A"),
        ("Blue", "#2A8CFF"),
    )
    assert allowed_colors_for_hardware(LedHardwareType.MONO_RED) == (("Red", "#FF2A2A"),)
    assert allowed_colors_for_hardware(LedHardwareType.RGB) is None
    assert allowed_colors_for_hardware(LedHardwareType.BICOLOR_RG) is None


def test_rgb_to_vkb_tuple_scales_to_0_7():
    assert rgb_to_vkb_tuple("#000000") == (0, 0, 0)
    assert rgb_to_vkb_tuple("#FFFFFF") == (7, 7, 7)
    assert rgb_to_vkb_tuple("#FF0000") == (7, 0, 0)
