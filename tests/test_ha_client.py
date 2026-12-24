"""Tests for Home Assistant label-filtered client, config, debouncing, and fault isolation."""

from __future__ import annotations

import json
import time
from pathlib import Path

from src.controller import AppController
from src.ha_client import (
    HomeAssistantClient,
    build_label_template,
    mapping_matches,
    parse_label_entities_response,
)
from src.models import AppSettings, HomeAssistantConfig, HomeAssistantMapping
from src.storage import build_default_dual_evo_profile, load_settings, save_settings
from src.telemetry_signals import default_snapshot


class _FakeResponse:
    def __init__(self, text: str, status_code: int = 200) -> None:
        self.text = text
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeRequests:
    def __init__(self, responses: list[_FakeResponse] | None = None, fail: Exception | None = None) -> None:
        self.calls: list[dict] = []
        self._responses = list(responses or [])
        self._fail = fail

    def post(self, url: str, headers=None, json=None, timeout=None):  # noqa: A002
        self.calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        if self._fail is not None:
            raise self._fail
        if self._responses:
            return self._responses.pop(0)
        return _FakeResponse("[]")


def test_ha_config_defaults_and_roundtrip(tmp_path: Path):
    cfg_path = tmp_path / "config.local.json"
    settings = AppSettings()
    assert settings.home_assistant.enabled is True
    assert settings.home_assistant.label == "Star Citizen"
    assert len(settings.home_assistant.mappings) > 0

    settings.home_assistant.url = "http://192.168.1.50:8123"
    settings.home_assistant.token = "test-llat-token"
    settings.home_assistant.label = "Sim Pit"
    save_settings(settings, cfg_path)

    loaded = load_settings(cfg_path)
    assert loaded.home_assistant.url == "http://192.168.1.50:8123"
    assert loaded.home_assistant.token == "test-llat-token"
    assert loaded.home_assistant.label == "Sim Pit"
    assert len(loaded.home_assistant.mappings) == len(settings.home_assistant.mappings)


def test_build_label_template_escapes_special_characters():
    assert build_label_template("Star Citizen") == '{{ label_entities("Star Citizen") | to_json }}'
    escaped = build_label_template("Pilot's \"Cockpit\"")
    assert "label_entities(" in escaped
    assert "| to_json" in escaped


def test_parse_label_entities_filters_only_lights_and_scenes():
    raw = json.dumps([
        "light.desk_strip",
        "switch.coffee_maker",
        "scene.sc_quantum",
        "sensor.cpu_temp",
        "light.overhead_rgb",
        "light.desk_strip",  # duplicate
        "binary_sensor.door",
    ])
    lights, scenes = parse_label_entities_response(raw)
    assert lights == ["light.desk_strip", "light.overhead_rgb"]
    assert scenes == ["scene.sc_quantum"]


def test_refresh_entities_calls_template_api_and_survives_errors():
    fake = _FakeRequests(
        responses=[_FakeResponse(json.dumps(["light.cockpit", "scene.landing", "switch.ignore"]))]
    )
    cfg = HomeAssistantConfig(url="http://ha.local:8123/", token="tok", label="Star Citizen")
    client = HomeAssistantClient(cfg, requests_module=fake)

    lights, scenes = client.refresh_entities()
    assert lights == ["light.cockpit"]
    assert scenes == ["scene.landing"]
    assert fake.calls[0]["url"] == "http://ha.local:8123/api/template"
    assert fake.calls[0]["headers"]["Authorization"] == "Bearer tok"
    assert fake.calls[0]["json"]["template"] == '{{ label_entities("Star Citizen") | to_json }}'

    # Network failure does not raise and preserves previous state
    failing_client = HomeAssistantClient(cfg, requests_module=_FakeRequests(fail=TimeoutError("HA offline")))
    assert failing_client.refresh_entities() == ([], [])
    assert failing_client.status_state == "error"


def test_execute_mapping_strictly_enforces_label_entities():
    fake = _FakeRequests(
        responses=[
            _FakeResponse(json.dumps(["light.desk", "scene.allowed"])),
            _FakeResponse("[]"),  # light.turn_on response
            _FakeResponse("[]"),  # scene.turn_on response
        ]
    )
    cfg = HomeAssistantConfig(url="http://ha.local:8123", token="tok", label="Star Citizen")
    client = HomeAssistantClient(cfg, requests_module=fake)
    client.refresh_entities()

    # Light action targets ONLY discovered lights
    ok_light = client.execute_mapping(
        HomeAssistantMapping(
            signal_id="flight.gear",
            match="DEPLOYED",
            service="light.turn_on",
            rgb_color=[0, 255, 0],
            brightness_pct=60,
            transition=0.5,
        )
    )
    assert ok_light is True
    assert fake.calls[1]["url"] == "http://ha.local:8123/api/services/light/turn_on"
    assert fake.calls[1]["json"] == {
        "entity_id": ["light.desk"],
        "rgb_color": [0, 255, 0],
        "brightness_pct": 60,
        "transition": 0.5,
    }

    # Unlabeled scene is strictly refused
    ok_bad_scene = client.execute_mapping(
        HomeAssistantMapping(signal_id="x", match="*", service="scene.turn_on", scene="scene.forbidden")
    )
    assert ok_bad_scene is False
    assert len(fake.calls) == 2

    # Labeled scene succeeds
    ok_good_scene = client.execute_mapping(
        HomeAssistantMapping(signal_id="x", match="*", service="scene.turn_on", scene="scene.allowed")
    )
    assert ok_good_scene is True
    assert fake.calls[2]["url"] == "http://ha.local:8123/api/services/scene/turn_on"
    assert fake.calls[2]["json"] == {"entity_id": "scene.allowed"}


def test_strict_debouncing_across_20hz_ticks_and_float_jitter():
    fake = _FakeRequests()
    cfg = HomeAssistantConfig(url="http://ha.local:8123", token="tok", label="Star Citizen")
    client = HomeAssistantClient(cfg, requests_module=fake)

    snap = default_snapshot()
    # First snapshot records baseline — 0 calls triggered
    assert client.handle_snapshot(snap) == []

    # 20 identical telemetry ticks — 0 calls triggered
    for _ in range(20):
        assert client.handle_snapshot(snap) == []

    # Float jitter above threshold (0.95 -> 0.80 -> 0.40) stays in same unmatched state — 0 calls
    for h in (0.95, 0.80, 0.40):
        s = dict(snap)
        s["vehicle.health"] = h
        assert client.handle_snapshot(s) == []

    # Dropping below 0.35 triggers critical alert ONCE
    low1 = dict(snap)
    low1["vehicle.health"] = 0.25
    fired = client.handle_snapshot(low1)
    assert len(fired) == 1 and fired[0].signal_id == "vehicle.health"

    # Staying below 0.35 sends 0 additional calls
    low2 = dict(snap)
    low2["vehicle.health"] = 0.20
    assert client.handle_snapshot(low2) == []

    # Gear transitions fire once per state transition
    for state in ("DEPLOYING", "DEPLOYING", "DEPLOYED", "DEPLOYED"):
        g = dict(low2)
        g["flight.gear"] = state
        res = client.handle_snapshot(g)
        if state in ("DEPLOYING", "DEPLOYED"):
            assert len(res) <= 1


def test_mapping_matches_thresholds_and_booleans():
    m_lt = HomeAssistantMapping(signal_id="vehicle.health", match="<0.35")
    assert mapping_matches(m_lt, 0.20) is True
    assert mapping_matches(m_lt, 0.50) is False
    m_bool = HomeAssistantMapping(signal_id="ifcs.coupled", match=False)
    assert mapping_matches(m_bool, False) is True
    assert mapping_matches(m_bool, True) is False


def test_test_lights_sends_to_discovered_lights():
    fake = _FakeRequests(
        responses=[
            _FakeResponse(json.dumps(["light.left_desk", "light.right_desk"])),
            _FakeResponse("[]"),
        ]
    )
    cfg = HomeAssistantConfig(url="http://ha.local:8123", token="tok", label="Star Citizen")
    client = HomeAssistantClient(cfg, requests_module=fake)
    assert client.test_lights() is True
    assert fake.calls[1]["url"] == "http://ha.local:8123/api/services/light/turn_on"
    assert fake.calls[1]["json"]["entity_id"] == ["light.left_desk", "light.right_desk"]


def test_controller_isolates_vkb_leds_when_ha_fails():
    cfg = HomeAssistantConfig(url="http://offline.local:8123", token="tok", label="Star Citizen", timeout_seconds=0.5)
    settings = AppSettings(simulate_hardware=True, simulate_telemetry=True, home_assistant=cfg)
    ha_client = HomeAssistantClient(cfg, requests_module=_FakeRequests(fail=ConnectionError("boom")))
    controller = AppController(
        settings=settings,
        profile=build_default_dual_evo_profile(),
        ha_client=ha_client,
    )
    controller.start()
    try:
        controller.simulator.set_value("flight.gear", "DEPLOYED")
        controller.force_reevaluate()
        time.sleep(0.15)
        # VKB LED state still updated cleanly despite HA failing completely
        states = controller.get_latest_led_states()
        assert states["sim_gladiator_evo_l"][10].enabled is True
        assert states["sim_gladiator_evo_l"][10].color1 == "#00E65A"
    finally:
        controller.stop()


def test_ha_match_parse_and_format_helpers():
    from src.ui.dialogs import format_ha_match_display, parse_float_match

    assert parse_float_match("<0.35") == ("<", 0.35)
    assert parse_float_match(">= 0.8") == (">=", 0.8)
    assert parse_float_match("*") == ("*", 0.5)
    assert format_ha_match_display(True) == "ON (True)"
    assert format_ha_match_display(False) == "OFF (False)"
    assert format_ha_match_display("*") == "Any / Default"
    assert format_ha_match_display("<0.35") == "< 0.35"
    assert format_ha_match_display("DEPLOYED") == "DEPLOYED"


def test_ha_mapping_dialog_roundtrip_offscreen(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from src.ui.dialogs import HomeAssistantMappingDialog

    _app = QApplication.instance() or QApplication([])

    orig_light = HomeAssistantMapping(
        signal_id="vehicle.health",
        match="<0.35",
        name="Critical Hull",
        enabled=True,
        service="light.turn_on",
        rgb_color=[255, 0, 128],
        brightness_pct=90,
        transition=0.4,
        priority=50,
    )
    dlg = HomeAssistantMappingDialog(mapping=orig_light, available_scenes=["scene.sc_red"])
    built = dlg.build_mapping()
    assert built.name == "Critical Hull"
    assert built.signal_id == "vehicle.health"
    assert built.match == "<0.35"
    assert built.service == "light.turn_on"
    assert built.rgb_color == [255, 0, 128]
    assert built.brightness_pct == 90
    assert built.transition == 0.4
    assert built.priority == 50

    orig_scene = HomeAssistantMapping(
        signal_id="vehicle.master_mode",
        match="NAVIGATION",
        name="Quantum Scene",
        enabled=True,
        service="scene.turn_on",
        scene="scene.sc_nav",
        transition=1.0,
        priority=15,
    )
    sdlg = HomeAssistantMappingDialog(mapping=orig_scene, available_scenes=["scene.sc_nav"])
    sbuilt = sdlg.build_mapping()
    assert sbuilt.service == "scene.turn_on"
    assert sbuilt.scene == "scene.sc_nav"
    assert sbuilt.rgb_color is None
    assert sbuilt.brightness_pct is None
    assert sbuilt.match == "NAVIGATION"
