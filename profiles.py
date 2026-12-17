from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional


CONFIG_DIR = Path.home() / ".config" / "droidloom-keymapper"
PROFILES_DIR = CONFIG_DIR / "profiles"
SETTINGS_PATH = CONFIG_DIR / "settings.json"

DEFAULT_SETTINGS: Dict[str, Any] = {
    "auto_switch_profile": True,
    "minimize_to_tray": True,
    "overlay_opacity": 0.85,
    "overlay_flash_only": False,
}

DEFAULT_STARTER_PROFILE: Dict[str, Any] = {
    "package": "example.game",
    "name": "Generic Starter",
    "toggle_key": "KEY_F8",
    "bindings": [
        {
            "type": "swipe",
            "label": "Swipe Left (A)",
            "keys": ["KEY_A", "KEY_LEFT"],
            "x1": 0.65,
            "y1": 0.50,
            "x2": 0.25,
            "y2": 0.50,
            "duration_ms": 70,
            "steps": 7,
        },
        {
            "type": "swipe",
            "label": "Swipe Right (D)",
            "keys": ["KEY_D", "KEY_RIGHT"],
            "x1": 0.35,
            "y1": 0.50,
            "x2": 0.75,
            "y2": 0.50,
            "duration_ms": 70,
            "steps": 7,
        },
        {
            "type": "swipe",
            "label": "Swipe Up (W / Space)",
            "keys": ["KEY_W", "KEY_UP", "KEY_SPACE"],
            "x1": 0.50,
            "y1": 0.65,
            "x2": 0.50,
            "y2": 0.28,
            "duration_ms": 70,
            "steps": 7,
        },
        {
            "type": "swipe",
            "label": "Swipe Down (S)",
            "keys": ["KEY_S", "KEY_DOWN"],
            "x1": 0.50,
            "y1": 0.35,
            "x2": 0.50,
            "y2": 0.72,
            "duration_ms": 70,
            "steps": 7,
        },
        {
            "type": "tap",
            "label": "Action 1",
            "keys": ["KEY_1", "KEY_KP1"],
            "x": 0.25,
            "y": 0.88,
            "hold": False,
        },
        {
            "type": "tap",
            "label": "Action 2",
            "keys": ["KEY_2", "KEY_KP2"],
            "x": 0.50,
            "y": 0.88,
            "hold": False,
        },
        {
            "type": "tap",
            "label": "Action 3",
            "keys": ["KEY_3", "KEY_KP3"],
            "x": 0.75,
            "y": 0.88,
            "hold": False,
        },
    ],
}

PROFILE_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "empty": {
        "label": "Empty Profile",
        "toggle_key": "KEY_F8",
        "bindings": [],
    },
    "generic": {
        "label": "Generic Starter",
        "toggle_key": "KEY_F8",
        "bindings": DEFAULT_STARTER_PROFILE["bindings"],
    },
    "runner": {
        "label": "Endless Runner (WASD Swipe + 1/2/3)",
        "toggle_key": "KEY_F8",
        "bindings": DEFAULT_STARTER_PROFILE["bindings"],
    },
    "moba": {
        "label": "MOBA / Brawl Stars (WASD Joystick + Skills)",
        "toggle_key": "KEY_F8",
        "bindings": [
            {
                "type": "joystick",
                "label": "Move (WASD)",
                "up": "KEY_W",
                "down": "KEY_S",
                "left": "KEY_A",
                "right": "KEY_D",
                "cx": 0.18,
                "cy": 0.74,
                "radius": 0.12,
            },
            {
                "type": "tap",
                "label": "Basic Attack",
                "keys": ["KEY_SPACE", "KEY_J"],
                "x": 0.84,
                "y": 0.78,
                "hold": True,
            },
            {
                "type": "tap",
                "label": "Skill 1",
                "keys": ["KEY_Q", "KEY_1"],
                "x": 0.74,
                "y": 0.66,
                "hold": False,
            },
            {
                "type": "tap",
                "label": "Skill 2",
                "keys": ["KEY_E", "KEY_2"],
                "x": 0.80,
                "y": 0.56,
                "hold": False,
            },
            {
                "type": "tap",
                "label": "Ultimate",
                "keys": ["KEY_R", "KEY_3"],
                "x": 0.90,
                "y": 0.54,
                "hold": False,
            },
        ],
    },
    "fps": {
        "label": "FPS / TPS (Mouse Aim + WASD Joystick)",
        "toggle_key": "KEY_F8",
        "bindings": [
            {
                "type": "mouse_aim",
                "label": "Mouse Aim (Tab)",
                "toggle_key": "KEY_TAB",
                "cx": 0.65,
                "cy": 0.48,
                "sensitivity": 1.0,
                "reset_radius": 0.25,
                "fire_x": 0.86,
                "fire_y": 0.72,
                "ads_x": 0.90,
                "ads_y": 0.52,
            },
            {
                "type": "joystick",
                "label": "Move (WASD)",
                "up": "KEY_W",
                "down": "KEY_S",
                "left": "KEY_A",
                "right": "KEY_D",
                "cx": 0.17,
                "cy": 0.73,
                "radius": 0.12,
            },
            {
                "type": "tap",
                "label": "Jump",
                "keys": ["KEY_SPACE"],
                "x": 0.92,
                "y": 0.66,
                "hold": False,
            },
            {
                "type": "tap",
                "label": "Crouch",
                "keys": ["KEY_C"],
                "x": 0.85,
                "y": 0.86,
                "hold": False,
            },
            {
                "type": "tap",
                "label": "Reload",
                "keys": ["KEY_R"],
                "x": 0.74,
                "y": 0.86,
                "hold": False,
            },
        ],
    },
}


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    try:
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(tmp_path, path)
    finally:
        tmp_path.unlink(missing_ok=True)


def load_settings() -> Dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_SETTINGS)
    if SETTINGS_PATH.exists():
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                cfg.update(data)
        except Exception:
            pass
    cfg["overlay_opacity"] = max(0.15, min(1.0, float(cfg.get("overlay_opacity", 0.85))))
    cfg["auto_switch_profile"] = bool(cfg.get("auto_switch_profile", True))
    cfg["minimize_to_tray"] = bool(cfg.get("minimize_to_tray", True))
    cfg["overlay_flash_only"] = bool(cfg.get("overlay_flash_only", False))
    return cfg


def save_settings(settings: Dict[str, Any]) -> Path:
    merged = copy.deepcopy(DEFAULT_SETTINGS)
    merged.update(settings)
    _atomic_write_text(SETTINGS_PATH, json.dumps(merged, indent=2, ensure_ascii=False) + "\n")
    return SETTINGS_PATH


def ensure_profiles_dir() -> Path:
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    if not any(PROFILES_DIR.glob("*.json")):
        save_profile(copy.deepcopy(DEFAULT_STARTER_PROFILE))
    return PROFILES_DIR


def list_profiles() -> List[Dict[str, Any]]:
    ensure_profiles_dir()
    profiles: List[Dict[str, Any]] = []
    for p in sorted(PROFILES_DIR.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("package"):
                profiles.append(data)
        except Exception:
            continue
    return profiles


def load_profile(package: str) -> Optional[Dict[str, Any]]:
    ensure_profiles_dir()
    path = PROFILES_DIR / f"{package}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _clamp01(val: Any, default: float = 0.5) -> float:
    try:
        return max(0.0, min(1.0, float(val)))
    except (TypeError, ValueError):
        return default


def _sanitize_binding(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    b = copy.deepcopy(raw)
    btype = str(b.get("type", "")).strip()
    if btype not in ("tap", "swipe", "joystick", "macro", "pinch", "mouse_aim"):
        return None
    b["type"] = btype
    if btype == "tap":
        b["x"] = _clamp01(b.get("x"), 0.5)
        b["y"] = _clamp01(b.get("y"), 0.5)
        b["hold"] = bool(b.get("hold", False))
        if "repeat_hz" in b:
            try:
                hz = max(0.0, min(60.0, float(b["repeat_hz"])))
            except (TypeError, ValueError):
                hz = 0.0
            if hz > 0:
                b["repeat_hz"] = hz
            else:
                b.pop("repeat_hz", None)
    elif btype == "swipe":
        b["x1"] = _clamp01(b.get("x1"), 0.4)
        b["y1"] = _clamp01(b.get("y1"), 0.5)
        b["x2"] = _clamp01(b.get("x2"), 0.6)
        b["y2"] = _clamp01(b.get("y2"), 0.5)
        b["duration_ms"] = max(5, min(5000, int(b.get("duration_ms", 70))))
        b["steps"] = max(1, min(120, int(b.get("steps", 7))))
    elif btype == "joystick":
        b["cx"] = _clamp01(b.get("cx"), 0.22)
        b["cy"] = _clamp01(b.get("cy"), 0.72)
        b["radius"] = max(0.02, min(0.5, float(b.get("radius", 0.12))))
    elif btype == "mouse_aim":
        b["cx"] = _clamp01(b.get("cx"), 0.65)
        b["cy"] = _clamp01(b.get("cy"), 0.48)
        b["sensitivity"] = max(0.05, min(10.0, float(b.get("sensitivity", 1.0))))
        b["reset_radius"] = max(0.05, min(0.48, float(b.get("reset_radius", 0.25))))
        if "fire_x" in b and "fire_y" in b:
            b["fire_x"] = _clamp01(b.get("fire_x"), 0.86)
            b["fire_y"] = _clamp01(b.get("fire_y"), 0.72)
        if "ads_x" in b and "ads_y" in b:
            b["ads_x"] = _clamp01(b.get("ads_x"), 0.90)
            b["ads_y"] = _clamp01(b.get("ads_y"), 0.52)
    elif btype == "pinch":
        b["x"] = _clamp01(b.get("x"), 0.5)
        b["y"] = _clamp01(b.get("y"), 0.5)
        b["start_dist"] = max(0.02, min(0.45, float(b.get("start_dist", 0.06))))
        b["end_dist"] = max(0.03, min(0.48, float(b.get("end_dist", 0.22))))
        b["scroll_wheel"] = bool(b.get("scroll_wheel", False))
    elif btype == "macro":
        steps = b.get("steps", [])
        b["steps"] = [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []
    return b


def validate_profile(data: Any) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("Profile JSON must be an object")
    pkg = str(data.get("package", "")).strip()
    if not pkg or "/" in pkg or "\\" in pkg or ".." in pkg:
        raise ValueError("Invalid or missing profile package name")
    bindings = data.get("bindings", [])
    if not isinstance(bindings, list):
        raise ValueError("Profile 'bindings' must be a list")
    cleaned = copy.deepcopy(data)
    cleaned["package"] = pkg
    cleaned["name"] = str(data.get("name") or pkg).strip()
    cleaned["toggle_key"] = str(data.get("toggle_key") or "KEY_F8").strip()
    cleaned["bindings"] = [sb for b in bindings if (sb := _sanitize_binding(b)) is not None]
    return cleaned


def save_profile(profile: Dict[str, Any]) -> Path:
    cleaned = validate_profile(profile)
    path = PROFILES_DIR / f"{cleaned['package']}.json"
    _atomic_write_text(path, json.dumps(cleaned, indent=2, ensure_ascii=False) + "\n")
    return path


def delete_profile(package: str) -> bool:
    pkg = package.strip()
    if not pkg or "/" in pkg or "\\" in pkg or ".." in pkg:
        return False
    path = PROFILES_DIR / f"{pkg}.json"
    if not path.exists():
        return False
    path.unlink(missing_ok=True)
    return True


def export_profile(profile: Dict[str, Any], dest_path: Path) -> Path:
    cleaned = validate_profile(profile)
    _atomic_write_text(dest_path, json.dumps(cleaned, indent=2, ensure_ascii=False) + "\n")
    return dest_path


def import_profile(src_path: Path) -> Dict[str, Any]:
    raw = json.loads(src_path.read_text(encoding="utf-8"))
    cleaned = validate_profile(raw)
    save_profile(cleaned)
    return cleaned


def create_empty_profile(package: str, name: Optional[str] = None) -> Dict[str, Any]:
    return create_profile_from_template(package, name=name, template_key="empty")


def create_profile_from_template(
    package: str,
    name: Optional[str] = None,
    template_key: str = "empty",
) -> Dict[str, Any]:
    tpl = PROFILE_TEMPLATES.get(template_key, PROFILE_TEMPLATES["empty"])
    return {
        "package": package.strip(),
        "name": (name or package).strip(),
        "toggle_key": tpl.get("toggle_key", "KEY_F8"),
        "bindings": copy.deepcopy(tpl.get("bindings", [])),
    }
