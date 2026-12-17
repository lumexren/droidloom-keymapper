#!/usr/bin/env python3
from __future__ import annotations

import argparse
import signal
import sys
import time
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from compositor import CompositorMonitor
from mapper_engine import KeymapperEngine, discover_keyboard_devices
from profiles import ensure_profiles_dir, list_profiles, load_profile
from qt_gui import run_qt_app
from scrcpy_touch import DroidloomWindowTracker, SCRCPY_SERVER_LOCAL, SCRCPY_VERSION, ScrcpyTouchClient


def _select_initial_profile(requested_pkg: str | None, tracker: DroidloomWindowTracker | None = None) -> dict:
    ensure_profiles_dir()
    if requested_pkg:
        prof = load_profile(requested_pkg)
        if prof is not None:
            return prof

    if tracker is not None:
        _, _, focused = tracker.get_state()
        if focused:
            prof = load_profile(focused)
            if prof is not None:
                return prof

    all_p = list_profiles()
    if not all_p:
        raise RuntimeError("No profiles found.")
    return all_p[0]


def run_check(serial: str | None, package: str | None) -> int:
    print(f"[OK] scrcpy config: version={SCRCPY_VERSION}, server={SCRCPY_SERVER_LOCAL}")
    tracker = DroidloomWindowTracker(serial=serial, target_package=package)
    tracker.refresh()

    prof = _select_initial_profile(package, tracker)
    tracker.set_target_package(prof["package"])
    tracker.refresh()
    print(f"[OK] Profile loaded: {prof.get('name')} ({prof.get('package')}), {len(prof.get('bindings', []))} bindings")

    kbds = discover_keyboard_devices()
    if not kbds:
        print("[ERROR] No evdev keyboard device found", file=sys.stderr)
        return 1
    print(f"[OK] Keyboard devices ({len(kbds)}): {[d.name for d in kbds]}")
    for d in kbds:
        d.close()

    print(f"[OK] Droidloom window state: {tracker.get_state()}")

    client = ScrcpyTouchClient(serial=serial)
    client.start()
    print(f"[OK] scrcpy-server handshake succeeded (serial={client.serial}, port={client.port})")
    client.shutdown()

    fm = CompositorMonitor(target_package=prof["package"])
    if fm.start(wait_timeout=1.5):
        cls, name, cap = fm.get_active_window()
        print(
            f"[OK] Compositor focus tracking active (backend={fm.backend_name}, "
            f"active window: class={cls!r}, name={name!r}, caption={cap!r})"
        )
        print(f"[OK] Target window geometry: {fm.get_target_geometry()}")
    else:
        print("[WARN] Compositor focus tracking unavailable (focus gating will be disabled)")
    fm.stop()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Low-latency Linux Wayland keymapper for Droidloom")
    parser.add_argument("--serial", help="ADB device serial/address (default: auto-detect)", default=None)
    parser.add_argument("--profile", help="Initial profile Android package name (default: auto-detect)", default=None)
    parser.add_argument("--headless", action="store_true", help="Run in headless mode without GUI")
    parser.add_argument("--version", action="version", version="droidloom-keymapper 1.1.0")
    parser.add_argument("--check", action="store_true", help="Verify system setup and connection, then exit")
    args = parser.parse_args()

    if args.check:
        return run_check(args.serial, args.profile)

    tracker = DroidloomWindowTracker(serial=args.serial, target_package=args.profile)
    tracker.start(interval=5.0)

    try:
        profile = _select_initial_profile(args.profile, tracker)
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1
    tracker.set_target_package(profile["package"])

    client = ScrcpyTouchClient(serial=args.serial)
    try:
        client.start()
    except Exception as exc:
        if args.headless:
            raise
        print(f"[WARN] Initial connection failed (will auto-reconnect in GUI): {exc}", file=sys.stderr)

    focus_monitor = CompositorMonitor(target_package=profile["package"])
    focus_monitor.start(wait_timeout=1.5)

    engine = KeymapperEngine(
        client=client,
        tracker=tracker,
        profile=profile,
        focus_monitor=focus_monitor,
        only_when_focused=True,
    )
    kbd_names = engine.start()
    print(
        f"Droidloom Keymapper started | Profile: {profile['package']} | "
        f"Devices: {kbd_names} | Compositor: {focus_monitor.backend_name}"
    )

    if args.headless:
        focus_monitor.on_focus_change = engine.on_focus_changed

        def _stop(_sig: int, _frame: object) -> None:
            engine.stop()
            tracker.stop()
            focus_monitor.stop()
            client.shutdown()
            sys.exit(0)

        signal.signal(signal.SIGINT, _stop)
        signal.signal(signal.SIGTERM, _stop)
        while True:
            time.sleep(1.0)
    else:
        return run_qt_app(
            client=client,
            tracker=tracker,
            engine=engine,
            initial_profile=profile,
            focus_monitor=focus_monitor,
        )


if __name__ == "__main__":
    raise SystemExit(main())
