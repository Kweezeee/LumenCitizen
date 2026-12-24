"""Catalog of VKB devices, known PIDs, LED layouts, and hardware color mapping."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from .models import DeviceInfo, LedHardwareType, LedSpec

VKB_VENDOR_ID = 0x231D


@dataclass(frozen=True)
class VkbModelPreset:
    model_id: str
    display_name: str
    category: str
    product_ids: tuple[int, ...]
    description: str
    leds: tuple[LedSpec, ...] = field(default_factory=tuple)


# Standard Gladiator NXT / NXT EVO LED map (verified by community VKB / MobiFlight layouts)
_EVO_LEDS: tuple[LedSpec, ...] = (
    LedSpec(
        led_id=0,
        name="Base Status LED",
        hw_type=LedHardwareType.BICOLOR_RB,
        group="Base",
        description="Bi-color Red / Blue LED on the front of the Gladiator base (ID #0).",
    ),
    LedSpec(
        led_id=10,
        name="Grip Center RGB LED",
        hw_type=LedHardwareType.RGB,
        group="Grip (SCG)",
        description="Primary RGB indicator LED on the Space Combat Grip head (ID #10).",
    ),
    LedSpec(
        led_id=11,
        name="Grip Hat / Sub-mode LED",
        hw_type=LedHardwareType.MONO_RED,
        group="Grip (SCG)",
        description="Monochrome Red LED near the A1/HAT switch on the grip (ID #11).",
    ),
)

_GUNFIGHTER_SCG_LEDS: tuple[LedSpec, ...] = (
    LedSpec(
        led_id=0,
        name="BlackBox Status LED 1",
        hw_type=LedHardwareType.BICOLOR_RG,
        group="BlackBox",
        description="Primary status LED on the BlackBox controller (ID #0).",
    ),
    LedSpec(
        led_id=1,
        name="BlackBox Status LED 2",
        hw_type=LedHardwareType.BICOLOR_RG,
        group="BlackBox",
        description="Secondary status LED on the BlackBox controller (ID #1).",
    ),
    LedSpec(
        led_id=10,
        name="Grip Center RGB LED",
        hw_type=LedHardwareType.RGB,
        group="Grip",
        description="Grip RGB LED (SCG / MCG — verify index with Identify/Flash).",
    ),
    LedSpec(
        led_id=11,
        name="Grip Secondary LED",
        hw_type=LedHardwareType.MONO_RED,
        group="Grip",
        description="Secondary grip LED (ID #11 — verify index with Identify/Flash).",
    ),
)

_STECS_LEDS: tuple[LedSpec, ...] = tuple(
    [
        LedSpec(
            led_id=0,
            name="Base / Mode LED",
            hw_type=LedHardwareType.RGB,
            group="Base",
            description="Primary STECS base indicator LED (ID #0).",
        ),
        LedSpec(
            led_id=1,
            name="LED #1 (Aux / Button)",
            hw_type=LedHardwareType.RGB,
            group="Base",
            description="STECS programmable LED #1 (use Identify/Flash to confirm location).",
        ),
        LedSpec(
            led_id=2,
            name="LED #2 (Aux / Button)",
            hw_type=LedHardwareType.RGB,
            group="Base",
            description="STECS programmable LED #2.",
        ),
        LedSpec(
            led_id=3,
            name="LED #3 (Aux / Button)",
            hw_type=LedHardwareType.RGB,
            group="Base",
            description="STECS programmable LED #3.",
        ),
        LedSpec(
            led_id=10,
            name="STEM / Grip LED #10",
            hw_type=LedHardwareType.BICOLOR_RG,
            group="STEM / Grip",
            description="Programmable LED #10 (often on STEM/ATEM module or grip).",
        ),
        LedSpec(
            led_id=11,
            name="STEM / Grip LED #11",
            hw_type=LedHardwareType.BICOLOR_RG,
            group="STEM / Grip",
            description="Programmable LED #11.",
        ),
        LedSpec(
            led_id=12,
            name="STEM / Grip LED #12",
            hw_type=LedHardwareType.BICOLOR_RG,
            group="STEM / Grip",
            description="Programmable LED #12.",
        ),
        LedSpec(
            led_id=13,
            name="STEM / Grip LED #13",
            hw_type=LedHardwareType.BICOLOR_RG,
            group="STEM / Grip",
            description="Programmable LED #13.",
        ),
        LedSpec(
            led_id=14,
            name="STEM / Grip LED #14",
            hw_type=LedHardwareType.BICOLOR_RG,
            group="STEM / Grip",
            description="Programmable LED #14.",
        ),
        LedSpec(
            led_id=15,
            name="STEM / Grip LED #15",
            hw_type=LedHardwareType.BICOLOR_RG,
            group="STEM / Grip",
            description="Programmable LED #15.",
        ),
    ]
)

_GNX_SEM_LEDS: tuple[LedSpec, ...] = tuple(
    LedSpec(
        led_id=i,
        name=label,
        hw_type=LedHardwareType.BICOLOR_RG,
        group="GNX-SEM",
        description=f"GNX-SEM indicator LED (default ID #{i}; adjust if chained to a base).",
    )
    for i, label in enumerate(
        [
            "Button A1 LED",
            "Button A2 LED",
            "Button B1 LED",
            "Button B2 LED",
            "Button B3 LED",
            "Landing Gear LED 1",
            "Landing Gear LED 2",
            "Landing Gear LED 3",
            "Flaps / Mode LED",
        ],
        start=0,
    )
)

_GNX_THQ_LEDS: tuple[LedSpec, ...] = tuple(
    LedSpec(
        led_id=i,
        name=f"THQ Button LED {i + 1}",
        hw_type=LedHardwareType.BICOLOR_RG,
        group="GNX-THQ",
        description=f"GNX-THQ programmable indicator LED (default ID #{i}; adjust if chained).",
    )
    for i in range(8)
)

_GNX_FSM_GA_LEDS: tuple[LedSpec, ...] = tuple(
    LedSpec(
        led_id=i,
        name=label,
        hw_type=LedHardwareType.BICOLOR_RG,
        group="GNX-FSM-GA",
        description=f"GNX-FSM-GA indicator LED (default ID #{i}; adjust if chained).",
    )
    for i, label in enumerate(
        [
            "HDG / Mode 1 LED",
            "TRK / Mode 2 LED",
            "NAV / Mode 3 LED",
            "APR / Mode 4 LED",
            "ALT / Mode 5 LED",
            "LVL / Mode 6 LED",
            "AP / Master LED",
            "YD / Aux LED",
            "VS / Pitch LED",
            "IAS / Speed LED",
        ],
        start=0,
    )
)

_GENERIC_VKB_LEDS: tuple[LedSpec, ...] = (
    LedSpec(
        led_id=0,
        name="LED #0",
        hw_type=LedHardwareType.BICOLOR_RB,
        group="Custom",
        description="Default base/status LED. Add or edit LED IDs in the sidebar for your setup.",
    ),
    LedSpec(
        led_id=10,
        name="LED #10",
        hw_type=LedHardwareType.RGB,
        group="Custom",
        description="Common grip/primary RGB LED index.",
    ),
    LedSpec(
        led_id=11,
        name="LED #11",
        hw_type=LedHardwareType.MONO_RED,
        group="Custom",
        description="Common secondary LED index.",
    ),
)

MODEL_PRESETS: tuple[VkbModelPreset, ...] = (
    VkbModelPreset(
        model_id="gladiator_evo_r",
        display_name="Gladiator NXT EVO (Right)",
        category="Gladiator",
        product_ids=(0x0200,),
        description="VKB Gladiator NXT EVO Right-hand stick (SCG Standard / Premium).",
        leds=_EVO_LEDS,
    ),
    VkbModelPreset(
        model_id="gladiator_evo_l",
        display_name="Gladiator NXT EVO (Left / Omni)",
        category="Gladiator",
        product_ids=(0x0201,),
        description="VKB Gladiator NXT EVO Left-hand stick or Omni-Throttle.",
        leds=_EVO_LEDS,
    ),
    VkbModelPreset(
        model_id="gladiator_nxt_r",
        display_name="Gladiator NXT (Legacy Right)",
        category="Gladiator",
        product_ids=(0x0120,),
        description="First-generation VKB Gladiator NXT Right-hand stick.",
        leds=_EVO_LEDS,
    ),
    VkbModelPreset(
        model_id="gladiator_nxt_l",
        display_name="Gladiator NXT (Legacy Left)",
        category="Gladiator",
        product_ids=(0x0121,),
        description="First-generation VKB Gladiator NXT Left-hand stick.",
        leds=_EVO_LEDS,
    ),
    VkbModelPreset(
        model_id="gunfighter_scg_r",
        display_name="Gunfighter Mk.III/IV (SCG Right)",
        category="Gunfighter",
        product_ids=(0x0126,),
        description="VKB Gunfighter base with BlackBox and Space Combat Grip (Right).",
        leds=_GUNFIGHTER_SCG_LEDS,
    ),
    VkbModelPreset(
        model_id="gunfighter_scg_l",
        display_name="Gunfighter Mk.III/IV (SCG Left)",
        category="Gunfighter",
        product_ids=(0x0127,),
        description="VKB Gunfighter base with BlackBox and Space Combat Grip (Left).",
        leds=_GUNFIGHTER_SCG_LEDS,
    ),
    VkbModelPreset(
        model_id="gunfighter_mcg",
        display_name="Gunfighter Mk.III/IV (MCG / MCGU)",
        category="Gunfighter",
        product_ids=(0x0125,),
        description="VKB Gunfighter with Modern Combat Grip / Ultimate.",
        leds=_GUNFIGHTER_SCG_LEDS,
    ),
    VkbModelPreset(
        model_id="stecs",
        display_name="STECS Throttle System",
        category="STECS",
        product_ids=(0x012E, 0x012F, 0x0130, 0x0131),
        description="VKB STECS Mini / Mini Plus / Standard / Max throttle system.",
        leds=_STECS_LEDS,
    ),
    VkbModelPreset(
        model_id="gnx_sem",
        display_name="GNX-SEM (Side Extension)",
        category="GNX Modules",
        product_ids=(0x2230, 0x2231),
        description="VKB GNX Side Extension Module (standalone USB or custom indices).",
        leds=_GNX_SEM_LEDS,
    ),
    VkbModelPreset(
        model_id="gnx_thq",
        display_name="GNX-THQ (Throttle Quadrant)",
        category="GNX Modules",
        product_ids=(0x2232, 0x2233),
        description="VKB GNX Throttle Quadrant Module (standalone USB or custom indices).",
        leds=_GNX_THQ_LEDS,
    ),
    VkbModelPreset(
        model_id="gnx_fsm_ga",
        display_name="GNX-FSM-GA (Front Switchboard)",
        category="GNX Modules",
        product_ids=(0x2234, 0x2235),
        description="VKB GNX Front Switchboard Module — General Aviation.",
        leds=_GNX_FSM_GA_LEDS,
    ),
    VkbModelPreset(
        model_id="generic_vkb",
        display_name="Generic VKB Device (Custom LEDs)",
        category="Custom",
        product_ids=(),
        description="Fallback profile for any VKB controller (VID 0x231D) with editable LED IDs.",
        leds=_GENERIC_VKB_LEDS,
    ),
)

PRESET_BY_ID: dict[str, VkbModelPreset] = {p.model_id: p for p in MODEL_PRESETS}


def match_preset(product_id: int, product_name: str = "") -> VkbModelPreset:
    """Best-effort match from USB PID (and optional product string) to a VKB preset."""
    for preset in MODEL_PRESETS:
        if product_id in preset.product_ids:
            return preset

    lowered = product_name.lower()
    if "stecs" in lowered:
        return PRESET_BY_ID["stecs"]
    if "evo" in lowered and ("left" in lowered or " l" in lowered or "omni" in lowered or "ot" in lowered):
        return PRESET_BY_ID["gladiator_evo_l"]
    if "evo" in lowered:
        return PRESET_BY_ID["gladiator_evo_r"]
    if "gladiator" in lowered and "left" in lowered:
        return PRESET_BY_ID["gladiator_nxt_l"]
    if "gladiator" in lowered:
        return PRESET_BY_ID["gladiator_nxt_r"]
    if "gunfighter" in lowered or "blackbox" in lowered:
        if "mcg" in lowered:
            return PRESET_BY_ID["gunfighter_mcg"]
        if "left" in lowered:
            return PRESET_BY_ID["gunfighter_scg_l"]
        return PRESET_BY_ID["gunfighter_scg_r"]
    if "fsm" in lowered:
        return PRESET_BY_ID["gnx_fsm_ga"]
    if "sem" in lowered:
        return PRESET_BY_ID["gnx_sem"]
    if "thq" in lowered:
        return PRESET_BY_ID["gnx_thq"]

    return PRESET_BY_ID["generic_vkb"]


def make_simulated_device(model_id: str, suffix: str = "") -> DeviceInfo:
    """Create a virtual DeviceInfo from a catalog preset."""
    preset = PRESET_BY_ID.get(model_id, PRESET_BY_ID["generic_vkb"])
    pid = preset.product_ids[0] if preset.product_ids else 0xFFFF
    key = f"sim_{preset.model_id}{f'_{suffix}' if suffix else ''}"
    label = f"{preset.display_name}{f' #{suffix}' if suffix else ''}"
    return DeviceInfo(
        device_key=key,
        model_id=preset.model_id,
        display_name=label,
        vendor_id=VKB_VENDOR_ID,
        product_id=pid,
        serial=f"SIM-{preset.model_id.upper()}{suffix}",
        path=f"sim://{key}",
        simulated=True,
        leds=list(preset.leds),
    )


def default_dual_evo_devices() -> list[DeviceInfo]:
    """Default simulated setup matching dual Gladiator NXT EVO sticks."""
    return [
        make_simulated_device("gladiator_evo_l"),
        make_simulated_device("gladiator_evo_r"),
    ]


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Parse '#RRGGBB' safely into (r, g, b) ints 0..255."""
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if len(cleaned) != 6:
        return (0, 0, 0)
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return (0, 0, 0)


FIXED_COLOR_OPTIONS: dict[LedHardwareType, tuple[tuple[str, str], ...]] = {
    LedHardwareType.BICOLOR_RB: (("Red", "#FF2A2A"), ("Blue", "#2A8CFF")),
    LedHardwareType.MONO_RED: (("Red", "#FF2A2A"),),
    LedHardwareType.MONO_GREEN: (("Green", "#00E65A"),),
    LedHardwareType.MONO_BLUE: (("Blue", "#2A8CFF"),),
}


def allowed_colors_for_hardware(hw_type: LedHardwareType) -> tuple[tuple[str, str], ...] | None:
    """Return fixed (label, hex) options for LEDs without a full color picker, or None for free picker."""
    return FIXED_COLOR_OPTIONS.get(hw_type)


def quantize_color_for_hardware(hex_color: str, hw_type: LedHardwareType) -> str:
    """Map an arbitrary RGB hex color to the closest color the physical LED can display."""
    r, g, b = hex_to_rgb(hex_color)
    if max(r, g, b) < 20:
        return "#000000"

    if hw_type == LedHardwareType.MONO_RED:
        return "#FF2A2A"
    if hw_type == LedHardwareType.MONO_GREEN:
        return "#00E65A"
    if hw_type == LedHardwareType.MONO_BLUE:
        return "#2A8CFF"
    if hw_type == LedHardwareType.BICOLOR_RB:
        return "#FF2A2A" if r >= b else "#2A8CFF"
    if hw_type == LedHardwareType.BICOLOR_RG:
        # Red vs Green vs Amber blend
        if r > 110 and g > 110 and b < 140:
            return "#FFAA00"
        return "#FF2A2A" if r >= g else "#00E65A"
    return f"#{r:02X}{g:02X}{b:02X}"


def rgb_to_vkb_tuple(hex_color: str) -> tuple[int, int, int]:
    """Scale '#RRGGBB' into (r, g, b) integers in range 0..7 used by VKB LED structs."""
    r, g, b = hex_to_rgb(hex_color)
    return (
        max(0, min(7, round(r / 255 * 7))),
        max(0, min(7, round(g / 255 * 7))),
        max(0, min(7, round(b / 255 * 7))),
    )


def build_device_key(
    model_id: str,
    product_id: int,
    serial: str,
    path: str,
    existing_keys: Sequence[str],
) -> str:
    """Generate a stable, unique key that distinguishes identical dual sticks."""
    if serial and serial.strip():
        candidate = f"{model_id}_{serial.strip()}"
    else:
        # Use a short hash of the USB path so two identical EVO sticks stay distinct
        import hashlib

        short = hashlib.sha1(path.encode("utf-8", errors="ignore")).hexdigest()[:6] if path else "0"
        candidate = f"{model_id}_{product_id:04x}_{short}"

    if candidate not in existing_keys:
        return candidate
    idx = 2
    while f"{candidate}_{idx}" in existing_keys:
        idx += 1
    return f"{candidate}_{idx}"
