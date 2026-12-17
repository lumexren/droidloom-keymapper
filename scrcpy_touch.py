from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import random
import re
import socket
import struct
import subprocess
import sys
import threading
import time
from typing import Optional, Tuple


SCRCPY_SERVER_REMOTE = "/data/local/tmp/scrcpy-server.jar"


def detect_scrcpy_server_path() -> str:
    env_path = os.environ.get("SCRCPY_SERVER_PATH")
    candidates = [
        env_path,
        "/usr/share/scrcpy/scrcpy-server",
        "/usr/local/share/scrcpy/scrcpy-server",
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return "/usr/share/scrcpy/scrcpy-server"


def detect_scrcpy_version() -> str:
    try:
        res = subprocess.run(
            ["scrcpy", "--version"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        m = re.search(r"scrcpy\s+(\d+\.\d+(?:\.\d+)?)", res.stdout or "")
        if m:
            return m.group(1)
    except Exception:
        pass
    return "3.1"


SCRCPY_SERVER_LOCAL = detect_scrcpy_server_path()
SCRCPY_VERSION = detect_scrcpy_version()

ACTION_DOWN = 0
ACTION_UP = 1
ACTION_MOVE = 2

TYPE_INJECT_TOUCH_EVENT = 2


def list_adb_devices() -> list[str]:
    """Return connected ADB device serials with Droidloom (10.177.*) prioritized."""
    res = subprocess.run(
        ["adb", "devices"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    devices: list[str] = []
    for line in res.stdout.splitlines()[1:]:
        parts = line.strip().split()
        if len(parts) >= 2 and parts[1] == "device":
            devices.append(parts[0])
    devices.sort(key=lambda d: (0 if ("10.177." in d or "droidloom" in d.lower()) else 1, d))
    return devices


def detect_adb_serial(preferred: Optional[str] = None) -> str:
    if preferred:
        return preferred
    devices = list_adb_devices()
    if not devices:
        raise RuntimeError("No connected ADB device found (is Droidloom running?)")
    return devices[0]


def encode_touch_packet(
    action: int,
    pointer_id: int,
    x: int,
    y: int,
    screen_w: int,
    screen_h: int,
    pressure: Optional[int] = None,
) -> bytes:
    """Encode a 32-byte scrcpy INJECT_TOUCH_EVENT binary control packet."""
    if pointer_id < 1:
        raise ValueError("pointer_id must be >= 1")
    if pressure is None:
        pressure = 0x0000 if action == ACTION_UP else 0xFFFF
    x_clamped = max(0, min(int(x), max(1, int(screen_w) - 1)))
    y_clamped = max(0, min(int(y), max(1, int(screen_h) - 1)))
    return struct.pack(
        "!BBqiiHHHII",
        TYPE_INJECT_TOUCH_EVENT,
        int(action),
        int(pointer_id),
        x_clamped,
        y_clamped,
        int(screen_w),
        int(screen_h),
        int(pressure),
        0,
        0,
    )


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class ScrcpyTouchClient:
    """Low-latency touch-only client talking to scrcpy-server 5.1 over ADB."""

    def __init__(
        self,
        serial: Optional[str] = None,
        server_local: str = SCRCPY_SERVER_LOCAL,
        server_remote: str = SCRCPY_SERVER_REMOTE,
    ) -> None:
        self._preferred_serial = serial
        self.serial: Optional[str] = None
        try:
            self.serial = detect_adb_serial(serial)
        except Exception:
            self.serial = serial
        self.server_local = server_local
        self.server_remote = server_remote
        self.scid = f"{random.randrange(0, 0x7FFFFFFF):08x}"
        self.port: Optional[int] = None
        self.proc: Optional[subprocess.Popen[bytes]] = None
        self.sock: Optional[socket.socket] = None
        self._lock = threading.Lock()
        self._swipe_lock = threading.Lock()
        self._swipe_cancel: Optional[threading.Event] = None
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="scrcpy-io")
        self._connected = False

    def _adb(self, *args: str, timeout: int = 10) -> subprocess.CompletedProcess[str]:
        if not self.serial:
            self.serial = detect_adb_serial(self._preferred_serial)
        return subprocess.run(
            ["adb", "-s", self.serial, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

    def start(self, connect_timeout: float = 8.0) -> None:
        if self._connected:
            return
        if not os.path.exists(self.server_local):
            raise FileNotFoundError(f"scrcpy-server not found: {self.server_local}")

        self.serial = detect_adb_serial(self._preferred_serial)

        local_size = os.path.getsize(self.server_local)
        stat_res = self._adb("shell", f"stat -c %s {self.server_remote} 2>/dev/null || echo 0", timeout=5)
        remote_size = int(stat_res.stdout.strip() or "0") if stat_res.returncode == 0 and stat_res.stdout.strip().isdigit() else 0
        if remote_size != local_size:
            push = self._adb("push", self.server_local, self.server_remote, timeout=15)
            if push.returncode != 0:
                raise RuntimeError(f"scrcpy-server push failed: {push.stderr.strip() or push.stdout.strip()}")

        self.port = _find_free_port()
        fwd = self._adb("forward", f"tcp:{self.port}", f"localabstract:scrcpy_{self.scid}")
        if fwd.returncode != 0:
            raise RuntimeError(f"adb forward failed: {fwd.stderr.strip() or fwd.stdout.strip()}")

        cmd = [
            "adb",
            "-s",
            self.serial,
            "shell",
            f"CLASSPATH={self.server_remote}",
            "app_process",
            "/",
            "com.genymobile.scrcpy.Server",
            SCRCPY_VERSION,
            f"scid={self.scid}",
            "log_level=info",
            "video=false",
            "audio=false",
            "control=true",
            "tunnel_forward=true",
            "send_dummy_byte=true",
            "send_device_meta=false",
            "send_frame_meta=false",
            "cleanup=false",
        ]
        self.proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )

        deadline = time.monotonic() + connect_timeout
        last_err: Optional[Exception] = None
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                out = self.proc.stdout.read().decode(errors="replace") if self.proc.stdout else ""
                self.close()
                raise RuntimeError(
                    f"scrcpy-server exited early (rc={self.proc.returncode}):\n{out}".strip()
                )
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(1.0)
            try:
                s.connect(("127.0.0.1", self.port))
                dummy = s.recv(1)
                if len(dummy) != 1:
                    s.close()
                    last_err = ConnectionResetError("adb forward EOF (server not ready yet)")
                    time.sleep(0.15)
                    continue
                s.settimeout(None)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.sock = s
                self._connected = True
                self._start_log_drain()
                return
            except OSError as exc:
                s.close()
                last_err = exc
                time.sleep(0.15)

        self.close()
        raise RuntimeError(f"Failed to connect to scrcpy-server control socket: {last_err}")

    def _start_log_drain(self) -> None:
        proc = self.proc
        if proc is None or proc.stdout is None:
            return

        def _drain() -> None:
            assert proc.stdout is not None
            try:
                for raw in proc.stdout:
                    line = raw.decode(errors="replace").strip()
                    if line and ("ERROR" in line or "WARN" in line or "Exception" in line):
                        print(f"[scrcpy-server] {line}", file=sys.stderr, flush=True)
            except Exception:
                pass

        threading.Thread(target=_drain, daemon=True).start()

    @property
    def is_connected(self) -> bool:
        return (
            self._connected
            and self.sock is not None
            and self.proc is not None
            and self.proc.poll() is None
        )

    def set_serial(self, serial: Optional[str]) -> None:
        self._preferred_serial = serial
        self.serial = serial

    def reconnect(self, connect_timeout: float = 6.0) -> bool:
        """Close any stale state, re-detect ADB, and reconnect scrcpy-server."""
        self.close()
        self.scid = f"{random.randrange(0, 0x7FFFFFFF):08x}"
        try:
            self.start(connect_timeout=connect_timeout)
            return True
        except Exception as exc:
            self._connected = False
            print(f"[scrcpy-touch] reconnect failed: {exc}", file=sys.stderr, flush=True)
            return False

    def send_touch(
        self,
        action: int,
        pointer_id: int,
        x: int,
        y: int,
        screen_w: int,
        screen_h: int,
        pressure: Optional[int] = None,
    ) -> None:
        pkt = encode_touch_packet(action, pointer_id, x, y, screen_w, screen_h, pressure)
        with self._lock:
            if not self.sock:
                self._connected = False
                raise RuntimeError("ScrcpyTouchClient is not connected")
            try:
                self.sock.sendall(pkt)
            except OSError:
                self._connected = False
                raise

    def touch_down(self, pointer_id: int, x: int, y: int, sw: int, sh: int) -> None:
        self.send_touch(ACTION_DOWN, pointer_id, x, y, sw, sh, 0xFFFF)

    def touch_move(self, pointer_id: int, x: int, y: int, sw: int, sh: int) -> None:
        self.send_touch(ACTION_MOVE, pointer_id, x, y, sw, sh, 0xFFFF)

    def touch_up(self, pointer_id: int, x: int, y: int, sw: int, sh: int) -> None:
        self.send_touch(ACTION_UP, pointer_id, x, y, sw, sh, 0x0000)

    def tap(
        self,
        pointer_id: int,
        x: int,
        y: int,
        sw: int,
        sh: int,
        duration_ms: int = 25,
    ) -> None:
        """Execute a crisp non-blocking tap on the persistent worker pool."""

        def _run() -> None:
            try:
                self.touch_down(pointer_id, x, y, sw, sh)
                time.sleep(max(0.005, duration_ms / 1000.0))
                self.touch_up(pointer_id, x, y, sw, sh)
            except Exception as exc:
                print(f"[scrcpy-touch] tap error: {exc}", file=sys.stderr, flush=True)

        self._executor.submit(_run)

    def swipe(
        self,
        pointer_id: int,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        sw: int,
        sh: int,
        duration_ms: int = 70,
        steps: int = 7,
    ) -> None:
        """Execute a serialized smooth non-blocking touch swipe on a single pointer."""
        prev_cancel = self._swipe_cancel
        if prev_cancel is not None:
            prev_cancel.set()

        def _run() -> None:
            with self._swipe_lock:
                cancel_evt = threading.Event()
                self._swipe_cancel = cancel_evt
                last_x, last_y = x1, y1
                try:
                    self.touch_down(pointer_id, x1, y1, sw, sh)
                    n = max(1, int(steps))
                    step_sleep = max(0.002, (duration_ms / 1000.0) / n)
                    for i in range(1, n + 1):
                        if cancel_evt.wait(step_sleep):
                            break
                        t = i / n
                        last_x = round(x1 + (x2 - x1) * t)
                        last_y = round(y1 + (y2 - y1) * t)
                        self.touch_move(pointer_id, last_x, last_y, sw, sh)
                    self.touch_up(pointer_id, last_x, last_y, sw, sh)
                except Exception as exc:
                    print(f"[scrcpy-touch] swipe error: {exc}", file=sys.stderr, flush=True)
                finally:
                    if self._swipe_cancel is cancel_evt:
                        self._swipe_cancel = None

        self._executor.submit(_run)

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
        """Execute a smooth two-finger symmetric pinch-to-zoom gesture."""

        def _run() -> None:
            try:
                n = max(1, int(steps))
                step_sleep = max(0.004, (duration_ms / 1000.0) / n)
                self.touch_down(pid1, cx - start_dist, cy, sw, sh)
                self.touch_down(pid2, cx + start_dist, cy, sw, sh)
                lx1, lx2 = cx - start_dist, cx + start_dist
                for i in range(1, n + 1):
                    time.sleep(step_sleep)
                    t = i / n
                    d = round(start_dist + (end_dist - start_dist) * t)
                    lx1, lx2 = cx - d, cx + d
                    self.touch_move(pid1, lx1, cy, sw, sh)
                    self.touch_move(pid2, lx2, cy, sw, sh)
                self.touch_up(pid1, lx1, cy, sw, sh)
                self.touch_up(pid2, lx2, cy, sw, sh)
            except Exception as exc:
                print(f"[scrcpy-touch] pinch error: {exc}", file=sys.stderr, flush=True)

        self._executor.submit(_run)

    def close(self) -> None:
        self._connected = False
        prev_cancel = self._swipe_cancel
        if prev_cancel is not None:
            prev_cancel.set()
        with self._lock:
            if self.sock is not None:
                try:
                    self.sock.close()
                except OSError:
                    pass
                self.sock = None
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None
        if self.port is not None:
            try:
                self._adb("forward", "--remove", f"tcp:{self.port}", timeout=3)
            except Exception:
                pass
            self.port = None

    def shutdown(self) -> None:
        """Close connections and terminate the background worker pool."""
        self.close()
        try:
            self._executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass


class DroidloomWindowTracker:
    """Tracks Android display size, focused package, and target window bounds."""

    _RE_CUR = re.compile(r"cur=(\d+)x(\d+)")
    _RE_FOCUS = re.compile(r"mCurrentFocus=Window\{[^\s]+\s+\S+\s+([^\s/]+)/")
    _RE_WIN_HDR = re.compile(r"Window #\d+ Window\{[^\s]+\s+\S+\s+([^\s/]+)/")
    _RE_FRAME = re.compile(r"frame=\[(\d+),(\d+)\]\[(\d+),(\d+)\]")

    def __init__(self, serial: Optional[str] = None, target_package: Optional[str] = None) -> None:
        self._preferred_serial = serial
        self.serial: Optional[str] = None
        try:
            self.serial = detect_adb_serial(serial)
        except Exception:
            self.serial = serial
        self.target_package = target_package
        self.display_size: Tuple[int, int] = (1920, 1080)
        self.window_frame: Tuple[int, int, int, int] = (0, 0, 1920, 1080)
        self.focused_package: Optional[str] = None
        self._lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def set_serial(self, serial: Optional[str]) -> None:
        with self._lock:
            self._preferred_serial = serial
            self.serial = serial

    def set_target_package(self, pkg: Optional[str]) -> None:
        with self._lock:
            if pkg != self.target_package:
                self.target_package = pkg
                dw, dh = self.display_size
                self.window_frame = (0, 0, dw, dh)

    def refresh(self) -> None:
        if not self.serial:
            try:
                self.serial = detect_adb_serial(self._preferred_serial)
            except Exception:
                return
        res = subprocess.run(
            [
                "adb",
                "-s",
                self.serial,
                "shell",
                "dumpsys window displays | grep -m1 cur=; dumpsys window windows | grep -E 'Window #[0-9]+ Window|mCurrentFocus|frame=\\['",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode != 0:
            try:
                self.serial = detect_adb_serial(self._preferred_serial)
            except Exception:
                pass
            return
        text = res.stdout

        disp = self.display_size
        m_cur = self._RE_CUR.search(text)
        if m_cur:
            disp = (int(m_cur.group(1)), int(m_cur.group(2)))

        focused: Optional[str] = None
        m_foc = self._RE_FOCUS.search(text)
        if m_foc:
            focused = m_foc.group(1)

        with self._lock:
            pkg = self.target_package or focused

        frame: Optional[Tuple[int, int, int, int]] = None
        if pkg:
            current_pkg: Optional[str] = None
            for line in text.splitlines():
                m_hdr = self._RE_WIN_HDR.search(line)
                if m_hdr:
                    current_pkg = m_hdr.group(1)
                    continue
                if current_pkg == pkg:
                    m_fr = self._RE_FRAME.search(line)
                    if m_fr:
                        l, t, r, b = (int(m_fr.group(i)) for i in range(1, 5))
                        if r > l and b > t:
                            frame = (l, t, r, b)
                            break

        with self._lock:
            self.display_size = disp
            self.focused_package = focused
            if frame is not None:
                self.window_frame = frame
            else:
                self.window_frame = (0, 0, disp[0], disp[1])

    def start(self, interval: float = 5.0) -> None:
        self.refresh()
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_evt.clear()

        def _loop() -> None:
            while not self._stop_evt.wait(interval):
                try:
                    self.refresh()
                except Exception:
                    pass

        self._thread = threading.Thread(target=_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()

    def get_state(self) -> Tuple[Tuple[int, int], Tuple[int, int, int, int], Optional[str]]:
        with self._lock:
            return self.display_size, self.window_frame, self.focused_package

    def get_orientation(self) -> str:
        _, (l, t, r, b), _ = self.get_state()
        return "landscape" if (r - l) >= (b - t) else "portrait"

    def norm_to_px(self, rx: float, ry: float) -> Tuple[int, int, int, int]:
        """Lock-free conversion of normalized [0..1] window coords to (px, py, display_w, display_h)."""
        (dw, dh), (l, t, r, b) = self.display_size, self.window_frame
        w = max(1, r - l)
        h = max(1, b - t)
        return round(l + rx * w), round(t + ry * h), dw, dh
