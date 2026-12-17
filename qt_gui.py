from __future__ import annotations

import copy
import math
from pathlib import Path
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import QPointF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from compositor import CompositorMonitor, capture_game_screenshot
from mapper_engine import KeymapperEngine, format_key_display, normalize_key_name
from profiles import create_empty_profile, list_profiles, save_profile
from scrcpy_touch import DroidloomWindowTracker, ScrcpyTouchClient


BG = "#12141a"
CARD_BG = "#1b1f27"
CARD_BORDER = "#2a303c"
FG = "#e8ecf2"
MUTED = "#94a3b8"
ACCENT = "#3b82f6"
ACCENT_HOVER = "#2563eb"
GREEN = "#22c55e"
RED = "#ef4444"
YELLOW = "#f59e0b"


DARK_QSS = f"""
QMainWindow, QDialog {{
    background-color: {BG};
    color: {FG};
}}
QFrame#Card {{
    background-color: {CARD_BG};
    border: 1px solid {CARD_BORDER};
    border-radius: 10px;
}}
QLabel {{
    color: {FG};
    background: transparent;
}}
QLabel#MutedLabel {{
    color: {MUTED};
    font-size: 12px;
}}
QLabel#StatusPill {{
    background-color: #14171f;
    border: 1px solid {CARD_BORDER};
    border-radius: 6px;
    padding: 5px 9px;
    color: {MUTED};
    font-size: 12px;
}}
QPushButton {{
    background-color: #262b36;
    color: {FG};
    border: 1px solid #333a48;
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: #303746;
}}
QPushButton:pressed {{
    background-color: #1f242e;
}}
QPushButton:disabled {{
    opacity: 0.55;
    color: {MUTED};
}}
QPushButton#PrimaryBtn {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    color: #ffffff;
    padding: 9px 14px;
    font-size: 13px;
}}
QPushButton#PrimaryBtn:hover {{
    background-color: {ACCENT_HOVER};
}}
QPushButton#DangerBtn {{
    background-color: #3b2328;
    border-color: #5c3139;
    color: #fca5a5;
}}
QPushButton#DangerBtn:hover {{
    background-color: #4b2a30;
}}
QPushButton#WarnBtn {{
    background-color: #3a2d14;
    border-color: #7c5818;
    color: #fcd34d;
    padding: 5px 10px;
}}
QPushButton#WarnBtn:hover {{
    background-color: #4d3b19;
}}
QComboBox, QLineEdit {{
    background-color: #12151c;
    color: {FG};
    border: 1px solid {CARD_BORDER};
    border-radius: 7px;
    padding: 5px 9px;
}}
QComboBox:hover, QLineEdit:focus {{
    border-color: {ACCENT};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QTableWidget {{
    background-color: #14171f;
    alternate-background-color: #181c25;
    color: {FG};
    border: 1px solid {CARD_BORDER};
    border-radius: 8px;
    gridline-color: #232833;
    selection-background-color: #243b61;
}}
QHeaderView::section {{
    background-color: #1d222c;
    color: {MUTED};
    border: none;
    border-bottom: 1px solid {CARD_BORDER};
    padding: 6px 8px;
    font-weight: 600;
}}
QListWidget {{
    background-color: #12151c;
    color: {FG};
    border: 1px solid {CARD_BORDER};
    border-radius: 8px;
    padding: 4px;
}}
QListWidget::item {{
    padding: 5px 6px;
    border-radius: 5px;
}}
QListWidget::item:selected {{
    background-color: #243b61;
    color: #ffffff;
}}
QCheckBox {{
    color: {FG};
    spacing: 7px;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #3c4454;
    background-color: #12151c;
}}
QCheckBox::indicator:checked {{
    background-color: {ACCENT};
    border-color: {ACCENT};
}}
"""


def _binding_keys_text(b: Dict[str, Any]) -> str:
    btype = b.get("type")
    if btype == "joystick":
        return "/".join(format_key_display(str(b.get(d, ""))) for d in ("up", "left", "down", "right"))
    return ", ".join(format_key_display(str(k)) for k in b.get("keys", []))


def _apply_dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(BG))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(FG))
    pal.setColor(QPalette.ColorRole.Base, QColor("#12151c"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(CARD_BG))
    pal.setColor(QPalette.ColorRole.Text, QColor(FG))
    pal.setColor(QPalette.ColorRole.Button, QColor("#262b36"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(FG))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    app.setPalette(pal)
    app.setStyleSheet(DARK_QSS)


_OVERLAY_FONT: Optional[QFont] = None


def _binding_overlay_label(b: Dict[str, Any]) -> str:
    keys = b.get("keys", [])
    if not keys:
        return ""
    return format_key_display(str(keys[0]))


def _draw_bindings(
    painter: QPainter,
    w: int,
    h: int,
    bindings: List[Dict[str, Any]],
    selected_idx: Optional[int] = None,
    active_key: Optional[str] = None,
    overlay_mode: bool = False,
) -> None:
    global _OVERLAY_FONT
    if _OVERLAY_FONT is None:
        _OVERLAY_FONT = QFont("Sans", 9, QFont.Weight.Bold)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setFont(_OVERLAY_FONT)

    for idx, b in enumerate(bindings):
        btype = b.get("type")
        is_sel = idx == selected_idx
        keys_txt = _binding_overlay_label(b)
        is_flash = bool(active_key and active_key in [format_key_display(str(k)) for k in b.get("keys", [])])

        if btype == "tap":
            px = float(b["x"]) * w
            py = float(b["y"]) * h
            r = 18.0
            col = QColor(YELLOW if (is_sel or is_flash) else GREEN)
            if overlay_mode:
                if is_flash:
                    halo = QColor(YELLOW)
                    halo.setAlpha(70)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(halo)
                    painter.drawEllipse(QPointF(px, py), r + 6.0, r + 6.0)
                fill = QColor(18, 22, 30, 195 if is_flash else 145)
                col.setAlpha(240 if is_flash else 190)
            else:
                fill = QColor(col)
                fill.setAlpha(190)
            painter.setPen(QPen(col, 2.5 if (is_flash or not overlay_mode) else 2.0))
            painter.setBrush(fill)
            painter.drawEllipse(QPointF(px, py), r, r)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(int(px - 36), int(py - 12), 72, 24, Qt.AlignmentFlag.AlignCenter, keys_txt)

        elif btype == "swipe":
            x1, y1 = float(b["x1"]) * w, float(b["y1"]) * h
            x2, y2 = float(b["x2"]) * w, float(b["y2"]) * h
            col = QColor(YELLOW if (is_sel or is_flash) else ACCENT)
            if overlay_mode and not is_flash:
                col.setAlpha(135)
            painter.setPen(QPen(col, 3.5 if is_flash else (2.0 if overlay_mode else 3.0)))
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

            ang = math.atan2(y2 - y1, x2 - x1)
            alen = 10.0 if overlay_mode else 11.0
            p_left = QPointF(x2 - alen * math.cos(ang - 0.45), y2 - alen * math.sin(ang - 0.45))
            p_right = QPointF(x2 - alen * math.cos(ang + 0.45), y2 - alen * math.sin(ang + 0.45))
            painter.setBrush(col)
            painter.drawPolygon(QPolygonF([QPointF(x2, y2), p_left, p_right]))

            if not overlay_mode:
                painter.setBrush(col)
                painter.setPen(QPen(QColor("#ffffff"), 1.5))
                painter.drawEllipse(QPointF(x1, y1), 7, 7)
                painter.setBrush(QColor("#ffffff"))
                painter.setPen(QPen(col, 2.0))
                painter.drawEllipse(QPointF(x2, y2), 7, 7)

            bx = x1 + 0.76 * (x2 - x1)
            by = y1 + 0.76 * (y2 - y1)
            pw = max(26, len(keys_txt) * 8 + 12)
            ph = 20
            pill_bg = QColor(18, 22, 30, 210 if is_flash else (170 if overlay_mode else 195))
            painter.setBrush(pill_bg)
            painter.setPen(QPen(col, 1.5))
            painter.drawRoundedRect(int(bx - pw / 2), int(by - ph / 2), pw, ph, 6, 6)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(int(bx - pw / 2), int(by - ph / 2), pw, ph, Qt.AlignmentFlag.AlignCenter, keys_txt)

        elif btype == "joystick":
            cx, cy = float(b["cx"]) * w, float(b["cy"]) * h
            rad = float(b["radius"]) * min(w, h)
            col = QColor(YELLOW if is_sel else "#a855f7")
            if overlay_mode:
                col.setAlpha(165)
            painter.setPen(QPen(col, 2.0, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(cx, cy), rad, rad)
            painter.setBrush(col)
            painter.setPen(QPen(QColor("#ffffff"), 1.5))
            painter.drawEllipse(QPointF(cx, cy), 10, 10)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(int(cx - 40), int(cy - rad - 22), 80, 20, Qt.AlignmentFlag.AlignCenter, "WASD")


class TouchOverlayWindow(QWidget):
    """Click-through translucent Qt6 overlay synced onto the game window."""

    def __init__(self, bindings: List[Dict[str, Any]]) -> None:
        super().__init__(None)
        self.setWindowTitle("DroidloomKeymapperOverlay")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._bindings: List[Dict[str, Any]] = bindings
        self._active_key: Optional[str] = None
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._clear_flash)

    def set_bindings(self, bindings: List[Dict[str, Any]]) -> None:
        self._bindings = bindings
        self.update()

    def sync_geometry(self, geom: Optional[Tuple[int, int, int, int, int, int]]) -> None:
        if geom is None:
            return
        gx, gy, gw, gh, _sw, _sh = geom
        if gw > 20 and gh > 20:
            cur = self.geometry()
            if (cur.x(), cur.y(), cur.width(), cur.height()) != (gx, gy, gw, gh):
                self.setGeometry(gx, gy, gw, gh)
                self.update()

    def flash_key(self, short_key: str) -> None:
        self._active_key = short_key
        self._flash_timer.start(180)
        self.update()

    def _clear_flash(self) -> None:
        self._active_key = None
        self.update()

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        _draw_bindings(
            painter,
            self.width(),
            self.height(),
            self._bindings,
            selected_idx=None,
            active_key=self._active_key,
            overlay_mode=True,
        )


class KeyCaptureDialog(QDialog):
    """Modal dialog that captures physical keypresses (including Numpad) or accepts aliases."""

    _captured_sig = pyqtSignal(str)

    def __init__(
        self,
        parent: QWidget,
        engine: Optional[KeymapperEngine],
        title: str,
        initial_keys: Optional[List[str]] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.engine = engine
        self._capture_enabled: bool = engine is not None
        self.result_keys: Optional[List[str]] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        info = QLabel("Press any key (including Numpad) or enter comma-separated names (e.g. NUM1, 1):")
        info.setWordWrap(True)
        layout.addWidget(info)

        self.edit = QLineEdit(", ".join(format_key_display(k) for k in (initial_keys or [])))
        self.edit.setFont(QFont("Sans", 11, QFont.Weight.Bold))
        layout.addWidget(self.edit)

        status_row = QHBoxLayout()
        self.status_lbl = QLabel()
        status_row.addWidget(self.status_lbl, 1)

        self.capture_btn = QPushButton()
        if self.engine is not None:
            self.capture_btn.setCheckable(True)
            self.capture_btn.setChecked(True)
            self.capture_btn.toggled.connect(self._set_capture_enabled)
        else:
            self.capture_btn.setText("Auto Capture: N/A")
            self.capture_btn.setEnabled(False)
        status_row.addWidget(self.capture_btn)
        layout.addLayout(status_row)

        btns = QHBoxLayout()
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self.edit.clear)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.setObjectName("DangerBtn")
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton("OK")
        ok_btn.setObjectName("PrimaryBtn")
        ok_btn.clicked.connect(self._on_ok)
        btns.addWidget(clear_btn)
        btns.addStretch(1)
        btns.addWidget(cancel_btn)
        btns.addWidget(ok_btn)
        layout.addLayout(btns)

        self._captured_sig.connect(self._append_captured_key)
        self._set_capture_enabled(self.engine is not None)

    def _set_capture_enabled(self, enabled: bool) -> None:
        self._capture_enabled = enabled and (self.engine is not None)
        if self.engine is not None:
            self.engine.set_capture_callback(self._captured_sig.emit if self._capture_enabled else None)
            if self._capture_enabled:
                self.capture_btn.setText("Auto Capture: ON")
                self.capture_btn.setStyleSheet(
                    f"background-color: {GREEN}; border-color: {GREEN}; color: #0b1215; font-weight: bold;"
                )
                self.status_lbl.setText("Live capture active — press a physical key.")
                self.status_lbl.setStyleSheet(f"color: {GREEN};")
            else:
                self.capture_btn.setText("Auto Capture: OFF")
                self.capture_btn.setStyleSheet("")
                self.status_lbl.setText("Live capture paused — type key name(s) manually.")
                self.status_lbl.setStyleSheet(f"color: {MUTED};")
        else:
            self.status_lbl.setText("Enter key name(s).")
            self.status_lbl.setStyleSheet(f"color: {MUTED};")

    def _append_captured_key(self, key_name: str) -> None:
        if not self._capture_enabled:
            return
        disp = format_key_display(key_name)
        current = [x.strip() for x in self.edit.text().split(",") if x.strip()]
        if disp not in current:
            current.append(disp)
            self.edit.setText(", ".join(current))
        self.status_lbl.setText(f"Captured: {disp} ({key_name})")

    def _on_ok(self) -> None:
        tokens = [x.strip() for x in self.edit.text().split(",") if x.strip()]
        parsed: List[str] = []
        invalid: List[str] = []
        for tok in tokens:
            norm = normalize_key_name(tok)
            if norm:
                if norm not in parsed:
                    parsed.append(norm)
            else:
                invalid.append(tok)
        if invalid:
            QMessageBox.critical(self, "Invalid Key", f"Unrecognized key(s): {', '.join(invalid)}")
            return
        if not parsed:
            QMessageBox.warning(self, "Warning", "Please enter at least one key.")
            return
        self.result_keys = parsed
        self.accept()

    def done(self, r: int) -> None:
        if self.engine is not None:
            self.engine.set_capture_callback(None)
        super().done(r)


class EditorCanvas(QWidget):
    """Interactive Qt6 canvas displaying live game screenshot + draggable key markers."""

    selection_changed = pyqtSignal(int)
    coords_changed = pyqtSignal()

    def __init__(self, profile: Dict[str, Any], aspect_w: int, aspect_h: int) -> None:
        super().__init__()
        self.profile = profile
        max_h = 660
        scale = min(1.0, max_h / max(200, aspect_h), 780 / max(200, aspect_w))
        cw = max(280, int(aspect_w * scale))
        ch = max(280, int(aspect_h * scale))
        self.setFixedSize(cw, ch)
        self.bg_pixmap: Optional[QPixmap] = None
        self.selected_idx: Optional[int] = None
        self._drag_info: Optional[Tuple[int, str]] = None

    def set_background_image(self, path: str) -> bool:
        pix = QPixmap(path)
        if pix.isNull():
            return False
        self.bg_pixmap = pix.scaled(
            self.width(),
            self.height(),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.update()
        return True

    def paintEvent(self, _event: Any) -> None:
        painter = QPainter(self)
        if self.bg_pixmap is not None:
            painter.drawPixmap(0, 0, self.bg_pixmap)
        else:
            painter.fillRect(self.rect(), QColor("#0d0f13"))
            painter.setPen(QPen(QColor("#222630"), 1, Qt.PenStyle.DashLine))
            for i in range(1, 4):
                painter.drawLine(int(self.width() * i / 4), 0, int(self.width() * i / 4), self.height())
                painter.drawLine(0, int(self.height() * i / 4), self.width(), int(self.height() * i / 4))
            painter.setPen(QColor("#6b7280"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Open the game window and click Refresh Screen\n(or use Load PNG)",
            )

        _draw_bindings(
            painter,
            self.width(),
            self.height(),
            self.profile.get("bindings", []),
            selected_idx=self.selected_idx,
            overlay_mode=False,
        )

    def mousePressEvent(self, event: Any) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        mx, my = event.position().x(), event.position().y()
        best_dist = 24.0
        hit: Optional[Tuple[int, str]] = None
        cw, ch = self.width(), self.height()

        for idx, b in enumerate(self.profile.get("bindings", [])):
            btype = b.get("type")
            if btype == "tap":
                d = math.hypot(b["x"] * cw - mx, b["y"] * ch - my)
                if d < best_dist:
                    best_dist, hit = d, (idx, "tap")
            elif btype == "swipe":
                d1 = math.hypot(b["x1"] * cw - mx, b["y1"] * ch - my)
                d2 = math.hypot(b["x2"] * cw - mx, b["y2"] * ch - my)
                if d1 < best_dist:
                    best_dist, hit = d1, (idx, "p1")
                if d2 < best_dist:
                    best_dist, hit = d2, (idx, "p2")
            elif btype == "joystick":
                d = math.hypot(b["cx"] * cw - mx, b["cy"] * ch - my)
                if d < best_dist:
                    best_dist, hit = d, (idx, "joy")

        self._drag_info = hit
        if hit is not None:
            self.selected_idx = hit[0]
            self.selection_changed.emit(hit[0])
            self.coords_changed.emit()
            self.update()

    def mouseMoveEvent(self, event: Any) -> None:
        if self._drag_info is None:
            return
        idx, part = self._drag_info
        rx = max(0.01, min(0.99, event.position().x() / self.width()))
        ry = max(0.01, min(0.99, event.position().y() / self.height()))
        b = self.profile["bindings"][idx]
        if part == "tap":
            b["x"], b["y"] = round(rx, 4), round(ry, 4)
        elif part == "p1":
            b["x1"], b["y1"] = round(rx, 4), round(ry, 4)
        elif part == "p2":
            b["x2"], b["y2"] = round(rx, 4), round(ry, 4)
        elif part == "joy":
            b["cx"], b["cy"] = round(rx, 4), round(ry, 4)
        self.coords_changed.emit()
        self.update()

    def mouseReleaseEvent(self, _event: Any) -> None:
        self._drag_info = None


class VisualEditorDialog(QDialog):
    """Qt6 Visual Profile Editor with live game screenshot capture."""

    def __init__(
        self,
        parent: QWidget,
        profile: Dict[str, Any],
        window_size: Tuple[int, int],
        engine: KeymapperEngine,
        focus_monitor: Optional[CompositorMonitor],
        on_save: Any,
    ) -> None:
        super().__init__(parent)
        self.profile = copy.deepcopy(profile)
        self.engine = engine
        self.focus_monitor = focus_monitor
        self.on_save = on_save
        self.setWindowTitle(f"Visual Editor — {profile.get('name', profile.get('package'))}")

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(14)

        canvas_card = QFrame()
        canvas_card.setObjectName("Card")
        cl = QVBoxLayout(canvas_card)
        cl.setContentsMargins(6, 6, 6, 6)
        self.canvas = EditorCanvas(self.profile, window_size[0], window_size[1])
        self.canvas.selection_changed.connect(self._on_canvas_select)
        self.canvas.coords_changed.connect(self._update_coord_label)
        cl.addWidget(self.canvas)
        root.addWidget(canvas_card)

        right = QFrame()
        right.setObjectName("Card")
        right.setFixedWidth(300)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(14, 14, 14, 14)
        rl.setSpacing(9)

        title = QLabel("Calibration & Keybindings")
        title.setFont(QFont("Sans", 11, QFont.Weight.Bold))
        rl.addWidget(title)

        cap_row = QHBoxLayout()
        refresh_btn = QPushButton("Refresh Screen")
        refresh_btn.clicked.connect(self._capture_live)
        load_btn = QPushButton("Load PNG")
        load_btn.clicked.connect(self._load_file)
        cap_row.addWidget(refresh_btn)
        cap_row.addWidget(load_btn)
        rl.addLayout(cap_row)

        self.listbox = QListWidget()
        self.listbox.currentRowChanged.connect(self._on_list_select)
        rl.addWidget(self.listbox, 1)

        self.coord_lbl = QLabel("Drag markers to position them.")
        self.coord_lbl.setObjectName("MutedLabel")
        self.coord_lbl.setWordWrap(True)
        rl.addWidget(self.coord_lbl)

        add_row = QHBoxLayout()
        for label, btype in (("+ Tap", "tap"), ("+ Swipe", "swipe"), ("+ Joy", "joystick")):
            btn = QPushButton(label)
            btn.clicked.connect(lambda _=False, t=btype: self._add_binding(t))
            add_row.addWidget(btn)
        rl.addLayout(add_row)

        rebind_btn = QPushButton("Bind / Edit Keys")
        rebind_btn.clicked.connect(self._rebind_selected)
        rl.addWidget(rebind_btn)

        del_btn = QPushButton("Delete Selected")
        del_btn.setObjectName("DangerBtn")
        del_btn.clicked.connect(self._delete_selected)
        rl.addWidget(del_btn)

        save_btn = QPushButton("Save && Apply")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.clicked.connect(self._save_and_close)
        rl.addWidget(save_btn)

        root.addWidget(right)

        self._refresh_list()
        self._capture_live()

    def _capture_live(self) -> None:
        geom = self.focus_monitor.get_target_geometry() if self.focus_monitor else None
        if geom is None or geom[2] <= 20 or geom[3] <= 20:
            self.canvas.bg_pixmap = None
            self.canvas.update()
            return
        path = capture_game_screenshot(geom)
        if path:
            self.canvas.set_background_image(path)

    def _load_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Game Screenshot",
            "",
            "Images (*.png *.jpg *.jpeg *.webp);;All (*)",
        )
        if path and not self.canvas.set_background_image(path):
            QMessageBox.critical(self, "Error", "Failed to load image.")

    def _refresh_list(self) -> None:
        sel = self.canvas.selected_idx
        self.listbox.blockSignals(True)
        self.listbox.clear()
        for b in self.profile.get("bindings", []):
            label = b.get("label") or b.get("type", "item")
            self.listbox.addItem(f"[{b.get('type')}] {label} ({_binding_keys_text(b)})")
        if sel is not None and 0 <= sel < self.listbox.count():
            self.listbox.setCurrentRow(sel)
        self.listbox.blockSignals(False)

    def _on_canvas_select(self, idx: int) -> None:
        self.listbox.blockSignals(True)
        self.listbox.setCurrentRow(idx)
        self.listbox.blockSignals(False)

    def _on_list_select(self, row: int) -> None:
        if row >= 0:
            self.canvas.selected_idx = row
            self._update_coord_label()
            self.canvas.update()

    def _update_coord_label(self) -> None:
        idx = self.canvas.selected_idx
        bindings = self.profile.get("bindings", [])
        if idx is None or not (0 <= idx < len(bindings)):
            return
        b = bindings[idx]
        if b.get("type") == "tap":
            self.coord_lbl.setText(f"Tap: x={b['x']:.3f}, y={b['y']:.3f}")
        elif b.get("type") == "swipe":
            self.coord_lbl.setText(f"Swipe: ({b['x1']:.2f},{b['y1']:.2f}) → ({b['x2']:.2f},{b['y2']:.2f})")
        elif b.get("type") == "joystick":
            self.coord_lbl.setText(f"Joystick: cx={b['cx']:.2f}, cy={b['cy']:.2f}, r={b['radius']:.2f}")

    def _add_binding(self, btype: str) -> None:
        if btype == "tap":
            dlg = KeyCaptureDialog(self, self.engine, "Bind Tap Key")
            if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.result_keys:
                return
            keys = dlg.result_keys
            self.profile["bindings"].append(
                {
                    "type": "tap",
                    "label": ", ".join(format_key_display(k) for k in keys),
                    "keys": keys,
                    "x": 0.5,
                    "y": 0.5,
                    "hold": False,
                }
            )
        elif btype == "swipe":
            dlg = KeyCaptureDialog(self, self.engine, "Bind Swipe Key")
            if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.result_keys:
                return
            keys = dlg.result_keys
            self.profile["bindings"].append(
                {
                    "type": "swipe",
                    "label": f"Swipe {format_key_display(keys[0])}",
                    "keys": keys,
                    "x1": 0.4,
                    "y1": 0.5,
                    "x2": 0.6,
                    "y2": 0.5,
                    "duration_ms": 70,
                    "steps": 7,
                }
            )
        elif btype == "joystick":
            self.profile["bindings"].append(
                {
                    "type": "joystick",
                    "label": "WASD Joystick",
                    "up": "KEY_W",
                    "down": "KEY_S",
                    "left": "KEY_A",
                    "right": "KEY_D",
                    "cx": 0.22,
                    "cy": 0.72,
                    "radius": 0.12,
                }
            )
        self.canvas.selected_idx = len(self.profile["bindings"]) - 1
        self._refresh_list()
        self.canvas.update()

    def _rebind_selected(self) -> None:
        idx = self.canvas.selected_idx
        bindings = self.profile.get("bindings", [])
        if idx is None or not (0 <= idx < len(bindings)):
            return
        b = bindings[idx]
        if b.get("type") == "joystick":
            QMessageBox.information(self, "Info", "Edit the profile JSON to customize joystick direction keys.")
            return
        dlg = KeyCaptureDialog(
            self,
            self.engine,
            f"Bind Keys — {b.get('label', b.get('type'))}",
            initial_keys=b.get("keys", []),
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_keys:
            b["keys"] = dlg.result_keys
            self._refresh_list()
            self.canvas.update()

    def _delete_selected(self) -> None:
        idx = self.canvas.selected_idx
        bindings = self.profile.get("bindings", [])
        if idx is None or not (0 <= idx < len(bindings)):
            return
        bindings.pop(idx)
        self.canvas.selected_idx = None
        self._refresh_list()
        self.canvas.update()

    def _save_and_close(self) -> None:
        self.on_save(self.profile)
        self.accept()


class KeymapperWindow(QMainWindow):
    """Main Qt6 control window for Droidloom Keymapper."""

    status_changed = pyqtSignal(bool)
    debug_event = pyqtSignal(str)
    focus_changed = pyqtSignal()
    geometry_changed = pyqtSignal(tuple)
    reconnect_finished = pyqtSignal(bool)

    def __init__(
        self,
        client: ScrcpyTouchClient,
        tracker: DroidloomWindowTracker,
        engine: KeymapperEngine,
        initial_profile: Dict[str, Any],
        focus_monitor: Optional[CompositorMonitor] = None,
    ) -> None:
        super().__init__()
        self.client = client
        self.tracker = tracker
        self.engine = engine
        self.focus_monitor = focus_monitor
        self.profiles: Dict[str, Dict[str, Any]] = {}
        self.current_profile = initial_profile
        self.overlay = TouchOverlayWindow(initial_profile.get("bindings", []))
        self._reconnecting = False
        self._last_reconnect_ts = 0.0
        self._last_win_text: Optional[str] = None
        self._last_conn_key: Optional[Tuple[bool, Optional[str]]] = None
        self._last_focus_key: Optional[Tuple[bool, str, bool, str]] = None
        self._last_enabled: Optional[bool] = None

        self.setWindowTitle("Droidloom Keymapper")
        self.resize(540, 560)

        self._build_ui()
        self._reload_profiles_list(select_pkg=initial_profile["package"])

        self.status_changed.connect(self._update_toggle_btn)
        self.debug_event.connect(self._on_debug_event)
        self.focus_changed.connect(self._update_focus_label)
        self.geometry_changed.connect(self._on_geometry_changed)
        self.reconnect_finished.connect(self._on_reconnect_finished)

        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._refresh_status)
        self._poll_timer.start(1000)
        self._refresh_status()

    def _build_ui(self) -> None:
        cw = QWidget()
        self.setCentralWidget(cw)
        root = QVBoxLayout(cw)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # Header card
        top = QFrame()
        top.setObjectName("Card")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(12, 10, 12, 10)
        tl.setSpacing(8)

        self.conn_lbl = QLabel("● Connecting...")
        self.conn_lbl.setFont(QFont("Sans", 10, QFont.Weight.Bold))
        tl.addWidget(self.conn_lbl)

        self.reconnect_btn = QPushButton("Reconnect")
        self.reconnect_btn.setObjectName("WarnBtn")
        self.reconnect_btn.clicked.connect(lambda: self._trigger_reconnect(auto=False))
        self.reconnect_btn.setVisible(False)
        tl.addWidget(self.reconnect_btn)

        tl.addStretch(1)

        self.toggle_btn = QPushButton("ACTIVE (F8)")
        self.toggle_btn.clicked.connect(self._on_toggle_click)
        tl.addWidget(self.toggle_btn)
        root.addWidget(top)

        # Profile & Focus card
        pcard = QFrame()
        pcard.setObjectName("Card")
        pl = QVBoxLayout(pcard)
        pl.setContentsMargins(12, 10, 12, 10)
        pl.setSpacing(8)

        prow = QHBoxLayout()
        lbl = QLabel("Profile:")
        lbl.setObjectName("MutedLabel")
        prow.addWidget(lbl)
        self.profile_combo = QComboBox()
        self.profile_combo.currentIndexChanged.connect(self._on_profile_selected)
        prow.addWidget(self.profile_combo, 1)
        new_btn = QPushButton("+ New")
        new_btn.clicked.connect(self._on_new_profile)
        prow.addWidget(new_btn)
        pl.addLayout(prow)

        self.win_lbl = QLabel("Display: detecting...")
        self.win_lbl.setObjectName("MutedLabel")
        pl.addWidget(self.win_lbl)

        self.focus_lbl = QLabel("Focus: detecting...")
        self.focus_lbl.setObjectName("MutedLabel")
        pl.addWidget(self.focus_lbl)
        root.addWidget(pcard)

        # Bindings table
        self.table = QTableWidget(0, 3)
        self.table.setAlternatingRowColors(True)
        self.table.setHorizontalHeaderLabels(["Action", "Type", "Keys"])
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self._open_editor())
        root.addWidget(self.table, 1)

        # Footer controls card
        fcard = QFrame()
        fcard.setObjectName("Card")
        fl = QVBoxLayout(fcard)
        fl.setContentsMargins(12, 10, 12, 10)
        fl.setSpacing(8)

        orow = QHBoxLayout()
        self.only_focused_cb = QCheckBox("Only active when game is focused")
        self.only_focused_cb.setChecked(self.engine.only_when_focused)
        self.only_focused_cb.toggled.connect(self._on_toggle_only_focused)
        orow.addWidget(self.only_focused_cb)

        self.overlay_cb = QCheckBox("Show touch overlay on game")
        self.overlay_cb.setChecked(False)
        self.overlay_cb.toggled.connect(self._on_toggle_overlay)
        orow.addWidget(self.overlay_cb)
        fl.addLayout(orow)

        self.debug_lbl = QLabel("Last action: -")
        self.debug_lbl.setObjectName("StatusPill")
        fl.addWidget(self.debug_lbl)

        ed_btn = QPushButton("Visual Editor / Calibrate")
        ed_btn.setObjectName("PrimaryBtn")
        ed_btn.clicked.connect(self._open_editor)
        fl.addWidget(ed_btn)
        root.addWidget(fcard)

    def _reload_profiles_list(self, select_pkg: Optional[str] = None) -> None:
        plist = list_profiles()
        self.profiles = {p["package"]: p for p in plist}
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        target_pkg = select_pkg or self.current_profile.get("package")
        target_idx = 0
        for idx, p in enumerate(plist):
            self.profile_combo.addItem(f"{p.get('name', p['package'])} ({p['package']})", p["package"])
            if p["package"] == target_pkg:
                target_idx = idx
        self.profile_combo.setCurrentIndex(target_idx)
        self.profile_combo.blockSignals(False)
        if plist:
            self._apply_profile(plist[target_idx])

    def _apply_profile(self, prof: Dict[str, Any]) -> None:
        self.current_profile = prof
        self.engine.load_profile(prof)
        if self.focus_monitor is not None:
            self.focus_monitor.set_target_package(str(prof.get("package", "")))
        self.overlay.set_bindings(prof.get("bindings", []))

        bindings = prof.get("bindings", [])
        self.table.setRowCount(len(bindings))
        for r, b in enumerate(bindings):
            self.table.setItem(r, 0, QTableWidgetItem(str(b.get("label", ""))))
            self.table.setItem(r, 1, QTableWidgetItem(str(b.get("type", ""))))
            self.table.setItem(r, 2, QTableWidgetItem(_binding_keys_text(b)))
        self._update_overlay_visibility()

    def _on_profile_selected(self, idx: int) -> None:
        pkg = self.profile_combo.itemData(idx)
        if pkg in self.profiles:
            self._apply_profile(self.profiles[pkg])

    def _on_new_profile(self) -> None:
        _, _, focused = self.tracker.get_state()
        pkg, ok = QInputDialog.getText(
            self,
            "New Profile",
            "Android package name (e.g. com.supercell.brawlstars):",
            text=focused or "",
        )
        if not ok or not pkg.strip():
            return
        name, ok2 = QInputDialog.getText(self, "Profile Name", "Display name:", text=pkg.strip())
        prof = create_empty_profile(pkg.strip(), name.strip() if ok2 and name.strip() else pkg.strip())
        save_profile(prof)
        self._reload_profiles_list(select_pkg=prof["package"])

    def _on_toggle_click(self) -> None:
        self.engine.toggle_enabled()
        self._update_toggle_btn(self.engine.enabled)

    def _update_toggle_btn(self, enabled: bool) -> None:
        if self._last_enabled == enabled:
            return
        self._last_enabled = enabled
        if enabled:
            self.toggle_btn.setText("ACTIVE (F8)")
            self.toggle_btn.setStyleSheet(
                f"background-color: {GREEN}; border-color: {GREEN}; color: #0b1215; font-weight: bold; padding: 6px 12px;"
            )
        else:
            self.toggle_btn.setText("PAUSED (F8)")
            self.toggle_btn.setStyleSheet(
                f"background-color: {RED}; border-color: {RED}; color: #ffffff; font-weight: bold; padding: 6px 12px;"
            )

    def _on_debug_event(self, msg: str) -> None:
        self.debug_lbl.setText(f"Last action: {msg}")
        short_k = msg.split("→", 1)[0].strip()
        if short_k and self.overlay.isVisible():
            self.overlay.flash_key(short_k)

    def _on_toggle_only_focused(self, checked: bool) -> None:
        self.engine.set_only_when_focused(checked)
        self._update_focus_label()

    def _update_overlay_visibility(self) -> None:
        if not self.overlay_cb.isChecked() or not self.focus_monitor or not self.focus_monitor.available:
            if self.overlay.isVisible():
                self.overlay.hide()
            return
        geom = self.focus_monitor.get_target_geometry()
        pkg = str(self.current_profile.get("package", ""))
        in_game = self.focus_monitor.is_package_focused(pkg)
        if geom is not None and geom[2] > 20 and geom[3] > 20 and in_game:
            self.overlay.sync_geometry(geom)
            if not self.overlay.isVisible():
                self.overlay.show()
        elif self.overlay.isVisible():
            self.overlay.hide()

    def _on_toggle_overlay(self, _checked: bool) -> None:
        self._update_overlay_visibility()

    def _on_geometry_changed(self, _geom: tuple) -> None:
        self._update_overlay_visibility()

    def _update_focus_label(self) -> None:
        self._update_overlay_visibility()
        if not self.focus_monitor or not self.focus_monitor.available:
            key = (False, "", self.engine.only_when_focused, "")
            if self._last_focus_key == key:
                return
            self._last_focus_key = key
            self.focus_lbl.setText("Focus: unavailable (use F8)")
            self.focus_lbl.setStyleSheet(f"color: {MUTED};")
            return
        cls, name, _ = self.focus_monitor.get_active_window()
        win_name = cls or name or "-"
        pkg = str(self.current_profile.get("package", ""))
        in_game = self.focus_monitor.is_package_focused(pkg)
        key = (True, win_name, self.engine.only_when_focused, str(in_game))
        if self._last_focus_key == key:
            return
        self._last_focus_key = key
        backend = self.focus_monitor.backend_name
        if in_game:
            self.focus_lbl.setText(f"Focus ({backend}): {win_name} (IN GAME)")
            self.focus_lbl.setStyleSheet(f"color: {GREEN}; font-weight: 600;")
        else:
            state = "standby" if self.engine.only_when_focused else "active everywhere"
            self.focus_lbl.setText(f"Focus ({backend}): {win_name} ({state})")
            self.focus_lbl.setStyleSheet(f"color: {MUTED};")

    def _trigger_reconnect(self, auto: bool = False) -> None:
        if self._reconnecting:
            return
        now = time.monotonic()
        if auto and (now - self._last_reconnect_ts) < 4.0:
            return
        self._reconnecting = True
        self._last_reconnect_ts = now
        self.reconnect_btn.setEnabled(False)
        self.reconnect_btn.setText("Connecting...")

        def _worker() -> None:
            ok = self.client.reconnect(connect_timeout=5.0)
            if ok:
                try:
                    self.tracker.serial = self.client.serial
                    self.tracker.refresh()
                except Exception:
                    pass
            self.reconnect_finished.emit(ok)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_reconnect_finished(self, ok: bool) -> None:
        self._reconnecting = False
        self.reconnect_btn.setEnabled(True)
        self.reconnect_btn.setText("Reconnect")
        if ok:
            self.reconnect_btn.setVisible(False)
            self.conn_lbl.setText(f"● Connected: {self.client.serial}")
            self.conn_lbl.setStyleSheet(f"color: {GREEN}; font-weight: bold;")
        else:
            self.reconnect_btn.setVisible(True)
            self.conn_lbl.setText("● Disconnected")
            self.conn_lbl.setStyleSheet(f"color: {RED}; font-weight: bold;")

    def _open_editor(self) -> None:
        _, (l, t, r, b), _ = self.tracker.get_state()
        w = max(200, r - l)
        h = max(200, b - t)

        def _on_save(updated: Dict[str, Any]) -> None:
            save_profile(updated)
            self._reload_profiles_list(select_pkg=updated["package"])

        dlg = VisualEditorDialog(
            self,
            self.current_profile,
            (w, h),
            engine=self.engine,
            focus_monitor=self.focus_monitor,
            on_save=_on_save,
        )
        dlg.exec()

    def _refresh_status(self) -> None:
        (dw, dh), (l, t, r, b), focused = self.tracker.get_state()
        win_txt = f"Display: {dw}x{dh} | Window: {r - l}x{b - t} | Android Focus: {focused or '-'}"
        if win_txt != self._last_win_text:
            self._last_win_text = win_txt
            self.win_lbl.setText(win_txt)

        self._update_focus_label()

        conn_ok = self.client.is_connected
        conn_key = (conn_ok, self.client.serial if conn_ok else None)
        if conn_key != self._last_conn_key:
            self._last_conn_key = conn_key
            if conn_ok:
                self.reconnect_btn.setVisible(False)
                self.conn_lbl.setText(f"● Connected: {self.client.serial}")
                self.conn_lbl.setStyleSheet(f"color: {GREEN}; font-weight: bold;")
            else:
                self.reconnect_btn.setVisible(True)
                self.conn_lbl.setText("● Disconnected")
                self.conn_lbl.setStyleSheet(f"color: {RED}; font-weight: bold;")
        if not conn_ok:
            self._trigger_reconnect(auto=True)
        self._update_toggle_btn(self.engine.enabled)

    def closeEvent(self, event: Any) -> None:
        self._poll_timer.stop()
        self.overlay.close()
        self.engine.stop()
        self.tracker.stop()
        if self.focus_monitor is not None:
            self.focus_monitor.stop()
        self.client.close()
        super().closeEvent(event)


def run_qt_app(
    client: ScrcpyTouchClient,
    tracker: DroidloomWindowTracker,
    engine: KeymapperEngine,
    initial_profile: Dict[str, Any],
    focus_monitor: Optional[CompositorMonitor] = None,
) -> int:
    app = QApplication(sys.argv)
    app.setDesktopFileName("droidloom-keymapper")
    icon_path = Path(__file__).resolve().parent / "assets" / "droidloom-keymapper.svg"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    else:
        app.setWindowIcon(QIcon.fromTheme("droidloom-keymapper"))
    _apply_dark_theme(app)
    win = KeymapperWindow(
        client=client,
        tracker=tracker,
        engine=engine,
        initial_profile=initial_profile,
        focus_monitor=focus_monitor,
    )
    engine.on_status_change = win.status_changed.emit
    engine.on_key_debug = win.debug_event.emit
    if focus_monitor is not None:
        def _on_focus(cls: str, name: str, cap: str) -> None:
            engine.on_focus_changed(cls, name, cap)
            win.focus_changed.emit()

        focus_monitor.on_focus_change = _on_focus
        focus_monitor.on_geometry_change = win.geometry_changed.emit

    win.show()
    return app.exec()
