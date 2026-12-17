from __future__ import annotations

import json
import struct
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from evdev import ecodes

import mapper_engine
import profiles
import scrcpy_touch


class FakeClient:
    def __init__(self) -> None:
        self.is_connected = True
        self.serial = "10.177.0.2:5555"
        self.events: list[tuple] = []

    def touch_down(self, pid: int, x: int, y: int, sw: int, sh: int) -> None:
        self.events.append(("down", pid, x, y, sw, sh))

    def touch_move(self, pid: int, x: int, y: int, sw: int, sh: int) -> None:
        self.events.append(("move", pid, x, y, sw, sh))

    def touch_up(self, pid: int, x: int, y: int, sw: int, sh: int) -> None:
        self.events.append(("up", pid, x, y, sw, sh))

    def tap(self, pid: int, x: int, y: int, sw: int, sh: int, duration_ms: int = 25) -> None:
        self.events.append(("tap", pid, x, y, sw, sh, duration_ms))

    def swipe(
        self,
        pid: int,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        sw: int,
        sh: int,
        duration_ms: int = 70,
        steps: int = 7,
    ) -> None:
        self.events.append(("swipe", pid, x1, y1, x2, y2, sw, sh, duration_ms, steps))

    def pinch(
        self,
        pid1: int,
        pid2: int,
        cx: int,
        cy: int,
        start_dist: int,
        end_dist: int,
        sw: int,
        sh: int,
        duration_ms: int = 120,
        steps: int = 8,
    ) -> None:
        self.events.append(("pinch", pid1, pid2, cx, cy, start_dist, end_dist, sw, sh))

    def set_serial(self, serial: str | None) -> None:
        self.serial = serial or ""

    def reconnect(self, connect_timeout: float = 5.0) -> bool:
        return True

    def close(self) -> None:
        pass

    def shutdown(self) -> None:
        pass


class FakeTracker:
    def __init__(self, dw: int = 1080, dh: int = 1920, frame: tuple[int, int, int, int] = (0, 0, 1080, 1920)) -> None:
        self.display_size = (dw, dh)
        self.window_frame = frame
        self.focused_package = "com.example.game"
        self.target_package: str | None = None
        self.serial = "10.177.0.2:5555"

    def set_target_package(self, pkg: str | None) -> None:
        self.target_package = pkg

    def set_serial(self, serial: str | None) -> None:
        self.serial = serial or ""

    def get_state(self):
        return self.display_size, self.window_frame, self.focused_package

    def get_orientation(self) -> str:
        _, (l, t, r, b), _ = self.get_state()
        return "landscape" if (r - l) >= (b - t) else "portrait"

    def norm_to_px(self, rx: float, ry: float) -> tuple[int, int, int, int]:
        l, t, r, b = self.window_frame
        w = max(1, r - l)
        h = max(1, b - t)
        return round(l + rx * w), round(t + ry * h), self.display_size[0], self.display_size[1]

    def stop(self) -> None:
        pass


class TestScrcpyTouch(unittest.TestCase):
    def test_encode_touch_packet_layout_and_clamping(self) -> None:
        pkt = scrcpy_touch.encode_touch_packet(
            scrcpy_touch.ACTION_DOWN, 5, -10, 5000, 1080, 1920
        )
        self.assertEqual(len(pkt), 32)
        msg_type, action, pid, x, y, sw, sh, pressure, _, _ = struct.unpack("!BBqiiHHHII", pkt)
        self.assertEqual(msg_type, scrcpy_touch.TYPE_INJECT_TOUCH_EVENT)
        self.assertEqual(action, scrcpy_touch.ACTION_DOWN)
        self.assertEqual(pid, 5)
        self.assertEqual(x, 0)
        self.assertEqual(y, 1919)
        self.assertEqual((sw, sh), (1080, 1920))
        self.assertEqual(pressure, 0xFFFF)

    def test_encode_touch_packet_up_and_invalid_pid(self) -> None:
        pkt = scrcpy_touch.encode_touch_packet(scrcpy_touch.ACTION_UP, 1, 100, 200, 1080, 1920)
        _, action, _, _, _, _, _, pressure, _, _ = struct.unpack("!BBqiiHHHII", pkt)
        self.assertEqual(action, scrcpy_touch.ACTION_UP)
        self.assertEqual(pressure, 0)
        with self.assertRaises(ValueError):
            scrcpy_touch.encode_touch_packet(scrcpy_touch.ACTION_DOWN, 0, 10, 10, 1080, 1920)

    def test_tracker_norm_to_px_and_orientation(self) -> None:
        tr = scrcpy_touch.DroidloomWindowTracker()
        tr.display_size = (1920, 1080)
        tr.window_frame = (100, 50, 1100, 650)
        self.assertEqual(tr.get_orientation(), "landscape")
        self.assertEqual(tr.norm_to_px(0.5, 0.5), (600, 350, 1920, 1080))
        tr.window_frame = (0, 0, 500, 900)
        self.assertEqual(tr.get_orientation(), "portrait")
        # Changing target package resets window_frame to display_size
        tr.set_target_package("com.new.game")
        self.assertEqual(tr.window_frame, (0, 0, 1920, 1080))


class TestKeyNormalization(unittest.TestCase):
    def test_aliases_and_display(self) -> None:
        self.assertEqual(mapper_engine.normalize_key_name("NUM1"), "KEY_KP1")
        self.assertEqual(mapper_engine.normalize_key_name("mb4"), "BTN_SIDE")
        self.assertEqual(mapper_engine.normalize_key_name("pad_a"), "BTN_SOUTH")
        self.assertEqual(mapper_engine.normalize_key_name("a"), "KEY_A")
        self.assertIsNone(mapper_engine.normalize_key_name("NOT_A_REAL_KEY_XYZ"))

        self.assertEqual(mapper_engine.format_key_display("KEY_KP1"), "NUM1")
        self.assertEqual(mapper_engine.format_key_display("BTN_SIDE"), "MB4")
        self.assertEqual(mapper_engine.format_key_display("BTN_SOUTH"), "PAD_A")


class TestProfiles(unittest.TestCase):
    def test_templates_and_validation(self) -> None:
        for key in profiles.PROFILE_TEMPLATES:
            prof = profiles.create_profile_from_template("com.test.app", name="Test", template_key=key)
            validated = profiles.validate_profile(prof)
            self.assertEqual(validated["package"], "com.test.app")
            self.assertIsInstance(validated["bindings"], list)

        with self.assertRaises(ValueError):
            profiles.validate_profile({"package": "../bad", "bindings": []})

        # Out-of-range coordinates are clamped and unknown binding types stripped
        sanitized = profiles.validate_profile(
            {
                "package": "com.test.clamp",
                "bindings": [
                    {"type": "tap", "keys": ["KEY_1"], "x": 4.2, "y": -0.5, "repeat_hz": 999},
                    {"type": "unknown_garbage", "x": 0.5},
                ],
            }
        )
        self.assertEqual(len(sanitized["bindings"]), 1)
        self.assertEqual(sanitized["bindings"][0]["x"], 1.0)
        self.assertEqual(sanitized["bindings"][0]["y"], 0.0)
        self.assertEqual(sanitized["bindings"][0]["repeat_hz"], 60.0)

    def test_import_export_and_settings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            with (
                mock.patch.object(profiles, "CONFIG_DIR", td_path),
                mock.patch.object(profiles, "PROFILES_DIR", td_path / "profiles"),
                mock.patch.object(profiles, "SETTINGS_PATH", td_path / "settings.json"),
            ):
                profiles.save_settings({"overlay_opacity": 0.65, "overlay_flash_only": True})
                loaded = profiles.load_settings()
                self.assertEqual(loaded["overlay_opacity"], 0.65)
                self.assertTrue(loaded["overlay_flash_only"])

                prof = profiles.create_profile_from_template("com.test.fps", "FPS", "fps")
                exp_path = td_path / "exported.json"
                profiles.export_profile(prof, exp_path)
                self.assertTrue(exp_path.exists())

                imp = profiles.import_profile(exp_path)
                self.assertEqual(imp["package"], "com.test.fps")
                self.assertTrue((td_path / "profiles" / "com.test.fps.json").exists())
                self.assertTrue(profiles.delete_profile("com.test.fps"))
                self.assertFalse((td_path / "profiles" / "com.test.fps.json").exists())
                self.assertFalse(profiles.delete_profile("../bad"))


class TestKeymapperEngine(unittest.TestCase):
    def _make_engine(self, bindings: list[dict]) -> tuple[mapper_engine.KeymapperEngine, FakeClient]:
        client = FakeClient()
        tracker = FakeTracker(1000, 2000, (0, 0, 1000, 2000))
        prof = {"package": "com.test", "name": "Test", "toggle_key": "KEY_F8", "bindings": bindings}
        eng = mapper_engine.KeymapperEngine(client=client, tracker=tracker, profile=prof, only_when_focused=False)
        return eng, client

    def test_tap_and_hold(self) -> None:
        eng, client = self._make_engine(
            [
                {"type": "tap", "keys": ["KEY_1"], "x": 0.5, "y": 0.5, "hold": False},
                {"type": "tap", "keys": ["KEY_2"], "x": 0.2, "y": 0.8, "hold": True},
            ]
        )
        eng._handle_key_event(ecodes.KEY_1, 1)
        eng._handle_key_event(ecodes.KEY_1, 0)
        self.assertEqual(client.events[0][:4], ("tap", 1, 500, 1000))

        eng._handle_key_event(ecodes.KEY_2, 1)
        eng._handle_key_event(ecodes.KEY_2, 0)
        self.assertEqual(client.events[1][:4], ("down", 2, 200, 1600))
        self.assertEqual(client.events[2][:4], ("up", 2, 200, 1600))

    def test_repeat_tap_stops_on_release(self) -> None:
        eng, client = self._make_engine(
            [{"type": "tap", "keys": ["KEY_3"], "x": 0.5, "y": 0.5, "repeat_hz": 20}]
        )
        eng._handle_key_event(ecodes.KEY_3, 1)
        time.sleep(0.08)
        eng._handle_key_event(ecodes.KEY_3, 0)
        taps = [e for e in client.events if e[0] == "tap"]
        self.assertGreaterEqual(len(taps), 1)

    def test_swipe_and_joystick(self) -> None:
        eng, client = self._make_engine(
            [
                {"type": "swipe", "keys": ["KEY_Q"], "x1": 0.2, "y1": 0.5, "x2": 0.8, "y2": 0.5},
                {
                    "type": "joystick",
                    "up": "KEY_W",
                    "down": "KEY_S",
                    "left": "KEY_A",
                    "right": "KEY_D",
                    "cx": 0.2,
                    "cy": 0.7,
                    "radius": 0.1,
                },
            ]
        )
        eng._handle_key_event(ecodes.KEY_Q, 1)
        self.assertEqual(client.events[0][:6], ("swipe", 100, 200, 1000, 800, 1000))

        eng._handle_key_event(ecodes.KEY_D, 1)
        eng._handle_key_event(ecodes.KEY_D, 0)
        kinds = [e[0] for e in client.events[1:]]
        self.assertEqual(kinds, ["down", "move", "up"])

    def test_macro_and_pinch_scroll(self) -> None:
        eng, client = self._make_engine(
            [
                {
                    "type": "macro",
                    "keys": ["KEY_M"],
                    "steps": [{"type": "tap", "x": 0.1, "y": 0.2, "delay_ms": 0}],
                },
                {
                    "type": "pinch",
                    "keys": ["KEY_Z"],
                    "x": 0.5,
                    "y": 0.5,
                    "direction": "out",
                    "scroll_wheel": True,
                },
            ]
        )
        eng._handle_key_event(ecodes.KEY_M, 1)
        time.sleep(0.05)
        self.assertTrue(any(e[0] == "tap" and e[2] == 100 for e in client.events))

        eng._handle_rel_event(ecodes.REL_WHEEL, 1)
        self.assertTrue(any(e[0] == "pinch" for e in client.events))

    def test_mouse_aim_toggle_move_and_recenter(self) -> None:
        aim_states: list[bool] = []
        eng, client = self._make_engine(
            [
                {
                    "type": "mouse_aim",
                    "toggle_key": "KEY_TAB",
                    "cx": 0.5,
                    "cy": 0.5,
                    "sensitivity": 1.0,
                    "reset_radius": 0.15,
                    "fire_x": 0.8,
                    "fire_y": 0.8,
                }
            ]
        )
        eng.on_aim_change = aim_states.append
        eng._handle_key_event(ecodes.KEY_TAB, 1)
        self.assertTrue(eng.mouse_aim_active)
        self.assertEqual(aim_states, [True])

        # Move mouse enough to trigger aim down + move, then recenter
        eng._handle_rel_event(ecodes.REL_X, 40)
        eng._handle_rel_event(ecodes.REL_X, 300)
        self.assertTrue(any(e[0] == "down" and e[1] == 80 for e in client.events))
        self.assertTrue(any(e[0] == "up" and e[1] == 80 for e in client.events))

        # LMB fires at fire_x/fire_y
        eng._handle_key_event(ecodes.BTN_LEFT, 1)
        eng._handle_key_event(ecodes.BTN_LEFT, 0)
        self.assertTrue(any(e[0] == "down" and e[1] == 81 for e in client.events))
        self.assertTrue(any(e[0] == "up" and e[1] == 81 for e in client.events))

        eng._handle_key_event(ecodes.KEY_TAB, 1)
        self.assertFalse(eng.mouse_aim_active)
        self.assertEqual(aim_states, [True, False])

    def test_batched_rel_delta_multi_hold_and_suspension(self) -> None:
        eng, client = self._make_engine(
            [
                {"type": "tap", "keys": ["KEY_1"], "x": 0.2, "y": 0.2, "hold": True},
                {"type": "tap", "keys": ["KEY_1"], "x": 0.8, "y": 0.8, "hold": True},
                {
                    "type": "macro",
                    "keys": ["KEY_M"],
                    "steps": [{"type": "tap", "x": 0.5, "y": 0.5, "delay_ms": 0}],
                },
                {
                    "type": "mouse_aim",
                    "toggle_key": "KEY_TAB",
                    "cx": 0.5,
                    "cy": 0.5,
                    "sensitivity": 1.0,
                },
            ]
        )
        # Single key holding two simultaneous pointers releases both cleanly
        eng._handle_key_event(ecodes.KEY_1, 1)
        eng._handle_key_event(ecodes.KEY_1, 0)
        downs = [e for e in client.events if e[0] == "down"]
        ups = [e for e in client.events if e[0] == "up"]
        self.assertEqual(len(downs), 2)
        self.assertEqual(len(ups), 2)

        # Macro finishes and cleans up its cancel event (no memory leak)
        eng._handle_key_event(ecodes.KEY_M, 1)
        time.sleep(0.05)
        self.assertEqual(len(eng._macro_cancels), 0)

        # Batched diagonal mouse delta emits a single touch_move instead of two
        client.events.clear()
        eng._handle_key_event(ecodes.KEY_TAB, 1)
        eng._handle_rel_delta(25.0, -30.0)
        moves = [e for e in client.events if e[0] == "move" and e[1] == 80]
        self.assertEqual(len(moves), 1)

        # Suspended mode blocks touch injection and releases aim, while capture still works
        captured: list[str] = []
        eng.set_suspended(True)
        self.assertFalse(eng.mouse_aim_active)
        client.events.clear()
        eng._handle_key_event(ecodes.KEY_1, 1)
        self.assertEqual(client.events, [])

        eng.set_capture_callback(captured.append)
        eng._handle_key_event(ecodes.KEY_KP5, 1)
        self.assertEqual(captured, ["KEY_KP5"])
        eng.set_capture_callback(None)
        eng.set_suspended(False)


if __name__ == "__main__":
    unittest.main()
