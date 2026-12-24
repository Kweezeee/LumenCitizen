"""Tests for telemetry snapshot extraction and simulator behavior."""

from types import SimpleNamespace

from src.sc_telemetry import TelemetrySimulator, extract_snapshot_from_response


def test_extract_snapshot_from_vehicle_response():
    fake_resp = SimpleNamespace(
        vehicle=SimpleNamespace(
            state=SimpleNamespace(
                name="RSI Constellation Taurus",
                lights_enabled=True,
                health=0.72,
                master_mode=SimpleNamespace(mode="NAVIGATION"),
                power=SimpleNamespace(
                    powerplants=True,
                    engines=True,
                    weapons=False,
                    coolers=True,
                    life_support=True,
                ),
                flight=SimpleNamespace(
                    state=SimpleNamespace(
                        is_landed=False,
                        gear="VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED",
                        vtol="VEHICLE_COMPONENT_DEPLOYMENT_STATE_RETRACTED",
                    ),
                    settings=SimpleNamespace(
                        ifcs_coupled=SimpleNamespace(active=False),
                        ifcs_cruise_mode=SimpleNamespace(active=True),
                        ifcs_speed_limiter=SimpleNamespace(active=True),
                    ),
                ),
            )
        ),
        weapons=SimpleNamespace(
            settings=SimpleNamespace(gimbals_locked=True, staggered_fire=False)
        ),
    )

    snap = extract_snapshot_from_response(fake_resp)
    assert snap["vehicle.in_vehicle"] is True
    assert snap["vehicle.name"] == "RSI Constellation Taurus"
    assert snap["vehicle.lights_enabled"] is True
    assert snap["vehicle.health"] == 0.72
    assert snap["vehicle.master_mode"] == "NAVIGATION"
    assert snap["flight.gear"] == "DEPLOYED"
    assert snap["flight.vtol"] == "RETRACTED"
    assert snap["ifcs.coupled"] is False
    assert snap["ifcs.cruise_mode"] is True
    assert snap["power.weapons"] is False
    assert snap["weapons.gimbals_locked"] is True


def test_extract_snapshot_handles_missing_vehicle_safely():
    snap = extract_snapshot_from_response(SimpleNamespace())
    assert snap["vehicle.in_vehicle"] is False
    assert snap["flight.gear"] == "RETRACTED"


def test_simulator_toggle_transitions_immediately_to_deploying():
    received = []
    sim = TelemetrySimulator(on_snapshot=received.append)
    sim.toggle_deployment("flight.gear", transition_seconds=5.0)
    assert received[-1]["flight.gear"] == "DEPLOYING"
    sim.toggle_deployment("flight.gear", transition_seconds=5.0)
    assert received[-1]["flight.gear"] == "RETRACTING"


def test_builtin_compiled_proto_stubs_load_and_handle_optional_health():
    from src.sc_telemetry import detect_compiled_proto_modules

    pb2, grpc_mod, msg = detect_compiled_proto_modules()
    assert pb2 is not None and grpc_mod is not None, msg
    assert hasattr(pb2, "TelemetryStreamRequest")
    assert hasattr(grpc_mod, "GameTelemetryServiceStub")

    # Build a real protobuf message WITHOUT optional health set — must NOT read as 0.0!
    resp = pb2.TelemetryStreamResponse()
    resp.vehicle.state.name = "Aegis Gladius"
    resp.vehicle.state.lights_enabled = True
    resp.vehicle.state.master_mode.mode = 1  # NAVIGATION
    resp.vehicle.state.flight.state.gear = 3  # DEPLOYED
    resp.vehicle.state.flight.settings.ifcs_coupled.active = False

    snap = extract_snapshot_from_response(resp)
    assert snap["vehicle.in_vehicle"] is True
    assert snap["vehicle.name"] == "Aegis Gladius"
    assert snap["vehicle.lights_enabled"] is True
    assert snap["vehicle.health"] == 1.0  # Unset optional field keeps default, not 0.0
    assert snap["vehicle.master_mode"] == "NAVIGATION"
    assert snap["flight.gear"] == "DEPLOYED"
    assert snap["ifcs.coupled"] is False
