"""Tarkov Companion's look: one palette, one set of fonts, one stylesheet for the whole app.

Design B "Field" (see design/DESIGN.md in the repository)
- Olive-black surfaces; sage is the only accent: selection, the main action of a page,
  the quests picked for this raid. No yellow, no blue, no gradients, glow or shadows.
- Square corners everywhere, 1px borders.
- IBM Plex Sans Condensed for text; IBM Plex Mono, UPPERCASE, 10-11px for labels, tags,
  counts and status values. Numbers are always in Plex Mono.
"""
from __future__ import annotations

import os
import sys
import tempfile

# --- Palette -----------------------------------------------------------------------
BG = "#121410"          # window background (olive-black)
RAIL = "#0e100c"        # left navigation rail
SURFACE = "#151712"     # detail panel, cards, map overlays
SURFACE_2 = "#191c16"   # inputs, buttons
SURFACE_3 = "#1d2119"   # hover / selected row / selected nav item
LINE = "#262a21"        # panel borders, separators
LINE_ROW = "#1c2018"    # row separators in lists
LINE_2 = "#2c3127"      # input / chip borders
LINE_3 = "#3a4033"      # secondary button border, READY tag border
TEXT = "#e4e2d6"        # main text
TEXT_HI = "#f1efe4"     # active quest names, selected nav
TEXT_2 = "#b9b8ab"      # secondary text, chip text
MUTED = "#8f9183"       # labels, map / level columns
DIM = "#6b6d61"         # done / locked
HINT = "#afb0a3"        # explanatory sentences (hints): brighter than MUTED so they read easily
LOCKED_TEXT = "#7d7f72"  # name of a locked quest

ACCENT = "#b4c29a"      # sage: the ONLY accent
ACCENT_HOVER = "#c2cfaa"
ON_ACCENT = "#12140f"   # text on ACCENT
ACCENT_SOFT = "#cfdab8"  # ACTIVE tag text
ACCENT_EDGE = "#4b5340"  # outlined tags in the detail panel
EDGE_TEXT = "#d3d7c4"    # text of those outlined tags, secondary buttons
WARN = "#d39a7c"        # rust: FAILED, problems written as words
WARN_EDGE = "#8a5a42"

# --- Fonts -------------------------------------------------------------------------
UI_FONT = "IBM Plex Sans Condensed"
HEAD_FONT = UI_FONT       # one family for text and headings
MONO_FONT = "IBM Plex Mono"
UI_FALLBACK = ("Bahnschrift", "Segoe UI")
MONO_FALLBACK = ("Cascadia Mono", "Consolas")
_CSS_UI = ", ".join(f"'{f}'" for f in (UI_FONT, *UI_FALLBACK))
_CSS_MONO = ", ".join(f"'{f}'" for f in (MONO_FONT, *MONO_FALLBACK))

# Bundled TTFs: next to this file in development, in PyInstaller's data folder once built
FONTS_DIR = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "fonts")


def load_fonts() -> list[str]:
    """Registers the bundled Plex fonts with Qt (call once a QApplication exists).
    Returns the families loaded; if none, Qt falls back to Bahnschrift / Segoe UI."""
    from PySide6.QtGui import QFontDatabase
    fams: list[str] = []
    try:
        names = sorted(os.listdir(FONTS_DIR))
    except OSError:
        return fams
    for name in names:
        if name.lower().endswith((".ttf", ".otf")):
            fid = QFontDatabase.addApplicationFont(os.path.join(FONTS_DIR, name))
            if fid >= 0:
                fams += [f for f in QFontDatabase.applicationFontFamilies(fid) if f not in fams]
    return fams


def font(px: int = 14, weight: str = "regular", mono: bool = False):
    """QFont in the UI (or mono) family at a pixel size, with the fallbacks."""
    from PySide6.QtGui import QFont
    f = QFont()
    f.setFamilies(list((MONO_FONT, *MONO_FALLBACK) if mono else (UI_FONT, *UI_FALLBACK)))
    f.setPixelSize(px)
    f.setWeight({"regular": QFont.Normal, "medium": QFont.Medium, "semibold": QFont.DemiBold}[weight])
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


# --- Line icons (16 x 16 grid, 1.2px stroke, drawn in the current colour) -------------
def icon_path(name: str):
    """QPainterPath of a rail / search icon on a 16 x 16 grid (outline only)."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QPainterPath, QPolygonF

    p = QPainterPath()

    def line(*pts):
        p.moveTo(*pts[0])
        for pt in pts[1:]:
            p.lineTo(*pt)

    if name == "map":
        p.addPolygon(QPolygonF([QPointF(x, y) for x, y in
                                ((1.5, 3.5), (5.5, 2), (10.5, 3.5), (14.5, 2), (14.5, 12.5),
                                 (10.5, 14), (5.5, 12.5), (1.5, 14), (1.5, 3.5))]))
        line((5.5, 2), (5.5, 12.5))
        line((10.5, 3.5), (10.5, 14))
    elif name == "quests":
        p.addRect(QRectF(3, 2.5, 10, 11))
        line((5.5, 6), (10.5, 6))
        line((5.5, 8.5), (10.5, 8.5))
        line((5.5, 11), (8.5, 11))
    elif name == "shared":
        p.addRect(QRectF(2, 4, 8, 8))
        line((6, 2), (14, 2), (14, 10))
    elif name == "squad":
        p.addEllipse(QPointF(5.5, 5.5), 2.3, 2.3)
        p.addEllipse(QPointF(11, 6), 2, 2)
        p.moveTo(1.5, 13.5)
        p.cubicTo(2, 11, 3.5, 10, 5.5, 10)
        p.cubicTo(7.5, 10, 9, 11, 9.5, 13.5)
        p.moveTo(10, 10)
        p.cubicTo(12, 10, 13.6, 10.8, 14.2, 13)
    elif name == "settings":
        line((2, 4.5), (9, 4.5))
        line((12, 4.5), (14, 4.5))
        line((2, 11.5), (4, 11.5))
        line((7, 11.5), (14, 11.5))
        p.addRect(QRectF(9, 3, 3, 3))
        p.addRect(QRectF(4, 10, 3, 3))
    elif name == "target":        # center on my position
        p.addEllipse(QPointF(8, 8), 4.5, 4.5)
        p.addRect(QRectF(7, 7, 2, 2))
        line((8, 1), (8, 3.5))
        line((8, 12.5), (8, 15))
        line((1, 8), (3.5, 8))
        line((12.5, 8), (15, 8))
    elif name == "down":
        line((4, 6), (8, 10), (12, 6))
    elif name == "up":
        line((4, 10), (8, 6), (12, 10))
    elif name == "search":
        p.addEllipse(QPointF(6, 6), 4.2, 4.2)
        line((9.2, 9.2), (12.5, 12.5))
    return p


def draw_icon(painter, name: str, x: float, y: float, color: str, size: float = 16, stroke: float = 1.2):
    """Draws a line icon with its top-left corner at (x, y)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPainter, QPen
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.translate(x, y)
    painter.scale(size / 16.0, size / 16.0)
    pen = QPen(QColor(color), stroke)
    pen.setJoinStyle(Qt.MiterJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(icon_path(name))
    painter.restore()


def line_icon(name: str, color: str, size: int = 16):
    """QIcon of a line icon (1x and 2x pixmaps)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    ic = QIcon()
    for scale in (1, 2):
        pm = QPixmap(size * scale, size * scale)
        pm.fill(Qt.transparent)
        pm.setDevicePixelRatio(scale)
        p = QPainter(pm)
        draw_icon(p, name, 0, 0, color, size)
        p.end()
        ic.addPixmap(pm)
    return ic


# --- Small images used by the stylesheet (check mark, arrows) -----------------------
_ASSETS = os.path.join(tempfile.gettempdir(), "tarkov_companion_theme_b")


def _draw_assets() -> dict[str, str]:
    """Draws the check mark / chevrons once (PNG, 1x and @2x for high-DPI screens)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen

    shapes = {
        "check": (ON_ACCENT, [(3.5, 8.2), (6.6, 11.2), (12.5, 4.8)], 1.8),
        "down": (TEXT_2, [(4.5, 6.5), (8, 10), (11.5, 6.5)], 1.4),
        "up": (TEXT_2, [(4.5, 9.5), (8, 6), (11.5, 9.5)], 1.4),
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
            pen.setCapStyle(Qt.SquareCap)
            pen.setJoinStyle(Qt.MiterJoin)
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
    mono = f"font-family:{_CSS_MONO};"
    return f"""
* {{ font-family:{_CSS_UI}; }}
QWidget {{ color:{TEXT}; font-size:14px; }}
QWidget#companion, QWidget#root, QWidget#page, QWidget#settings, QStackedWidget, QScrollArea,
QWidget#scrollbody, QWidget#pagetop {{ background:{BG}; }}
QToolTip {{ background:{SURFACE_2}; color:{TEXT}; border:1px solid {LINE_2}; border-radius:0; padding:5px 8px; }}

/* ---- left rail */
QFrame#rail {{ background:{RAIL}; border:none; border-right:1px solid {LINE}; }}
QLabel#wordmark1 {{ font-size:15px; font-weight:600; color:{TEXT}; }}
QLabel#wordmark2 {{ font-size:13px; color:{MUTED}; }}
QFrame#railsep {{ background:{LINE}; border:none; }}
QLabel#railkey {{ {mono} font-size:11px; color:{MUTED}; }}
QLabel#railval {{ {mono} font-size:11px; color:{TEXT}; }}
QLabel#railval[state="accent"] {{ color:{ACCENT}; }}
QLabel#railval[state="warn"] {{ color:{WARN}; }}
QLabel#railval[state="muted"] {{ color:{MUTED}; }}
QPushButton#railbtn {{ {mono} font-size:11px; color:{TEXT}; background:transparent; border:none;
               border-radius:0; padding:0; text-align:right; }}
QPushButton#railbtn:hover {{ color:{TEXT_HI}; text-decoration:underline; }}

/* ---- text */
QLabel#h1 {{ font-size:26px; font-weight:600; color:{TEXT}; }}
QLabel#h2 {{ font-size:16px; font-weight:600; }}
QLabel#section, QLabel#pagecaption, QLabel#caption {{ {mono} color:{MUTED}; font-size:11px; }}
QLabel#grouplabel {{ {mono} color:{MUTED}; font-size:11px; }}
QLabel#sub, QLabel#tagline {{ color:{MUTED}; font-size:14px; }}
QLabel#hint {{ color:{HINT}; font-size:13px; }}
QLabel#footnote {{ color:{HINT}; font-size:12px; }}
QLabel#banner {{ background:{SURFACE}; border:1px solid {LINE}; border-radius:0; padding:11px 14px;
                 color:{TEXT_2}; font-size:14px; }}
QFrame#card {{ background:{SURFACE}; border:1px solid {LINE}; border-radius:0; }}
QFrame#sep {{ background:{LINE}; border:none; }}
QFrame#vsep {{ background:{LINE_2}; border:none; }}

/* ---- buttons (square, 1px, no shadow) */
QPushButton {{ background:{SURFACE_2}; color:{EDGE_TEXT}; border:1px solid {LINE_3}; border-radius:0;
               padding:7px 14px; }}
QPushButton:hover {{ background:{SURFACE_3}; color:{TEXT_HI}; }}
QPushButton:pressed {{ background:{LINE}; }}
QPushButton:disabled {{ color:{DIM}; background:transparent; border-color:{LINE}; }}
QPushButton#primary {{ background:{ACCENT}; color:{ON_ACCENT}; border:1px solid {ACCENT}; font-weight:600; }}
QPushButton#primary:hover {{ background:{ACCENT_HOVER}; border-color:{ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background:transparent; color:{DIM}; border-color:{LINE_2}; }}
QPushButton#secondary {{ background:transparent; color:{EDGE_TEXT}; border:1px solid {LINE_3}; }}
QPushButton#secondary:hover {{ background:{SURFACE_3}; color:{TEXT_HI}; }}
QPushButton#secondary:disabled {{ color:{DIM}; border-color:{LINE}; }}
QPushButton#ghost {{ background:transparent; border:1px solid transparent; color:{TEXT_2}; }}
QPushButton#ghost:hover {{ background:{SURFACE_2}; color:{TEXT}; }}
QPushButton#ghost:disabled {{ color:{DIM}; background:transparent; }}

/* segmented control (PvP | Seasonal | PvE, Trader | Map) */
QPushButton#seg {{ {mono} background:transparent; color:{TEXT_2}; border:1px solid {LINE_2}; border-radius:0;
                   padding:0 10px; min-height:26px; font-size:11px; }}
QPushButton#seg:hover {{ color:{TEXT}; background:{SURFACE_2}; }}
QPushButton#seg:checked {{ background:{SURFACE_3}; color:{TEXT_HI}; border-color:{LINE_3}; }}
QPushButton#seg[pos="mid"], QPushButton#seg[pos="last"] {{ border-left:none; }}

/* filter chips */
QPushButton#chip {{ {mono} background:transparent; color:{TEXT_2}; border:1px solid {LINE_2}; border-radius:0;
                    padding:0 10px; min-height:26px; font-size:11px; }}
QPushButton#chip:hover {{ color:{TEXT}; border-color:{LINE_3}; background:{SURFACE_2}; }}
QPushButton#chip:checked {{ background:{ACCENT}; color:{ON_ACCENT}; border-color:{ACCENT}; }}
QPushButton#chip:checked:hover {{ background:{ACCENT_HOVER}; border-color:{ACCENT_HOVER}; }}

/* map overlay buttons */
QToolButton#flat {{ background:transparent; color:{TEXT_2}; border:none; border-radius:0; padding:4px 9px;
                    font-size:14px; }}
QToolButton#flat:hover {{ color:{TEXT}; background:{SURFACE_3}; }}

/* ---- inputs */
QLineEdit, QComboBox, QSpinBox, QDateEdit, QPlainTextEdit {{ background:{SURFACE_2}; color:{TEXT};
               border:1px solid {LINE_2}; border-radius:0; padding:6px 9px;
               selection-background-color:{ACCENT_EDGE}; selection-color:{TEXT_HI}; }}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDateEdit:hover, QPlainTextEdit:hover {{ border-color:{LINE_3}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDateEdit:focus, QPlainTextEdit:focus {{
               border-color:{ACCENT}; }}
QLineEdit:disabled, QDateEdit:disabled {{ color:{DIM}; }}
QLineEdit#search {{ padding:0 8px 0 2px; min-height:32px; }}
QPlainTextEdit#code {{ {mono} font-size:12px; color:{TEXT_2}; }}
QComboBox {{ padding-right:28px; }}
QComboBox::drop-down, QDateEdit::drop-down {{ border:none; width:26px; subcontrol-origin:padding;
               subcontrol-position:center right; }}
QComboBox::down-arrow, QDateEdit::down-arrow {{ {down} width:16px; height:16px; }}
QComboBox QAbstractItemView {{ background:{SURFACE_2}; color:{TEXT}; border:1px solid {LINE_2}; padding:2px;
               outline:0; selection-background-color:{SURFACE_3}; selection-color:{TEXT_HI}; }}
QSpinBox {{ padding-right:24px; }}
QSpinBox::up-button, QSpinBox::down-button {{ subcontrol-origin:border; width:22px; border:none;
               background:transparent; }}
QSpinBox::up-button {{ subcontrol-position:top right; margin-top:2px; }}
QSpinBox::down-button {{ subcontrol-position:bottom right; margin-bottom:2px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background:{SURFACE_3}; }}
QSpinBox::up-arrow {{ {up} width:12px; height:12px; }}
QSpinBox::down-arrow {{ {down} width:12px; height:12px; }}

QCheckBox {{ color:{TEXT_2}; spacing:8px; }}
QCheckBox:hover {{ color:{TEXT}; }}
QCheckBox::indicator, QTreeWidget::indicator {{ width:12px; height:12px; border:1px solid {LINE_3};
               border-radius:0; background:transparent; }}
QCheckBox::indicator:hover, QTreeWidget::indicator:hover {{ border-color:{ACCENT}; }}
QCheckBox::indicator:checked, QTreeWidget::indicator:checked {{ background:{ACCENT}; border-color:{ACCENT};
               {check} }}

/* ---- lists and detail panel */
QTreeWidget {{ background:{BG}; border:none; border-radius:0; outline:0; font-size:14px;
               selection-background-color:{SURFACE_3}; selection-color:{TEXT}; }}
QTreeWidget::item {{ padding:0 6px; border:none; }}
QTreeWidget::item:hover {{ background:{SURFACE}; }}
QTreeWidget::item:selected {{ background:{SURFACE_3}; }}
QTreeWidget::branch {{ background:transparent; }}
QTreeWidget#squad {{ background:{SURFACE}; border:1px solid {LINE}; }}
QTreeWidget#squad::item {{ padding:8px 6px; border-bottom:1px solid {LINE_ROW}; }}
QHeaderView {{ background:transparent; }}
QHeaderView::section {{ {mono} background:{BG}; color:{MUTED}; border:none; border-bottom:1px solid {LINE};
               padding:8px 6px; font-size:11px; }}
QHeaderView::section:first {{ padding-left:9px; }}
QTreeWidget#squad QHeaderView::section {{ background:{SURFACE}; }}
QFrame#detailpanel {{ background:{SURFACE}; border:none; }}
QTextBrowser#detail {{ background:{SURFACE}; border:none; border-radius:0; padding:14px 18px 6px 18px;
               font-size:14px; }}

QScrollArea {{ border:none; }}
QScrollBar:vertical {{ background:transparent; width:9px; margin:2px; }}
QScrollBar::handle:vertical {{ background:{LINE_2}; border-radius:0; min-height:32px; }}
QScrollBar::handle:vertical:hover {{ background:{LINE_3}; }}
QScrollBar:horizontal {{ background:transparent; height:9px; margin:2px; }}
QScrollBar::handle:horizontal {{ background:{LINE_2}; border-radius:0; min-width:32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height:0; width:0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
QSplitter::handle {{ background:transparent; }}

QMenu {{ background:{SURFACE_2}; color:{TEXT}; border:1px solid {LINE_2}; border-radius:0; padding:4px; }}
QMenu::item {{ padding:7px 22px 7px 14px; border-radius:0; }}
QMenu::item:selected {{ background:{SURFACE_3}; color:{TEXT_HI}; }}
QMenu::item:checked {{ color:{ACCENT}; }}
QMenu::separator {{ height:1px; background:{LINE_2}; margin:4px 6px; }}

QMessageBox, QDialog {{ background:{BG}; }}

/* ---- map tab: overlays on top of the map (SURFACE at 95%) */
QFrame#group {{ background:rgba(21, 23, 18, 0.95); border:1px solid {LINE_2}; border-radius:0; }}
QFrame#status {{ background:rgba(21, 23, 18, 0.95); border:1px solid {LINE_2}; border-radius:0; }}
QFrame#status QLabel#grouplabel {{ color:{MUTED}; }}
QLabel#k {{ {mono} color:{MUTED}; font-size:11px; }}
QLabel#v {{ color:{TEXT}; font-size:13px; }}
QLabel#v[num="true"] {{ {mono} font-size:12px; }}
QLabel#v[state="warn"] {{ color:{WARN}; }}
QLabel#coords {{ background:rgba(21, 23, 18, 0.95); border:1px solid {LINE_2}; border-radius:0;
               padding:4px 9px; color:{TEXT_2}; font-size:12px; {mono} }}
QFrame#group QComboBox {{ background:transparent; border:none; padding:4px 26px 4px 6px; min-width:150px; }}
QFrame#group QComboBox:hover {{ background:{SURFACE_3}; }}
QFrame#group QCheckBox {{ color:{TEXT_2}; }}
"""


def apply(app) -> None:
    """Fonts (bundled Plex, loaded first) + stylesheet for the whole application."""
    load_fonts()
    app.setFont(font(14))
    app.setStyleSheet(stylesheet())
