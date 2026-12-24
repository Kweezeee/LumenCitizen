"""Persistent JSON storage for settings and LED binding profiles."""

from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path

from .bindings import (
    make_cruise_binding,
    make_decoupled_warning_binding,
    make_landing_gear_binding,
    make_low_health_binding,
    make_master_mode_binding,
    make_vtol_binding,
)
from .models import AppSettings, Profile

logger = logging.getLogger(__name__)


def get_app_root() -> Path:
    """Return writable app directory (next to .exe when frozen, repo root in dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


APP_ROOT = get_app_root()
PROFILES_DIR = APP_ROOT / "profiles"
SETTINGS_PATH = APP_ROOT / "config.local.json"


def _slugify(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", name.strip()).strip("_").lower()
    return cleaned or "profile"


def build_default_dual_evo_profile() -> Profile:
    """Starter profile tuned for dual VKB Gladiator NXT EVO sticks."""
    left_key = "sim_gladiator_evo_l"
    right_key = "sim_gladiator_evo_r"
    return Profile(
        name="Default Dual EVO",
        description=(
            "Starter setup for dual VKB Gladiator NXT EVO sticks: "
            "Left stick tracks Landing Gear, Cruise Control & VTOL; "
            "Right stick tracks Master Mode, Decoupled alert & Low Hull warning."
        ),
        bindings=[
            make_landing_gear_binding(
                device_key=left_key,
                led_id=10,
                device_label="Gladiator NXT EVO (Left / Omni)",
                priority=20,
            ),
            make_cruise_binding(
                device_key=left_key,
                led_id=0,
                device_label="Gladiator NXT EVO (Left / Omni)",
                priority=12,
            ),
            make_vtol_binding(
                device_key=left_key,
                led_id=11,
                device_label="Gladiator NXT EVO (Left / Omni)",
                priority=15,
            ),
            make_master_mode_binding(
                device_key=right_key,
                led_id=10,
                device_label="Gladiator NXT EVO (Right)",
                priority=5,
            ),
            make_decoupled_warning_binding(
                device_key=right_key,
                led_id=0,
                device_label="Gladiator NXT EVO (Right)",
                priority=18,
            ),
            make_low_health_binding(
                device_key=right_key,
                led_id=11,
                device_label="Gladiator NXT EVO (Right)",
                priority=50,
            ),
        ],
    )


def load_settings(path: Path = SETTINGS_PATH) -> AppSettings:
    if not path.exists():
        return AppSettings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return AppSettings.from_dict(data)
    except Exception as exc:
        logger.warning("Failed reading settings from %s: %s; using defaults.", path, exc)
        return AppSettings()


def save_settings(settings: AppSettings, path: Path = SETTINGS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings.to_dict(), indent=2), encoding="utf-8")


def profile_path(name: str, profiles_dir: Path = PROFILES_DIR) -> Path:
    return profiles_dir / f"{_slugify(name)}.json"


def list_profiles(profiles_dir: Path = PROFILES_DIR) -> list[str]:
    profiles_dir.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    for file in sorted(profiles_dir.glob("*.json")):
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            names.append(str(data.get("name", file.stem)))
        except Exception:
            continue
    return names


def save_profile(profile: Profile, profiles_dir: Path = PROFILES_DIR) -> Path:
    profiles_dir.mkdir(parents=True, exist_ok=True)
    target = profile_path(profile.name, profiles_dir)
    target.write_text(json.dumps(profile.to_dict(), indent=2), encoding="utf-8")
    return target


def load_profile(name: str, profiles_dir: Path = PROFILES_DIR) -> Profile:
    profiles_dir.mkdir(parents=True, exist_ok=True)
    # Exact slug match first
    candidate = profile_path(name, profiles_dir)
    if candidate.exists():
        data = json.loads(candidate.read_text(encoding="utf-8"))
        return Profile.from_dict(data)
    # Fallback scan by internal "name" field
    for file in profiles_dir.glob("*.json"):
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            if str(data.get("name", "")).lower() == name.lower():
                return Profile.from_dict(data)
        except Exception:
            continue
    raise FileNotFoundError(f"Profile '{name}' not found in {profiles_dir}")


def delete_profile(name: str, profiles_dir: Path = PROFILES_DIR) -> bool:
    candidate = profile_path(name, profiles_dir)
    if candidate.exists():
        candidate.unlink()
        return True
    return False


def ensure_default_profile(profiles_dir: Path = PROFILES_DIR) -> Profile:
    existing = list_profiles(profiles_dir)
    if not existing:
        default = build_default_dual_evo_profile()
        save_profile(default, profiles_dir)
        return default
    try:
        return load_profile(existing[0], profiles_dir)
    except Exception:
        default = build_default_dual_evo_profile()
        save_profile(default, profiles_dir)
        return default


def export_profile(profile: Profile, destination: Path) -> None:
    destination.write_text(json.dumps(profile.to_dict(), indent=2), encoding="utf-8")


def import_profile(source: Path, profiles_dir: Path = PROFILES_DIR) -> Profile:
    data = json.loads(source.read_text(encoding="utf-8"))
    profile = Profile.from_dict(data)
    save_profile(profile, profiles_dir)
    return profile
