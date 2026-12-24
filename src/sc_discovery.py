"""Zero-setup Star Citizen install, user.cfg, and telemetry passphrase discovery."""

from __future__ import annotations

import logging
import os
import re
import string
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

SC_CHANNELS: tuple[str, ...] = ("LIVE", "PTU", "EPTU", "HOTFIX", "TECH-PREVIEW")

_CHANNEL_PATH_RE = re.compile(
    r"([A-Za-z]:[\\/][^\"'\r\n<>|]*?StarCitizen[\\/](LIVE|PTU|EPTU|HOTFIX|TECH-PREVIEW))",
    re.IGNORECASE,
)
_CFG_LINE_RE = re.compile(r"^\s*([A-Za-z0-9_.]+)\s*=\s*(.*?)\s*$")


@dataclass(frozen=True)
class StarCitizenInstallInfo:
    """Detected Star Citizen channel directory and telemetry configuration status."""

    channel_name: str
    channel_dir: Path
    user_cfg_path: Path
    attributes_xml_path: Path | None
    telemetry_enabled_in_cfg: bool | None
    telemetry_enabled_in_attrs: bool | None
    passphrase: str
    passphrase_source: str  # "user.cfg", "attributes.xml", or ""

    @property
    def telemetry_configured(self) -> bool:
        return bool(self.telemetry_enabled_in_cfg is True or self.telemetry_enabled_in_attrs is True)


def _looks_like_sc_channel(path: Path) -> bool:
    try:
        if not path.is_dir():
            return False
        markers = (
            path / "Data.p4k",
            path / "Bin64" / "StarCitizen.exe",
            path / "USER",
            path / "user.cfg",
            path / "USER.cfg",
        )
        return any(m.exists() for m in markers)
    except OSError:
        return False


def _parse_paths_from_rsi_launcher_logs(appdata_dir: Path | None = None) -> list[Path]:
    """Extract StarCitizen/<CHANNEL> install paths from RSI Launcher logs."""
    found: list[Path] = []
    base = appdata_dir
    if base is None:
        raw = os.environ.get("APPDATA", "")
        if not raw:
            return found
        base = Path(raw)

    log_candidates = [
        base / "rsilauncher" / "logs" / "log.log",
        base / "rsilauncher" / "log.log",
    ]
    for log_file in log_candidates:
        if not log_file.is_file():
            continue
        try:
            text = log_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in _CHANNEL_PATH_RE.finditer(text):
            raw_path = match.group(1).replace("\\\\", "\\").rstrip("\\/")
            found.append(Path(raw_path))
    return found


def find_star_citizen_installs(
    extra_roots: list[Path] | None = None,
    appdata_dir: Path | None = None,
) -> list[Path]:
    """Discover installed Star Citizen channel directories (LIVE preferred first)."""
    candidates: list[Path] = []
    if extra_roots:
        candidates.extend(extra_roots)
    candidates.extend(_parse_paths_from_rsi_launcher_logs(appdata_dir=appdata_dir))

    if os.name == "nt":
        relative_bases = (
            Path("Program Files") / "Roberts Space Industries" / "StarCitizen",
            Path("Roberts Space Industries") / "StarCitizen",
            Path("Games") / "Roberts Space Industries" / "StarCitizen",
            Path("Games") / "StarCitizen",
            Path("StarCitizen"),
        )
        for letter in string.ascii_uppercase:
            drive = Path(f"{letter}:\\")
            try:
                if not drive.exists():
                    continue
            except OSError:
                continue
            for rel in relative_bases:
                sc_root = drive / rel
                try:
                    if not sc_root.is_dir():
                        continue
                except OSError:
                    continue
                for ch in SC_CHANNELS:
                    candidates.append(sc_root / ch)

    seen: set[str] = set()
    unique: list[Path] = []
    for path in candidates:
        try:
            norm = os.path.normcase(str(path.resolve()))
        except OSError:
            norm = os.path.normcase(str(path))
        if norm in seen:
            continue
        seen.add(norm)
        if _looks_like_sc_channel(path):
            unique.append(path)

    def _sort_key(p: Path) -> tuple[int, float]:
        name_upper = p.name.upper()
        try:
            ch_rank = SC_CHANNELS.index(name_upper)
        except ValueError:
            ch_rank = len(SC_CHANNELS)
        attr_path = find_attributes_xml(p)
        mtime = attr_path.stat().st_mtime if (attr_path and attr_path.exists()) else 0.0
        return (ch_rank, -mtime)

    unique.sort(key=_sort_key)
    return unique


def find_attributes_xml(channel_dir: Path) -> Path | None:
    """Find the most relevant USER/Client/0/Profiles/<profile>/attributes.xml file."""
    profiles_dir = channel_dir / "USER" / "Client" / "0" / "Profiles"
    if not profiles_dir.is_dir():
        return None

    default_attr = profiles_dir / "default" / "attributes.xml"
    if default_attr.is_file():
        return default_attr

    candidates = sorted(
        profiles_dir.glob("*/attributes.xml"),
        key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
        reverse=True,
    )
    return candidates[0] if candidates else None


def read_attributes_xml_telemetry(attributes_path: Path) -> tuple[bool | None, str]:
    """Read (GameTelemetryEnabled, GameTelemetryPassphrase) from Star Citizen attributes.xml."""
    if not attributes_path.is_file():
        return None, ""
    try:
        tree = ET.parse(attributes_path)
        root = tree.getroot()
    except Exception as exc:
        logger.debug("Could not parse %s: %s", attributes_path, exc)
        return None, ""

    enabled: bool | None = None
    passphrase = ""
    for elem in root.iter():
        if elem.tag.lower() != "attr":
            continue
        name = (elem.attrib.get("name") or "").strip().lower()
        val = (elem.attrib.get("value") or "").strip()
        if name == "gametelemetrypassphrase" and val:
            passphrase = val
        elif name == "gametelemetryenabled":
            if val.lower() in ("1", "true", "yes", "on"):
                enabled = True
            elif val.lower() in ("0", "false", "no", "off"):
                enabled = False
    return enabled, passphrase


def resolve_user_cfg_path(channel_dir: Path) -> Path:
    """Return existing user.cfg/USER.cfg path, or default lowercase user.cfg path."""
    for name in ("user.cfg", "USER.cfg"):
        candidate = channel_dir / name
        if candidate.is_file():
            return candidate
    return channel_dir / "user.cfg"


def read_user_cfg_telemetry(user_cfg_path: Path) -> tuple[bool | None, str]:
    """Read (server.game.telemetry.enabled, server.game.telemetry.passphrase) from user.cfg."""
    if not user_cfg_path.is_file():
        return None, ""
    try:
        text = user_cfg_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None, ""

    enabled: bool | None = None
    passphrase = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith((";", "#", "--")):
            continue
        # Strip trailing inline comment if not inside passphrase
        match = _CFG_LINE_RE.match(stripped)
        if not match:
            continue
        key = match.group(1).strip().lower()
        raw_val = match.group(2).strip()
        if key == "server.game.telemetry.enabled":
            val = raw_val.split(";")[0].split("#")[0].strip().lower()
            if val in ("1", "true", "yes", "on"):
                enabled = True
            elif val in ("0", "false", "no", "off"):
                enabled = False
        elif key == "server.game.telemetry.passphrase":
            passphrase = raw_val.strip().strip('"').strip("'")
    return enabled, passphrase


def inspect_channel_dir(channel_dir: Path) -> StarCitizenInstallInfo:
    """Inspect a Star Citizen channel directory for telemetry settings and passphrase."""
    cfg_path = resolve_user_cfg_path(channel_dir)
    cfg_enabled, cfg_passphrase = read_user_cfg_telemetry(cfg_path)
    attr_path = find_attributes_xml(channel_dir)
    attr_enabled, attr_passphrase = (
        read_attributes_xml_telemetry(attr_path) if attr_path is not None else (None, "")
    )

    if cfg_passphrase:
        passphrase = cfg_passphrase
        source = "user.cfg"
    elif attr_passphrase:
        passphrase = attr_passphrase
        source = "attributes.xml"
    else:
        passphrase = ""
        source = ""

    return StarCitizenInstallInfo(
        channel_name=channel_dir.name.upper(),
        channel_dir=channel_dir,
        user_cfg_path=cfg_path,
        attributes_xml_path=attr_path,
        telemetry_enabled_in_cfg=cfg_enabled,
        telemetry_enabled_in_attrs=attr_enabled,
        passphrase=passphrase,
        passphrase_source=source,
    )


def detect_sc_telemetry_info(
    extra_roots: list[Path] | None = None,
    appdata_dir: Path | None = None,
) -> StarCitizenInstallInfo | None:
    """Return the best detected Star Citizen install (preferring one with a passphrase)."""
    installs = find_star_citizen_installs(extra_roots=extra_roots, appdata_dir=appdata_dir)
    if not installs:
        return None
    infos = [inspect_channel_dir(p) for p in installs]
    # Prefer an install that already has a passphrase, keeping LIVE-first ordering
    for info in infos:
        if info.passphrase:
            return info
    return infos[0]


def discover_passphrase(
    extra_roots: list[Path] | None = None,
    appdata_dir: Path | None = None,
) -> str:
    """Auto-read Star Citizen's telemetry passphrase from user.cfg or attributes.xml."""
    info = detect_sc_telemetry_info(extra_roots=extra_roots, appdata_dir=appdata_dir)
    return info.passphrase if info is not None else ""


def enable_telemetry_in_user_cfg(channel_dir: Path) -> Path:
    """Safely enable server.game.telemetry.enabled = 1 in user.cfg without clobbering other lines."""
    cfg_path = resolve_user_cfg_path(channel_dir)
    target_line = "server.game.telemetry.enabled = 1"

    if cfg_path.is_file():
        original = cfg_path.read_text(encoding="utf-8", errors="ignore")
        lines = original.splitlines()
        replaced = False
        new_lines: list[str] = []
        for line in lines:
            match = _CFG_LINE_RE.match(line.strip())
            if match and match.group(1).strip().lower() == "server.game.telemetry.enabled":
                if not replaced:
                    new_lines.append(target_line)
                    replaced = True
                continue
            new_lines.append(line)
        if not replaced:
            if new_lines and new_lines[-1].strip():
                new_lines.append("")
            new_lines.append("; Added by LumenCitizen to enable local Star Citizen telemetry")
            new_lines.append(target_line)
        content = "\n".join(new_lines) + "\n"
    else:
        content = (
            "; Added by LumenCitizen to enable local Star Citizen telemetry\n"
            f"{target_line}\n"
        )

    cfg_path.write_text(content, encoding="utf-8")
    return cfg_path
