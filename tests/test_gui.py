from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PyQt6.QtWidgets import QApplication
    import qt_gui
    _HAS_QT = True
except Exception:
    _HAS_QT = False

import mapper_engine
import profiles
from tests.test_core import FakeClient, FakeTracker


@unittest.skipUnless(_HAS_QT, "PyQt6 is not installed")
class TestQtGui(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        qt_gui._apply_dark_theme(cls.app)

    def _make_stack(self, template: str = "fps"):
        prof = profiles.create_profile_from_template("com.test.game", "Test Game", template)
        client = FakeClient()
        tracker = FakeTracker()
        eng = mapper_engine.KeymapperEngine(client, tracker, prof, only_when_focused=False)
        return prof, client, tracker, eng

    def test_new_profile_dialog_validation_and_creation(self) -> None:
        dlg = qt_gui.NewProfileDialog(None, suggested_pkg="com.sega.sprint")
        dlg.show()
        self.assertEqual(dlg.name_edit.text(), "Sprint")

        # Invalid package shows inline error without crashing
        dlg.pkg_edit.setText("../invalid")
        dlg._on_create()
        self.assertTrue(dlg.err_lbl.isVisible())
        self.assertIsNone(dlg.result_profile)

        # Valid package + template creates validated profile
        dlg.pkg_edit.setText("com.supercell.brawlstars")
        idx = dlg.tpl_combo.findData("moba")
        dlg.tpl_combo.setCurrentIndex(idx)
        dlg._on_create()
        self.assertIsNotNone(dlg.result_profile)
        assert dlg.result_profile is not None
        self.assertEqual(dlg.result_profile["package"], "com.supercell.brawlstars")
        self.assertGreater(len(dlg.result_profile["bindings"]), 0)
        dlg.close()

    def test_visual_editor_selection_edit_and_delete_to_empty(self) -> None:
        prof, _client, _tracker, eng = self._make_stack("fps")
        saved: list[dict] = []
        ed = qt_gui.VisualEditorDialog(
            None, prof, (1920, 1080), eng, None, saved.append, initial_selected=2
        )
        ed.show()
        self.assertEqual(ed.canvas.selected_idx, 2)
        self.assertTrue(ed.props_card.isVisible())

        # Edit tap properties
        ed.prop_label.setText("Super Jump")
        ed.prop_hold.setChecked(True)
        ed.prop_repeat_hz.setValue(12)
        self.assertEqual(ed.profile["bindings"][2]["label"], "Super Jump")
        self.assertEqual(ed.profile["bindings"][2]["repeat_hz"], 12)

        # Delete all bindings one by one and ensure props_card hides cleanly at 0
        while ed.profile["bindings"]:
            ed._delete_selected()
        self.assertIsNone(ed.canvas.selected_idx)
        self.assertFalse(ed.props_card.isVisible())

        ed._save_and_close()
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["bindings"], [])

    def test_overlay_cached_meta_and_flash_modes(self) -> None:
        prof, *_ = self._make_stack("fps")
        prof["bindings"].extend(
            [
                {"type": "macro", "keys": ["KEY_M"], "steps": [{"type": "tap", "x": 0.5, "y": 0.5}]},
                {"type": "pinch", "keys": [], "x": 0.5, "y": 0.5, "scroll_wheel": True},
            ]
        )
        ov = qt_gui.TouchOverlayWindow(prof["bindings"])
        ov.resize(800, 450)
        self.assertEqual(len(ov._draw_meta), len(prof["bindings"]))
        ov.set_opacity(0.6)
        ov.set_flash_only(False)
        ov.repaint()

        ov.set_flash_only(True)
        for k in ("TAB", "LMB", "RMB", "W", "M", "WHEEL"):
            ov.flash_key(k)
            ov.repaint()
        ov.close()

    def test_main_window_prefs_drawer_async_adb_and_debounced_save(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            with (
                mock.patch.object(profiles, "CONFIG_DIR", td_path),
                mock.patch.object(profiles, "PROFILES_DIR", td_path / "profiles"),
                mock.patch.object(profiles, "SETTINGS_PATH", td_path / "settings.json"),
                mock.patch.object(qt_gui, "list_adb_devices", return_value=["10.177.0.2:5555"]),
            ):
                prof, client, tracker, eng = self._make_stack("fps")
                profiles.save_profile(prof)

                win = qt_gui.KeymapperWindow(client, tracker, eng, prof, focus_monitor=None)
                win.show()

                # Preferences drawer starts collapsed and toggles via prefs_btn
                self.assertFalse(win.prefs_card.isVisible())
                win.prefs_btn.setChecked(True)
                self.assertTrue(win.prefs_card.isVisible())

                # Single ADB device keeps header compact; 2+ devices reveals selector
                win._apply_adb_devices(["10.177.0.2:5555"])
                self.assertFalse(win.adb_combo.isVisible())
                win._apply_adb_devices(["10.177.0.2:5555", "emulator-5554"])
                self.assertTrue(win.adb_combo.isVisible())

                # Slider drag debounces settings write and flushes cleanly on close
                win.opacity_slider.setValue(70)
                self.assertTrue(win._settings_save_timer.isActive())

                win._quitting = True
                win.close()
                self.assertFalse(win._settings_save_timer.isActive())
                saved_cfg = profiles.load_settings()
                self.assertEqual(saved_cfg["overlay_opacity"], 0.7)


if __name__ == "__main__":
    unittest.main()
