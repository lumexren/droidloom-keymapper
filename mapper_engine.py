from __future__ import annotations

import math
import selectors
import sys
import threading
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
}

_DISPLAY_OVERRIDES: Dict[str, str] = {
    "KEY_KPENTER": "NUM_ENTER",
    "KEY_KPPLUS": "NUM+",
    "KEY_KPMINUS": "NUM-",
    "KEY_KPASTERISK": "NUM*",
    "KEY_KPSLASH": "NUM/",
    "KEY_KPDOT": "NUM.",
}


def normalize_key_name(raw: str) -> Optional[str]:
    """Normalize user-entered key names/aliases (e.g. NUM1, KP1, A) to evdev KEY_*."""
    s = raw.strip().upper().replace(" ", "")
    if not s:
        return None
    if s in _KEY_ALIASES:
        cand = _KEY_ALIASES[s]
    elif s.startswith("KEY_"):
        cand = s
    elif s.startswith("KP") and len(s) >= 3:
        cand = f"KEY_{s}"
    else:
        cand = f"KEY_{s}"
    return cand if isinstance(ecodes.ecodes.get(cand), int) else None


def format_key_display(key_name: str) -> str:
    """Format evdev KEY_* name for compact UI display (e.g. KEY_KP1 -> NUM1)."""
    k = str(key_name).strip().upper()
    if k in _DISPLAY_OVERRIDES:
        return _DISPLAY_OVERRIDES[k]
    if k.startswith("KEY_KP") and len(k) == 7 and k[-1].isdigit():
        return f"NUM{k[-1]}"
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


_MOUSE_BUTTON_CODES = (ecodes.BTN_LEFT, ecodes.BTN_RIGHT, ecodes.BTN_MIDDLE)


def _key_name_to_code(name: str) -> Optional[int]:
    code = ecodes.ecodes.get(name)
    return int(code) if isinstance(code, int) else None


class KeymapperEngine:
    """Listens to host evdev keyboards and injects touch/swipe/joystick events."""

    def __init__(
        self,
        client: ScrcpyTouchClient,
        tracker: DroidloomWindowTracker,
        profile: Dict[str, Any],
        focus_monitor: Optional["CompositorMonitor"] = None,
        only_when_focused: bool = True,
        on_status_change: Optional[Callable[[bool], None]] = None,
        on_key_debug: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.client = client
        self.tracker = tracker
        self.focus_monitor = focus_monitor
        self.only_when_focused: bool = only_when_focused
        self.on_status_change = on_status_change
        self.on_key_debug = on_key_debug
        self._capture_cb: Optional[Callable[[str], None]] = None

        self._lock = threading.Lock()
        self.enabled: bool = True
        self.profile: Dict[str, Any] = {}
        self._toggle_code: int = ecodes.KEY_F8

        # Compiled bindings
        self._tap_by_code: Dict[int, List[Tuple[int, Dict[str, Any]]]] = {}
        self._swipe_by_code: Dict[int, List[Dict[str, Any]]] = {}
        self._joysticks: List[Dict[str, Any]] = []
        self._joy_by_code: Dict[int, List[Tuple[int, str]]] = {}

        # Active pointer states
        self._held_taps: Dict[int, Tuple[int, int, int, int, int]] = {}  # code -> (pid, x, y, dw, dh)
        self._joy_dirs: Dict[int, Set[str]] = {}  # joy_idx -> {"up","down","left","right"}
        self._joy_active: Dict[int, Tuple[int, int, int, int, int]] = {}  # joy_idx -> (pid, x, y, dw, dh)
        self._mouse_buttons_down: Set[int] = set()
        self._swipe_pid: int = 100

        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._devices: List[evdev.InputDevice] = []

        self.load_profile(profile)

    def load_profile(self, profile: Dict[str, Any]) -> None:
        with self._lock:
            self._release_all_locked()
            self.profile = profile
            toggle_name = str(profile.get("toggle_key", "KEY_F8"))
            self._toggle_code = _key_name_to_code(toggle_name) or ecodes.KEY_F8

            self._tap_by_code.clear()
            self._swipe_by_code.clear()
            self._joysticks.clear()
            self._joy_by_code.clear()

            next_tap_pid = 1
            for b in profile.get("bindings", []):
                btype = b.get("type")
                if btype == "tap":
                    pid = next_tap_pid
                    next_tap_pid += 1
                    for k in b.get("keys", []):
                        code = _key_name_to_code(k)
                        if code is not None:
                            self._tap_by_code.setdefault(code, []).append((pid, b))
                elif btype == "swipe":
                    for k in b.get("keys", []):
                        code = _key_name_to_code(k)
                        if code is not None:
                            self._swipe_by_code.setdefault(code, []).append(b)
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

            pkg = profile.get("package")
            if pkg:
                self.tracker.set_target_package(pkg)

    def set_only_when_focused(self, value: bool) -> None:
        with self._lock:
            self.only_when_focused = bool(value)
            if self.only_when_focused and self.focus_monitor and self.focus_monitor.available:
                if not self.focus_monitor.is_package_focused(str(self.profile.get("package", ""))):
                    self._release_all_locked()

    def on_focus_changed(self, _cls: str, _name: str, _cap: str) -> None:
        with self._lock:
            if self.only_when_focused and self.focus_monitor and self.focus_monitor.available:
                if not self.focus_monitor.is_package_focused(str(self.profile.get("package", ""))):
                    self._release_all_locked()

    def set_capture_callback(self, cb: Optional[Callable[[str], None]]) -> None:
        with self._lock:
            self._capture_cb = cb

    def set_enabled(self, value: bool) -> None:
        with self._lock:
            self.enabled = bool(value)
            if not self.enabled:
                self._release_all_locked()
            cb = self.on_status_change
        if cb:
            try:
                cb(self.enabled)
            except Exception:
                pass

    def toggle_enabled(self) -> bool:
        with self._lock:
            self.enabled = not self.enabled
            if not self.enabled:
                self._release_all_locked()
            new_state = self.enabled
            cb = self.on_status_change
        if cb:
            try:
                cb(new_state)
            except Exception:
                pass
        return new_state

    def _release_all_locked(self) -> None:
        for code, (pid, x, y, dw, dh) in list(self._held_taps.items()):
            try:
                self.client.touch_up(pid, x, y, dw, dh)
            except Exception:
                pass
        self._held_taps.clear()

        for j_idx, (pid, x, y, dw, dh) in list(self._joy_active.items()):
            try:
                self.client.touch_up(pid, x, y, dw, dh)
            except Exception:
                pass
        self._joy_active.clear()
        for dirs in self._joy_dirs.values():
            dirs.clear()

    def _next_swipe_pid(self) -> int:
        pid = self._swipe_pid
        self._swipe_pid += 1
        if self._swipe_pid > 199:
            self._swipe_pid = 100
        return pid

    def _update_joystick_locked(self, j_idx: int) -> None:
        j = self._joysticks[j_idx]
        dirs = self._joy_dirs.get(j_idx, set())
        pid = int(j["pid"])

        dx = (1.0 if "right" in dirs else 0.0) - (1.0 if "left" in dirs else 0.0)
        dy = (1.0 if "down" in dirs else 0.0) - (1.0 if "up" in dirs else 0.0)

        if dx == 0.0 and dy == 0.0:
            active = self._joy_active.pop(j_idx, None)
            if active is not None:
                _, x, y, dw, dh = active
                try:
                    self.client.touch_up(pid, x, y, dw, dh)
                except Exception:
                    pass
            return

        mag = math.hypot(dx, dy)
        nx = dx / mag
        ny = dy / mag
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

    def _handle_key_event(self, code: int, value: int) -> None:
        if value == 2:
            return  # ignore auto-repeat

        if code in _MOUSE_BUTTON_CODES:
            with self._lock:
                if value == 1:
                    self._mouse_buttons_down.add(code)
                elif value == 0:
                    self._mouse_buttons_down.discard(code)
            return

        if code == self._toggle_code:
            if value == 1:
                self.toggle_enabled()
            return

        with self._lock:
            if self._capture_cb is not None:
                if value == 1:
                    kname = ecodes.KEY.get(code, str(code))
                    if isinstance(kname, list):
                        kname = kname[0]
                    cb = self._capture_cb
                    try:
                        cb(str(kname))
                    except Exception:
                        pass
                return

            if not self.enabled or not self.client.is_connected:
                return

            if self.only_when_focused and self.focus_monitor and self.focus_monitor.available:
                pkg = str(self.profile.get("package", ""))
                if not self.focus_monitor.is_package_focused(pkg):
                    return

            if value == 1 and (
                code not in self._swipe_by_code
                and code not in self._tap_by_code
                and code not in self._joy_by_code
            ):
                return
            if value == 0 and code not in self._held_taps and code not in self._joy_by_code:
                return

            debug_msg: Optional[str] = None
            kname = ecodes.KEY.get(code, str(code))
            if isinstance(kname, list):
                kname = kname[0]
            short_k = format_key_display(str(kname))

            if value == 1:
                if self._mouse_buttons_down:
                    return

                if code in self._swipe_by_code:
                    for b in self._swipe_by_code[code]:
                        x1, y1, dw, dh = self.tracker.norm_to_px(float(b["x1"]), float(b["y1"]))
                        x2, y2, _, _ = self.tracker.norm_to_px(float(b["x2"]), float(b["y2"]))
                        self.client.swipe(
                            100,
                            x1,
                            y1,
                            x2,
                            y2,
                            dw,
                            dh,
                            duration_ms=int(b.get("duration_ms", 70)),
                            steps=int(b.get("steps", 7)),
                        )
                        debug_msg = f"{short_k} → swipe ({x1},{y1})→({x2},{y2})"

                if code in self._tap_by_code:
                    for pid, b in self._tap_by_code[code]:
                        px, py, dw, dh = self.tracker.norm_to_px(float(b["x"]), float(b["y"]))
                        try:
                            if b.get("hold", False):
                                self.client.touch_down(pid, px, py, dw, dh)
                                self._held_taps[code] = (pid, px, py, dw, dh)
                            else:
                                self.client.tap(pid, px, py, dw, dh, duration_ms=25)
                            debug_msg = f"{short_k} → tap ({px},{py})"
                        except Exception as exc:
                            print(f"[keymapper] touch_down error: {exc}", file=sys.stderr, flush=True)

                if code in self._joy_by_code:
                    for j_idx, dname in self._joy_by_code[code]:
                        self._joy_dirs.setdefault(j_idx, set()).add(dname)
                        self._update_joystick_locked(j_idx)
                    debug_msg = f"{short_k} → joy {dname}"

            elif value == 0:
                held = self._held_taps.pop(code, None)
                if held is not None:
                    pid, px, py, dw, dh = held
                    try:
                        self.client.touch_up(pid, px, py, dw, dh)
                    except Exception as exc:
                        print(f"[keymapper] touch_up error: {exc}", file=sys.stderr, flush=True)

                if code in self._joy_by_code:
                    for j_idx, dname in self._joy_by_code[code]:
                        self._joy_dirs.setdefault(j_idx, set()).discard(dname)
                        self._update_joystick_locked(j_idx)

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
        mice = discover_mouse_devices({d.path for d in kbds})
        self._devices = kbds + mice

        self._stop_evt.clear()
        sel = selectors.DefaultSelector()
        for dev in self._devices:
            sel.register(dev, selectors.EVENT_READ)

        def _loop() -> None:
            try:
                while not self._stop_evt.is_set():
                    for key, _ in sel.select(timeout=0.2):
                        dev = key.fileobj
                        try:
                            for ev in dev.read():
                                if ev.type == ecodes.EV_KEY:
                                    self._handle_key_event(ev.code, ev.value)
                        except OSError:
                            continue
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
        with self._lock:
            self._release_all_locked()
        for dev in self._devices:
            try:
                dev.close()
            except Exception:
                pass
        self._devices.clear()
