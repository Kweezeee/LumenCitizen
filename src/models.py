"""Core data models for LumenCitizen."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any


class LedHardwareType(str, Enum):
    MONO_RED = "mono_red"
    MONO_GREEN = "mono_green"
    MONO_BLUE = "mono_blue"
    BICOLOR_RB = "bicolor_rb"  # e.g. Gladiator NXT/EVO Base LED #0 (Red / Blue)
    BICOLOR_RG = "bicolor_rg"  # e.g. GNX SEM / THQ / FSM-GA indicator LEDs
    RGB = "rgb"  # e.g. Gladiator NXT/EVO Grip LED #10, STECS RGB


class LedMode(str, Enum):
    OFF = "off"
    SOLID = "solid"
    BLINK_SLOW = "blink_slow"
    BLINK_FAST = "blink_fast"
    BLINK_VERY_FAST = "blink_very_fast"
    PULSE = "pulse"


class LedColorMode(str, Enum):
    COLOR1 = "color1"
    COLOR2 = "color2"
    ALTERNATE = "alternate"


class Operator(str, Enum):
    EQ = "eq"
    NEQ = "neq"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    IS_TRUE = "is_true"
    IS_FALSE = "is_false"
    DEFAULT = "default"


@dataclass(frozen=True)
class LedSpec:
    """Metadata describing a physical LED on a VKB device."""

    led_id: int
    name: str
    hw_type: LedHardwareType
    group: str = "General"
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "led_id": self.led_id,
            "name": self.name,
            "hw_type": self.hw_type.value,
            "group": self.group,
            "description": self.description,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LedSpec":
        return cls(
            led_id=int(data["led_id"]),
            name=str(data.get("name", f"LED #{data['led_id']}")),
            hw_type=LedHardwareType(data.get("hw_type", LedHardwareType.RGB.value)),
            group=str(data.get("group", "Custom")),
            description=str(data.get("description", "")),
        )


@dataclass(frozen=True)
class LedState:
    """Desired runtime state for a single LED."""

    enabled: bool = False
    mode: LedMode = LedMode.OFF
    color1: str = "#00FF44"  # Hex RGB string
    color2: str = "#000000"  # Used when mode/color_mode alternates
    color_mode: LedColorMode = LedColorMode.COLOR1

    @classmethod
    def off(cls) -> "LedState":
        return cls(enabled=False, mode=LedMode.OFF, color1="#000000", color2="#000000")

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "mode": self.mode.value,
            "color1": self.color1,
            "color2": self.color2,
            "color_mode": self.color_mode.value,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LedState":
        return cls(
            enabled=bool(data.get("enabled", False)),
            mode=LedMode(data.get("mode", LedMode.OFF.value)),
            color1=str(data.get("color1", "#00FF44")),
            color2=str(data.get("color2", "#000000")),
            color_mode=LedColorMode(data.get("color_mode", LedColorMode.COLOR1.value)),
        )


@dataclass
class DeviceInfo:
    """A connected or simulated VKB HID device."""

    device_key: str  # Stable key used in bindings (e.g. "evo_right_1" or serial)
    model_id: str  # Matches catalog preset ID (e.g. "gladiator_evo_r")
    display_name: str
    vendor_id: int = 0x231D
    product_id: int = 0x0200
    serial: str = ""
    path: str = ""
    simulated: bool = False
    leds: list[LedSpec] = field(default_factory=list)

    def get_led(self, led_id: int) -> LedSpec | None:
        for spec in self.leds:
            if spec.led_id == led_id:
                return spec
        return None


@dataclass
class BindingRule:
    """A single condition -> LED state mapping inside a binding."""

    operator: Operator = Operator.EQ
    value: Any = None
    state: LedState = field(default_factory=LedState.off)
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "operator": self.operator.value,
            "value": self.value,
            "state": self.state.to_dict(),
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "BindingRule":
        return cls(
            operator=Operator(data.get("operator", Operator.EQ.value)),
            value=data.get("value"),
            state=LedState.from_dict(data.get("state", {})),
            label=str(data.get("label", "")),
        )


@dataclass
class LedBinding:
    """Binds a telemetry signal to a specific VKB device LED."""

    binding_id: str
    name: str
    device_key: str
    led_id: int
    signal_id: str
    enabled: bool = True
    priority: int = 10  # Higher priority wins if two bindings target the same LED
    rules: list[BindingRule] = field(default_factory=list)
    device_label: str = ""  # Informational label when device is unplugged

    def to_dict(self) -> dict[str, Any]:
        return {
            "binding_id": self.binding_id,
            "name": self.name,
            "device_key": self.device_key,
            "led_id": self.led_id,
            "signal_id": self.signal_id,
            "enabled": self.enabled,
            "priority": self.priority,
            "device_label": self.device_label,
            "rules": [r.to_dict() for r in self.rules],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LedBinding":
        return cls(
            binding_id=str(data["binding_id"]),
            name=str(data.get("name", "Binding")),
            device_key=str(data["device_key"]),
            led_id=int(data["led_id"]),
            signal_id=str(data["signal_id"]),
            enabled=bool(data.get("enabled", True)),
            priority=int(data.get("priority", 10)),
            device_label=str(data.get("device_label", "")),
            rules=[BindingRule.from_dict(r) for r in data.get("rules", [])],
        )


@dataclass
class Profile:
    """A saved collection of LED bindings and custom per-device LED definitions."""

    name: str
    description: str = ""
    bindings: list[LedBinding] = field(default_factory=list)
    custom_leds: dict[str, list[LedSpec]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "name": self.name,
            "description": self.description,
            "bindings": [b.to_dict() for b in self.bindings],
            "custom_leds": {
                k: [spec.to_dict() for spec in v]
                for k, v in self.custom_leds.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Profile":
        custom_leds: dict[str, list[LedSpec]] = {}
        for dev_key, raw_list in data.get("custom_leds", {}).items():
            custom_leds[str(dev_key)] = [LedSpec.from_dict(item) for item in raw_list]
        return cls(
            name=str(data.get("name", "Default")),
            description=str(data.get("description", "")),
            bindings=[LedBinding.from_dict(b) for b in data.get("bindings", [])],
            custom_leds=custom_leds,
        )


@dataclass
class HomeAssistantMapping:
    """Maps a telemetry signal condition to a Home Assistant light or scene action."""

    signal_id: str
    match: Any = "*"  # Exact value (str/bool/num), threshold ("<0.35"), or "*"/"default"
    name: str = ""
    enabled: bool = True
    service: str = "light.turn_on"  # "light.turn_on", "light.turn_off", "scene.turn_on"
    rgb_color: list[int] | None = None  # [r, g, b] 0..255
    brightness_pct: int | None = None  # 0..100
    transition: float | None = None  # seconds
    scene: str = ""  # scene.entity_id (must carry configured HA label)
    priority: int = 10

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "signal_id": self.signal_id,
            "match": self.match,
            "name": self.name,
            "enabled": self.enabled,
            "service": self.service,
            "priority": self.priority,
        }
        if self.rgb_color is not None:
            data["rgb_color"] = [int(c) for c in self.rgb_color[:3]]
        if self.brightness_pct is not None:
            data["brightness_pct"] = max(0, min(100, int(self.brightness_pct)))
        if self.transition is not None:
            data["transition"] = float(self.transition)
        if self.scene:
            data["scene"] = self.scene
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HomeAssistantMapping":
        raw_rgb = data.get("rgb_color")
        rgb: list[int] | None = None
        if isinstance(raw_rgb, (list, tuple)) and len(raw_rgb) >= 3:
            rgb = [max(0, min(255, int(c))) for c in raw_rgb[:3]]
        raw_bri = data.get("brightness_pct")
        bri = max(0, min(100, int(raw_bri))) if raw_bri is not None else None
        raw_trans = data.get("transition")
        trans = float(raw_trans) if raw_trans is not None else None
        scene = str(data.get("scene") or "").strip()
        service = str(data.get("service") or "").strip()
        if not service:
            service = "scene.turn_on" if scene else "light.turn_on"
        return cls(
            signal_id=str(data.get("signal_id", "")),
            match=data.get("match", "*"),
            name=str(data.get("name", "")),
            enabled=bool(data.get("enabled", True)),
            service=service,
            rgb_color=rgb,
            brightness_pct=bri,
            transition=trans,
            scene=scene,
            priority=int(data.get("priority", 10)),
        )


def default_home_assistant_mappings() -> list[HomeAssistantMapping]:
    """Default telemetry-to-Home-Assistant mappings covering key Star Citizen states."""
    return [
        HomeAssistantMapping(
            signal_id="flight.gear",
            match="DEPLOYED",
            name="Landing Gear Down",
            service="light.turn_on",
            rgb_color=[0, 230, 90],
            brightness_pct=65,
            transition=0.8,
            priority=20,
        ),
        HomeAssistantMapping(
            signal_id="flight.gear",
            match="DEPLOYING",
            name="Landing Gear Deploying",
            service="light.turn_on",
            rgb_color=[255, 170, 0],
            brightness_pct=70,
            transition=0.3,
            priority=20,
        ),
        HomeAssistantMapping(
            signal_id="flight.gear",
            match="RETRACTING",
            name="Landing Gear Retracting",
            service="light.turn_on",
            rgb_color=[255, 170, 0],
            brightness_pct=55,
            transition=0.3,
            priority=20,
        ),
        HomeAssistantMapping(
            signal_id="flight.gear",
            match="RETRACTED",
            name="Landing Gear Up",
            service="light.turn_on",
            rgb_color=[30, 120, 255],
            brightness_pct=45,
            transition=1.0,
            priority=20,
        ),
        HomeAssistantMapping(
            signal_id="vehicle.master_mode",
            match="SCM",
            name="Master Mode — SCM",
            service="light.turn_on",
            rgb_color=[255, 50, 40],
            brightness_pct=55,
            transition=0.6,
            priority=10,
        ),
        HomeAssistantMapping(
            signal_id="vehicle.master_mode",
            match="NAVIGATION",
            name="Master Mode — NAV / Quantum",
            service="light.turn_on",
            rgb_color=[0, 190, 255],
            brightness_pct=70,
            transition=0.8,
            priority=10,
        ),
        HomeAssistantMapping(
            signal_id="vehicle.master_mode",
            match="STEALTH",
            name="Master Mode — Stealth",
            service="light.turn_on",
            rgb_color=[140, 30, 255],
            brightness_pct=20,
            transition=1.2,
            priority=10,
        ),
        HomeAssistantMapping(
            signal_id="ifcs.coupled",
            match=False,
            name="Alert — Decoupled Flight",
            service="light.turn_on",
            rgb_color=[255, 120, 0],
            brightness_pct=75,
            transition=0.3,
            priority=25,
        ),
        HomeAssistantMapping(
            signal_id="vehicle.health",
            match="<0.35",
            name="Alert — Critical Hull Health",
            service="light.turn_on",
            rgb_color=[255, 0, 0],
            brightness_pct=100,
            transition=0.2,
            priority=50,
        ),
        HomeAssistantMapping(
            signal_id="power.powerplants",
            match=False,
            name="Ship Power Off",
            service="light.turn_off",
            transition=1.5,
            priority=30,
        ),
        HomeAssistantMapping(
            signal_id="power.powerplants",
            match=True,
            name="Ship Power On",
            service="light.turn_on",
            rgb_color=[200, 225, 255],
            brightness_pct=50,
            transition=1.2,
            priority=15,
        ),
        HomeAssistantMapping(
            signal_id="vehicle.lights_enabled",
            match=True,
            name="Ship Exterior Lights On",
            service="light.turn_on",
            rgb_color=[248, 250, 252],
            brightness_pct=85,
            transition=0.5,
            priority=8,
        ),
    ]


@dataclass
class HomeAssistantConfig:
    """Home Assistant integration settings stored inside config.local.json."""

    enabled: bool = True
    url: str = "http://homeassistant.local:8123"
    token: str = ""
    label: str = "Star Citizen"
    timeout_seconds: float = 4.0
    mappings: list[HomeAssistantMapping] = field(default_factory=default_home_assistant_mappings)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "url": self.url,
            "token": self.token,
            "label": self.label,
            "timeout_seconds": self.timeout_seconds,
            "mappings": [m.to_dict() for m in self.mappings],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HomeAssistantConfig":
        raw_mappings = data.get("mappings")
        if isinstance(raw_mappings, list):
            mappings = [HomeAssistantMapping.from_dict(m) for m in raw_mappings]
        else:
            mappings = default_home_assistant_mappings()
        try:
            timeout = max(0.5, min(30.0, float(data.get("timeout_seconds", 4.0))))
        except (TypeError, ValueError):
            timeout = 4.0
        return cls(
            enabled=bool(data.get("enabled", True)),
            url=str(data.get("url", "http://homeassistant.local:8123")).strip(),
            token=str(data.get("token", "")).strip(),
            label=str(data.get("label", "Star Citizen")).strip() or "Star Citizen",
            timeout_seconds=timeout,
            mappings=mappings,
        )


@dataclass
class AppSettings:
    """Persistent application configuration."""

    sc_host: str = "127.0.0.1"
    sc_port: int = 2942
    sc_passphrase: str = ""
    simulate_telemetry: bool = False
    simulate_hardware: bool = False
    update_rate_hz: int = 10
    restore_leds_on_exit: bool = True
    active_profile: str = "Default Dual EVO"
    minimize_to_tray: bool = True
    home_assistant: HomeAssistantConfig = field(default_factory=HomeAssistantConfig)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["home_assistant"] = self.home_assistant.to_dict()
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppSettings":
        raw_ha = data.get("home_assistant")
        ha_cfg = HomeAssistantConfig.from_dict(raw_ha) if isinstance(raw_ha, dict) else HomeAssistantConfig()
        return cls(
            sc_host=str(data.get("sc_host", "127.0.0.1")),
            sc_port=int(data.get("sc_port", 2942)),
            sc_passphrase=str(data.get("sc_passphrase", "")),
            simulate_telemetry=bool(data.get("simulate_telemetry", False)),
            simulate_hardware=bool(data.get("simulate_hardware", False)),
            update_rate_hz=max(1, min(30, int(data.get("update_rate_hz", 10)))),
            restore_leds_on_exit=bool(data.get("restore_leds_on_exit", True)),
            active_profile=str(data.get("active_profile", "Default Dual EVO")),
            minimize_to_tray=bool(data.get("minimize_to_tray", True)),
            home_assistant=ha_cfg,
        )
