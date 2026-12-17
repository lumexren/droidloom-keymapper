# droidloom-keymapper

Keyboard, mouse, and gamepad-to-touch keymapper for [Droidloom](https://github.com/denialwm/droidloom) on Linux. Supports tap (single, hold, rapid-fire repeat), swipe, `WASD` / analog joystick, multi-step macro, pinch-to-zoom, and FPS/TPS mouse aim bindings, with a visual profile editor, auto-profile switching, system tray support, and an on-screen touch overlay.

## Requirements

- Linux (Wayland or X11)
- `python3` (3.10+), `adb`, `scrcpy`
- Optional: `grim`, `spectacle`, `gnome-screenshot`, or `scrot` for live screenshot capture in the visual editor
- Optional: `python-gobject` for KDE Plasma 6 focus tracking
- Input device permissions:
  ```bash
  sudo usermod -aG input "$USER"
  # log out and back in
  ```

## Install

### Packages

- **Arch Linux (AUR):**
  ```bash
  yay -S droidloom-keymapper
  # or prebuilt release archive:
  yay -S droidloom-keymapper-bin
  ```
- **Debian / Ubuntu (`.deb`), Fedora / openSUSE (`.rpm`), Arch (`.pkg.tar.zst`):** Download from [GitHub Releases](https://github.com/lumexren/droidloom-keymapper/releases).

### From source

```bash
git clone https://github.com/lumexren/droidloom-keymapper.git
cd droidloom-keymapper
./install.sh
```

This sets up `.venv`, installs dependencies, and adds `droidloom-keymapper` to `~/.local/bin` and your application menu.

## Usage

```bash
droidloom-keymapper            # start GUI
droidloom-keymapper --check    # verify setup and connection
droidloom-keymapper --headless # run without GUI
```

- Press `F8` anytime to toggle active/paused.
- Use **Visual Editor / Calibrate** to drag tap, swipe, joystick, mouse aim (`LMB`/`RMB`), macro, and pinch markers onto a live screenshot (or load a PNG manually), and edit per-binding properties (`Hold`, `Repeat Hz`, `Duration`, `Radius`, `Sensitivity`, `Scroll wheel zoom`).
- In the key capture dialog, press any key or button directly—including Numpad (`NUM0`–`NUM9`), mouse side buttons (`MB4`, `MB5`), and gamepad buttons (`PAD_A`, `PAD_B`, `PAD_X`, `PAD_Y`, `PAD_L1`/`R1`/`L2`/`R2`)—or toggle **Auto Capture: OFF** to type key names manually.
- Built-in profile templates (`Generic Starter`, `Endless Runner`, `MOBA / Brawl Stars`, `FPS / TPS`), JSON profile **Import / Export**, automatic profile switching on game focus, ADB device selector, and system tray integration.
- Set `SCRCPY_SERVER_PATH=/path/to/scrcpy-server` if your distro installs it outside `/usr/share/scrcpy/scrcpy-server`.

### CLI flags

- `--profile <package>`: Android package name to load on startup (default: auto-detect)
- `--serial <serial>`: ADB device serial (default: auto-detect)
- `--headless`: run without opening the Qt6 window
- `--check`: run diagnostics and exit

## Compositor Support

| Compositor | Focus Gating | Window Geometry & Crop |
| --- | --- | --- |
| KDE Plasma 6 | Yes | Yes |
| Hyprland | Yes | Yes |
| Sway | Yes | Yes |
| Niri | Yes | Manual PNG / full screen |
| GNOME / Other Wayland / X11 | Manual (`F8`) | Manual PNG / full screen |

## Profiles

Profiles are saved in `~/.config/droidloom-keymapper/profiles/<package>.json`:

```json
{
  "package": "example.game",
  "name": "Example Game",
  "toggle_key": "KEY_F8",
  "bindings": [
    {
      "type": "swipe",
      "label": "Swipe Left (A)",
      "keys": ["KEY_A", "KEY_LEFT"],
      "x1": 0.65, "y1": 0.50,
      "x2": 0.25, "y2": 0.50,
      "duration_ms": 70, "steps": 7
    },
    {
      "type": "tap",
      "label": "Action 1",
      "keys": ["KEY_1", "KEY_KP1"],
      "x": 0.25, "y": 0.88,
      "hold": false
    },
    {
      "type": "joystick",
      "label": "WASD Joystick",
      "up": "KEY_W", "down": "KEY_S", "left": "KEY_A", "right": "KEY_D",
      "cx": 0.22, "cy": 0.72, "radius": 0.12
    }
  ]
}
```

---

<div align="center">

**Built with ❤️ by lumexren**

*Star ⭐ this repo if you find it useful!*

This project is licensed under the **GNU General Public License v3.0**. See [LICENSE](./LICENSE) for details.

</div>
