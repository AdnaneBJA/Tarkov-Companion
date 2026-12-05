"""Tarkov Companion's look: one palette, one set of fonts, one stylesheet for the whole app.

Design rules
- Neutral graphite surfaces; the amber accent is kept for what matters: the current
  selection, the main action of a page and the quests picked for this raid.
- Sentence-case labels (no letter-spaced capitals), one heading size per level.
- Segoe UI Variable (Windows 11) with Segoe UI as fallback.
"""
from __future__ import annotations

import os
import tempfile

# --- Palette -----------------------------------------------------------------------
BG = "#111214"          # window background
SURFACE = "#17181b"     # panels: lists, detail, cards
SURFACE_2 = "#1e2024"   # inputs, chips, buttons
SURFACE_3 = "#282a2f"   # hover / selected (neutral)
LINE = "#25272c"        # separators, panel borders
LINE_2 = "#34373d"      # input borders
TEXT = "#ecebe7"
TEXT_2 = "#b9b7b0"      # secondary text
MUTED = "#8b8983"
DIM = "#64635e"

ACCENT = "#e0a83e"      # amber
ACCENT_HOVER = "#ecb95a"
ACCENT_TEXT = "#f1c777"  # accent text on a dark tint
ACCENT_TINT = "rgba(224, 168, 62, 0.14)"
ACCENT_EDGE = "rgba(224, 168, 62, 0.55)"
ON_ACCENT = "#17130a"

BLUE, GREEN, RED, GREY = "#6ea8fe", "#5cc98a", "#e5676b", "#6b6a66"

# --- Fonts -------------------------------------------------------------------------
def _has_font(file_name: str) -> bool:
    dirs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")]
    return any(os.path.exists(os.path.join(d, file_name)) for d in dirs if d)


# Segoe UI Variable ships with Windows 11; Windows 10 falls back to Segoe UI.
_VARIABLE = _has_font("SegUIVar.ttf")
UI_FONT = "Segoe UI Variable Text" if _VARIABLE else "Segoe UI"
HEAD_FONT = "Segoe UI Variable Display" if _VARIABLE else "Segoe UI"
MONO_FONT = "Cascadia Mono"


# --- Small images used by the stylesheet (check mark, arrows) -----------------------
_ASSETS = os.path.join(tempfile.gettempdir(), "tarkov_companion_theme")


def _draw_assets() -> dict[str, str]:
    """Draws the check mark / chevrons once (PNG, 1x and @2x for high-DPI screens)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

    shapes = {
        "check": (ON_ACCENT, [(3.5, 8.2), (6.6, 11.2), (12.5, 4.8)], 2.0),
        "down": (TEXT_2, [(4.5, 6.5), (8, 10), (11.5, 6.5)], 1.6),
        "up": (TEXT_2, [(4.5, 9.5), (8, 6), (11.5, 9.5)], 1.6),
    }
    os.makedirs(_ASSETS, exist_ok=True)
    out = {}
    for name, (color, pts, width) in shapes.items():
        for scale, suffix in ((1, ""), (2, "@2x")):
            img = QImage(16 * scale, 16 * scale, QImage.Format_ARGB32)
            img.fill(Qt.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            p.scale(scale, scale)
            pen = QPen(QColor(color), width)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            path = QPainterPath(QPointF(*pts[0]))
            for pt in pts[1:]:
                path.lineTo(QPointF(*pt))
            p.drawPath(path)
            p.end()
            img.save(os.path.join(_ASSETS, f"{name}{suffix}.png"))
        out[name] = os.path.join(_ASSETS, f"{name}.png").replace("\\", "/")
    return out


def stylesheet() -> str:
    """The whole app's stylesheet (call once a QApplication exists)."""
    try:
        img = _draw_assets()
    except Exception:  # noqa: BLE001  (no image: Qt draws its default indicators)
        img = {"check": "", "down": "", "up": ""}
    check = f"image:url('{img['check']}');" if img["check"] else ""
    down = f"image:url('{img['down']}');" if img["down"] else ""
    up = f"image:url('{img['up']}');" if img["up"] else ""
    return f"""
* {{ font-family:'{UI_FONT}'; }}
QWidget {{ color:{TEXT}; font-size:14px; }}
QWidget#companion, QWidget#root, QWidget#page, QWidget#settings, QStackedWidget, QScrollArea,
QWidget#scrollbody {{ background:{BG}; }}
QToolTip {{ background:{SURFACE_2}; color:{TEXT}; border:1px solid {LINE_2}; padding:5px 8px; }}

/* ---- top bar */
QFrame#companionbar {{ background:{BG}; border-bottom:1px solid {LINE}; }}
QLabel#companiontitle {{ font-family:'{HEAD_FONT}'; font-size:15px; font-weight:600; color:{TEXT}; }}
QPushButton#tab {{ background:transparent; color:{MUTED}; border:none; border-bottom:2px solid transparent;
                   border-radius:0; padding:14px 4px 12px 4px; margin:0 8px; font-size:14px; }}
QPushButton#tab:hover {{ color:{TEXT}; }}
QPushButton#tab:checked {{ color:{TEXT}; border-bottom:2px solid {ACCENT}; }}
QFrame#pill {{ background:{SURFACE_2}; border:1px solid {LINE}; border-radius:12px; }}
QLabel#pilltext {{ color:{TEXT_2}; font-size:12px; }}

/* ---- text */
QLabel#h1 {{ font-family:'{HEAD_FONT}'; font-size:22px; font-weight:600; }}
QLabel#h2 {{ font-family:'{HEAD_FONT}'; font-size:16px; font-weight:600; }}
QLabel#section {{ color:{TEXT_2}; font-size:13px; font-weight:600; }}
QLabel#caption, QLabel#grouplabel {{ color:{MUTED}; font-size:13px; }}
QLabel#sub, QLabel#tagline {{ color:{MUTED}; font-size:14px; }}
QLabel#hint {{ color:{MUTED}; font-size:13px; }}
QLabel#banner {{ background:{SURFACE}; border:1px solid {LINE}; border-radius:8px; padding:11px 14px;
                 color:{TEXT_2}; font-size:14px; }}
QFrame#card {{ background:{SURFACE}; border:1px solid {LINE}; border-radius:10px; }}
QFrame#sep {{ background:{LINE}; border:none; }}

/* ---- buttons */
QPushButton {{ background:{SURFACE_2}; color:{TEXT}; border:1px solid {LINE_2}; border-radius:6px;
               padding:7px 14px; }}
QPushButton:hover {{ background:{SURFACE_3}; }}
QPushButton:pressed {{ background:{LINE_2}; }}
QPushButton:disabled {{ color:{DIM}; background:{SURFACE}; border-color:{LINE}; }}
QPushButton#primary {{ background:{ACCENT}; color:{ON_ACCENT}; border:1px solid {ACCENT}; font-weight:600; }}
QPushButton#primary:hover {{ background:{ACCENT_HOVER}; border-color:{ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background:{SURFACE_2}; color:{DIM}; border-color:{LINE_2}; }}
QPushButton#ghost {{ background:transparent; border:1px solid transparent; color:{TEXT_2}; }}
QPushButton#ghost:hover {{ background:{SURFACE_2}; color:{TEXT}; }}
QPushButton#ghost:disabled {{ color:{DIM}; background:transparent; }}

/* segmented control (PvP | Seasonal | PvE, Trader | Map) */
QPushButton#seg {{ background:{SURFACE_2}; color:{MUTED}; border:1px solid {LINE_2}; border-radius:0;
                   padding:6px 13px; font-size:13px; }}
QPushButton#seg:hover {{ color:{TEXT}; }}
QPushButton#seg:checked {{ background:#34373d; color:{TEXT}; border-color:{LINE_2}; }}
QPushButton#seg[pos="first"] {{ border-top-left-radius:6px; border-bottom-left-radius:6px; }}
QPushButton#seg[pos="mid"], QPushButton#seg[pos="last"] {{ border-left:none; }}
QPushButton#seg[pos="last"] {{ border-top-right-radius:6px; border-bottom-right-radius:6px; }}
QPushButton#seg[pos="only"] {{ border-radius:6px; }}

/* filter chips */
QPushButton#chip {{ background:transparent; color:{TEXT_2}; border:1px solid {LINE_2}; border-radius:14px;
                    padding:4px 12px; font-size:13px; }}
QPushButton#chip:hover {{ color:{TEXT}; border-color:#4a4d54; background:{SURFACE_2}; }}
QPushButton#chip:checked {{ background:{ACCENT_TINT}; color:{ACCENT_TEXT}; border-color:{ACCENT_EDGE}; }}

/* map overlay buttons */
QToolButton#flat {{ background:transparent; color:{TEXT_2}; border:none; border-radius:5px; padding:4px 9px;
                    font-size:14px; }}
QToolButton#flat:hover {{ color:{TEXT}; background:{SURFACE_3}; }}

/* ---- inputs */
QLineEdit, QComboBox, QSpinBox, QDateEdit, QPlainTextEdit {{ background:{SURFACE_2}; color:{TEXT};
               border:1px solid {LINE_2}; border-radius:6px; padding:6px 9px;
               selection-background-color:#5a4720; selection-color:{TEXT}; }}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDateEdit:hover, QPlainTextEdit:hover {{ border-color:#45484f; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QPlainTextEdit:focus {{
               border-color:{ACCENT_EDGE}; }}
QLineEdit:disabled, QDateEdit:disabled {{ color:{DIM}; }}
QLineEdit#search {{ padding:8px 12px; }}
QComboBox {{ padding-right:28px; }}
QComboBox::drop-down, QDateEdit::drop-down {{ border:none; width:26px; subcontrol-origin:padding;
               subcontrol-position:center right; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ {down} width:16px; height:16px; }}
QComboBox QAbstractItemView {{ background:{SURFACE_2}; color:{TEXT}; border:1px solid {LINE_2}; padding:4px;
               outline:0; selection-background-color:{SURFACE_3}; selection-color:{TEXT}; }}
QSpinBox {{ padding-right:24px; }}
QSpinBox::up-button, QSpinBox::down-button {{ subcontrol-origin:border; width:22px; border:none;
               background:transparent; }}
QSpinBox::up-button {{ subcontrol-position:top right; margin-top:2px; }}
QSpinBox::down-button {{ subcontrol-position:bottom right; margin-bottom:2px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background:{SURFACE_3}; border-radius:4px; }}
QSpinBox::up-arrow {{ {up} width:12px; height:12px; }}
QSpinBox::down-arrow {{ {down} width:12px; height:12px; }}

QCheckBox {{ color:{TEXT_2}; spacing:8px; }}
QCheckBox:hover {{ color:{TEXT}; }}
QCheckBox::indicator, QTreeWidget::indicator {{ width:16px; height:16px; border:1px solid #4a4d54;
               border-radius:4px; background:{SURFACE_2}; }}
QCheckBox::indicator:hover, QTreeWidget::indicator:hover {{ border-color:#6a6d74; }}
QCheckBox::indicator:checked, QTreeWidget::indicator:checked {{ background:{ACCENT}; border-color:{ACCENT};
               {check} }}

/* ---- lists and detail panel */
QTreeWidget, QTextBrowser#detail {{ background:{SURFACE}; border:1px solid {LINE}; border-radius:10px;
               outline:0; selection-background-color:{SURFACE_3}; selection-color:{TEXT}; }}
QTreeWidget {{ font-size:14px; padding:2px; }}
QTreeWidget::item {{ padding:6px 4px; border:none; }}
QTreeWidget::item:hover {{ background:{SURFACE_2}; }}
QTreeWidget::item:selected {{ background:{SURFACE_3}; color:{TEXT}; }}
QTreeWidget::branch {{ background:transparent; }}
QTreeWidget::branch:hover {{ background:{SURFACE_2}; }}
QTreeWidget::branch:selected {{ background:{SURFACE_3}; }}
QHeaderView {{ background:transparent; }}
QHeaderView::section {{ background:{SURFACE}; color:{MUTED}; border:none; border-bottom:1px solid {LINE};
               padding:9px 6px; font-size:13px; font-weight:600; }}
QTextBrowser#detail {{ padding:18px 20px; font-size:14px; }}

QScrollArea {{ border:none; }}
QScrollBar:vertical {{ background:transparent; width:10px; margin:3px; }}
QScrollBar::handle:vertical {{ background:#33363c; border-radius:4px; min-height:32px; }}
QScrollBar::handle:vertical:hover {{ background:#4a4d54; }}
QScrollBar:horizontal {{ background:transparent; height:10px; margin:3px; }}
QScrollBar::handle:horizontal {{ background:#33363c; border-radius:4px; min-width:32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height:0; width:0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
QSplitter::handle {{ background:transparent; }}

QMenu {{ background:{SURFACE_2}; color:{TEXT}; border:1px solid {LINE_2}; border-radius:8px; padding:5px; }}
QMenu::item {{ padding:7px 22px 7px 14px; border-radius:5px; }}
QMenu::item:selected {{ background:{SURFACE_3}; }}
QMenu::separator {{ height:1px; background:{LINE_2}; margin:5px 8px; }}

/* ---- map tab: overlays on top of the map */
QFrame#group {{ background:rgba(23, 24, 27, 0.94); border:1px solid {LINE_2}; border-radius:8px; }}
QFrame#status {{ background:rgba(23, 24, 27, 0.95); border:1px solid {LINE_2}; border-radius:10px; }}
QFrame#status QLabel#grouplabel {{ color:{TEXT_2}; font-weight:600; }}
QLabel#k {{ color:{MUTED}; font-size:13px; }}
QLabel#v {{ color:{TEXT}; font-size:13px; }}
QLabel#coords {{ background:rgba(23, 24, 27, 0.92); border:1px solid {LINE_2}; border-radius:6px;
               padding:4px 9px; color:{TEXT_2}; font-size:12px; font-family:'{MONO_FONT}'; }}
QFrame#group QComboBox {{ background:transparent; border:none; padding:4px 26px 4px 6px; min-width:150px; }}
QFrame#group QComboBox:hover {{ background:{SURFACE_3}; }}
QFrame#vsep {{ background:{LINE_2}; border:none; }}
"""


def apply(app) -> None:
    """Fonts + stylesheet for the whole application."""
    from PySide6.QtGui import QFont
    f = QFont(UI_FONT)
    f.setPointSize(10)
    f.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(f)
    app.setStyleSheet(stylesheet())
