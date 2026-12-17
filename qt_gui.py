from __future__ import annotations

import copy
import math
from pathlib import Path
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import QPointF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
    QPolygonF,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from compositor import CompositorMonitor, capture_game_screenshot
from mapper_engine import KeymapperEngine, format_key_display, normalize_key_name
from profiles import (
    PROFILE_TEMPLATES,
    create_profile_from_template,
    delete_profile,
    export_profile,
    import_profile,
    list_profiles,
    load_settings,
    save_profile,
    save_settings,
    validate_profile,
)
from scrcpy_touch import DroidloomWindowTracker, ScrcpyTouchClient, list_adb_devices


BG = "#0f1117"
CARD_BG = "#161922"
CARD_ALT = "#12151e"
CARD_BORDER = "#242938"
WELL_BG = "#0b0d12"
FG = "#e6eaf2"
MUTED = "#8b95a7"
ACCENT = "#3b82f6"
ACCENT_HOVER = "#2563eb"
GREEN = "#22c55e"
RED = "#ef4444"
YELLOW = "#f59e0b"

# Pre-allocated QColors for zero-allocation paintEvent rendering
_C_WHITE = QColor("#ffffff")
_C_GRID_BG = QColor("#0b0d12")
_C_GRID_LINE = QColor("#1f2432")
_C_HINT = QColor("#64748b")
_C_GREEN = QColor(GREEN)
_C_ACCENT = QColor(ACCENT)
_C_YELLOW = QColor(YELLOW)
_C_PURPLE = QColor("#a855f7")
_C_ORANGE = QColor("#f97316")
_C_CYAN = QColor("#06b6d4")
_C_TEAL = QColor("#14b8a6")
_C_RED = QColor("#ef4444")
_C_SKY = QColor("#38bdf8")

_TYPE_BADGES: Dict[str, Tuple[str, str]] = {
    "tap": ("TAP", GREEN),
    "swipe": ("SWIPE", ACCENT),
    "joystick": ("JOY", "#a855f7"),
    "mouse_aim": ("AIM", "#06b6d4"),
    "macro": ("MACRO", "#f97316"),
    "pinch": ("ZOOM", "#14b8a6"),
}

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
QFrame#SubCard {{
    background-color: {CARD_ALT};
    border: 1px solid {CARD_BORDER};
    border-radius: 8px;
}}
QLabel {{
    color: {FG};
    background: transparent;
}}
QLabel#MutedLabel {{
    color: {MUTED};
    font-size: 12px;
}}
QLabel#SectionTitle {{
    color: {MUTED};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.5px;
}}
QLabel#StatusPill {{
    background-color: {WELL_BG};
    border: 1px solid {CARD_BORDER};
    border-radius: 7px;
    padding: 4px 10px;
    color: {MUTED};
    font-size: 12px;
}}
QPushButton {{
    background-color: #1f2432;
    color: {FG};
    border: 1px solid #2d3446;
    border-radius: 7px;
    padding: 6px 12px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: #282f42;
    border-color: #3a435a;
}}
QPushButton:pressed {{
    background-color: #181c27;
}}
QPushButton:checked {{
    background-color: #1e3a5f;
    border-color: {ACCENT};
    color: #93c5fd;
}}
QPushButton:disabled {{
    color: #555e70;
    background-color: #171a23;
    border-color: #212532;
}}
QPushButton#IconBtn {{
    padding: 5px 9px;
    font-size: 13px;
}}
QPushButton#PrimaryBtn {{
    background-color: {ACCENT};
    border-color: {ACCENT};
    color: #ffffff;
    padding: 8px 16px;
    font-size: 13px;
}}
QPushButton#PrimaryBtn:hover {{
    background-color: {ACCENT_HOVER};
    border-color: {ACCENT_HOVER};
}}
QPushButton#DangerBtn {{
    background-color: #2d1a20;
    border-color: #4c2730;
    color: #fca5a5;
}}
QPushButton#DangerBtn:hover {{
    background-color: #3d2129;
}}
QPushButton#WarnBtn {{
    background-color: #332712;
    border-color: #6b4e18;
    color: #fcd34d;
    padding: 5px 10px;
}}
QPushButton#WarnBtn:hover {{
    background-color: #453517;
}}
QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{
    background-color: {WELL_BG};
    color: {FG};
    border: 1px solid {CARD_BORDER};
    border-radius: 7px;
    padding: 5px 9px;
}}
QComboBox:hover, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {ACCENT};
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QMenu {{
    background-color: {CARD_BG};
    color: {FG};
    border: 1px solid #2e3547;
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 14px;
    border-radius: 5px;
}}
QMenu::item:selected {{
    background-color: {ACCENT};
    color: #ffffff;
}}
QTableWidget {{
    background-color: {CARD_BG};
    alternate-background-color: #191d28;
    color: {FG};
    border: 1px solid {CARD_BORDER};
    border-radius: 10px;
    gridline-color: transparent;
    selection-background-color: #1e3252;
    outline: none;
}}
QTableWidget::item {{
    padding: 4px 8px;
}}
QHeaderView::section {{
    background-color: {CARD_ALT};
    color: {MUTED};
    border: none;
    border-bottom: 1px solid {CARD_BORDER};
    padding: 7px 10px;
    font-size: 11px;
    font-weight: 700;
}}
QListWidget {{
    background-color: {WELL_BG};
    color: {FG};
    border: 1px solid {CARD_BORDER};
    border-radius: 8px;
    padding: 4px;
    outline: none;
}}
QListWidget::item {{
    padding: 6px 8px;
    border-radius: 6px;
}}
QListWidget::item:selected {{
    background-color: #1e3252;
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
    border: 1px solid #384154;
    background-color: {WELL_BG};
}}
QCheckBox::indicator:hover {{
    border-color: {ACCENT};
}}
QCheckBox::indicator:checked {{
    background-color: {ACCENT};
    border-color: {ACCENT};
}}
QSlider::groove:horizontal {{
    height: 5px;
    background: #232838;
    border-radius: 2px;
}}
QSlider::sub-page:horizontal {{
    background: {ACCENT};
    border-radius: 2px;
}}
QSlider::handle:horizontal {{
    background: #ffffff;
    border: 2px solid {ACCENT};
    width: 12px;
    height: 12px;
    margin: -5px 0;
    border-radius: 7px;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #2b3244;
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""


def _binding_keys_text(b: Dict[str, Any]) -> str:
    btype = b.get("type")
    if btype == "joystick":
        return "/".join(format_key_display(str(b.get(d, ""))) for d in ("up", "left", "down", "right"))
    if btype == "mouse_aim":
        base = format_key_display(str(b.get("toggle_key", "KEY_TAB")))
        extras = []
        if "fire_x" in b and "fire_y" in b:
            extras.append("LMB")
        if "ads_x" in b and "ads_y" in b:
            extras.append("RMB")
        return f"{base} ({'+'.join(extras)})" if extras else base
    if btype == "pinch" and not b.get("keys") and b.get("scroll_wheel"):
        return "WHEEL"
    return ", ".join(format_key_display(str(k)) for k in b.get("keys", []))


def _binding_mode_summary(b: Dict[str, Any]) -> str:
    btype = str(b.get("type", ""))
    badge, _ = _TYPE_BADGES.get(btype, (btype.upper(), MUTED))
    if btype == "tap":
        hz = float(b.get("repeat_hz", 0) or 0)
        if hz > 0:
            return f"{badge} · {hz:.0f}Hz"
        if b.get("hold"):
            return f"{badge} · HOLD"
    elif btype == "macro":
        return f"{badge} · {len(b.get('steps', []))}×"
    return badge


def _apply_dark_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(BG))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(FG))
    pal.setColor(QPalette.ColorRole.Base, QColor(WELL_BG))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(CARD_BG))
    pal.setColor(QPalette.ColorRole.Text, QColor(FG))
    pal.setColor(QPalette.ColorRole.Button, QColor("#1f2432"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(FG))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.ColorRole.HighlightedText, _C_WHITE)
    app.setPalette(pal)
    app.setStyleSheet(DARK_QSS)


_OVERLAY_FONT: Optional[QFont] = None


def _binding_overlay_label(b: Dict[str, Any]) -> str:
    btype = b.get("type")
    if btype == "mouse_aim":
        return format_key_display(str(b.get("toggle_key", "KEY_TAB")))
    if btype == "pinch" and not b.get("keys") and b.get("scroll_wheel"):
        return "ZOOM"
    keys = b.get("keys", [])
    return format_key_display(str(keys[0])) if keys else ""


def _compile_draw_meta(bindings: List[Dict[str, Any]]) -> List[Tuple[str, frozenset[str]]]:
    """Precompute display label and flash match-set per binding to avoid per-frame string churn."""
    meta: List[Tuple[str, frozenset[str]]] = []
    for b in bindings:
        btype = b.get("type")
        lbl = _binding_overlay_label(b)
        mset = {format_key_display(str(k)) for k in b.get("keys", [])}
        if btype == "joystick":
            for d in ("up", "down", "left", "right"):
                if b.get(d):
                    mset.add(format_key_display(str(b[d])))
        elif btype == "mouse_aim":
            mset.add(format_key_display(str(b.get("toggle_key", "KEY_TAB"))))
            if "fire_x" in b and "fire_y" in b:
                mset.add("LMB")
            if "ads_x" in b and "ads_y" in b:
                mset.add("RMB")
        elif btype == "pinch" and b.get("scroll_wheel"):
            mset.add("WHEEL")
        meta.append((lbl, frozenset(mset)))
    return meta


def _draw_bindings(
    painter: QPainter,
    w: int,
    h: int,
    bindings: List[Dict[str, Any]],
    selected_idx: Optional[int] = None,
    active_key: Optional[str] = None,
    overlay_mode: bool = False,
    flash_only: bool = False,
    cached_meta: Optional[List[Tuple[str, frozenset[str]]]] = None,
) -> None:
    global _OVERLAY_FONT
    if _OVERLAY_FONT is None:
        _OVERLAY_FONT = QFont("Sans", 9, QFont.Weight.Bold)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setFont(_OVERLAY_FONT)

    meta = cached_meta if (cached_meta is not None and len(cached_meta) == len(bindings)) else _compile_draw_meta(bindings)

    for idx, b in enumerate(bindings):
        btype = b.get("type")
        is_sel = idx == selected_idx
        keys_txt, match_keys = meta[idx]
        is_flash = bool(active_key and active_key in match_keys)
        if overlay_mode and flash_only and not is_flash:
            continue

        if btype == "tap":
            px = float(b["x"]) * w
            py = float(b["y"]) * h
            r = 18.0
            base_col = _C_YELLOW if (is_sel or is_flash) else _C_GREEN
            col = QColor(base_col)
            if overlay_mode:
                if is_flash:
                    halo = QColor(_C_YELLOW)
                    halo.setAlpha(75)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(halo)
                    painter.drawEllipse(QPointF(px, py), r + 6.0, r + 6.0)
                fill = QColor(15, 18, 26, 205 if is_flash else 155)
                col.setAlpha(245 if is_flash else 195)
            else:
                if is_sel:
                    ring = QColor(_C_YELLOW)
                    ring.setAlpha(65)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(ring)
                    painter.drawEllipse(QPointF(px, py), r + 6.0, r + 6.0)
                fill = QColor(15, 18, 26, 215)
            painter.setPen(QPen(col, 2.5 if (is_sel or is_flash or not overlay_mode) else 2.0))
            painter.setBrush(fill)
            painter.drawEllipse(QPointF(px, py), r, r)
            painter.setPen(_C_WHITE)
            painter.drawText(int(px - 36), int(py - 12), 72, 24, Qt.AlignmentFlag.AlignCenter, keys_txt)

        elif btype == "swipe":
            x1, y1 = float(b["x1"]) * w, float(b["y1"]) * h
            x2, y2 = float(b["x2"]) * w, float(b["y2"]) * h
            col = QColor(_C_YELLOW if (is_sel or is_flash) else _C_ACCENT)
            if overlay_mode and not is_flash:
                col.setAlpha(145)
            painter.setPen(QPen(col, 3.5 if (is_sel or is_flash) else (2.0 if overlay_mode else 2.8)))
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

            ang = math.atan2(y2 - y1, x2 - x1)
            alen = 10.0 if overlay_mode else 11.0
            p_left = QPointF(x2 - alen * math.cos(ang - 0.45), y2 - alen * math.sin(ang - 0.45))
            p_right = QPointF(x2 - alen * math.cos(ang + 0.45), y2 - alen * math.sin(ang + 0.45))
            painter.setBrush(col)
            painter.drawPolygon(QPolygonF([QPointF(x2, y2), p_left, p_right]))

            if not overlay_mode:
                painter.setBrush(col)
                painter.setPen(QPen(_C_WHITE, 1.5))
                painter.drawEllipse(QPointF(x1, y1), 6.5, 6.5)
                painter.setBrush(_C_WHITE)
                painter.setPen(QPen(col, 2.0))
                painter.drawEllipse(QPointF(x2, y2), 6.5, 6.5)

            bx = x1 + 0.76 * (x2 - x1)
            by = y1 + 0.76 * (y2 - y1)
            pw = max(26, len(keys_txt) * 8 + 12)
            ph = 20
            painter.setBrush(QColor(15, 18, 26, 220 if is_flash else (175 if overlay_mode else 210)))
            painter.setPen(QPen(col, 1.5))
            painter.drawRoundedRect(int(bx - pw / 2), int(by - ph / 2), pw, ph, 6, 6)
            painter.setPen(_C_WHITE)
            painter.drawText(int(bx - pw / 2), int(by - ph / 2), pw, ph, Qt.AlignmentFlag.AlignCenter, keys_txt)

        elif btype == "joystick":
            cx, cy = float(b["cx"]) * w, float(b["cy"]) * h
            rad = float(b["radius"]) * min(w, h)
            col = QColor(_C_YELLOW if (is_sel or is_flash) else _C_PURPLE)
            if overlay_mode and not is_flash:
                col.setAlpha(165)
            painter.setPen(QPen(col, 2.0, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(15, 18, 26, 55 if overlay_mode else 85))
            painter.drawEllipse(QPointF(cx, cy), rad, rad)
            painter.setBrush(col)
            painter.setPen(QPen(_C_WHITE, 1.5))
            painter.drawEllipse(QPointF(cx, cy), 9.5, 9.5)
            painter.setPen(_C_WHITE)
            painter.drawText(int(cx - 40), int(cy - rad - 22), 80, 20, Qt.AlignmentFlag.AlignCenter, "WASD")

        elif btype == "macro":
            steps = b.get("steps", [])
            if steps:
                s0 = steps[0]
                px = float(s0.get("x", s0.get("x1", 0.5))) * w
                py = float(s0.get("y", s0.get("y1", 0.5))) * h
                col = QColor(_C_YELLOW if (is_sel or is_flash) else _C_ORANGE)
                painter.setPen(QPen(col, 2.2))
                painter.setBrush(QColor(15, 18, 26, 205))
                painter.drawRoundedRect(int(px - 19), int(py - 15), 38, 30, 8, 8)
                painter.setPen(_C_WHITE)
                painter.drawText(int(px - 28), int(py - 12), 56, 24, Qt.AlignmentFlag.AlignCenter, keys_txt or "M")

        elif btype == "mouse_aim":
            cx, cy = float(b.get("cx", 0.65)) * w, float(b.get("cy", 0.48)) * h
            col = QColor(_C_YELLOW if (is_sel or is_flash) else _C_CYAN)
            painter.setPen(QPen(col, 2.0, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(15, 18, 26, 80))
            painter.drawEllipse(QPointF(cx, cy), 22.0, 22.0)
            painter.drawLine(QPointF(cx - 10, cy), QPointF(cx + 10, cy))
            painter.drawLine(QPointF(cx, cy - 10), QPointF(cx, cy + 10))
            painter.setPen(_C_WHITE)
            painter.drawText(int(cx - 44), int(cy - 38), 88, 18, Qt.AlignmentFlag.AlignCenter, f"AIM:{keys_txt}")

            for xk, yk, tag, scol in (
                ("fire_x", "fire_y", "LMB", _C_RED),
                ("ads_x", "ads_y", "RMB", _C_SKY),
            ):
                if xk in b and yk in b:
                    sx, sy = float(b[xk]) * w, float(b[yk]) * h
                    sub_flash = active_key == tag
                    c_sub = QColor(_C_YELLOW if (is_sel or sub_flash) else scol)
                    painter.setPen(QPen(c_sub, 2.0))
                    painter.setBrush(QColor(15, 18, 26, 205))
                    painter.drawEllipse(QPointF(sx, sy), 15.0, 15.0)
                    painter.setPen(_C_WHITE)
                    painter.drawText(int(sx - 24), int(sy - 10), 48, 20, Qt.AlignmentFlag.AlignCenter, tag)

        elif btype == "pinch":
            px, py = float(b.get("x", 0.5)) * w, float(b.get("y", 0.5)) * h
            col = QColor(_C_YELLOW if (is_sel or is_flash) else _C_TEAL)
            painter.setPen(QPen(col, 2.0))
            painter.setBrush(QColor(15, 18, 26, 200))
            painter.drawEllipse(QPointF(px, py), 19.0, 19.0)
            painter.setPen(_C_WHITE)
            painter.drawText(int(px - 36), int(py - 12), 72, 24, Qt.AlignmentFlag.AlignCenter, keys_txt or "ZOOM")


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
        self._draw_meta: List[Tuple[str, frozenset[str]]] = _compile_draw_meta(bindings)
        self._active_key: Optional[str] = None
        self._opacity: float = 0.85
        self._flash_only: bool = False
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._clear_flash)

    def set_bindings(self, bindings: List[Dict[str, Any]]) -> None:
        self._bindings = bindings
        self._draw_meta = _compile_draw_meta(bindings)
        self.update()

    def set_opacity(self, opacity: float) -> None:
        clamped = max(0.15, min(1.0, float(opacity)))
        if abs(clamped - self._opacity) > 0.005:
            self._opacity = clamped
            self.update()

    def set_flash_only(self, enabled: bool) -> None:
        val = bool(enabled)
        if val != self._flash_only:
            self._flash_only = val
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
        changed = self._active_key != short_key
        self._active_key = short_key
        self._flash_timer.start(180)
        if changed:
            self.update()

    def _clear_flash(self) -> None:
        if self._active_key is not None:
            self._active_key = None
            self.update()

    def paintEvent(self, _event: Any) -> None:
        if self._flash_only and not self._active_key:
            return
        painter = QPainter(self)
        painter.setOpacity(self._opacity)
        _draw_bindings(
            painter,
            self.width(),
            self.height(),
            self._bindings,
            selected_idx=None,
            active_key=self._active_key,
            overlay_mode=True,
            flash_only=self._flash_only,
            cached_meta=self._draw_meta,
        )


class NewProfileDialog(QDialog):
    """Single-step modern dialog for creating a new game profile from a starter template."""

    def __init__(self, parent: Optional[QWidget], suggested_pkg: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle("New Game Profile")
        self.setModal(True)
        self.setMinimumWidth(400)
        self.result_profile: Optional[Dict[str, Any]] = None
        self._name_manually_edited = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.pkg_edit = QLineEdit(suggested_pkg)
        self.pkg_edit.setPlaceholderText("e.g. com.sega.sprint")
        self.pkg_edit.textChanged.connect(self._on_pkg_changed)
        form.addRow("Package:", self.pkg_edit)

        self.name_edit = QLineEdit(self._suggest_name(suggested_pkg))
        self.name_edit.setPlaceholderText("e.g. Sonic Forces")
        self.name_edit.textEdited.connect(self._on_name_edited)
        form.addRow("Name:", self.name_edit)

        self.tpl_combo = QComboBox()
        for tkey, tval in PROFILE_TEMPLATES.items():
            self.tpl_combo.addItem(str(tval.get("label", tkey)), tkey)
        form.addRow("Template:", self.tpl_combo)

        layout.addLayout(form)

        self.err_lbl = QLabel("")
        self.err_lbl.setStyleSheet(f"color: {RED}; font-size: 12px;")
        self.err_lbl.setVisible(False)
        layout.addWidget(self.err_lbl)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        create_btn = QPushButton("Create Profile")
        create_btn.setObjectName("PrimaryBtn")
        create_btn.setDefault(True)
        create_btn.clicked.connect(self._on_create)
        btns.addWidget(cancel_btn)
        btns.addWidget(create_btn)
        layout.addLayout(btns)

    @staticmethod
    def _suggest_name(pkg: str) -> str:
        tail = pkg.strip().split(".")[-1] if pkg.strip() else ""
        return tail.replace("_", " ").replace("-", " ").title() if tail else ""

    def _on_name_edited(self, _txt: str) -> None:
        self._name_manually_edited = True

    def _on_pkg_changed(self, txt: str) -> None:
        if not self._name_manually_edited:
            self.name_edit.setText(self._suggest_name(txt))
        if self.err_lbl.isVisible():
            self.err_lbl.setVisible(False)

    def _on_create(self) -> None:
        pkg = self.pkg_edit.text().strip()
        name = self.name_edit.text().strip() or pkg
        tpl_key = str(self.tpl_combo.currentData() or "empty")
        try:
            prof = create_profile_from_template(pkg, name=name, template_key=tpl_key)
            self.result_profile = validate_profile(prof)
            self.accept()
        except ValueError as exc:
            self.err_lbl.setText(str(exc))
            self.err_lbl.setVisible(True)


class KeyCaptureDialog(QDialog):
    """Modal dialog that captures physical keypresses (including Numpad/Mouse/Gamepad) or accepts aliases."""

    _captured_sig = pyqtSignal(str)

    def __init__(
        self,
        parent: Optional[QWidget],
        engine: Optional[KeymapperEngine],
        title: str,
        initial_keys: Optional[List[str]] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(420)
        self.engine = engine
        self._capture_enabled: bool = engine is not None
        self.result_keys: Optional[List[str]] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        info = QLabel("Press any key/button (Keyboard, Numpad, MB4/MB5, Gamepad) or type comma-separated names:")
        info.setObjectName("MutedLabel")
        info.setWordWrap(True)
        layout.addWidget(info)

        self.edit = QLineEdit(", ".join(format_key_display(k) for k in (initial_keys or [])))
        self.edit.setFont(QFont("Sans", 11, QFont.Weight.Bold))
        self.edit.setPlaceholderText("e.g. W, UP, SPACE, NUM1, MB4, PAD_A")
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
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton("Apply")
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
                self.status_lbl.setText("Listening for physical input...")
                self.status_lbl.setStyleSheet(f"color: {GREEN}; font-size: 12px;")
            else:
                self.capture_btn.setText("Auto Capture: OFF")
                self.capture_btn.setStyleSheet("")
                self.status_lbl.setText("Manual input mode.")
                self.status_lbl.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
                self.edit.setFocus()
        else:
            self.status_lbl.setText("Enter key name(s) manually.")
            self.status_lbl.setStyleSheet(f"color: {MUTED}; font-size: 12px;")

    def _append_captured_key(self, key_name: str) -> None:
        if not self._capture_enabled:
            return
        disp = format_key_display(key_name)
        current = [x.strip() for x in self.edit.text().split(",") if x.strip()]
        if disp not in current:
            current.append(disp)
            self.edit.setText(", ".join(current))
        self.status_lbl.setText(f"Captured: {disp}")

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
        self.setMouseTracking(True)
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
        pw, ph = max(200, pix.width()), max(200, pix.height())
        scale = min(1.0, 660 / ph, 780 / pw)
        cw = max(280, int(pw * scale))
        ch = max(280, int(ph * scale))
        if abs(cw - self.width()) > 8 or abs(ch - self.height()) > 8:
            self.setFixedSize(cw, ch)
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
            painter.fillRect(self.rect(), _C_GRID_BG)
            painter.setPen(QPen(_C_GRID_LINE, 1, Qt.PenStyle.DashLine))
            for i in range(1, 4):
                painter.drawLine(int(self.width() * i / 4), 0, int(self.width() * i / 4), self.height())
                painter.drawLine(0, int(self.height() * i / 4), self.width(), int(self.height() * i / 4))
            painter.setPen(_C_HINT)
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

    def _hit_test(self, mx: float, my: float) -> Optional[Tuple[int, str]]:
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
            elif btype == "mouse_aim":
                d = math.hypot(b.get("cx", 0.65) * cw - mx, b.get("cy", 0.48) * ch - my)
                if d < best_dist:
                    best_dist, hit = d, (idx, "aim")
                if "fire_x" in b and "fire_y" in b:
                    df = math.hypot(float(b["fire_x"]) * cw - mx, float(b["fire_y"]) * ch - my)
                    if df < best_dist:
                        best_dist, hit = df, (idx, "aim_fire")
                if "ads_x" in b and "ads_y" in b:
                    da = math.hypot(float(b["ads_x"]) * cw - mx, float(b["ads_y"]) * ch - my)
                    if da < best_dist:
                        best_dist, hit = da, (idx, "aim_ads")
            elif btype == "pinch":
                d = math.hypot(b.get("x", 0.5) * cw - mx, b.get("y", 0.5) * ch - my)
                if d < best_dist:
                    best_dist, hit = d, (idx, "pinch")
            elif btype == "macro" and b.get("steps"):
                s0 = b["steps"][0]
                sx = float(s0.get("x", s0.get("x1", 0.5)))
                sy = float(s0.get("y", s0.get("y1", 0.5)))
                d = math.hypot(sx * cw - mx, sy * ch - my)
                if d < best_dist:
                    best_dist, hit = d, (idx, "macro")
        return hit

    def mousePressEvent(self, event: Any) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        hit = self._hit_test(event.position().x(), event.position().y())
        self._drag_info = hit
        if hit is not None:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.selected_idx = hit[0]
            self.selection_changed.emit(hit[0])
            self.coords_changed.emit()
            self.update()

    def mouseMoveEvent(self, event: Any) -> None:
        if self._drag_info is None:
            hit = self._hit_test(event.position().x(), event.position().y())
            self.setCursor(
                Qt.CursorShape.OpenHandCursor if hit is not None else Qt.CursorShape.ArrowCursor
            )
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
        elif part == "aim":
            b["cx"], b["cy"] = round(rx, 4), round(ry, 4)
        elif part == "aim_fire":
            b["fire_x"], b["fire_y"] = round(rx, 4), round(ry, 4)
        elif part == "aim_ads":
            b["ads_x"], b["ads_y"] = round(rx, 4), round(ry, 4)
        elif part == "pinch":
            b["x"], b["y"] = round(rx, 4), round(ry, 4)
        elif part == "macro" and b.get("steps"):
            s0 = b["steps"][0]
            if "x" in s0:
                s0["x"], s0["y"] = round(rx, 4), round(ry, 4)
            elif "x1" in s0:
                s0["x1"], s0["y1"] = round(rx, 4), round(ry, 4)
        self.coords_changed.emit()
        self.update()

    def mouseReleaseEvent(self, event: Any) -> None:
        self._drag_info = None
        hit = self._hit_test(event.position().x(), event.position().y())
        self.setCursor(Qt.CursorShape.OpenHandCursor if hit is not None else Qt.CursorShape.ArrowCursor)


class VisualEditorDialog(QDialog):
    """Qt6 Visual Profile Editor with non-blocking live game screenshot capture."""

    _capture_finished = pyqtSignal(str)

    def __init__(
        self,
        parent: Optional[QWidget],
        profile: Dict[str, Any],
        window_size: Tuple[int, int],
        engine: KeymapperEngine,
        focus_monitor: Optional[CompositorMonitor],
        on_save: Any,
        initial_selected: Optional[int] = None,
    ) -> None:
        super().__init__(parent)
        self.profile = copy.deepcopy(profile)
        self.engine = engine
        self.focus_monitor = focus_monitor
        self.on_save = on_save
        self._capturing = False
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
        right.setFixedWidth(320)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(14, 14, 14, 14)
        rl.setSpacing(10)

        cap_row = QHBoxLayout()
        cap_row.setSpacing(6)
        self.refresh_btn = QPushButton("Refresh Screen")
        self.refresh_btn.clicked.connect(self._capture_live)
        load_btn = QPushButton("Load PNG")
        load_btn.clicked.connect(self._load_file)
        cap_row.addWidget(self.refresh_btn, 1)
        cap_row.addWidget(load_btn, 1)
        rl.addLayout(cap_row)

        add_lbl = QLabel("ADD BINDING")
        add_lbl.setObjectName("SectionTitle")
        rl.addWidget(add_lbl)

        add_grid = QGridLayout()
        add_grid.setSpacing(6)
        for i, (label, btype) in enumerate(
            (
                ("+ Tap", "tap"),
                ("+ Swipe", "swipe"),
                ("+ Joystick", "joystick"),
                ("+ Aim", "mouse_aim"),
                ("+ Macro", "macro"),
                ("+ Zoom", "pinch"),
            )
        ):
            btn = QPushButton(label)
            btn.clicked.connect(lambda _=False, t=btype: self._add_binding(t))
            add_grid.addWidget(btn, i // 3, i % 3)
        rl.addLayout(add_grid)

        list_lbl = QLabel("BINDINGS")
        list_lbl.setObjectName("SectionTitle")
        rl.addWidget(list_lbl)

        self.listbox = QListWidget()
        self.listbox.currentRowChanged.connect(self._on_list_select)
        rl.addWidget(self.listbox, 1)

        # Selected binding contextual card
        self.props_card = QFrame()
        self.props_card.setObjectName("SubCard")
        pv = QVBoxLayout(self.props_card)
        pv.setContentsMargins(10, 10, 10, 10)
        pv.setSpacing(8)

        self.coord_lbl = QLabel("Select a marker to edit")
        self.coord_lbl.setObjectName("MutedLabel")
        pv.addWidget(self.coord_lbl)

        pf = QFormLayout()
        pf.setContentsMargins(0, 0, 0, 0)
        pf.setSpacing(6)

        self.prop_label = QLineEdit()
        self.prop_label.textChanged.connect(self._on_prop_changed)
        pf.addRow("Label:", self.prop_label)

        self.prop_hold = QCheckBox("Hold while pressed")
        self.prop_hold.toggled.connect(self._on_prop_changed)
        pf.addRow(self.prop_hold)

        self.prop_repeat_hz = QSpinBox()
        self.prop_repeat_hz.setRange(0, 30)
        self.prop_repeat_hz.setSuffix(" Hz")
        self.prop_repeat_hz.valueChanged.connect(self._on_prop_changed)
        pf.addRow("Repeat:", self.prop_repeat_hz)

        self.prop_duration = QSpinBox()
        self.prop_duration.setRange(10, 2000)
        self.prop_duration.setSuffix(" ms")
        self.prop_duration.valueChanged.connect(self._on_prop_changed)
        pf.addRow("Duration:", self.prop_duration)

        self.prop_steps = QSpinBox()
        self.prop_steps.setRange(1, 60)
        self.prop_steps.valueChanged.connect(self._on_prop_changed)
        pf.addRow("Steps:", self.prop_steps)

        self.prop_radius = QDoubleSpinBox()
        self.prop_radius.setRange(0.04, 0.45)
        self.prop_radius.setSingleStep(0.01)
        self.prop_radius.valueChanged.connect(self._on_prop_changed)
        pf.addRow("Radius:", self.prop_radius)

        self.prop_sens = QDoubleSpinBox()
        self.prop_sens.setRange(0.1, 5.0)
        self.prop_sens.setSingleStep(0.1)
        self.prop_sens.valueChanged.connect(self._on_prop_changed)
        pf.addRow("Sens:", self.prop_sens)

        self.prop_scroll = QCheckBox("Scroll wheel zoom")
        self.prop_scroll.toggled.connect(self._on_prop_changed)
        pf.addRow(self.prop_scroll)
        pv.addLayout(pf)

        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        self.rebind_btn = QPushButton("Edit Keys")
        self.rebind_btn.clicked.connect(self._rebind_selected)
        del_btn = QPushButton("Delete")
        del_btn.setObjectName("DangerBtn")
        del_btn.clicked.connect(self._delete_selected)
        act_row.addWidget(self.rebind_btn, 1)
        act_row.addWidget(del_btn)
        pv.addLayout(act_row)

        self._props_form = pf
        self.props_card.setVisible(False)
        rl.addWidget(self.props_card)

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save && Apply")
        save_btn.setObjectName("PrimaryBtn")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._save_and_close)
        bottom_row.addWidget(cancel_btn)
        bottom_row.addWidget(save_btn, 1)
        rl.addLayout(bottom_row)

        root.addWidget(right)

        del_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Delete), self)
        del_shortcut.activated.connect(self._on_delete_shortcut)

        self._capture_finished.connect(self._on_capture_finished)

        self._refresh_list()
        bindings = self.profile.get("bindings", [])
        if initial_selected is not None and 0 <= initial_selected < len(bindings):
            self.listbox.setCurrentRow(initial_selected)
        elif bindings:
            self.listbox.setCurrentRow(0)

        if self.focus_monitor is not None:
            QTimer.singleShot(30, self._capture_live)

    def _on_delete_shortcut(self) -> None:
        if not self.prop_label.hasFocus():
            self._delete_selected()

    def _capture_live(self) -> None:
        if self._capturing:
            return
        geom = self.focus_monitor.get_target_geometry() if self.focus_monitor else None
        if geom is None or geom[2] <= 20 or geom[3] <= 20:
            self.canvas.bg_pixmap = None
            self.canvas.update()
            return
        self._capturing = True
        self.refresh_btn.setEnabled(False)
        self.refresh_btn.setText("Capturing...")

        def _worker() -> None:
            path = capture_game_screenshot(geom) or ""
            self._capture_finished.emit(path)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_capture_finished(self, path: str) -> None:
        self._capturing = False
        self.refresh_btn.setEnabled(True)
        self.refresh_btn.setText("Refresh Screen")
        if path and self.canvas.set_background_image(path):
            self.adjustSize()

    def _load_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Game Screenshot",
            "",
            "Images (*.png *.jpg *.jpeg *.webp);;All (*)",
        )
        if path:
            if self.canvas.set_background_image(path):
                self.adjustSize()
            else:
                QMessageBox.critical(self, "Error", "Failed to load image.")

    def _refresh_list(self) -> None:
        sel = self.canvas.selected_idx
        self.listbox.blockSignals(True)
        self.listbox.clear()
        for b in self.profile.get("bindings", []):
            label = b.get("label") or b.get("type", "item")
            keys = _binding_keys_text(b)
            mode = _binding_mode_summary(b)
            suffix = f" · {keys}" if keys else ""
            self.listbox.addItem(f"{label}  [{mode}{suffix}]")
        if sel is not None and 0 <= sel < self.listbox.count():
            self.listbox.setCurrentRow(sel)
        self.listbox.blockSignals(False)

    def _on_canvas_select(self, idx: int) -> None:
        self.listbox.blockSignals(True)
        self.listbox.setCurrentRow(idx)
        self.listbox.blockSignals(False)
        self._update_coord_label()
        self._sync_props_panel()

    def _on_list_select(self, row: int) -> None:
        if row >= 0:
            self.canvas.selected_idx = row
            self._update_coord_label()
            self._sync_props_panel()
            self.canvas.update()
        else:
            self.canvas.selected_idx = None
            self._sync_props_panel()
            self.canvas.update()

    def _sync_props_panel(self) -> None:
        idx = self.canvas.selected_idx
        bindings = self.profile.get("bindings", [])
        if idx is None or not (0 <= idx < len(bindings)):
            self.props_card.setVisible(False)
            return
        b = bindings[idx]
        btype = b.get("type")
        self.props_card.setVisible(True)
        self.rebind_btn.setEnabled(btype != "joystick")

        widgets = (
            self.prop_label,
            self.prop_hold,
            self.prop_repeat_hz,
            self.prop_duration,
            self.prop_steps,
            self.prop_radius,
            self.prop_sens,
            self.prop_scroll,
        )
        for w in widgets:
            w.blockSignals(True)

        self.prop_label.setText(str(b.get("label", "")))
        self._set_form_row_visible(self.prop_hold, btype == "tap")
        self._set_form_row_visible(self.prop_repeat_hz, btype == "tap")
        self._set_form_row_visible(self.prop_duration, btype == "swipe")
        self._set_form_row_visible(self.prop_steps, btype == "swipe")
        self._set_form_row_visible(self.prop_radius, btype == "joystick")
        self._set_form_row_visible(self.prop_sens, btype == "mouse_aim")
        self._set_form_row_visible(self.prop_scroll, btype == "pinch")

        if btype == "tap":
            self.prop_hold.setChecked(bool(b.get("hold", False)))
            self.prop_repeat_hz.setValue(int(b.get("repeat_hz", 0) or 0))
        elif btype == "swipe":
            self.prop_duration.setValue(int(b.get("duration_ms", 70)))
            self.prop_steps.setValue(int(b.get("steps", 7)))
        elif btype == "joystick":
            self.prop_radius.setValue(float(b.get("radius", 0.12)))
        elif btype == "mouse_aim":
            self.prop_sens.setValue(float(b.get("sensitivity", 1.0)))
        elif btype == "pinch":
            self.prop_scroll.setChecked(bool(b.get("scroll_wheel", True)))

        for w in widgets:
            w.blockSignals(False)

    def _set_form_row_visible(self, field: QWidget, visible: bool) -> None:
        field.setVisible(visible)
        lbl = self._props_form.labelForField(field)
        if lbl is not None:
            lbl.setVisible(visible)

    def _on_prop_changed(self) -> None:
        idx = self.canvas.selected_idx
        bindings = self.profile.get("bindings", [])
        if idx is None or not (0 <= idx < len(bindings)):
            return
        b = bindings[idx]
        b["label"] = self.prop_label.text().strip() or str(b.get("type", "item"))
        btype = b.get("type")
        if btype == "tap":
            b["hold"] = self.prop_hold.isChecked()
            hz = self.prop_repeat_hz.value()
            if hz > 0:
                b["repeat_hz"] = hz
            else:
                b.pop("repeat_hz", None)
        elif btype == "swipe":
            b["duration_ms"] = self.prop_duration.value()
            b["steps"] = self.prop_steps.value()
        elif btype == "joystick":
            b["radius"] = round(self.prop_radius.value(), 3)
        elif btype == "mouse_aim":
            b["sensitivity"] = round(self.prop_sens.value(), 2)
        elif btype == "pinch":
            b["scroll_wheel"] = self.prop_scroll.isChecked()
        self._refresh_list()
        self.canvas.update()

    def _update_coord_label(self) -> None:
        idx = self.canvas.selected_idx
        bindings = self.profile.get("bindings", [])
        if idx is None or not (0 <= idx < len(bindings)):
            self.coord_lbl.setText("Select a marker to edit")
            return
        b = bindings[idx]
        btype = b.get("type")
        if btype == "tap":
            self.coord_lbl.setText(f"Tap · ({b['x']:.3f}, {b['y']:.3f})")
        elif btype == "swipe":
            self.coord_lbl.setText(f"Swipe · ({b['x1']:.2f}, {b['y1']:.2f}) → ({b['x2']:.2f}, {b['y2']:.2f})")
        elif btype == "joystick":
            self.coord_lbl.setText(f"Joystick · ({b['cx']:.2f}, {b['cy']:.2f}) · r={b['radius']:.2f}")
        elif btype == "mouse_aim":
            self.coord_lbl.setText(f"Mouse Aim · ({b.get('cx', 0.65):.2f}, {b.get('cy', 0.48):.2f})")
        elif btype == "pinch":
            self.coord_lbl.setText(f"Zoom · ({b.get('x', 0.5):.2f}, {b.get('y', 0.5):.2f})")
        elif btype == "macro":
            self.coord_lbl.setText(f"Macro · {len(b.get('steps', []))} step(s)")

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
        elif btype == "mouse_aim":
            self.profile["bindings"].append(
                {
                    "type": "mouse_aim",
                    "label": "Mouse Aim",
                    "toggle_key": "KEY_TAB",
                    "cx": 0.65,
                    "cy": 0.48,
                    "sensitivity": 1.0,
                    "reset_radius": 0.25,
                    "fire_x": 0.86,
                    "fire_y": 0.72,
                    "ads_x": 0.90,
                    "ads_y": 0.52,
                }
            )
        elif btype == "macro":
            dlg = KeyCaptureDialog(self, self.engine, "Bind Macro Key")
            if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.result_keys:
                return
            keys = dlg.result_keys
            self.profile["bindings"].append(
                {
                    "type": "macro",
                    "label": f"Macro {format_key_display(keys[0])}",
                    "keys": keys,
                    "steps": [
                        {"type": "tap", "x": 0.5, "y": 0.5, "delay_ms": 0},
                        {"type": "tap", "x": 0.6, "y": 0.6, "delay_ms": 120},
                    ],
                }
            )
        elif btype == "pinch":
            self.profile["bindings"].append(
                {
                    "type": "pinch",
                    "label": "Pinch Zoom",
                    "keys": [],
                    "x": 0.5,
                    "y": 0.5,
                    "direction": "out",
                    "start_dist": 0.06,
                    "end_dist": 0.22,
                    "scroll_wheel": True,
                }
            )
        self.canvas.selected_idx = len(self.profile["bindings"]) - 1
        self._refresh_list()
        self._update_coord_label()
        self._sync_props_panel()
        self.canvas.update()

    def _rebind_selected(self) -> None:
        idx = self.canvas.selected_idx
        bindings = self.profile.get("bindings", [])
        if idx is None or not (0 <= idx < len(bindings)):
            return
        b = bindings[idx]
        if b.get("type") == "joystick":
            return
        initial = [b.get("toggle_key", "KEY_TAB")] if b.get("type") == "mouse_aim" else b.get("keys", [])
        dlg = KeyCaptureDialog(
            self,
            self.engine,
            f"Edit Keys — {b.get('label', b.get('type'))}",
            initial_keys=initial,
        )
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_keys:
            if b.get("type") == "mouse_aim":
                b["toggle_key"] = dlg.result_keys[0]
            else:
                b["keys"] = dlg.result_keys
            self._refresh_list()
            self.canvas.update()

    def _delete_selected(self) -> None:
        idx = self.canvas.selected_idx
        bindings = self.profile.get("bindings", [])
        if idx is None or not (0 <= idx < len(bindings)):
            return
        bindings.pop(idx)
        if bindings:
            self.canvas.selected_idx = min(idx, len(bindings) - 1)
        else:
            self.canvas.selected_idx = None
        self._refresh_list()
        self._update_coord_label()
        self._sync_props_panel()
        self.canvas.update()

    def _save_and_close(self) -> None:
        self.on_save(self.profile)
        self.accept()


class KeymapperWindow(QMainWindow):
    """Streamlined, modern Qt6 control window for Droidloom Keymapper."""

    status_changed = pyqtSignal(bool)
    aim_changed = pyqtSignal(bool)
    debug_event = pyqtSignal(str)
    focus_changed = pyqtSignal()
    geometry_changed = pyqtSignal(tuple)
    reconnect_finished = pyqtSignal(bool)
    adb_devices_ready = pyqtSignal(list)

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
        self.settings: Dict[str, Any] = load_settings()
        self.profiles: Dict[str, Dict[str, Any]] = {}
        self.current_profile = initial_profile
        self.overlay = TouchOverlayWindow(initial_profile.get("bindings", []))
        self.overlay.set_opacity(float(self.settings.get("overlay_opacity", 0.85)))
        self.overlay.set_flash_only(bool(self.settings.get("overlay_flash_only", False)))

        self._reconnecting = False
        self._refreshing_adb = False
        self._quitting = False
        self._tray: Optional[QSystemTrayIcon] = None
        self._tray_profiles_menu: Optional[QMenu] = None
        self._tray_active_act: Optional[QAction] = None
        self._tray_overlay_act: Optional[QAction] = None

        self._last_reconnect_ts = 0.0
        self._last_debug_ts = 0.0
        self._last_debug_msg = ""
        self._last_win_text: Optional[str] = None
        self._last_conn_key: Optional[Tuple[bool, Optional[str]]] = None
        self._last_focus_key: Optional[Tuple[bool, str, bool, str]] = None
        self._last_enabled: Optional[bool] = None

        self.setWindowTitle("Droidloom Keymapper")
        self.resize(560, 560)

        self.status_changed.connect(self._update_toggle_btn)
        self.aim_changed.connect(self._update_aim_badge)
        self.debug_event.connect(self._on_debug_event)
        self.focus_changed.connect(self._update_focus_label)
        self.geometry_changed.connect(self._on_geometry_changed)
        self.reconnect_finished.connect(self._on_reconnect_finished)
        self.adb_devices_ready.connect(self._apply_adb_devices)

        self._build_ui()
        self._setup_tray()
        self._reload_profiles_list(select_pkg=initial_profile["package"])
        self._refresh_adb_devices()

        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._refresh_status)
        self._poll_timer.start(1000)

        self._settings_save_timer = QTimer(self)
        self._settings_save_timer.setSingleShot(True)
        self._settings_save_timer.timeout.connect(self._flush_ui_settings)

        self._refresh_status()

    def _build_ui(self) -> None:
        cw = QWidget()
        self.setCentralWidget(cw)
        root = QVBoxLayout(cw)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # 1. Clean Header Bar
        top = QFrame()
        top.setObjectName("Card")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(12, 9, 12, 9)
        tl.setSpacing(8)

        self.conn_lbl = QLabel("● Connecting...")
        self.conn_lbl.setFont(QFont("Sans", 10, QFont.Weight.Bold))
        tl.addWidget(self.conn_lbl)

        self.reconnect_btn = QPushButton("Reconnect")
        self.reconnect_btn.setObjectName("WarnBtn")
        self.reconnect_btn.clicked.connect(lambda: self._trigger_reconnect(auto=False))
        self.reconnect_btn.setVisible(False)
        tl.addWidget(self.reconnect_btn)

        self.adb_combo = QComboBox()
        self.adb_combo.setMinimumWidth(135)
        self.adb_combo.currentIndexChanged.connect(self._on_adb_device_changed)
        self.adb_combo.setVisible(False)
        tl.addWidget(self.adb_combo)

        self.adb_ref_btn = QPushButton("↻")
        self.adb_ref_btn.setObjectName("IconBtn")
        self.adb_ref_btn.setToolTip("Refresh ADB devices")
        self.adb_ref_btn.clicked.connect(self._refresh_adb_devices)
        tl.addWidget(self.adb_ref_btn)

        tl.addStretch(1)

        self.aim_lbl = QLabel("AIM")
        self.aim_lbl.setStyleSheet(
            "background-color: #083344; color: #22d3ee; border: 1px solid #06b6d4; "
            "border-radius: 6px; padding: 4px 8px; font-weight: bold; font-size: 11px;"
        )
        self.aim_lbl.setVisible(False)
        tl.addWidget(self.aim_lbl)

        self.prefs_btn = QPushButton("⚙")
        self.prefs_btn.setObjectName("IconBtn")
        self.prefs_btn.setToolTip("Preferences & Overlay Settings")
        self.prefs_btn.setCheckable(True)
        self.prefs_btn.toggled.connect(self._toggle_prefs_panel)
        tl.addWidget(self.prefs_btn)

        self.toggle_btn = QPushButton("ACTIVE · F8")
        self.toggle_btn.clicked.connect(self._on_toggle_click)
        tl.addWidget(self.toggle_btn)
        root.addWidget(top)

        # 2. Streamlined Profile Card
        pcard = QFrame()
        pcard.setObjectName("Card")
        pl = QVBoxLayout(pcard)
        pl.setContentsMargins(12, 10, 12, 10)
        pl.setSpacing(7)

        prow = QHBoxLayout()
        prow.setSpacing(6)
        self.profile_combo = QComboBox()
        self.profile_combo.currentIndexChanged.connect(self._on_profile_selected)
        prow.addWidget(self.profile_combo, 1)

        new_btn = QPushButton("+ New")
        new_btn.clicked.connect(self._on_new_profile)
        prow.addWidget(new_btn)

        more_btn = QPushButton("⋯")
        more_btn.setObjectName("IconBtn")
        more_btn.setToolTip("Profile Actions")
        more_menu = QMenu(more_btn)
        more_menu.addAction("Import JSON…", self._on_import_profile)
        more_menu.addAction("Export JSON…", self._on_export_profile)
        more_menu.addAction("Duplicate Profile…", self._on_duplicate_profile)
        more_menu.addSeparator()
        more_menu.addAction("Delete Profile", self._on_delete_profile)
        more_btn.setMenu(more_menu)
        prow.addWidget(more_btn)
        pl.addLayout(prow)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)
        self.focus_lbl = QLabel("Focus: detecting...")
        self.focus_lbl.setObjectName("MutedLabel")
        meta_row.addWidget(self.focus_lbl)
        meta_row.addStretch(1)
        self.win_lbl = QLabel("Display: -")
        self.win_lbl.setObjectName("MutedLabel")
        meta_row.addWidget(self.win_lbl)
        pl.addLayout(meta_row)
        root.addWidget(pcard)

        # 3. Clean Bindings Table
        self.table = QTableWidget(0, 3)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setHorizontalHeaderLabels(["Action", "Mode", "Keys"])
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.cellDoubleClicked.connect(lambda r, _c: self._open_editor(selected_row=r))
        root.addWidget(self.table, 1)

        # 4. Collapsible Preferences Drawer (hidden by default for clean everyday UX)
        self.prefs_card = QFrame()
        self.prefs_card.setObjectName("Card")
        pfl = QVBoxLayout(self.prefs_card)
        pfl.setContentsMargins(12, 10, 12, 10)
        pfl.setSpacing(8)

        p_hdr = QLabel("PREFERENCES")
        p_hdr.setObjectName("SectionTitle")
        pfl.addWidget(p_hdr)

        p_grid = QGridLayout()
        p_grid.setSpacing(8)

        self.auto_switch_cb = QCheckBox("Auto-switch profile on game focus")
        self.auto_switch_cb.setChecked(bool(self.settings.get("auto_switch_profile", True)))
        self.auto_switch_cb.toggled.connect(self._save_ui_settings)
        p_grid.addWidget(self.auto_switch_cb, 0, 0)

        self.tray_cb = QCheckBox("Minimize to system tray on close")
        self.tray_cb.setChecked(bool(self.settings.get("minimize_to_tray", True)))
        self.tray_cb.toggled.connect(self._save_ui_settings)
        p_grid.addWidget(self.tray_cb, 0, 1)

        self.flash_only_cb = QCheckBox("Flash-only HUD (pressed keys only)")
        self.flash_only_cb.setChecked(bool(self.settings.get("overlay_flash_only", False)))
        self.flash_only_cb.toggled.connect(self._on_overlay_style_changed)
        p_grid.addWidget(self.flash_only_cb, 1, 0, 1, 2)
        pfl.addLayout(p_grid)

        op_row = QHBoxLayout()
        op_lbl = QLabel("Overlay Opacity:")
        op_lbl.setObjectName("MutedLabel")
        op_row.addWidget(op_lbl)
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(20, 100)
        self.opacity_slider.setValue(int(round(float(self.settings.get("overlay_opacity", 0.85)) * 100)))
        self.opacity_slider.valueChanged.connect(self._on_overlay_style_changed)
        op_row.addWidget(self.opacity_slider, 1)
        self.opacity_val_lbl = QLabel(f"{self.opacity_slider.value()}%")
        self.opacity_val_lbl.setObjectName("MutedLabel")
        self.opacity_val_lbl.setFixedWidth(36)
        op_row.addWidget(self.opacity_val_lbl)
        pfl.addLayout(op_row)

        self.prefs_card.setVisible(False)
        root.addWidget(self.prefs_card)

        # 5. Primary Footer Bar
        fcard = QFrame()
        fcard.setObjectName("Card")
        fl = QVBoxLayout(fcard)
        fl.setContentsMargins(12, 10, 12, 10)
        fl.setSpacing(8)

        cta_row = QHBoxLayout()
        cta_row.setSpacing(12)

        toggles_col = QVBoxLayout()
        toggles_col.setSpacing(5)
        self.only_focused_cb = QCheckBox("Only active when game is focused")
        self.only_focused_cb.setChecked(self.engine.only_when_focused)
        self.only_focused_cb.toggled.connect(self._on_toggle_only_focused)
        toggles_col.addWidget(self.only_focused_cb)

        self.overlay_cb = QCheckBox("Show touch overlay on game")
        self.overlay_cb.setChecked(False)
        self.overlay_cb.toggled.connect(self._on_toggle_overlay)
        toggles_col.addWidget(self.overlay_cb)
        cta_row.addLayout(toggles_col, 1)

        ed_btn = QPushButton("Visual Editor")
        ed_btn.setObjectName("PrimaryBtn")
        ed_btn.setMinimumHeight(40)
        ed_btn.clicked.connect(lambda: self._open_editor())
        cta_row.addWidget(ed_btn)
        fl.addLayout(cta_row)

        self.debug_lbl = QLabel("Last input: —")
        self.debug_lbl.setObjectName("StatusPill")
        fl.addWidget(self.debug_lbl)

        root.addWidget(fcard)

    def _toggle_prefs_panel(self, checked: bool) -> None:
        self.prefs_card.setVisible(checked)

    def _reload_profiles_list(self, select_pkg: Optional[str] = None) -> None:
        plist = list_profiles()
        self.profiles = {p["package"]: p for p in plist}
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        target_pkg = select_pkg or self.current_profile.get("package")
        target_idx = 0
        for idx, p in enumerate(plist):
            self.profile_combo.addItem(f"{p.get('name', p['package'])}  ({p['package']})", p["package"])
            if p["package"] == target_pkg:
                target_idx = idx
        self.profile_combo.setCurrentIndex(target_idx)
        self.profile_combo.blockSignals(False)
        if plist:
            self._apply_profile(plist[target_idx])
        self._rebuild_tray_profiles()

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = self.windowIcon()
        if icon.isNull():
            icon = QApplication.windowIcon()
        if icon.isNull():
            icon = QIcon.fromTheme("input-gaming")
        self._tray = QSystemTrayIcon(icon, self)
        menu = QMenu(self)

        show_act = QAction("Show / Hide Window", self)
        show_act.triggered.connect(self._toggle_window_visibility)
        menu.addAction(show_act)

        self._tray_active_act = QAction("Active (F8)", self)
        self._tray_active_act.setCheckable(True)
        self._tray_active_act.setChecked(self.engine.enabled)
        self._tray_active_act.triggered.connect(lambda c: self.engine.set_enabled(c))
        menu.addAction(self._tray_active_act)

        self._tray_overlay_act = QAction("Touch Overlay", self)
        self._tray_overlay_act.setCheckable(True)
        self._tray_overlay_act.setChecked(self.overlay_cb.isChecked())
        self._tray_overlay_act.triggered.connect(self.overlay_cb.setChecked)
        menu.addAction(self._tray_overlay_act)

        self._tray_profiles_menu = menu.addMenu("Profiles")
        menu.addSeparator()

        quit_act = QAction("Quit", self)
        quit_act.triggered.connect(self._quit_app)
        menu.addAction(quit_act)

        self._tray.setContextMenu(menu)
        self._tray.activated.connect(
            lambda reason: self._toggle_window_visibility()
            if reason == QSystemTrayIcon.ActivationReason.Trigger
            else None
        )
        self._tray.show()

    def _rebuild_tray_profiles(self) -> None:
        if self._tray_profiles_menu is None:
            return
        self._tray_profiles_menu.clear()
        cur_pkg = self.current_profile.get("package")
        for pkg, prof in self.profiles.items():
            act = QAction(f"{prof.get('name', pkg)} ({pkg})", self)
            act.setCheckable(True)
            act.setChecked(pkg == cur_pkg)
            act.triggered.connect(lambda _=False, p=pkg: self._select_profile_by_pkg(p))
            self._tray_profiles_menu.addAction(act)

    def _select_profile_by_pkg(self, pkg: str) -> None:
        if pkg not in self.profiles:
            return
        idx = self.profile_combo.findData(pkg)
        if idx >= 0:
            self.profile_combo.setCurrentIndex(idx)

    def _toggle_window_visibility(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.showNormal()
            self.raise_()
            self.activateWindow()

    def _quit_app(self) -> None:
        self._quitting = True
        self.close()
        QApplication.quit()

    def _save_ui_settings(self) -> None:
        self.settings["auto_switch_profile"] = self.auto_switch_cb.isChecked()
        self.settings["minimize_to_tray"] = self.tray_cb.isChecked()
        self.settings["overlay_flash_only"] = self.flash_only_cb.isChecked()
        self.settings["overlay_opacity"] = round(self.opacity_slider.value() / 100.0, 2)
        self._settings_save_timer.start(300)

    def _flush_ui_settings(self) -> None:
        save_settings(self.settings)

    def _on_overlay_style_changed(self) -> None:
        val = self.opacity_slider.value()
        self.opacity_val_lbl.setText(f"{val}%")
        self.overlay.set_opacity(val / 100.0)
        self.overlay.set_flash_only(self.flash_only_cb.isChecked())
        self._save_ui_settings()

    def _refresh_adb_devices(self) -> None:
        """Asynchronously query ADB devices off the UI thread so Qt never stalls."""
        if self._refreshing_adb:
            return
        self._refreshing_adb = True

        def _worker() -> None:
            try:
                devices = list_adb_devices()
            except Exception:
                devices = []
            self.adb_devices_ready.emit(devices)

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_adb_devices(self, devices: List[str]) -> None:
        self._refreshing_adb = False
        cur = self.client.serial
        merged = list(devices)
        if cur and cur not in merged:
            merged.insert(0, cur)

        self.adb_combo.blockSignals(True)
        self.adb_combo.clear()
        for d in merged:
            self.adb_combo.addItem(d, d)
        if cur and cur in merged:
            self.adb_combo.setCurrentIndex(merged.index(cur))
        self.adb_combo.blockSignals(False)
        # Only take header space when choosing between multiple ADB targets
        self.adb_combo.setVisible(len(merged) > 1)

    def _on_adb_device_changed(self, idx: int) -> None:
        serial = self.adb_combo.itemData(idx)
        if not serial or serial == self.client.serial:
            return
        self.client.set_serial(str(serial))
        self.tracker.set_serial(str(serial))
        self._trigger_reconnect(auto=False)

    def _update_aim_badge(self, active: bool) -> None:
        self.aim_lbl.setVisible(active)

    def _apply_profile(self, prof: Dict[str, Any]) -> None:
        self.current_profile = prof
        self.engine.load_profile(prof)
        if self.focus_monitor is not None:
            self.focus_monitor.set_target_package(str(prof.get("package", "")))
        bindings = prof.get("bindings", [])
        self.overlay.set_bindings(bindings)

        self.table.setRowCount(len(bindings))
        key_font = QFont("Monospace", 9, QFont.Weight.Bold)
        badge_font = QFont("Sans", 8, QFont.Weight.Bold)
        for r, b in enumerate(bindings):
            act_item = QTableWidgetItem(str(b.get("label", "")))
            btype = str(b.get("type", ""))
            _, col_hex = _TYPE_BADGES.get(btype, (btype.upper(), MUTED))
            mode_item = QTableWidgetItem(_binding_mode_summary(b))
            mode_item.setFont(badge_font)
            mode_item.setForeground(QColor(col_hex))
            mode_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            keys_item = QTableWidgetItem(_binding_keys_text(b))
            keys_item.setFont(key_font)
            keys_item.setForeground(QColor("#cbd5e1"))

            self.table.setItem(r, 0, act_item)
            self.table.setItem(r, 1, mode_item)
            self.table.setItem(r, 2, keys_item)
        self._update_overlay_visibility()

    def _on_profile_selected(self, idx: int) -> None:
        pkg = self.profile_combo.itemData(idx)
        if pkg in self.profiles:
            self._apply_profile(self.profiles[pkg])
            self._rebuild_tray_profiles()

    def _on_new_profile(self) -> None:
        _, _, focused = self.tracker.get_state()
        suggested = focused if (focused and focused not in self.profiles) else ""
        dlg = NewProfileDialog(self, suggested_pkg=suggested or "")
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_profile is not None:
            save_profile(dlg.result_profile)
            self._reload_profiles_list(select_pkg=dlg.result_profile["package"])

    def _on_duplicate_profile(self) -> None:
        dlg = NewProfileDialog(self, suggested_pkg=f"{self.current_profile.get('package', 'game')}.copy")
        dlg.setWindowTitle("Duplicate Profile")
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_profile is not None:
            dup = copy.deepcopy(self.current_profile)
            dup["package"] = dlg.result_profile["package"]
            dup["name"] = dlg.result_profile["name"]
            save_profile(dup)
            self._reload_profiles_list(select_pkg=dup["package"])

    def _on_import_profile(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import Profile JSON", "", "JSON (*.json);;All (*)")
        if not path:
            return
        try:
            prof = import_profile(Path(path))
            self._reload_profiles_list(select_pkg=prof["package"])
        except Exception as exc:
            QMessageBox.critical(self, "Import Error", str(exc))

    def _on_export_profile(self) -> None:
        default_name = f"{self.current_profile.get('package', 'profile')}.json"
        path, _ = QFileDialog.getSaveFileName(self, "Export Profile JSON", default_name, "JSON (*.json)")
        if not path:
            return
        try:
            export_profile(self.current_profile, Path(path))
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))

    def _on_delete_profile(self) -> None:
        if len(self.profiles) <= 1:
            QMessageBox.information(self, "Info", "At least one profile must remain.")
            return
        pkg = str(self.current_profile.get("package", ""))
        name = str(self.current_profile.get("name", pkg))
        ans = QMessageBox.question(
            self,
            "Delete Profile",
            f"Delete profile '{name}' ({pkg})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes and delete_profile(pkg):
            self._reload_profiles_list()

    def _on_toggle_click(self) -> None:
        self.engine.toggle_enabled()
        self._update_toggle_btn(self.engine.enabled)

    def _update_toggle_btn(self, enabled: bool) -> None:
        if self._last_enabled == enabled:
            return
        self._last_enabled = enabled
        if self._tray_active_act is not None:
            self._tray_active_act.blockSignals(True)
            self._tray_active_act.setChecked(enabled)
            self._tray_active_act.blockSignals(False)
        if enabled:
            self.toggle_btn.setText("ACTIVE · F8")
            self.toggle_btn.setStyleSheet(
                f"background-color: {GREEN}; border-color: {GREEN}; color: #0b1215; font-weight: bold; padding: 6px 12px;"
            )
        else:
            self.toggle_btn.setText("PAUSED · F8")
            self.toggle_btn.setStyleSheet(
                f"background-color: {RED}; border-color: {RED}; color: #ffffff; font-weight: bold; padding: 6px 12px;"
            )

    def _on_debug_event(self, msg: str) -> None:
        short_k = msg.split("→", 1)[0].strip()
        if short_k and self.overlay.isVisible():
            self.overlay.flash_key(short_k)
        now = time.monotonic()
        if msg == self._last_debug_msg and (now - self._last_debug_ts) < 0.05:
            return
        self._last_debug_msg = msg
        self._last_debug_ts = now
        self.debug_lbl.setText(f"Last input: {msg}")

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
        if self._tray_overlay_act is not None:
            self._tray_overlay_act.blockSignals(True)
            self._tray_overlay_act.setChecked(self.overlay_cb.isChecked())
            self._tray_overlay_act.blockSignals(False)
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
            self.focus_lbl.setText("Focus: manual (F8)")
            self.focus_lbl.setStyleSheet(f"color: {MUTED};")
            return

        cls, name, _ = self.focus_monitor.get_active_window()
        win_name = cls or name or "-"

        if self.auto_switch_cb.isChecked():
            c_l, n_l = cls.lower(), name.lower()
            cur_pkg = str(self.current_profile.get("package", "")).lower()
            if "keymapper" not in c_l and "keymapper" not in n_l:
                matched_pkg: Optional[str] = None
                for p_pkg in self.profiles:
                    pl = p_pkg.lower()
                    if pl == c_l or pl == n_l:
                        matched_pkg = p_pkg
                        break
                if matched_pkg is None:
                    for p_pkg in sorted(self.profiles, key=len, reverse=True):
                        pl = p_pkg.lower()
                        if pl and (pl in c_l or pl in n_l):
                            matched_pkg = p_pkg
                            break
                if matched_pkg is not None and matched_pkg.lower() != cur_pkg:
                    self._select_profile_by_pkg(matched_pkg)

        pkg = str(self.current_profile.get("package", ""))
        in_game = self.focus_monitor.is_package_focused(pkg)
        key = (True, win_name, self.engine.only_when_focused, str(in_game))
        if self._last_focus_key == key:
            return
        self._last_focus_key = key
        backend = self.focus_monitor.backend_name
        if in_game:
            self.focus_lbl.setText(f"● In Game ({backend})")
            self.focus_lbl.setStyleSheet(f"color: {GREEN}; font-weight: 600;")
        else:
            state = "Standby" if self.engine.only_when_focused else "Global"
            self.focus_lbl.setText(f"○ {state} · {win_name}")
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
        self._last_conn_key = None
        self._refresh_status()
        if ok:
            self._refresh_adb_devices()

    def _open_editor(self, selected_row: Optional[int] = None) -> None:
        _, (l, t, r, b), _ = self.tracker.get_state()
        w = max(200, r - l)
        h = max(200, b - t)
        if selected_row is None and self.table.currentRow() >= 0:
            selected_row = self.table.currentRow()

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
            initial_selected=selected_row,
        )
        self.engine.set_suspended(True)
        try:
            dlg.exec()
        finally:
            self.engine.set_suspended(False)

    def _refresh_status(self) -> None:
        (dw, dh), (l, t, r, b), _focused = self.tracker.get_state()
        ww, wh = r - l, b - t
        win_txt = f"{ww}×{wh}" if (ww, wh) != (dw, dh) else f"{dw}×{dh}"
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
                self.conn_lbl.setText(f"● {self.client.serial}")
                self.conn_lbl.setStyleSheet(f"color: {GREEN}; font-weight: bold;")
            else:
                self.reconnect_btn.setVisible(True)
                self.conn_lbl.setText("● Disconnected")
                self.conn_lbl.setStyleSheet(f"color: {RED}; font-weight: bold;")
        if not conn_ok:
            self._trigger_reconnect(auto=True)
        self._update_toggle_btn(self.engine.enabled)

    def closeEvent(self, event: Any) -> None:
        if not self._quitting and self._tray is not None and self.tray_cb.isChecked():
            event.ignore()
            self.hide()
            return
        self._poll_timer.stop()
        if self._settings_save_timer.isActive():
            self._settings_save_timer.stop()
            self._flush_ui_settings()
        if self._tray is not None:
            self._tray.hide()
        self.overlay.close()
        self.engine.stop()
        self.tracker.stop()
        if self.focus_monitor is not None:
            self.focus_monitor.stop()
        self.client.shutdown()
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
    engine.on_aim_change = win.aim_changed.emit
    engine.on_key_debug = win.debug_event.emit
    if focus_monitor is not None:
        def _on_focus(cls: str, name: str, cap: str) -> None:
            engine.on_focus_changed(cls, name, cap)
            win.focus_changed.emit()

        focus_monitor.on_focus_change = _on_focus
        focus_monitor.on_geometry_change = win.geometry_changed.emit

    win.show()
    return app.exec()
