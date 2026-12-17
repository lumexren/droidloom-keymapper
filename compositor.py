from __future__ import annotations

import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

from PIL import Image

try:
    from gi.repository import Gio, GLib
    _HAS_GIO = True
except Exception:
    _HAS_GIO = False


BUS_NAME = f"io.droidloom.Keymapper.p{os.getpid()}"
OBJ_PATH = "/Focus"
IFACE_NAME = "io.droidloom.Keymapper.Focus"
SCRIPT_PLUGIN_NAME = f"droidloom_keymapper_focus_{os.getpid()}"
OVERLAY_CAPTION = "DroidloomKeymapperOverlay"

INTROSPECTION_XML = f"""
<node>
  <interface name="{IFACE_NAME}">
    <method name="SetActiveWindow">
      <arg type="s" name="resource_class" direction="in"/>
      <arg type="s" name="resource_name" direction="in"/>
      <arg type="s" name="caption" direction="in"/>
    </method>
    <method name="SetTargetGeometry">
      <arg type="s" name="package" direction="in"/>
      <arg type="i" name="x" direction="in"/>
      <arg type="i" name="y" direction="in"/>
      <arg type="i" name="w" direction="in"/>
      <arg type="i" name="h" direction="in"/>
      <arg type="i" name="screen_w" direction="in"/>
      <arg type="i" name="screen_h" direction="in"/>
    </method>
  </interface>
</node>
"""


def _build_kwin_js(target_package: str) -> str:
    pkg_escaped = target_package.replace("\\", "\\\\").replace('"', '\\"')
    return f"""var TARGET_PKG = "{pkg_escaped}".toLowerCase();
var OVERLAY_CAPTION = "{OVERLAY_CAPTION}";
var _hookedGame = null;

function reportActive(w) {{
    if (w && w.caption === OVERLAY_CAPTION) {{
        var gw = findGameWindow();
        if (gw && !gw.minimized) {{
            workspace.activeWindow = gw;
        }}
        return;
    }}
    var cls = w ? (w.resourceClass || "") : "";
    var name = w ? (w.resourceName || "") : "";
    var cap = w ? (w.caption || "") : "";
    callDBus("{BUS_NAME}", "{OBJ_PATH}", "{IFACE_NAME}", "SetActiveWindow", String(cls), String(name), String(cap));
}}

function isGameWindow(w) {{
    if (!w) return false;
    var cls = String(w.resourceClass || "").toLowerCase();
    var name = String(w.resourceName || "").toLowerCase();
    if (cls.indexOf("keymapper") !== -1 || name.indexOf("keymapper") !== -1) return false;
    return Boolean(TARGET_PKG && (cls.indexOf(TARGET_PKG) !== -1 || name.indexOf(TARGET_PKG) !== -1));
}}

function findGameWindow() {{
    var wins = workspace.windowList();
    var fallback = null;
    for (var i = 0; i < wins.length; i++) {{
        var w = wins[i];
        if (!w || w.caption === OVERLAY_CAPTION) continue;
        var cls = String(w.resourceClass || "").toLowerCase();
        var name = String(w.resourceName || "").toLowerCase();
        if (cls.indexOf("keymapper") !== -1 || name.indexOf("keymapper") !== -1) continue;
        if (isGameWindow(w)) return w;
        if (!fallback && (name === "droidloom-wayland" || cls.indexOf("droidloom-wayland") !== -1)) {{
            fallback = w;
        }}
    }}
    return fallback;
}}

function findOverlayWindow() {{
    var wins = workspace.windowList();
    for (var i = 0; i < wins.length; i++) {{
        if (wins[i] && wins[i].caption === OVERLAY_CAPTION) return wins[i];
    }}
    return null;
}}

function syncGeometry() {{
    var gw = findGameWindow();
    if (!gw || gw.minimized) {{
        callDBus("{BUS_NAME}", "{OBJ_PATH}", "{IFACE_NAME}", "SetTargetGeometry", "", 0, 0, 0, 0, 0, 0);
        return;
    }}
    if (_hookedGame !== gw) {{
        if (_hookedGame) {{
            try {{ if (_hookedGame.frameGeometryChanged) _hookedGame.frameGeometryChanged.disconnect(syncGeometry); }} catch (e) {{}}
            try {{ if (_hookedGame.minimizedChanged) _hookedGame.minimizedChanged.disconnect(syncGeometry); }} catch (e) {{}}
        }}
        _hookedGame = gw;
        if (gw.frameGeometryChanged) gw.frameGeometryChanged.connect(syncGeometry);
        if (gw.minimizedChanged) gw.minimizedChanged.connect(syncGeometry);
    }}
    var cg = gw.clientGeometry || gw.frameGeometry;
    var vs = workspace.virtualScreenSize || {{width: 1920, height: 1080}};
    callDBus(
        "{BUS_NAME}", "{OBJ_PATH}", "{IFACE_NAME}", "SetTargetGeometry",
        String(gw.resourceClass || gw.resourceName || ""),
        Math.round(cg.x), Math.round(cg.y), Math.round(cg.width), Math.round(cg.height),
        Math.round(vs.width), Math.round(vs.height)
    );
    var ov = findOverlayWindow();
    if (ov) {{
        ov.keepAbove = true;
        ov.skipTaskbar = true;
        ov.skipPager = true;
        ov.skipSwitcher = true;
        var fg = ov.frameGeometry;
        if (!fg || Math.round(fg.x) !== Math.round(cg.x) || Math.round(fg.y) !== Math.round(cg.y) || Math.round(fg.width) !== Math.round(cg.width) || Math.round(fg.height) !== Math.round(cg.height)) {{
            ov.frameGeometry = cg;
        }}
        if (workspace.activeWindow === ov && !gw.minimized) {{
            workspace.activeWindow = gw;
        }}
    }}
}}

if (workspace.windowActivated) {{
    workspace.windowActivated.connect(function(w) {{
        reportActive(w);
        syncGeometry();
    }});
    reportActive(workspace.activeWindow);
}}
if (workspace.windowAdded) {{
    workspace.windowAdded.connect(function(_w) {{
        syncGeometry();
    }});
}}
if (workspace.windowRemoved) {{
    workspace.windowRemoved.connect(function(_w) {{
        syncGeometry();
    }});
}}
syncGeometry();
"""


def _crop_to_geom(img: Image.Image, geom: Optional[Tuple[int, int, int, int, int, int]]) -> Image.Image:
    if geom is None:
        return img
    gx, gy, gw, gh, sw, sh = geom
    if gw > 20 and gh > 20 and sw > 0 and sh > 0:
        sx = img.width / float(sw)
        sy = img.height / float(sh)
        left = max(0, int(round(gx * sx)))
        top = max(0, int(round(gy * sy)))
        right = min(img.width, int(round((gx + gw) * sx)))
        bottom = min(img.height, int(round((gy + gh) * sy)))
        if right > left + 10 and bottom > top + 10:
            return img.crop((left, top, right, bottom))
    return img


def capture_game_screenshot(
    geom: Optional[Tuple[int, int, int, int, int, int]],
) -> Optional[str]:
    """Capture game window screenshot across Wayland (grim/spectacle/gnome-screenshot) or X11 (scrot)."""
    cache_dir = Path.home() / ".cache" / "droidloom-keymapper"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_path = cache_dir / "game_capture.png"

    if shutil.which("grim"):
        try:
            cmd = ["grim"]
            if geom is not None and geom[2] > 20 and geom[3] > 20:
                gx, gy, gw, gh, _sw, _sh = geom
                cmd.extend(["-g", f"{gx},{gy} {gw}x{gh}"])
            cmd.append(str(out_path))
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=6, check=False)
            if res.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0:
                return str(out_path)
        except Exception:
            pass

    for tool, args_fn in (
        ("spectacle", lambda p: ["spectacle", "-b", "-n", "-f", "-o", p]),
        ("gnome-screenshot", lambda p: ["gnome-screenshot", "-f", p]),
        ("scrot", lambda p: ["scrot", p]),
    ):
        if not shutil.which(tool):
            continue
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp_path = Path(tf.name)
        try:
            res = subprocess.run(args_fn(str(tmp_path)), capture_output=True, text=True, timeout=6, check=False)
            if res.returncode == 0 and tmp_path.exists() and tmp_path.stat().st_size > 0:
                img = _crop_to_geom(Image.open(tmp_path), geom)
                img.save(out_path, format="PNG")
                return str(out_path)
        except Exception:
            pass
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass
    return None


class CompositorMonitor:
    """Multi-compositor Wayland active-window & geometry monitor (KWin, Hyprland, Sway, Niri)."""

    def __init__(
        self,
        target_package: str = "",
        on_focus_change: Optional[Callable[[str, str, str], None]] = None,
        on_geometry_change: Optional[Callable[[Tuple[int, int, int, int, int, int]], None]] = None,
    ) -> None:
        self.target_package = target_package
        self.on_focus_change = on_focus_change
        self.on_geometry_change = on_geometry_change
        self.available: bool = False
        self.backend_name: str = "none"

        self._lock = threading.Lock()
        self._kwin_lock = threading.Lock()
        self._active: Tuple[str, str, str] = ("", "", "")
        self._target_geom: Optional[Tuple[int, int, int, int, int, int]] = None
        self._last_emitted_geom: Optional[Tuple[int, int, int, int, int, int]] = None
        self._first_event = threading.Event()
        self._geom_event = threading.Event()
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None

        # KWin-specific state
        self._loop: Optional[Any] = None
        self._conn: Optional[Any] = None
        self._owner_id: Optional[int] = None
        self._reg_id: Optional[int] = None

        # Socket-based compositor state (Hyprland / Sway / Niri)
        self._ipc_sock: Optional[socket.socket] = None

    def _emit_active(self, cls: str, name: str, cap: str) -> None:
        if cap == OVERLAY_CAPTION:
            return
        with self._lock:
            if self._active == (cls, name, cap) and self._first_event.is_set():
                return
            self._active = (cls, name, cap)
        self._first_event.set()
        cb = self.on_focus_change
        if cb:
            try:
                cb(cls, name, cap)
            except Exception:
                pass

    def _emit_geom(self, geom: Tuple[int, int, int, int, int, int]) -> None:
        valid = geom[2] > 20 and geom[3] > 20
        norm_geom = geom if valid else None
        with self._lock:
            changed = self._last_emitted_geom != geom or not self._geom_event.is_set()
            self._last_emitted_geom = geom
            self._target_geom = norm_geom
        self._geom_event.set()
        if not changed:
            return
        gcb = self.on_geometry_change
        if gcb:
            try:
                gcb(geom)
            except Exception:
                pass

    def _match_target(self, cls: str, name: str) -> bool:
        pkg = self.target_package.lower()
        c_l, n_l = cls.lower(), name.lower()
        if "keymapper" in c_l or "keymapper" in n_l:
            return False
        if pkg and (pkg in c_l or pkg in n_l):
            return True
        return "droidloom-wayland" in c_l or "droidloom-wayland" in n_l

    def set_target_package(self, pkg: str) -> None:
        if pkg == self.target_package:
            return
        self.target_package = pkg
        if not self.available:
            return
        if self.backend_name == "kwin" and self._conn is not None:
            try:
                self._reload_kwin_script()
            except Exception:
                pass
        elif self.backend_name == "hyprland":
            self._hypr_refresh_geometry()
        elif self.backend_name == "sway":
            self._sway_refresh_state()

    def start(self, wait_timeout: float = 1.5) -> bool:
        if self._thread is not None and self._thread.is_alive():
            return self.available

        self._stop_evt.clear()
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            if self._start_hyprland(wait_timeout):
                return True
        if os.environ.get("SWAYSOCK"):
            if self._start_sway(wait_timeout):
                return True
        if os.environ.get("NIRI_SOCKET"):
            if self._start_niri(wait_timeout):
                return True
        if _HAS_GIO and self._start_kwin(wait_timeout):
            return True

        self.backend_name = "none"
        self.available = False
        return False

    # --- KDE Plasma 6 (KWin) ---
    def _reload_kwin_script(self) -> None:
        with self._kwin_lock:
            assert self._conn is not None
            script_dir = Path.home() / ".cache" / "droidloom-keymapper"
            script_dir.mkdir(parents=True, exist_ok=True)
            script_path = script_dir / "kwin_focus.js"
            script_path.write_text(_build_kwin_js(self.target_package), encoding="utf-8")

            try:
                self._conn.call_sync(
                    "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "unloadScript",
                    GLib.Variant("(s)", (SCRIPT_PLUGIN_NAME,)), None, Gio.DBusCallFlags.NONE, 1500, None,
                )
            except Exception:
                pass

            res = self._conn.call_sync(
                "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "loadScript",
                GLib.Variant("(ss)", (str(script_path), SCRIPT_PLUGIN_NAME)),
                GLib.VariantType("(i)"), Gio.DBusCallFlags.NONE, 2000, None,
            )
            script_id = int(res.unpack()[0])
            if script_id < 0:
                raise RuntimeError(f"KWin loadScript failed (id={script_id})")

            self._conn.call_sync(
                "org.kde.KWin", f"/Scripting/Script{script_id}", "org.kde.kwin.Script", "run",
                None, None, Gio.DBusCallFlags.NONE, 2000, None,
            )

    def _start_kwin(self, wait_timeout: float) -> bool:
        ready_evt = threading.Event()

        def _run() -> None:
            ctx = GLib.MainContext()
            ctx.push_thread_default()
            try:
                node_info = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION_XML)
                iface_info = node_info.lookup_interface(IFACE_NAME)
                self._conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)

                def _on_method_call(
                    _c: Any, _s: str, _p: str, _i: str, method_name: str,
                    params: Any, invocation: Any,
                ) -> None:
                    if method_name == "SetActiveWindow":
                        cls, name, cap = params.unpack()
                        self._emit_active(str(cls), str(name), str(cap))
                    elif method_name == "SetTargetGeometry":
                        _pkg, gx, gy, gw, gh, sw, sh = params.unpack()
                        self._emit_geom((int(gx), int(gy), int(gw), int(gh), int(sw), int(sh)))
                    invocation.return_value(None)

                self._reg_id = self._conn.register_object(OBJ_PATH, iface_info, _on_method_call, None, None)

                def _on_name_acquired(_c: Any, _n: str) -> None:
                    try:
                        self._reload_kwin_script()
                        self.backend_name = "kwin"
                        self.available = True
                    except Exception:
                        self.available = False
                    ready_evt.set()

                def _on_name_lost(_c: Any, _n: str) -> None:
                    self.available = False
                    ready_evt.set()

                self._owner_id = Gio.bus_own_name_on_connection(
                    self._conn, BUS_NAME,
                    Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | Gio.BusNameOwnerFlags.REPLACE,
                    _on_name_acquired, _on_name_lost,
                )
                self._loop = GLib.MainLoop(ctx)
                self._loop.run()
            except Exception:
                self.available = False
                ready_evt.set()
            finally:
                ctx.pop_thread_default()

        self._thread = threading.Thread(target=_run, daemon=True)
        self._thread.start()
        ready_evt.wait(timeout=wait_timeout)
        if self.available:
            self._first_event.wait(timeout=min(1.0, wait_timeout))
            self._geom_event.wait(timeout=0.3)
        return self.available

    # --- Hyprland ---
    def _hypr_cmd(self, cmd: str) -> str:
        sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
        xdg = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        sock_path = Path(xdg) / "hypr" / sig / ".socket.sock"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1.5)
            s.connect(str(sock_path))
            s.sendall(cmd.encode())
            chunks: list[bytes] = []
            while True:
                data = s.recv(8192)
                if not data:
                    break
                chunks.append(data)
        return b"".join(chunks).decode(errors="replace")

    def _hypr_refresh_geometry(self) -> None:
        try:
            clients = json.loads(self._hypr_cmd("j/clients"))
            monitors = json.loads(self._hypr_cmd("j/monitors"))
            sw = max((int(m.get("x", 0) + m.get("width", 1920)) for m in monitors), default=1920)
            sh = max((int(m.get("y", 0) + m.get("height", 1080)) for m in monitors), default=1080)
            target = None
            for c in clients:
                if c.get("title") == OVERLAY_CAPTION:
                    continue
                if self._match_target(str(c.get("class", "")), str(c.get("initialClass", ""))):
                    target = c
                    break
            if target:
                at = target.get("at", [0, 0])
                sz = target.get("size", [0, 0])
                self._emit_geom((int(at[0]), int(at[1]), int(sz[0]), int(sz[1]), sw, sh))
            else:
                self._emit_geom((0, 0, 0, 0, 0, 0))
        except Exception:
            pass

    def _start_hyprland(self, wait_timeout: float) -> bool:
        sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
        xdg = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        sock2 = Path(xdg) / "hypr" / sig / ".socket2.sock"
        if not sock2.exists():
            return False

        ready = threading.Event()

        def _run() -> None:
            try:
                aw = json.loads(self._hypr_cmd("j/activewindow"))
                self._emit_active(str(aw.get("class", "")), str(aw.get("initialClass", "")), str(aw.get("title", "")))
                self._hypr_refresh_geometry()

                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(str(sock2))
                s.settimeout(0.5)
                self._ipc_sock = s
                self.backend_name = "hyprland"
                self.available = True
                ready.set()

                buf = ""
                while not self._stop_evt.is_set():
                    try:
                        data = s.recv(4096)
                        if not data:
                            break
                        buf += data.decode(errors="replace")
                        while "\n" in buf:
                            line, buf = buf.split("\n", 1)
                            if line.startswith("activewindow>>"):
                                payload = line[14:]
                                cls, _, cap = payload.partition(",")
                                self._emit_active(cls, cls, cap)
                            elif line.startswith(("movewindow>>", "resizewindow>>", "openwindow>>", "closewindow>>", "fullscreen>>")):
                                self._hypr_refresh_geometry()
                    except socket.timeout:
                        continue
            except Exception:
                self.available = False
                ready.set()

        self._thread = threading.Thread(target=_run, daemon=True)
        self._thread.start()
        ready.wait(timeout=wait_timeout)
        return self.available

    # --- Sway ---
    @staticmethod
    def _recv_exact(sock: socket.socket, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            if not chunk:
                raise EOFError("Sway IPC socket closed")
            buf.extend(chunk)
        return bytes(buf)

    @classmethod
    def _sway_msg(cls, sock: socket.socket, mtype: int, payload: bytes = b"") -> Any:
        sock.sendall(struct.pack("=6sII", b"i3-ipc", len(payload), mtype) + payload)
        hdr = cls._recv_exact(sock, 14)
        _magic, length, _rtype = struct.unpack("=6sII", hdr)
        body = cls._recv_exact(sock, length)
        return json.loads(body.decode(errors="replace"))

    def _sway_walk_tree(self, node: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        focused = node if node.get("focused") else None
        target = None
        app_id = str(node.get("app_id") or "")
        wclass = str((node.get("window_properties") or {}).get("class") or "")
        if node.get("name") != OVERLAY_CAPTION and self._match_target(app_id, wclass):
            target = node
        for child in node.get("nodes", []) + node.get("floating_nodes", []):
            cf, ct = self._sway_walk_tree(child)
            if focused is None and cf is not None:
                focused = cf
            if target is None and ct is not None:
                target = ct
        return focused, target

    def _sway_refresh_state(self) -> None:
        swaysock = os.environ.get("SWAYSOCK", "")
        if not swaysock:
            return
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(1.5)
                s.connect(swaysock)
                tree = self._sway_msg(s, 4)  # GET_TREE
                outputs = self._sway_msg(s, 3)  # GET_OUTPUTS
            sw = max((int(o["rect"]["x"] + o["rect"]["width"]) for o in outputs if o.get("active")), default=1920)
            sh = max((int(o["rect"]["y"] + o["rect"]["height"]) for o in outputs if o.get("active")), default=1080)
            focused, target = self._sway_walk_tree(tree)
            if focused:
                app_id = str(focused.get("app_id") or "")
                wclass = str((focused.get("window_properties") or {}).get("class") or app_id)
                self._emit_active(app_id, wclass, str(focused.get("name") or ""))
            if target and "rect" in target:
                r = target["rect"]
                self._emit_geom((int(r["x"]), int(r["y"]), int(r["width"]), int(r["height"]), sw, sh))
            else:
                self._emit_geom((0, 0, 0, 0, 0, 0))
        except Exception:
            pass

    def _start_sway(self, wait_timeout: float) -> bool:
        swaysock = os.environ.get("SWAYSOCK", "")
        if not swaysock or not Path(swaysock).exists():
            return False
        ready = threading.Event()

        def _run() -> None:
            try:
                self._sway_refresh_state()
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(swaysock)
                s.settimeout(1.5)
                self._sway_msg(s, 2, b'["window"]')  # SUBSCRIBE
                s.settimeout(0.5)
                self._ipc_sock = s
                self.backend_name = "sway"
                self.available = True
                ready.set()

                while not self._stop_evt.is_set():
                    try:
                        hdr = self._recv_exact(s, 14)
                        _m, length, _t = struct.unpack("=6sII", hdr)
                        body = self._recv_exact(s, length)
                        ev = json.loads(body.decode(errors="replace"))
                        if ev.get("change") in ("focus", "move", "floating", "fullscreen_mode", "new", "close"):
                            self._sway_refresh_state()
                    except socket.timeout:
                        continue
            except Exception:
                self.available = False
                ready.set()

        self._thread = threading.Thread(target=_run, daemon=True)
        self._thread.start()
        ready.wait(timeout=wait_timeout)
        return self.available

    # --- Niri ---
    def _start_niri(self, wait_timeout: float) -> bool:
        niri_sock = os.environ.get("NIRI_SOCKET", "")
        if not niri_sock or not Path(niri_sock).exists():
            return False
        ready = threading.Event()

        def _run() -> None:
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(niri_sock)
                s.sendall(b'"EventStream"\n')
                s.settimeout(0.5)
                self._ipc_sock = s
                self.backend_name = "niri"
                self.available = True
                ready.set()

                windows: Dict[int, Dict[str, Any]] = {}
                buf = ""
                while not self._stop_evt.is_set():
                    try:
                        data = s.recv(8192)
                        if not data:
                            break
                        buf += data.decode(errors="replace")
                        while "\n" in buf:
                            line, buf = buf.split("\n", 1)
                            if not line.strip():
                                continue
                            ev = json.loads(line)
                            if "WindowsChanged" in ev:
                                windows = {w["id"]: w for w in ev["WindowsChanged"].get("windows", [])}
                                for w in windows.values():
                                    if w.get("is_focused"):
                                        aid = str(w.get("app_id") or "")
                                        self._emit_active(aid, aid, str(w.get("title") or ""))
                            elif "WindowOpenedOrChanged" in ev:
                                w = ev["WindowOpenedOrChanged"].get("window", {})
                                if "id" in w:
                                    windows[w["id"]] = w
                                    if w.get("is_focused"):
                                        aid = str(w.get("app_id") or "")
                                        self._emit_active(aid, aid, str(w.get("title") or ""))
                            elif "WindowFocusChanged" in ev:
                                wid = ev["WindowFocusChanged"].get("id")
                                w = windows.get(wid) if wid is not None else None
                                if w:
                                    aid = str(w.get("app_id") or "")
                                    self._emit_active(aid, aid, str(w.get("title") or ""))
                                else:
                                    self._emit_active("", "", "")
                    except socket.timeout:
                        continue
            except Exception:
                self.available = False
                ready.set()

        self._thread = threading.Thread(target=_run, daemon=True)
        self._thread.start()
        ready.wait(timeout=wait_timeout)
        return self.available

    # --- Public accessors ---
    def get_active_window(self) -> Tuple[str, str, str]:
        with self._lock:
            return self._active

    def get_target_geometry(self) -> Optional[Tuple[int, int, int, int, int, int]]:
        with self._lock:
            return self._target_geom

    def is_package_focused(self, package: str) -> bool:
        cls, name, _ = self.get_active_window()
        c_l, n_l = cls.lower(), name.lower()
        if "keymapper" in c_l or "keymapper" in n_l:
            return False
        if not package:
            return True
        pkg_l = package.lower()
        return pkg_l == c_l or pkg_l == n_l or pkg_l in c_l or pkg_l in n_l

    def stop(self) -> None:
        self._stop_evt.set()
        self.available = False
        if self._ipc_sock is not None:
            try:
                self._ipc_sock.close()
            except Exception:
                pass
            self._ipc_sock = None
        if self._conn is not None:
            try:
                self._conn.call_sync(
                    "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "unloadScript",
                    GLib.Variant("(s)", (SCRIPT_PLUGIN_NAME,)), None, Gio.DBusCallFlags.NONE, 1000, None,
                )
            except Exception:
                pass
            if self._reg_id is not None:
                try:
                    self._conn.unregister_object(self._reg_id)
                except Exception:
                    pass
                self._reg_id = None
        if self._owner_id is not None:
            try:
                Gio.bus_unown_name(self._owner_id)
            except Exception:
                pass
            self._owner_id = None
        if self._loop is not None:
            try:
                self._loop.quit()
            except Exception:
                pass
            self._loop = None
