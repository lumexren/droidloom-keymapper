from __future__ import annotations

import errno
import math
import selectors
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple, TYPE_CHECKING

import evdev
from evdev import ecodes

from scrcpy_touch import DroidloomWindowTracker, ScrcpyTouchClient

if TYPE_CHECKING:
    from compositor import CompositorMonitor


_KEY_ALIASES: Dict[str, str] = {
    "NUM0": "KEY_KP0",
    "NUM1": "KEY_KP1",
    "NUM2": "KEY_KP2",
    "NUM3": "KEY_KP3",
    "NUM4": "KEY_KP4",
    "NUM5": "KEY_KP5",
    "NUM6": "KEY_KP6",
    "NUM7": "KEY_KP7",
    "NUM8": "KEY_KP8",
    "NUM9": "KEY_KP9",
    "NUMPAD0": "KEY_KP0",
    "NUMPAD1": "KEY_KP1",
    "NUMPAD2": "KEY_KP2",
    "NUMPAD3": "KEY_KP3",
    "NUMPAD4": "KEY_KP4",
    "NUMPAD5": "KEY_KP5",
    "NUMPAD6": "KEY_KP6",
    "NUMPAD7": "KEY_KP7",
    "NUMPAD8": "KEY_KP8",
    "NUMPAD9": "KEY_KP9",
    "NUMENTER": "KEY_KPENTER",
    "NUM_ENTER": "KEY_KPENTER",
    "KPENTER": "KEY_KPENTER",
    "NUM+": "KEY_KPPLUS",
    "NUMPLUS": "KEY_KPPLUS",
    "KP+": "KEY_KPPLUS",
    "NUM-": "KEY_KPMINUS",
    "NUMMINUS": "KEY_KPMINUS",
    "KP-": "KEY_KPMINUS",
    "NUM*": "KEY_KPASTERISK",
    "KP*": "KEY_KPASTERISK",
    "NUM/": "KEY_KPSLASH",
    "KP/": "KEY_KPSLASH",
    "NUM.": "KEY_KPDOT",
    "KP.": "KEY_KPDOT",
    "NUMLOCK": "KEY_NUMLOCK",
    # Mouse buttons
    "LMB": "BTN_LEFT",
    "RMB": "BTN_RIGHT",
    "MMB": "BTN_MIDDLE",
    "MB4": "BTN_SIDE",
    "MOUSE4": "BTN_SIDE",
    "MB5": "BTN_EXTRA",
    "MOUSE5": "BTN_EXTRA",
    # Gamepad buttons
    "PAD_A": "BTN_SOUTH",
    "PAD_B": "BTN_EAST",
    "PAD_X": "BTN_WEST",
    "PAD_Y": "BTN_NORTH",
    "PAD_L1": "BTN_TL",
    "PAD_R1": "BTN_TR",
    "PAD_L2": "BTN_TL2",
    "PAD_R2": "BTN_TR2",
    "PAD_START": "BTN_START",
    "PAD_SELECT": "BTN_SELECT",
}

_DISPLAY_OVERRIDES: Dict[str, str] = {
    "KEY_KPENTER": "NUM_ENTER",
    "KEY_KPPLUS": "NUM+",
    "KEY_KPMINUS": "NUM-",
    "KEY_KPASTERISK": "NUM*",
    "KEY_KPSLASH": "NUM/",
    "KEY_KPDOT": "NUM.",
    "BTN_LEFT": "LMB",
    "BTN_RIGHT": "RMB",
    "BTN_MIDDLE": "MMB",
    "BTN_SIDE": "MB4",
    "BTN_EXTRA": "MB5",
    "BTN_SOUTH": "PAD_A",
    "BTN_EAST": "PAD_B",
    "BTN_WEST": "PAD_X",
    "BTN_NORTH": "PAD_Y",
    "BTN_TL": "PAD_L1",
    "BTN_TR": "PAD_R1",
    "BTN_TL2": "PAD_L2",
    "BTN_TR2": "PAD_R2",
    "BTN_START": "PAD_START",
    "BTN_SELECT": "PAD_SELECT",
}


def normalize_key_name(raw: str) -> Optional[str]:
    """Normalize user-entered key/button names/aliases (e.g. NUM1, MB4, PAD_A) to evdev code name."""
    s = raw.strip().upper().replace(" ", "")
    if not s:
        return None
    if s in _KEY_ALIASES:
        cand = _KEY_ALIASES[s]
    elif s.startswith("KEY_") or s.startswith("BTN_"):
        cand = s
    elif s.startswith("KP") and len(s) >= 3:
        cand = f"KEY_{s}"
    else:
        cand = f"KEY_{s}"
    return cand if isinstance(ecodes.ecodes.get(cand), int) else None


def format_key_display(key_name: str) -> str:
    """Format evdev KEY_*/BTN_* name for compact UI display."""
    k = str(key_name).strip().upper()
    if k in _DISPLAY_OVERRIDES:
        return _DISPLAY_OVERRIDES[k]
    if k.startswith("KEY_KP") and len(k) == 7 and k[-1].isdigit():
        return f"NUM{k[-1]}"
    if k.startswith("BTN_"):
        return k.replace("BTN_", "")
    return k.replace("KEY_", "")


def discover_keyboard_devices() -> List[evdev.InputDevice]:
    """Return readable host input devices that expose alphabetic keys (KEY_A)."""
    keyboards: List[evdev.InputDevice] = []
    for path in evdev.list_devices():
        try:
            dev = evdev.InputDevice(path)
            caps = dev.capabilities()
            keys = caps.get(ecodes.EV_KEY, [])
            if ecodes.KEY_A in keys:
                keyboards.append(dev)
            else:
                dev.close()
        except Exception:
            continue
    return keyboards


def discover_mouse_devices(exclude_paths: Optional[Set[str]] = None) -> List[evdev.InputDevice]:
    """Return readable host input devices that expose mouse buttons (BTN_LEFT)."""
    mice: List[evdev.InputDevice] = []
    skip = exclude_paths or set()
    for path in evdev.list_devices():
        if path in skip:
            continue
        try:
            dev = evdev.InputDevice(path)
            caps = dev.capabilities()
            keys = caps.get(ecodes.EV_KEY, [])
            if ecodes.BTN_LEFT in keys:
                mice.append(dev)
            else:
                dev.close()
        except Exception:
            continue
    return mice


def discover_gamepad_devices(exclude_paths: Optional[Set[str]] = None) -> List[evdev.InputDevice]:
    """Return readable host gamepad/controller devices (BTN_SOUTH or BTN_GAMEPAD)."""
    pads: List[evdev.InputDevice] = []
    skip = exclude_paths or set()
    for path in evdev.list_devices():
        if path in skip:
            continue
        try:
            dev = evdev.InputDevice(path)
            caps = dev.capabilities()
            keys = caps.get(ecodes.EV_KEY, [])
            if ecodes.BTN_SOUTH in keys or ecodes.BTN_GAMEPAD in keys:
                pads.append(dev)
            else:
                dev.close()
        except Exception:
            continue
    return pads


_MOUSE_BUTTON_CODES = (ecodes.BTN_LEFT, ecodes.BTN_RIGHT, ecodes.BTN_MIDDLE)
_ABS_DEADZONE = 0.15


def _key_name_to_code(name: str) -> Optional[int]:
    code = ecodes.ecodes.get(name)
    return int(code) if isinstance(code, int) else None


def _code_to_name(code: int) -> str:
    kname = ecodes.KEY.get(code) or ecodes.BTN.get(code) or str(code)
    if isinstance(kname, list):
        kname = kname[0]
    return str(kname)


class KeymapperEngine:
    """Listens to host evdev keyboards/mice/gamepads and injects scrcpy touch events."""

    def __init__(
        self,
        client: ScrcpyTouchClient,
        tracker: DroidloomWindowTracker,
        profile: Dict[str, Any],
        focus_monitor: Optional["CompositorMonitor"] = None,
        only_when_focused: bool = True,
        on_status_change: Optional[Callable[[bool], None]] = None,
        on_key_debug: Optional[Callable[[str], None]] = None,
        on_aim_change: Optional[Callable[[bool], None]] = None,
    ) -> None:
        self.client = client
        self.tracker = tracker
        self.focus_monitor = focus_monitor
        self.only_when_focused: bool = only_when_focused
        self.on_status_change = on_status_change
        self.on_key_debug = on_key_debug
        self.on_aim_change = on_aim_change
        self._capture_cb: Optional[Callable[[str], None]] = None

        self._lock = threading.Lock()
        self.enabled: bool = True
        self.suspended: bool = False
        self.mouse_aim_active: bool = False
        self.profile: Dict[str, Any] = {}
        self._toggle_code: int = ecodes.KEY_F8

        # Compiled bindings
        self._tap_by_code: Dict[int, List[Tuple[int, Dict[str, Any]]]] = {}
        self._swipe_by_code: Dict[int, List[Dict[str, Any]]] = {}
        self._macro_by_code: Dict[int, List[Dict[str, Any]]] = {}
        self._pinch_by_code: Dict[int, List[Dict[str, Any]]] = {}
        self._scroll_pinches: List[Dict[str, Any]] = []
        self._joysticks: List[Dict[str, Any]] = []
        self._joy_by_code: Dict[int, List[Tuple[int, str]]] = {}
        self._mouse_aim: Optional[Dict[str, Any]] = None
        self._aim_toggle_code: Optional[int] = None

        # Active pointer states
        self._held_taps: Dict[int, List[Tuple[int, int, int, int, int]]] = {}  # code -> [(pid, x, y, dw, dh), ...]
        self._repeat_cancels: Dict[int, threading.Event] = {}
        self._macro_cancels: Set[threading.Event] = set()
        self._joy_dirs: Dict[int, Set[str]] = {}
        self._joy_active: Dict[int, Tuple[int, int, int, int, int]] = {}
        self._mouse_buttons_down: Set[int] = set()

        # Mouse aim pointer state (pid 80=aim, 81=fire, 82=ads)
        self._aim_down: bool = False
        self._aim_norm: Tuple[float, float] = (0.5, 0.5)
        self._aim_held_btns: Dict[int, Tuple[int, int, int, int, int]] = {}
        self._grabbed_mice: List[evdev.InputDevice] = []

        # Gamepad analog state
        self._abs_info: Dict[str, Dict[int, Tuple[int, int]]] = {}  # dev_path -> {abs_code: (min, max)}
        self._pad_left_xy: List[float] = [0.0, 0.0]
        self._pad_right_xy: List[float] = [0.0, 0.0]

        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._devices: List[evdev.InputDevice] = []
        self._mouse_devices: List[evdev.InputDevice] = []
        self._gamepad_devices: List[evdev.InputDevice] = []

        self.load_profile(profile)

    def load_profile(self, profile: Dict[str, Any]) -> None:
        with self._lock:
            self._release_all_locked()
            self.profile = profile
            toggle_name = str(profile.get("toggle_key", "KEY_F8"))
            self._toggle_code = _key_name_to_code(toggle_name) or ecodes.KEY_F8

            self._tap_by_code.clear()
            self._swipe_by_code.clear()
            self._macro_by_code.clear()
            self._pinch_by_code.clear()
            self._scroll_pinches.clear()
            self._joysticks.clear()
            self._joy_by_code.clear()
            self._mouse_aim = None
            self._aim_toggle_code = None

            next_tap_pid = 1
            for b in profile.get("bindings", []):
                btype = b.get("type")
                if btype == "tap":
                    pid = next_tap_pid
                    next_tap_pid += 1
                    for k in b.get("keys", []):
                        code = _key_name_to_code(str(k))
                        if code is not None:
                            self._tap_by_code.setdefault(code, []).append((pid, b))
                elif btype == "swipe":
                    for k in b.get("keys", []):
                        code = _key_name_to_code(str(k))
                        if code is not None:
                            self._swipe_by_code.setdefault(code, []).append(b)
                elif btype == "macro":
                    for k in b.get("keys", []):
                        code = _key_name_to_code(str(k))
                        if code is not None:
                            self._macro_by_code.setdefault(code, []).append(b)
                elif btype == "pinch":
                    for k in b.get("keys", []):
                        code = _key_name_to_code(str(k))
                        if code is not None:
                            self._pinch_by_code.setdefault(code, []).append(b)
                    if b.get("scroll_wheel", False):
                        self._scroll_pinches.append(b)
                elif btype == "joystick":
                    j_idx = len(self._joysticks)
                    j_entry = {
                        "pid": 50 + j_idx,
                        "cx": float(b.get("cx", 0.2)),
                        "cy": float(b.get("cy", 0.75)),
                        "radius": float(b.get("radius", 0.1)),
                        "up": b.get("up", "KEY_W"),
                        "down": b.get("down", "KEY_S"),
                        "left": b.get("left", "KEY_A"),
                        "right": b.get("right", "KEY_D"),
                    }
                    self._joysticks.append(j_entry)
                    self._joy_dirs[j_idx] = set()
                    for dname in ("up", "down", "left", "right"):
                        code = _key_name_to_code(str(j_entry[dname]))
                        if code is not None:
                            self._joy_by_code.setdefault(code, []).append((j_idx, dname))
                elif btype == "mouse_aim" and self._mouse_aim is None:
                    self._mouse_aim = b
                    t_key = str(b.get("toggle_key", "KEY_TAB"))
                    self._aim_toggle_code = _key_name_to_code(t_key) or ecodes.KEY_TAB

            pkg = profile.get("package")
            if pkg:
                self.tracker.set_target_package(pkg)
            aim_cb = self.on_aim_change if self.mouse_aim_active else None
            if self.mouse_aim_active:
                self.mouse_aim_active = False
        if aim_cb:
            try:
                aim_cb(False)
            except Exception:
                pass

    def _is_game_focused_locked(self) -> bool:
        if self.only_when_focused and self.focus_monitor and self.focus_monitor.available:
            pkg = str(self.profile.get("package", ""))
            return self.focus_monitor.is_package_focused(pkg)
        return True

    def set_only_when_focused(self, value: bool) -> None:
        aim_cb = None
        with self._lock:
            self.only_when_focused = bool(value)
            if not self._is_game_focused_locked():
                aim_cb = self._release_all_locked()
        if aim_cb:
            try:
                aim_cb(False)
            except Exception:
                pass

    def on_focus_changed(self, _cls: str, _name: str, _cap: str) -> None:
        aim_cb = None
        with self._lock:
            if not self._is_game_focused_locked():
                aim_cb = self._release_all_locked()
        if aim_cb:
            try:
                aim_cb(False)
            except Exception:
                pass

    def set_capture_callback(self, cb: Optional[Callable[[str], None]]) -> None:
        with self._lock:
            self._capture_cb = cb

    def set_suspended(self, suspended: bool) -> None:
        """Temporarily suspend touch/aim injection (e.g. while Visual Editor is open)."""
        aim_cb = None
        with self._lock:
            self.suspended = bool(suspended)
            if self.suspended:
                aim_cb = self._release_all_locked()
        if aim_cb:
            try:
                aim_cb(False)
            except Exception:
                pass

    def set_enabled(self, value: bool) -> None:
        aim_cb = None
        with self._lock:
            self.enabled = bool(value)
            if not self.enabled:
                aim_cb = self._release_all_locked()
            cb = self.on_status_change
            new_state = self.enabled
        if aim_cb:
            try:
                aim_cb(False)
            except Exception:
                pass
        if cb:
            try:
                cb(new_state)
            except Exception:
                pass

    def toggle_enabled(self) -> bool:
        aim_cb = None
        with self._lock:
            self.enabled = not self.enabled
            if not self.enabled:
                aim_cb = self._release_all_locked()
            new_state = self.enabled
            cb = self.on_status_change
        if aim_cb:
            try:
                aim_cb(False)
            except Exception:
                pass
        if cb:
            try:
                cb(new_state)
            except Exception:
                pass
        return new_state

    def _set_mouse_grab_locked(self, grab: bool) -> None:
        if grab:
            if self._grabbed_mice:
                return
            for dev in self._mouse_devices:
                try:
                    dev.grab()
                    self._grabbed_mice.append(dev)
                except Exception:
                    pass
        else:
            for dev in self._grabbed_mice:
                try:
                    dev.ungrab()
                except Exception:
                    pass
            self._grabbed_mice.clear()

    def _release_aim_locked(self) -> Optional[Callable[[bool], None]]:
        was_active = self.mouse_aim_active
        self.mouse_aim_active = False
        self._set_mouse_grab_locked(False)
        if self._aim_down:
            try:
                ax, ay, dw, dh = self.tracker.norm_to_px(*self._aim_norm)
                self.client.touch_up(80, ax, ay, dw, dh)
            except Exception:
                pass
            self._aim_down = False
        for btn_code, (pid, px, py, dw, dh) in list(self._aim_held_btns.items()):
            try:
                self.client.touch_up(pid, px, py, dw, dh)
            except Exception:
                pass
        self._aim_held_btns.clear()
        return self.on_aim_change if was_active else None

    def _release_all_locked(self) -> Optional[Callable[[bool], None]]:
        for evt in self._repeat_cancels.values():
            evt.set()
        self._repeat_cancels.clear()

        for evt in self._macro_cancels:
            evt.set()
        self._macro_cancels.clear()

        for _code, held_list in list(self._held_taps.items()):
            for pid, x, y, dw, dh in held_list:
                try:
                    self.client.touch_up(pid, x, y, dw, dh)
                except Exception:
                    pass
        self._held_taps.clear()

        for _j_idx, (pid, x, y, dw, dh) in list(self._joy_active.items()):
            try:
                self.client.touch_up(pid, x, y, dw, dh)
            except Exception:
                pass
        self._joy_active.clear()
        for dirs in self._joy_dirs.values():
            dirs.clear()

        return self._release_aim_locked()

    def _update_joystick_locked(self, j_idx: int) -> None:
        j = self._joysticks[j_idx]
        dirs = self._joy_dirs.get(j_idx, set())
        pid = int(j["pid"])

        dx = (1.0 if "right" in dirs else 0.0) - (1.0 if "left" in dirs else 0.0)
        dy = (1.0 if "down" in dirs else 0.0) - (1.0 if "up" in dirs else 0.0)

        if dx == 0.0 and dy == 0.0:
            self._set_joystick_vector_locked(j_idx, 0.0, 0.0)
            return

        mag = math.hypot(dx, dy)
        self._set_joystick_vector_locked(j_idx, dx / mag, dy / mag)

    def _set_joystick_vector_locked(self, j_idx: int, nx: float, ny: float) -> None:
        if not (0 <= j_idx < len(self._joysticks)):
            return
        j = self._joysticks[j_idx]
        pid = int(j["pid"])

        if nx == 0.0 and ny == 0.0:
            active = self._joy_active.pop(j_idx, None)
            if active is not None:
                _, x, y, dw, dh = active
                try:
                    self.client.touch_up(pid, x, y, dw, dh)
                except Exception:
                    pass
            return

        rx = float(j["cx"]) + nx * float(j["radius"])
        ry = float(j["cy"]) + ny * float(j["radius"])
        tx, ty, dw, dh = self.tracker.norm_to_px(rx, ry)

        if j_idx not in self._joy_active:
            cx_px, cy_px, _, _ = self.tracker.norm_to_px(float(j["cx"]), float(j["cy"]))
            try:
                self.client.touch_down(pid, cx_px, cy_px, dw, dh)
                self.client.touch_move(pid, tx, ty, dw, dh)
                self._joy_active[j_idx] = (pid, tx, ty, dw, dh)
            except Exception:
                pass
        else:
            try:
                self.client.touch_move(pid, tx, ty, dw, dh)
                self._joy_active[j_idx] = (pid, tx, ty, dw, dh)
            except Exception:
                pass

    def _start_repeat_tap_locked(self, code: int, pid: int, px: int, py: int, dw: int, dh: int, hz: float) -> None:
        old = self._repeat_cancels.pop(code, None)
        if old is not None:
            old.set()
        evt = threading.Event()
        self._repeat_cancels[code] = evt
        interval = max(0.025, 1.0 / max(1.0, hz))

        def _worker() -> None:
            while not evt.is_set() and not self._stop_evt.is_set():
                try:
                    self.client.tap(pid, px, py, dw, dh, duration_ms=15)
                except Exception:
                    pass
                if evt.wait(interval):
                    break

        threading.Thread(target=_worker, daemon=True).start()

    def _run_macro_locked(self, b: Dict[str, Any]) -> None:
        steps = b.get("steps", [])
        if not steps:
            return
        evt = threading.Event()
        self._macro_cancels.add(evt)
        steps_copy = list(steps)

        def _worker() -> None:
            try:
                for i, step in enumerate(steps_copy):
                    if evt.is_set() or self._stop_evt.is_set():
                        break
                    delay_ms = int(step.get("delay_ms", 0))
                    if delay_ms > 0 and evt.wait(delay_ms / 1000.0):
                        break
                    stype = step.get("type", "tap")
                    pid = 150 + (i % 40)
                    if stype == "tap":
                        px, py, dw, dh = self.tracker.norm_to_px(float(step["x"]), float(step["y"]))
                        self.client.tap(pid, px, py, dw, dh, duration_ms=int(step.get("duration_ms", 25)))
                    elif stype == "swipe":
                        x1, y1, dw, dh = self.tracker.norm_to_px(float(step["x1"]), float(step["y1"]))
                        x2, y2, _, _ = self.tracker.norm_to_px(float(step["x2"]), float(step["y2"]))
                        self.client.swipe(
                            pid, x1, y1, x2, y2, dw, dh,
                            duration_ms=int(step.get("duration_ms", 70)),
                            steps=int(step.get("steps", 7)),
                        )
            except Exception as exc:
                print(f"[keymapper] macro error: {exc}", file=sys.stderr, flush=True)
            finally:
                with self._lock:
                    self._macro_cancels.discard(evt)

        threading.Thread(target=_worker, daemon=True).start()

    def _trigger_pinch_locked(self, b: Dict[str, Any], direction_override: Optional[str] = None) -> str:
        cx, cy, dw, dh = self.tracker.norm_to_px(float(b.get("x", 0.5)), float(b.get("y", 0.5)))
        min_dim = max(100, min(dw, dh))
        d_small = max(15, round(float(b.get("start_dist", 0.06)) * min_dim))
        d_large = max(d_small + 20, round(float(b.get("end_dist", 0.22)) * min_dim))
        direction = direction_override or str(b.get("direction", "out"))
        s_dist, e_dist = (d_small, d_large) if direction == "out" else (d_large, d_small)
        self.client.pinch(90, 91, cx, cy, s_dist, e_dist, dw, dh)
        return f"pinch {direction} ({cx},{cy})"

    def _apply_aim_delta_locked(self, dx: float, dy: float) -> None:
        aim = self._mouse_aim
        if not aim or not self.mouse_aim_active or not self.client.is_connected:
            return
        sens = float(aim.get("sensitivity", 1.0))
        cx = float(aim.get("cx", 0.65))
        cy = float(aim.get("cy", 0.48))
        reset_r = max(0.08, float(aim.get("reset_radius", 0.25)))

        (dw, dh), _, _ = self.tracker.get_state()
        scale_x = (dx * sens) / max(320.0, float(dw))
        scale_y = (dy * sens) / max(320.0, float(dh))

        if not self._aim_down:
            ax, ay, _, _ = self.tracker.norm_to_px(cx, cy)
            try:
                self.client.touch_down(80, ax, ay, dw, dh)
                self._aim_down = True
                self._aim_norm = (cx, cy)
            except Exception:
                return

        nx = self._aim_norm[0] + scale_x
        ny = self._aim_norm[1] + scale_y

        if math.hypot(nx - cx, ny - cy) >= reset_r or not (0.04 < nx < 0.96 and 0.04 < ny < 0.96):
            try:
                ox, oy, _, _ = self.tracker.norm_to_px(self._aim_norm[0], self._aim_norm[1])
                self.client.touch_up(80, ox, oy, dw, dh)
                rx, ry, _, _ = self.tracker.norm_to_px(cx, cy)
                self.client.touch_down(80, rx, ry, dw, dh)
                nx = cx + scale_x
                ny = cy + scale_y
            except Exception:
                self._aim_down = False
                return

        tx, ty, _, _ = self.tracker.norm_to_px(nx, ny)
        try:
            self.client.touch_move(80, tx, ty, dw, dh)
            self._aim_norm = (nx, ny)
        except Exception:
            pass

    def _handle_rel_delta(self, dx: float, dy: float) -> None:
        if dx == 0.0 and dy == 0.0:
            return
        with self._lock:
            if (
                not self.enabled
                or self.suspended
                or not self.mouse_aim_active
                or not self.client.is_connected
                or not self._is_game_focused_locked()
            ):
                return
            self._apply_aim_delta_locked(dx, dy)

    def _handle_rel_event(self, code: int, value: int) -> None:
        if value == 0:
            return
        if code in (ecodes.REL_X, ecodes.REL_Y):
            self._handle_rel_delta(
                float(value) if code == ecodes.REL_X else 0.0,
                float(value) if code == ecodes.REL_Y else 0.0,
            )
            return
        with self._lock:
            if (
                not self.enabled
                or self.suspended
                or not self.client.is_connected
                or not self._is_game_focused_locked()
            ):
                return
            if code == ecodes.REL_WHEEL and self._scroll_pinches:
                direction = "out" if value > 0 else "in"
                msg = self._trigger_pinch_locked(self._scroll_pinches[0], direction_override=direction)
                cb = self.on_key_debug
            else:
                return
        if cb and msg:
            try:
                cb(f"WHEEL → {msg}")
            except Exception:
                pass

    def _normalize_abs_value(self, dev_path: str, code: int, value: int) -> Optional[float]:
        bounds = self._abs_info.get(dev_path, {}).get(code)
        if not bounds:
            return None
        amin, amax = bounds
        span = max(1, amax - amin)
        norm = ((value - amin) / span) * 2.0 - 1.0
        return 0.0 if abs(norm) < _ABS_DEADZONE else norm

    def _handle_abs_batch(self, dev_path: str, axes: Dict[int, int]) -> None:
        left_dirty = False
        right_dirty = False
        for code, value in axes.items():
            norm = self._normalize_abs_value(dev_path, code, value)
            if norm is None:
                continue
            if code == ecodes.ABS_X:
                self._pad_left_xy[0] = norm
                left_dirty = True
            elif code == ecodes.ABS_Y:
                self._pad_left_xy[1] = norm
                left_dirty = True
            elif code == ecodes.ABS_RX:
                self._pad_right_xy[0] = norm
                right_dirty = True
            elif code == ecodes.ABS_RY:
                self._pad_right_xy[1] = norm
                right_dirty = True

        if not left_dirty and not right_dirty:
            return

        with self._lock:
            if (
                not self.enabled
                or self.suspended
                or not self.client.is_connected
                or not self._is_game_focused_locked()
            ):
                return
            if left_dirty and self._joysticks:
                self._set_joystick_vector_locked(0, self._pad_left_xy[0], self._pad_left_xy[1])
            if right_dirty:
                rx, ry = self._pad_right_xy[0], self._pad_right_xy[1]
                if len(self._joysticks) > 1:
                    self._set_joystick_vector_locked(1, rx, ry)
                elif self.mouse_aim_active and (rx != 0.0 or ry != 0.0):
                    self._apply_aim_delta_locked(rx * 18.0, ry * 18.0)

    def _handle_abs_event(self, dev_path: str, code: int, value: int) -> None:
        self._handle_abs_batch(dev_path, {code: value})

    def _handle_key_event(self, code: int, value: int) -> None:
        if value == 2:
            return  # ignore auto-repeat

        if code == self._toggle_code:
            if value == 1:
                self.toggle_enabled()
            return

        aim_cb: Optional[Callable[[bool], None]] = None
        aim_new_state: bool = False
        debug_msg: Optional[str] = None

        with self._lock:
            if self._capture_cb is not None:
                if value == 1:
                    cb = self._capture_cb
                    kname = _code_to_name(code)
                    try:
                        cb(kname)
                    except Exception:
                        pass
                return

            # Mouse aim LMB/RMB routing when mouse aim is active
            if self.mouse_aim_active and self._mouse_aim and code in (ecodes.BTN_LEFT, ecodes.BTN_RIGHT):
                if not self.enabled or not self.client.is_connected or not self._is_game_focused_locked():
                    aim_cb = self._release_aim_locked()
                    aim_new_state = False
                else:
                    is_fire = code == ecodes.BTN_LEFT
                    xk = "fire_x" if is_fire else "ads_x"
                    yk = "fire_y" if is_fire else "ads_y"
                    pid = 81 if is_fire else 82
                    if xk in self._mouse_aim and yk in self._mouse_aim:
                        if value == 1:
                            px, py, dw, dh = self.tracker.norm_to_px(
                                float(self._mouse_aim[xk]), float(self._mouse_aim[yk])
                            )
                            try:
                                self.client.touch_down(pid, px, py, dw, dh)
                                self._aim_held_btns[code] = (pid, px, py, dw, dh)
                                debug_msg = f"{'LMB' if is_fire else 'RMB'} → {'fire' if is_fire else 'ads'}"
                            except Exception:
                                pass
                        elif value == 0:
                            held = self._aim_held_btns.pop(code, None)
                            if held is not None:
                                try:
                                    self.client.touch_up(*held)
                                except Exception:
                                    pass
                # Do not fall through to normal suppression
                if debug_msg and self.on_key_debug:
                    try:
                        self.on_key_debug(debug_msg)
                    except Exception:
                        pass
                if aim_cb:
                    try:
                        aim_cb(aim_new_state)
                    except Exception:
                        pass
                return

            if code in _MOUSE_BUTTON_CODES:
                if value == 1:
                    self._mouse_buttons_down.add(code)
                elif value == 0:
                    self._mouse_buttons_down.discard(code)
                if code not in self._tap_by_code and code not in self._swipe_by_code:
                    return

            if not self.enabled or self.suspended or not self.client.is_connected:
                return

            if not self._is_game_focused_locked():
                return

            # Mouse aim toggle key
            if self._aim_toggle_code is not None and code == self._aim_toggle_code:
                if value == 1 and self._mouse_aim is not None:
                    if self.mouse_aim_active:
                        aim_cb = self._release_aim_locked()
                        aim_new_state = False
                        debug_msg = f"{format_key_display(_code_to_name(code))} → Mouse Aim OFF"
                    else:
                        self.mouse_aim_active = True
                        self._set_mouse_grab_locked(True)
                        aim_cb = self.on_aim_change
                        aim_new_state = True
                        debug_msg = f"{format_key_display(_code_to_name(code))} → Mouse Aim ON"
                # Release lock before callbacks below
                if debug_msg or aim_cb:
                    pass
                else:
                    return
            else:
                has_binding = (
                    code in self._swipe_by_code
                    or code in self._tap_by_code
                    or code in self._joy_by_code
                    or code in self._macro_by_code
                    or code in self._pinch_by_code
                )
                if value == 1 and not has_binding:
                    return
                if (
                    value == 0
                    and code not in self._held_taps
                    and code not in self._repeat_cancels
                    and code not in self._joy_by_code
                ):
                    return

                short_k = format_key_display(_code_to_name(code))

                if value == 1:
                    if self._mouse_buttons_down and code not in _MOUSE_BUTTON_CODES:
                        return

                    if code in self._swipe_by_code:
                        for b in self._swipe_by_code[code]:
                            x1, y1, dw, dh = self.tracker.norm_to_px(float(b["x1"]), float(b["y1"]))
                            x2, y2, _, _ = self.tracker.norm_to_px(float(b["x2"]), float(b["y2"]))
                            self.client.swipe(
                                100, x1, y1, x2, y2, dw, dh,
                                duration_ms=int(b.get("duration_ms", 70)),
                                steps=int(b.get("steps", 7)),
                            )
                            debug_msg = f"{short_k} → swipe ({x1},{y1})→({x2},{y2})"

                    if code in self._tap_by_code:
                        for pid, b in self._tap_by_code[code]:
                            px, py, dw, dh = self.tracker.norm_to_px(float(b["x"]), float(b["y"]))
                            try:
                                repeat_hz = float(b.get("repeat_hz", 0) or 0)
                                if repeat_hz > 0:
                                    self._start_repeat_tap_locked(code, pid, px, py, dw, dh, repeat_hz)
                                    debug_msg = f"{short_k} → repeat {repeat_hz:.0f}Hz ({px},{py})"
                                elif b.get("hold", False):
                                    self.client.touch_down(pid, px, py, dw, dh)
                                    self._held_taps.setdefault(code, []).append((pid, px, py, dw, dh))
                                    debug_msg = f"{short_k} → hold ({px},{py})"
                                else:
                                    self.client.tap(pid, px, py, dw, dh, duration_ms=25)
                                    debug_msg = f"{short_k} → tap ({px},{py})"
                            except Exception as exc:
                                print(f"[keymapper] touch_down error: {exc}", file=sys.stderr, flush=True)

                    if code in self._macro_by_code:
                        for b in self._macro_by_code[code]:
                            self._run_macro_locked(b)
                            debug_msg = f"{short_k} → macro ({len(b.get('steps', []))} steps)"

                    if code in self._pinch_by_code:
                        for b in self._pinch_by_code[code]:
                            pmsg = self._trigger_pinch_locked(b)
                            debug_msg = f"{short_k} → {pmsg}"

                    if code in self._joy_by_code:
                        for j_idx, dname in self._joy_by_code[code]:
                            self._joy_dirs.setdefault(j_idx, set()).add(dname)
                            self._update_joystick_locked(j_idx)
                        debug_msg = f"{short_k} → joy {dname}"

                elif value == 0:
                    rep = self._repeat_cancels.pop(code, None)
                    if rep is not None:
                        rep.set()

                    held_list = self._held_taps.pop(code, None)
                    if held_list is not None:
                        for pid, px, py, dw, dh in held_list:
                            try:
                                self.client.touch_up(pid, px, py, dw, dh)
                            except Exception as exc:
                                print(f"[keymapper] touch_up error: {exc}", file=sys.stderr, flush=True)

                    if code in self._joy_by_code:
                        for j_idx, dname in self._joy_by_code[code]:
                            self._joy_dirs.setdefault(j_idx, set()).discard(dname)
                            self._update_joystick_locked(j_idx)

        if aim_cb:
            try:
                aim_cb(aim_new_state)
            except Exception:
                pass
        if debug_msg and self.on_key_debug:
            try:
                self.on_key_debug(debug_msg)
            except Exception:
                pass

    def start(self) -> List[str]:
        if self._thread is not None and self._thread.is_alive():
            return [d.name for d in self._devices]
        kbds = discover_keyboard_devices()
        if not kbds:
            raise RuntimeError("No evdev keyboard device could be opened (check /dev/input/event* permissions).")
        seen = {d.path for d in kbds}
        mice = discover_mouse_devices(seen)
        seen.update(d.path for d in mice)
        pads = discover_gamepad_devices(seen)

        self._mouse_devices = mice
        self._gamepad_devices = pads
        self._devices = kbds + mice + pads

        self._abs_info.clear()
        for pad in pads:
            try:
                caps = pad.capabilities(absinfo=True)
                abs_map: Dict[int, Tuple[int, int]] = {}
                for acode, ainfo in caps.get(ecodes.EV_ABS, []):
                    abs_map[int(acode)] = (int(ainfo.min), int(ainfo.max))
                self._abs_info[pad.path] = abs_map
            except Exception:
                pass

        self._stop_evt.clear()
        sel = selectors.DefaultSelector()
        for dev in self._devices:
            sel.register(dev, selectors.EVENT_READ)

        def _loop() -> None:
            try:
                while not self._stop_evt.is_set():
                    for key, _ in sel.select(timeout=0.2):
                        dev = key.fileobj
                        rel_dx = 0.0
                        rel_dy = 0.0
                        abs_axes: Dict[int, int] = {}
                        try:
                            for ev in dev.read():
                                if ev.type == ecodes.EV_KEY:
                                    self._handle_key_event(ev.code, ev.value)
                                elif ev.type == ecodes.EV_REL:
                                    if ev.code == ecodes.REL_X:
                                        rel_dx += float(ev.value)
                                    elif ev.code == ecodes.REL_Y:
                                        rel_dy += float(ev.value)
                                    else:
                                        self._handle_rel_event(ev.code, ev.value)
                                elif ev.type == ecodes.EV_ABS:
                                    abs_axes[ev.code] = ev.value
                        except OSError as exc:
                            if exc.errno in (errno.ENODEV, errno.EBADF):
                                try:
                                    sel.unregister(dev)
                                except Exception:
                                    pass
                                try:
                                    dev.close()
                                except Exception:
                                    pass
                            continue
                        if rel_dx != 0.0 or rel_dy != 0.0:
                            self._handle_rel_delta(rel_dx, rel_dy)
                        if abs_axes:
                            self._handle_abs_batch(dev.path, abs_axes)
            finally:
                sel.close()

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()
        return [d.name for d in self._devices]

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None
        aim_cb = None
        with self._lock:
            aim_cb = self._release_all_locked()
        if aim_cb:
            try:
                aim_cb(False)
            except Exception:
                pass
        for dev in self._devices:
            try:
                dev.close()
            except Exception:
                pass
        self._devices.clear()
        self._mouse_devices.clear()
        self._gamepad_devices.clear()
