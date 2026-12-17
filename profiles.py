from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict, List, Optional


PROFILES_DIR = Path.home() / ".config" / "droidloom-keymapper" / "profiles"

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


def save_profile(profile: Dict[str, Any]) -> Path:
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    pkg = str(profile["package"]).strip()
    if not pkg:
        raise ValueError("Profile package name cannot be empty")
    path = PROFILES_DIR / f"{pkg}.json"
    path.write_text(json.dumps(profile, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def create_empty_profile(package: str, name: Optional[str] = None) -> Dict[str, Any]:
    return {
        "package": package.strip(),
        "name": (name or package).strip(),
        "toggle_key": "KEY_F8",
        "bindings": [],
    }
