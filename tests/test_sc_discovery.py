"""Tests for zero-setup Star Citizen install, passphrase, and user.cfg discovery."""

from __future__ import annotations

from pathlib import Path

from src.sc_discovery import (
    detect_sc_telemetry_info,
    discover_passphrase,
    enable_telemetry_in_user_cfg,
    find_star_citizen_installs,
    inspect_channel_dir,
    read_attributes_xml_telemetry,
    read_user_cfg_telemetry,
)


def _make_fake_sc_channel(root: Path, channel: str = "LIVE", passphrase: str = "", cfg_text: str = "") -> Path:
    ch_dir = root / "StarCitizen" / channel
    profiles = ch_dir / "USER" / "Client" / "0" / "Profiles" / "default"
    profiles.mkdir(parents=True, exist_ok=True)
    if passphrase is not None:
        attr_xml = profiles / "attributes.xml"
        attr_xml.write_text(
            f'<Attributes Version="31">\n'
            f'  <Attr name="GameTelemetryEnabled" value="1" />\n'
            f'  <Attr name="GameTelemetryPassphrase" value="{passphrase}" />\n'
            f'</Attributes>\n',
            encoding="utf-8",
        )
    if cfg_text:
        (ch_dir / "user.cfg").write_text(cfg_text, encoding="utf-8")
    return ch_dir


def test_read_attributes_xml_telemetry(tmp_path: Path):
    attr_path = tmp_path / "attributes.xml"
    attr_path.write_text(
        '<Attributes Version="31">'
        '<Attr name="GameTelemetryEnabled" value="1"/>'
        '<Attr name="GameTelemetryPassphrase" value="abc-123-secret"/>'
        '</Attributes>',
        encoding="utf-8",
    )
    enabled, passphrase = read_attributes_xml_telemetry(attr_path)
    assert enabled is True
    assert passphrase == "abc-123-secret"


def test_read_user_cfg_telemetry_handles_comments_and_quotes(tmp_path: Path):
    cfg = tmp_path / "user.cfg"
    cfg.write_text(
        "; user settings\n"
        "r_VSync = 0\n"
        "# server.game.telemetry.enabled = 0\n"
        "server.game.telemetry.enabled = 1 ; enable api\n"
        'server.game.telemetry.passphrase = "my-pass-42"\n',
        encoding="utf-8",
    )
    enabled, passphrase = read_user_cfg_telemetry(cfg)
    assert enabled is True
    assert passphrase == "my-pass-42"


def test_enable_telemetry_in_user_cfg_creates_and_updates_without_clobbering(tmp_path: Path):
    ch_dir = tmp_path / "LIVE"
    ch_dir.mkdir()

    # Creating from scratch
    cfg_path = enable_telemetry_in_user_cfg(ch_dir)
    assert cfg_path.is_file()
    enabled, _ = read_user_cfg_telemetry(cfg_path)
    assert enabled is True

    # Updating existing disabled line preserves unrelated settings
    cfg_path.write_text("r_VSync = 0\nserver.game.telemetry.enabled = 0\ncon_restricted = 0\n", encoding="utf-8")
    enable_telemetry_in_user_cfg(ch_dir)
    updated = cfg_path.read_text(encoding="utf-8")
    assert "r_VSync = 0" in updated
    assert "con_restricted = 0" in updated
    assert "server.game.telemetry.enabled = 1" in updated
    assert "server.game.telemetry.enabled = 0" not in updated


def test_detect_and_discover_passphrase_from_rsi_launcher_log(tmp_path: Path):
    live_dir = _make_fake_sc_channel(tmp_path, "LIVE", passphrase="live-auto-key")
    _make_fake_sc_channel(tmp_path, "PTU", passphrase="ptu-auto-key")

    appdata = tmp_path / "AppData" / "Roaming"
    log_dir = appdata / "rsilauncher" / "logs"
    log_dir.mkdir(parents=True)
    (log_dir / "log.log").write_text(
        f'Launching "{live_dir}\\Bin64\\StarCitizen.exe"\n',
        encoding="utf-8",
    )

    installs = find_star_citizen_installs(extra_roots=[tmp_path / "StarCitizen" / "PTU"], appdata_dir=appdata)
    assert installs[0].resolve() == live_dir.resolve()

    info = detect_sc_telemetry_info(extra_roots=[live_dir], appdata_dir=appdata)
    assert info is not None
    assert info.channel_name == "LIVE"
    assert info.passphrase == "live-auto-key"
    assert info.passphrase_source == "attributes.xml"
    assert discover_passphrase(extra_roots=[live_dir], appdata_dir=appdata) == "live-auto-key"


def test_inspect_channel_prefers_user_cfg_passphrase_override(tmp_path: Path):
    live_dir = _make_fake_sc_channel(
        tmp_path,
        "LIVE",
        passphrase="attr-key",
        cfg_text="server.game.telemetry.enabled = 1\nserver.game.telemetry.passphrase = cfg-override\n",
    )
    info = inspect_channel_dir(live_dir)
    assert info.telemetry_enabled_in_cfg is True
    assert info.passphrase == "cfg-override"
    assert info.passphrase_source == "user.cfg"
