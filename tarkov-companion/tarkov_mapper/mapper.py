"""Tarkov Mapper Local: shows your position on the map each time you take a
screenshot in Escape from Tarkov.

- No network access while running (everything is read locally).
- Only reads: the Screenshots folder (file names) and the game logs
  (to know which map is loaded). Never touches the game or its memory.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (QBrush, QColor, QFont, QIcon, QPainter, QPainterPath,
                           QPen, QPixmap, QPolygonF, QTransform)
from PySide6.QtWidgets import (QApplication, QGraphicsRectItem, QGraphicsSimpleTextItem, QCheckBox, QColorDialog, QComboBox, QFileDialog,
                               QFormLayout, QFrame, QGraphicsEllipseItem, QGraphicsItemGroup,
                               QGraphicsPathItem, QGraphicsPixmapItem, QGraphicsPolygonItem,
                               QGraphicsScene, QGraphicsView, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QPushButton, QSpinBox, QStackedWidget,
                               QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget)

# App folder (next to the .exe once built)
HERE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # theme.py
import theme  # noqa: E402
from core import (LogWatcher, MapInfo, Position, find_logs_dirs,  # noqa: E402
                  guess_map_by_bounds, parse_screenshot_name)

APP_NAME = "Tarkov Mapper Local"
VERSION = "0.3"
CACHE = os.environ.get("TM_CACHE", os.path.join(HERE, "maps_cache"))
CONFIG_PATH = os.environ.get("TM_CONFIG", os.path.join(HERE, "config.json"))
K = 8.0  # scene units per projection unit

# Design B "Field": sage is the only accent (see theme.py)
ACCENT = theme.ACCENT
WARN = theme.WARN
OLD_ARROW_COLOR = "#FFD400"     # the previous default: a config still holding it gets the new one

DEFAULT_CONFIG = {
    "screenshots_dir": os.path.join(os.path.expanduser("~"), "Documents", "Escape from Tarkov", "Screenshots"),
    "logs_dir": "",              # empty = automatic detection
    "opacity": 1.0,
    "geometry": None,            # [x, y, width, height], saved automatically
    "follow": False,             # True = recenter the map on each screenshot
    "show_trail": True,
    "arrow_color": ACCENT,
    "trail_length": 30,
    "heading_offset_deg": 0,     # adjust if the arrow points the wrong way
    "delete_screenshots_after_read": False,
    "always_on_top": False,
    "status_open": True,
    "show_extracts": True,
    "show_transits": True,
}

# Muted tones that sit with the palette (same meanings as before)
EXTRACT_COLORS = {"PMC": "#9fc08a", "Scav": "#d39a7c", "Shared": "#8fb3c4", "PMC/Scav": "#e4e2d6"}
TRANSIT_COLOR = "#b8a7c9"



def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as fh:
            cfg.update(json.load(fh))
    except (OSError, ValueError):
        pass
    if str(cfg.get("arrow_color", "")).upper() == OLD_ARROW_COLOR:
        cfg["arrow_color"] = ACCENT     # never picked by hand: follow the new default
    return cfg


def arrow_color(cfg: dict) -> str:
    return cfg.get("arrow_color") or ACCENT


def save_config(cfg: dict):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2, ensure_ascii=False)
    except OSError:
        pass


def load_maps() -> dict[str, MapInfo]:
    path = os.path.join(CACHE, "maps_index.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {m["key"]: MapInfo.from_json(m) for m in data.get("maps", [])}


PRETTY = {
    "customs": "Customs", "factory": "Factory", "interchange": "Interchange",
    "the-lab": "The Lab", "lighthouse": "Lighthouse", "reserve": "Reserve",
    "shoreline": "Shoreline", "woods": "Woods", "ground-zero": "Ground Zero",
    "streets-of-tarkov": "Streets of Tarkov", "the-labyrinth": "Labyrinth",
    "terminal": "Terminal", "icebreaker": "Icebreaker",
}


SNAPSHOT = os.path.join(HERE, "extracts_snapshot.json")
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    _snap = os.path.join(sys._MEIPASS, "extracts_snapshot.json")
    if not os.path.exists(SNAPSHOT) and os.path.exists(_snap):
        SNAPSHOT = _snap


def _merge_same_extract(lst: list) -> list:
    """PMC and Scav sharing the same extract (same name, < 20 m) -> a single point."""
    out = []
    for m in lst:
        if m.get("c") == "extracts":
            for o in out:
                if (o.get("c") == "extracts" and o["n"] == m["n"] and o["s"] != m["s"]
                        and abs(o["p"][0] - m["p"][0]) < 20 and abs(o["p"][2] - m["p"][2]) < 20):
                    o["s"] = "PMC/Scav" if {o["s"], m["s"]} == {"PMC", "Scav"} else "Shared"
                    break
            else:
                out.append(dict(m))
        else:
            out.append(dict(m))
    return out


def load_markers() -> tuple[dict[str, list], str]:
    """Extracts/transits: downloaded data (markers.json), otherwise the bundled snapshot."""
    snap = {}
    try:
        with open(SNAPSHOT, encoding="utf-8") as fh:
            snap = json.load(fh).get("maps", {})
    except (OSError, ValueError):
        pass
    data, src = {}, "bundled snapshot"
    try:
        with open(os.path.join(CACHE, "markers.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        src = "tarkov.dev"
    except (OSError, ValueError):
        pass
    merged = dict(snap)
    merged.update({k: v for k, v in data.items() if v})
    for lst in merged.values():   # data saved by older versions used French labels
        for m in lst:
            if m.get("s") == "Partag\u00e9e":
                m["s"] = "Shared"
    return {k: _merge_same_extract(v) for k, v in merged.items()}, (src if merged else "none")


def pretty(key: str | None) -> str:
    return PRETTY.get(key or "", key or "—")


def tarkov_running() -> bool | None:
    """True/False on Windows; None if we can't tell."""
    if os.name != "nt":
        return None
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq EscapeFromTarkov.exe", "/NH"],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return "escapefromtarkov.exe" in out.lower()
    except (OSError, subprocess.SubprocessError):
        return None


def make_icon() -> QIcon:
    import logo           # Tarkov Companion's logo (one folder up, next to theme.py)
    return logo.make_icon()


def nav_icon(kind: str, color: str) -> QIcon:
    """Small drawn icons (folded map / gear), no external file."""
    pm = QPixmap(40, 40)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), 3)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if kind == "map":
        p.drawPolygon(QPolygonF([QPointF(6, 10), QPointF(15, 6), QPointF(25, 10), QPointF(34, 6),
                                 QPointF(34, 30), QPointF(25, 34), QPointF(15, 30), QPointF(6, 34)]))
        p.drawLine(15, 6, 15, 30)
        p.drawLine(25, 10, 25, 34)
    else:
        import math
        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(QPointF(20 + 10 * math.cos(a), 20 + 10 * math.sin(a)),
                       QPointF(20 + 15 * math.cos(a), 20 + 15 * math.sin(a)))
        p.drawEllipse(QPointF(20, 20), 10, 10)
        p.drawEllipse(QPointF(20, 20), 4, 4)
    p.end()
    return QIcon(pm)


class MapView(QGraphicsView):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor(theme.BG))
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setMouseTracking(True)
        self.zoom = 1.0
        self.on_mouse = None
        self.on_resize = None

    def wheelEvent(self, ev):
        self._zoom(1.25 if ev.angleDelta().y() > 0 else 0.8)

    def zoom_by(self, f: float):
        old = self.transformationAnchor()
        self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
        self._zoom(f)
        self.setTransformationAnchor(old)

    def _zoom(self, f):
        new = max(0.02, min(40.0, self.zoom * f))
        f = new / self.zoom
        self.zoom = new
        self.scale(f, f)

    def mouseMoveEvent(self, ev):
        super().mouseMoveEvent(ev)
        if self.on_mouse:
            self.on_mouse(self.mapToScene(ev.position().toPoint()))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.on_resize:
            self.on_resize()


class MainWindow(QWidget):
    def __init__(self, parent=None):
        # parent=None: standalone window. Otherwise: embedded in Tarkov Companion (the "Map" tab),
        # and the parent window handles size/position, the taskbar icon, etc.
        super().__init__(parent, Qt.Window if parent is None else Qt.Widget)
        self.embedded = parent is not None
        self._fitted_once = False
        self.cfg = load_config()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_icon())
        self.setMinimumSize(420, 360)
        if self.cfg.get("always_on_top") and not self.embedded:
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.maps = load_maps()
        self.markers, self.markers_src = load_markers()
        self._marker_items: dict[str, list] = {"extracts": [], "transits": []}
        self.current_key: str | None = None
        self.manual_key: str | None = None
        self.last_pos: Position | None = None
        self.last_shot_time: str = "—"
        self.map_source = "—"
        self.trail: list[tuple[str, Position]] = []
        self.n_parsed = 0
        self._img_cache: dict[str, QPixmap] = {}
        self._dyn_items: list = []
        self._base_item = None

        self.setObjectName("root")
        self._build_ui()
        if not self.embedded:
            self.setWindowOpacity(float(self.cfg["opacity"]))
            self._restore_geometry()

        logs = find_logs_dirs([self.cfg.get("logs_dir", "")])
        self.logwatch = LogWatcher(logs, self.maps.keys())
        self.log_map = self.logwatch.poll()
        self._raid_counter = self.logwatch.raid.raid_counter

        self.seen: set[str] = set()
        self._prime_screenshots()

        self.timer = QTimer(self, timeout=self._tick, interval=400)
        self.timer.start()
        self.log_timer = QTimer(self, timeout=self._poll_logs, interval=2000)
        self.log_timer.start()
        self.proc_timer = QTimer(self, timeout=self._update_watch_status, interval=5000)
        self.proc_timer.start()
        self.raid_timer = QTimer(self, timeout=self._refresh_raid, interval=1000)
        self.raid_timer.start()
        QTimer.singleShot(200, self._update_watch_status)
        if not self.embedded:
            self._setup_tray()

        if self.current_key is None and self.maps:
            if self.log_map:
                self.map_source = "game log"
            self.show_map(self.log_map or sorted(self.maps, key=pretty)[0])
        self._refresh_status()

    # ================================================================ UI
    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- top bar: name + status pill
        top = QFrame(self, objectName="topbar")
        self.topbar = top
        tl = QHBoxLayout(top)
        tl.setContentsMargins(10, 6, 10, 6)
        tl.setSpacing(10)
        ico = QLabel(top)
        ico.setPixmap(make_icon().pixmap(20, 20))
        tl.addWidget(ico)
        tl.addWidget(QLabel(APP_NAME, top, objectName="appname"))
        pill = QFrame(top, objectName="pill")
        self.status_pill = pill
        pl = QHBoxLayout(pill)
        pl.setContentsMargins(9, 3, 11, 3)
        pl.setSpacing(6)
        self.dot = QLabel(pill)          # kept for older callers; status is written in words
        self.dot.hide()
        self.pill_text = QLabel("Starting…", pill, objectName="pilltext")
        # (key, value, state, tooltip) for Tarkov Companion's rail: e.g. ("SHOTS", "WATCHING", "", path)
        self.watch_state = ("MAP", "STARTING", "muted", "")
        pl.addWidget(self.pill_text)
        tl.addWidget(pill)
        tl.addStretch(1)
        outer.addWidget(top)
        top.setVisible(not self.embedded)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer.addLayout(body, 1)

        # --- sidebar
        side = QFrame(self, objectName="sidebar")
        self.sidebar = side          # hidden in Tarkov Companion (its top bar has the tabs)
        side.setFixedWidth(62)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(4, 8, 4, 8)
        sl.setSpacing(4)
        self.nav_map = QToolButton(side, objectName="nav", text="Map", checkable=True, checked=True)
        self.nav_set = QToolButton(side, objectName="nav", text="Settings", checkable=True)
        for b, kind in ((self.nav_map, "map"), (self.nav_set, "gear")):
            ic = QIcon()
            ic.addPixmap(nav_icon(kind, theme.MUTED).pixmap(40, 40), QIcon.Normal, QIcon.Off)
            ic.addPixmap(nav_icon(kind, theme.TEXT_HI).pixmap(40, 40), QIcon.Normal, QIcon.On)
            b.setIcon(ic)
            b.setIconSize(QPixmap(20, 20).size())
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setFixedWidth(56)
            sl.addWidget(b)
        self.nav_map.clicked.connect(lambda: self._nav(0))
        self.nav_set.clicked.connect(lambda: self._nav(1))
        sl.addStretch(1)
        sl.addWidget(QLabel(f"v{VERSION}", side, objectName="version"), 0, Qt.AlignHCenter)
        body.addWidget(side)

        self.stack = QStackedWidget(self)
        body.addWidget(self.stack, 1)

        # --- map page
        self.view = MapView(self)
        self.view.on_mouse = self._mouse_coords
        self.view.on_resize = self._place_floating
        self.stack.addWidget(self.view)
        self._build_floating()

        # --- settings page
        self.stack.addWidget(self._build_settings())

    def _group(self, parent):
        g = QFrame(parent, objectName="group")
        lay = QHBoxLayout(g)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(4)
        return g, lay

    def _flat(self, parent, text, tip, slot):
        b = QToolButton(parent, objectName="flat", text=text, toolTip=tip)
        b.clicked.connect(slot)
        return b

    def _build_floating(self):
        v = self.view
        self.toolbar = QWidget(v)
        tb = QHBoxLayout(self.toolbar)
        tb.setContentsMargins(0, 0, 0, 0)
        tb.setSpacing(8)

        g1, l1 = self._group(self.toolbar)
        self.map_combo = QComboBox(g1, toolTip="Choose the map")
        self.map_combo.addItem("Auto (detect)", None)
        for k in sorted(self.maps, key=pretty):
            self.map_combo.addItem(pretty(k), k)
        self.map_combo.activated.connect(lambda i: self._set_manual(self.map_combo.itemData(i)))
        l1.addWidget(self.map_combo)
        tb.addWidget(g1)

        g2, l2 = self._group(self.toolbar)
        l2.addWidget(self._flat(g2, "−", "Zoom out", lambda: self.view.zoom_by(0.8)))
        l2.addWidget(self._flat(g2, "+", "Zoom in", lambda: self.view.zoom_by(1.25)))
        l2.addWidget(self._flat(g2, "Fit", "Show the whole map", self._fit_map))
        center = self._flat(g2, "", "Center on my position", self._recenter)
        center.setIcon(theme.line_icon("target", theme.TEXT_2))
        l2.addWidget(center)
        tb.addWidget(g2)

        g3, l3 = self._group(self.toolbar)
        self.trail_cb = QCheckBox("Trail", g3, checked=bool(self.cfg.get("show_trail", True)))
        self.trail_cb.toggled.connect(self._set_show_trail)
        l3.addWidget(self.trail_cb)
        l3.addWidget(self._flat(g3, "Clear", "Clear the trail", self._clear_trail))
        self.color_btn = QToolButton(g3, toolTip="Arrow color")
        self.color_btn.setFixedSize(18, 18)
        self.color_btn.clicked.connect(self._pick_color)
        l3.addWidget(self.color_btn)
        self._paint_color_btn()
        tb.addWidget(g3)

        g4, l4 = self._group(self.toolbar)
        self.extract_cb = QCheckBox("Extracts", g4, checked=bool(self.cfg.get("show_extracts", True)),
                                    toolTip="Green = PMC · Rust = Scav · Blue-grey = shared/co-op · White = PMC and Scav")
        self.extract_cb.toggled.connect(lambda on: self._toggle_layer("extracts", on))
        self.transit_cb = QCheckBox("Transits", g4, checked=bool(self.cfg.get("show_transits", True)),
                                    toolTip="Passages to another map")
        self.transit_cb.toggled.connect(lambda on: self._toggle_layer("transits", on))
        l4.addWidget(self.extract_cb)
        l4.addWidget(self.transit_cb)
        tb.addWidget(g4)
        self.toolbar.adjustSize()

        # STATUS panel (collapsible)
        self.status_panel = QFrame(v, objectName="status")
        sp = QVBoxLayout(self.status_panel)
        sp.setContentsMargins(12, 8, 12, 10)
        sp.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(QLabel("STATUS", self.status_panel, objectName="grouplabel"))
        head.addStretch(1)
        self.status_toggle = self._flat(self.status_panel, "", "Collapse / expand", self._toggle_status)
        head.addWidget(self.status_toggle)
        sp.addLayout(head)
        self.status_body = QWidget(self.status_panel)
        grid = QGridLayout(self.status_body)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(5)
        self.status_vals = {}
        for i, (key, label) in enumerate([("map", "Map"), ("source", "Source"), ("floor", "Floor"),
                                          ("pos", "Position"), ("heading", "Heading"),
                                          ("raid", "Raid"), ("raidtime", "Raid time"),
                                          ("extracts", "Extracts"), ("time", "Last screenshot"),
                                          ("count", "Screenshots read")]):
            grid.addWidget(QLabel(label.upper(), self.status_body, objectName="k"), i, 0)
            val = QLabel("—", self.status_body, objectName="v")
            val.setAlignment(Qt.AlignRight)
            if key in ("pos", "heading", "raidtime", "time", "count"):
                val.setProperty("num", True)        # numbers in Plex Mono
            grid.addWidget(val, i, 1)
            self.status_vals[key] = val
        sp.addWidget(self.status_body)
        self.status_body.setVisible(bool(self.cfg.get("status_open", True)))
        self.status_toggle.setIcon(theme.line_icon("down" if self.cfg.get("status_open", True) else "up",
                                                   theme.MUTED, 12))

        self.coords = QLabel("x —   z —", v, objectName="coords")
        self._place_floating()

    def _place_floating(self):
        if not hasattr(self, "coords"):
            return
        v = self.view
        self.toolbar.adjustSize()
        self.toolbar.move(14, 14)
        self.status_panel.setFixedWidth(300)
        self.status_panel.adjustSize()
        self.status_panel.move(14, v.height() - self.status_panel.height() - 14)
        self.coords.adjustSize()
        self.coords.move(v.width() - self.coords.width() - 14, v.height() - self.coords.height() - 14)

    def _toggle_status(self):
        on = not self.status_body.isVisible()
        self.status_body.setVisible(on)
        self.status_toggle.setIcon(theme.line_icon("down" if on else "up", theme.MUTED, 12))
        self._set_cfg("status_open", on)
        QTimer.singleShot(0, self._place_floating)

    def _build_settings(self):
        w = QWidget(self, objectName="settings")
        self.settings_page = w
        lay = QVBoxLayout(w)
        lay.setContentsMargins(28, 22, 28, 20)
        lay.setSpacing(14)
        card = QFrame(w, objectName="card")
        self.settings_card = card
        cv = QVBoxLayout(card)
        cv.setContentsMargins(20, 18, 20, 18)
        cv.setSpacing(12)
        cv.addWidget(QLabel("Map", card, objectName="h2"))
        g = QGridLayout()
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(12)
        g.setColumnMinimumWidth(0, 220)
        g.setColumnStretch(1, 1)
        row = 0

        def add(text, widget, hint=""):
            nonlocal row
            g.addWidget(QLabel(text, card), row, 0, Qt.AlignLeft | Qt.AlignVCenter)
            if isinstance(widget, QHBoxLayout):
                g.addLayout(widget, row, 1)
            else:
                g.addWidget(widget, row, 1, Qt.AlignLeft)
            row += 1
            if hint:
                g.addWidget(QLabel(hint, card, objectName="hint"), row, 1)
                row += 1

        def folder_row(key, placeholder):
            r = QHBoxLayout()
            r.setSpacing(8)
            edit = QLineEdit(self.cfg.get(key, ""), card)
            edit.setPlaceholderText(placeholder)
            edit.editingFinished.connect(lambda: self._set_cfg(key, edit.text().strip()))
            b = QPushButton("Browse…", card)

            def browse():
                d = QFileDialog.getExistingDirectory(self, "Choose a folder", edit.text() or os.path.expanduser("~"))
                if d:
                    edit.setText(d)
                    self._set_cfg(key, d)
            b.clicked.connect(browse)
            r.addWidget(edit, 1)
            r.addWidget(b)
            return r

        add("Screenshots folder", folder_row("screenshots_dir", ""),
            "Take a screenshot in raid (Print Screen) and the map shows where you are.")
        if not self.embedded:   # in Tarkov Companion the logs folder is set once, under Quests
            add("Tarkov Logs folder", folder_row("logs_dir", "Automatic detection"),
                "Takes effect the next time the app starts.")

        tl = QSpinBox(card, minimum=1, maximum=500, value=int(self.cfg.get("trail_length", 30)))
        tl.valueChanged.connect(lambda v: self._set_cfg("trail_length", v))
        tl.setSuffix("  positions")
        tl.setFixedWidth(150)
        add("Trail length", tl)
        ho = QSpinBox(card, minimum=-180, maximum=180, singleStep=90, value=int(self.cfg.get("heading_offset_deg", 0)))
        ho.valueChanged.connect(lambda v: (self._set_cfg("heading_offset_deg", v), self._update_dynamic()))
        ho.setSuffix(" °")
        ho.setFixedWidth(150)
        add("Arrow correction", ho, "Only if your arrow points the wrong way.")
        cb = QPushButton("Change color…", card)
        cb.clicked.connect(self._pick_color)
        add("Arrow color", cb)

        def check(key, text, after=None):
            c = QCheckBox(text, card, checked=bool(self.cfg.get(key)))
            c.toggled.connect(lambda on: (self._set_cfg(key, bool(on)), after(on) if after else None))
            return c
        opts = QVBoxLayout()
        opts.setSpacing(10)
        opts.addWidget(check("follow", "Recenter the map on each screenshot"))
        opts.addWidget(check("always_on_top", "Keep the window on top of the game", self._apply_on_top))
        opts.addWidget(check("delete_screenshots_after_read", "Delete screenshots after reading them"))
        g.addWidget(QLabel("Options", card), row, 0, Qt.AlignLeft | Qt.AlignTop)
        g.addLayout(opts, row, 1)
        cv.addLayout(g)
        lay.addWidget(card)
        lay.addStretch(1)
        return w

    def _nav(self, i):
        self.stack.setCurrentIndex(i)
        self.nav_map.setChecked(i == 0)
        self.nav_set.setChecked(i == 1)

    def _set_cfg(self, key, value):
        self.cfg[key] = value
        save_config(self.cfg)
        if key == "screenshots_dir":
            self._rescan_folder()

    def _rescan_folder(self):
        self.seen = set()
        try:
            self.seen = {e.name for e in os.scandir(self.cfg["screenshots_dir"])}
        except OSError:
            pass
        self._update_watch_status()

    def _apply_on_top(self, on):
        win = self.window()  # the main window, even when the map is a tab
        win.setWindowFlag(Qt.WindowStaysOnTopHint, bool(on))
        win.show()

    def _paint_color_btn(self):
        c = arrow_color(self.cfg)
        self.color_btn.setStyleSheet(f"QToolButton{{background:{c};border:1px solid {theme.LINE_3};border-radius:0}}"
                                     f"QToolButton:hover{{border-color:{theme.TEXT_2}}}")

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(arrow_color(self.cfg)), self, "Arrow color")
        if c.isValid():
            self._set_cfg("arrow_color", c.name())
            self._paint_color_btn()
            self._update_dynamic()

    def _set_show_trail(self, on):
        self._set_cfg("show_trail", bool(on))
        self._update_dynamic()

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(make_icon(), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
        menu.addAction("Show", lambda: (self.showNormal(), self.raise_(), self.activateWindow()))
        menu.addSeparator()
        menu.addAction("Quit", QApplication.quit)
        self.tray.setContextMenu(menu)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self._tray_menu = menu

    # ================================================================ status
    def _update_watch_status(self):
        d = self.cfg["screenshots_dir"]
        running = tarkov_running()
        if running is False:
            self.logwatch.raid.end()  # game closed: the raid is necessarily over
        # Problems are written as words (rust when something is wrong), never as a coloured dot
        if not self.maps:
            state, text = ("MAPS", "MISSING", "warn"), "No maps downloaded"
        elif not os.path.isdir(d):
            state, text = ("SHOTS", "NOT FOUND", "warn"), f"Folder not found: {d}"
        elif running is False:
            state, text = ("GAME", "NOT RUNNING", "muted"), "Waiting for Tarkov…"
        else:
            state, text = ("SHOTS", "WATCHING", ""), f"Watching {d}"
        self._set_watch(*state, text, d)

    def _set_watch(self, key: str, value: str, state: str, text: str, tip: str = ""):
        self.watch_state = (key, value, state, f"{text}\n{tip}" if tip and tip not in text else text)
        self.pill_text.setText(text)
        self.pill_text.setToolTip(tip)
        self.pill_text.setStyleSheet(f"color:{WARN}" if state == "warn" else "")

    def _refresh_status(self):
        if not hasattr(self, "status_vals"):
            return
        sv = self.status_vals
        sv["map"].setText(pretty(self.current_key))
        sv["source"].setText(self.map_source)
        p = self.last_pos
        layer = None
        here = bool(p and self.current_key in self.maps and self.trail and self.trail[-1][0] == self.current_key)
        if here:
            layer = self.maps[self.current_key].layer_for(p)
        sv["floor"].setText(layer["name"] if layer else ("Main" if here else "—"))
        sv["pos"].setText(f"{p.x:.1f}, {p.z:.1f}  (h {p.y:.1f})" if p else "—")
        if here:
            hd = self.maps[self.current_key].projection.heading_deg(p) + float(self.cfg.get("heading_offset_deg", 0))
            sv["heading"].setText(f"{hd % 360:.0f}°")
        else:
            sv["heading"].setText("—")
        sv["time"].setText(self.last_shot_time)
        sv["count"].setText(str(self.n_parsed))
        n = sum(1 for m in self.markers.get(self.current_key or "", []) if m.get("c") == "extracts")
        if n:
            sv["extracts"].setText(f"{n} · {self.markers_src}")
            sv["extracts"].setStyleSheet("")
        else:
            sv["extracts"].setText("no data for this map")
            sv["extracts"].setStyleSheet(f"color:{WARN}")
        self._refresh_raid()
        QTimer.singleShot(0, self._place_floating)

    def _mouse_coords(self, scene_pt):
        if self.current_key not in self.maps:
            return
        x, z = self.maps[self.current_key].projection.unproject(scene_pt.x() / K, scene_pt.y() / K)
        self.coords.setText(f"x {x:.1f}   z {z:.1f}")
        self._place_floating()

    # ================================================================ window
    def _restore_geometry(self):
        g = self.cfg.get("geometry")
        if g and len(g) == 4:
            rect = QRect(*g)
            if any(sc.availableGeometry().intersects(rect) for sc in QApplication.screens()):
                self.setGeometry(rect)
                return
        sc = QApplication.primaryScreen().availableGeometry()
        w, h = min(1100, sc.width() - 80), max(500, int(sc.height() * 0.85))
        self.setGeometry(sc.right() - w - 20, sc.top() + 40, w, h)

    def moveEvent(self, ev):
        super().moveEvent(ev)
        self._save_geometry()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._save_geometry()

    def _save_geometry(self):
        if self.embedded or not self.isVisible():
            return
        g = self.geometry()
        self.cfg["geometry"] = [g.x(), g.y(), g.width(), g.height()]
        save_config(self.cfg)

    def showEvent(self, ev):
        super().showEvent(ev)
        if not self._fitted_once:  # not on every tab switch: keep your zoom
            self._fitted_once = True
            QTimer.singleShot(0, self._fit_map)
        QTimer.singleShot(0, self._place_floating)

    # ================================================================ data
    def _set_manual(self, key):
        self.manual_key = key
        self.map_source = "manual" if key else ("game log" if self.log_map else "coordinates")
        self.show_map(key or self.log_map or self.current_key)

    def _clear_trail(self):
        self.trail = self.trail[-1:]  # keep only the current position
        self._update_dynamic()

    def _prime_screenshots(self):
        """Remembers existing screenshots; shows the latest one if it is < 15 min old."""
        d = self.cfg["screenshots_dir"]
        latest = None
        try:
            for e in os.scandir(d):
                self.seen.add(e.name)
                if parse_screenshot_name(e.name) and (latest is None or e.stat().st_mtime > latest[1]):
                    latest = (e.name, e.stat().st_mtime)
        except OSError:
            return
        if latest and time.time() - latest[1] < 15 * 60:
            self.handle_position(parse_screenshot_name(latest[0]))

    def _poll_logs(self):
        k = self.logwatch.poll()
        new_raid = self.logwatch.raid.raid_counter != self._raid_counter
        self._raid_counter = self.logwatch.raid.raid_counter
        if new_raid:
            # new raid: start with an empty trail
            self.trail.clear()
            self.last_pos = None
        if k and k != self.log_map:
            self.log_map = k
            self.trail.clear()
            if self.manual_key is None:
                self.map_source = "game log"
                self.show_map(k)
        elif new_raid:
            self._update_dynamic()

    def _refresh_raid(self):
        if not hasattr(self, "logwatch") or not hasattr(self, "status_vals"):
            return
        raid = self.logwatch.raid
        label = raid.state
        if raid.map and raid.state != raid.IDLE:
            label += f" · {pretty(raid.map)}"
        self.status_vals["raid"].setText(label)
        el = raid.elapsed()
        if el is None:
            self.status_vals["raidtime"].setText("—")
        else:
            m, sec = divmod(int(el), 60)
            h, m = divmod(m, 60)
            self.status_vals["raidtime"].setText(f"{h}:{m:02d}:{sec:02d}" if h else f"{m:02d}:{sec:02d}")

    def _tick(self):
        d = self.cfg["screenshots_dir"]
        try:
            names = [e.name for e in os.scandir(d)]
        except OSError:
            return
        new = [n for n in names if n not in self.seen]
        for n in sorted(new):
            self.seen.add(n)
            pos = parse_screenshot_name(n)
            if pos:
                self.handle_position(pos)
                if self.cfg.get("delete_screenshots_after_read"):
                    QTimer.singleShot(1500, lambda p=os.path.join(d, n): self._try_delete(p))

    @staticmethod
    def _try_delete(path):
        try:
            os.remove(path)
        except OSError:
            pass

    def choose_map(self, pos: Position) -> tuple[str | None, str]:
        if self.manual_key:
            return self.manual_key, "manual"
        if self.log_map and self.log_map in self.maps:
            return self.log_map, "game log"
        k = guess_map_by_bounds(self.maps.values(), pos, self.current_key)
        if k:
            return k, "coordinates"
        return self.current_key, "map on screen"

    def handle_position(self, pos: Position):
        self.logwatch.poll()
        self.log_map = self.logwatch.current or self.log_map
        key, self.map_source = self.choose_map(pos)
        self.last_pos = pos
        self.n_parsed += 1
        self.last_shot_time = time.strftime("%H:%M:%S")
        if key:
            self.trail.append((key, pos))
            self.trail = self.trail[-max(1, int(self.cfg.get("trail_length", 30))):]
        self.show_map(key)
        if self.cfg.get("follow"):
            self._recenter()

    # ================================================================ drawing
    def _pix(self, rel: str) -> QPixmap:
        if rel not in self._img_cache:
            self._img_cache[rel] = QPixmap(os.path.join(CACHE, rel))
        return self._img_cache[rel]

    def _add_image(self, scene, entry, opacity=1.0, z=0):
        pm = self._pix(entry["file"])
        if pm.isNull():
            return None
        x0, y0, x1, y1 = entry["box"]
        it = QGraphicsPixmapItem(pm)
        it.setTransformationMode(Qt.SmoothTransformation)
        it.setPos(x0 * K, y0 * K)
        it.setTransform(QTransform.fromScale((x1 - x0) * K / pm.width(), (y1 - y0) * K / pm.height()))
        it.setOpacity(opacity)
        it.setZValue(z)
        scene.addItem(it)
        return it

    def _map_rect(self, mi) -> QRectF:
        x0, y0, x1, y1 = mi.base["box"]
        return QRectF(x0 * K, y0 * K, (x1 - x0) * K, (y1 - y0) * K)

    def show_map(self, key: str | None):
        """Switches map if needed, then updates the arrow/trail.
        The view (zoom, position) is never changed by a screenshot."""
        if not key or key not in self.maps:
            self._refresh_status()
            return
        if key != self.current_key:
            self.current_key = key
            mi = self.maps[key]
            scene = self.view.scene()
            scene.clear()
            self._dyn_items = []
            self._base_item = self._add_image(scene, mi.base, 1.0, z=0)
            scene.setSceneRect(self._map_rect(mi).adjusted(-800, -800, 800, 800))
            self._build_markers(key)
            QTimer.singleShot(0, self._fit_map)
        self.map_combo.setItemText(0, f"Auto · {pretty(key)}")
        idx = self.map_combo.findData(self.manual_key) if self.manual_key else 0
        self.map_combo.setCurrentIndex(max(0, idx))
        self._update_dynamic()

    def reload_maps(self):
        """Reloads maps_cache (after the first download) without restarting the app."""
        self.maps = load_maps()
        self.markers, self.markers_src = load_markers()
        self._img_cache.clear()
        self.map_combo.clear()
        self.map_combo.addItem("Auto (detect)", None)
        for k in sorted(self.maps, key=pretty):
            self.map_combo.addItem(pretty(k), k)
        self.logwatch = LogWatcher(find_logs_dirs([self.cfg.get("logs_dir", "")]), self.maps.keys())
        self.log_map = self.logwatch.poll()
        self._raid_counter = self.logwatch.raid.raid_counter
        self.current_key = None
        if self.maps:
            self.map_source = "game log" if self.log_map else "—"
            self.show_map(self.log_map or sorted(self.maps, key=pretty)[0])
        self.proc_timer.start()
        self._update_watch_status()

    def refresh_markers_in_background(self):
        """Updates the extracts from tarkov.dev (at most once a week).
        If it fails, the bundled snapshot is still used."""
        import threading
        path = os.path.join(CACHE, "markers.json")
        try:
            if time.time() - os.path.getmtime(path) < 7 * 86400:
                return
        except OSError:
            pass
        state = {"done": False}

        def job():
            old = sys.stdout
            sys.stdout = _Capture()
            try:
                import setup_data
                setup_data.main()
            except BaseException:  # noqa: BLE001
                pass
            finally:
                sys.stdout = old
                state["done"] = True

        threading.Thread(target=job, daemon=True).start()
        t = QTimer(self)

        def check():
            if state["done"]:
                t.stop()
                self.markers, self.markers_src = load_markers()
                if self.current_key in self.maps:
                    for items in self._marker_items.values():
                        for it in items:
                            self.view.scene().removeItem(it)
                    self._build_markers(self.current_key)
                self._refresh_status()
        t.timeout.connect(check)
        t.start(1000)

    def _toggle_layer(self, cat, on):
        self._set_cfg(f"show_{cat}", bool(on))
        for it in self._marker_items.get(cat, []):
            it.setVisible(bool(on))

    def _build_markers(self, key):
        """Extracts and transits of the map (local data from setup_data.py)."""
        self._marker_items = {"extracts": [], "transits": []}
        mi = self.maps[key]
        scene = self.view.scene()
        for m in self.markers.get(key, []):
            cat = m.get("c")
            if cat not in self._marker_items:
                continue
            x, _, z = m["p"]
            px, py = mi.projection.project(x, z)
            if cat == "extracts":
                color = QColor(EXTRACT_COLORS.get(m.get("s"), theme.TEXT))
                tip = f"Extract {m.get('s', '')} · {m.get('n', '')}"
            else:
                color = QColor(TRANSIT_COLOR)
                tip = f"Transit · {m.get('n', '')}"
            g = self._poi(px * K, py * K, color, m.get("n", ""), square=(cat == "transits"))
            g.setToolTip(tip)
            g.setVisible(bool(self.cfg.get(f"show_{cat}", True)))
            scene.addItem(g)
            self._marker_items[cat].append(g)

    def _poi(self, x, y, color, text, square=False):
        """Square marker (colour fill, 1px BG outline, glyph in BG) + name in capitals under it.
        square=True: transit (two opposite arrows); otherwise extract (door + exit arrow)."""
        g = QGraphicsItemGroup()
        bg = QColor(theme.BG)
        body = QGraphicsRectItem(-9, -9, 18, 18)
        body.setBrush(color)
        body.setPen(QPen(bg, 1))
        g.addToGroup(body)
        glyph = QPainterPath()
        if square:  # transit: two opposite arrows
            glyph.moveTo(-5, -3); glyph.lineTo(5, -3); glyph.moveTo(2, -6); glyph.lineTo(5, -3); glyph.lineTo(2, 0)
            glyph.moveTo(5, 3); glyph.lineTo(-5, 3); glyph.moveTo(-2, 0); glyph.lineTo(-5, 3); glyph.lineTo(-2, 6)
        else:  # extract: door + exit arrow
            glyph.addRect(-5, -6, 6, 12)
            glyph.moveTo(-1, 0); glyph.lineTo(6, 0); glyph.moveTo(3, -3); glyph.lineTo(6, 0); glyph.lineTo(3, 3)
        gi = QGraphicsPathItem(glyph)
        gpen = QPen(bg, 1.6)
        gpen.setCapStyle(Qt.SquareCap)
        gpen.setJoinStyle(Qt.MiterJoin)
        gi.setPen(gpen)
        g.addToGroup(gi)
        if text:
            f = theme.font(12, "semibold")
            path = QPainterPath()
            path.addText(0, 0, f, text.upper())
            br = path.boundingRect()
            path.translate(-br.width() / 2 - br.x(), 24 - br.y() - br.height())
            outline = QGraphicsPathItem(path)
            outline.setPen(QPen(QColor(18, 20, 16, 235), 3.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            g.addToGroup(outline)
            label = QGraphicsPathItem(path)
            label.setBrush(color)
            label.setPen(Qt.NoPen)
            g.addToGroup(label)
        g.setPos(x, y)
        g.setFlag(g.GraphicsItemFlag.ItemIgnoresTransformations)
        g.setZValue(8)
        return g

    def _fit_map(self):
        if self.current_key in self.maps:
            self.view.fitInView(self._map_rect(self.maps[self.current_key]).adjusted(-40, -40, 40, 40),
                                Qt.KeepAspectRatio)
            self.view.zoom = self.view.transform().m11()

    def _update_dynamic(self):
        """Removes and redraws only the floor, the trail and the arrow."""
        key = self.current_key
        if key not in self.maps:
            return
        mi = self.maps[key]
        scene = self.view.scene()
        for it in self._dyn_items:
            scene.removeItem(it)
        self._dyn_items = []
        pos = self.last_pos if (self.trail and self.trail[-1][0] == key) else None
        layer = mi.layer_for(pos) if pos else None
        if self._base_item is not None:
            self._base_item.setOpacity(0.45 if layer else 1.0)
        if layer:
            it = self._add_image(scene, layer, 1.0, z=1)
            if it:
                self._dyn_items.append(it)
        color = QColor(arrow_color(self.cfg))
        trail = QColor(theme.ACCENT)
        trail.setAlphaF(0.6)                 # trail: sage at 60 %
        if self.cfg.get("show_trail", True):
            pts = [mi.projection.project(p.x, p.z) for k, p in self.trail if k == key]
            if len(pts) >= 2:
                path = QPainterPath(QPointF(pts[0][0] * K, pts[0][1] * K))
                for px, py in pts[1:]:
                    path.lineTo(px * K, py * K)
                line = QGraphicsPathItem(path)
                pen = QPen(trail, 2, Qt.DashLine)
                pen.setCosmetic(True)  # same thickness at any zoom
                line.setPen(pen)
                line.setZValue(4)
                scene.addItem(line)
                self._dyn_items.append(line)
            for px, py in pts[:-1]:
                dot = QGraphicsRectItem(-3, -3, 6, 6)
                dot.setBrush(trail)
                dot.setPen(QPen(QColor(theme.BG), 1))
                dot.setFlag(dot.GraphicsItemFlag.ItemIgnoresTransformations)
                dot.setPos(px * K, py * K)
                dot.setZValue(5)
                scene.addItem(dot)
                self._dyn_items.append(dot)
        if pos:
            px, py = mi.projection.project(pos.x, pos.z)
            heading = mi.projection.heading_deg(pos) + float(self.cfg.get("heading_offset_deg", 0))
            m = self._marker(px * K, py * K, heading, color)
            scene.addItem(m)
            self._dyn_items.append(m)
        self._refresh_status()

    def _marker(self, x, y, heading, color):
        g = QGraphicsItemGroup()
        halo = QGraphicsEllipseItem(-16, -16, 32, 32)
        h = QColor(color)
        h.setAlpha(60)
        halo.setBrush(h)
        halo.setPen(Qt.NoPen)
        arrow = QGraphicsPolygonItem(QPolygonF([QPointF(0, -14), QPointF(9, 10), QPointF(0, 5), QPointF(-9, 10)]))
        arrow.setBrush(QBrush(color))
        arrow.setPen(QPen(QColor(theme.BG), 1.5))
        arrow.setRotation(heading)
        g.addToGroup(halo)
        g.addToGroup(arrow)
        g.setPos(x, y)
        g.setFlag(g.GraphicsItemFlag.ItemIgnoresTransformations)
        g.setZValue(10)
        return g

    def _recenter(self):
        if self.last_pos and self.current_key in self.maps:
            px, py = self.maps[self.current_key].projection.project(self.last_pos.x, self.last_pos.z)
            self.view.centerOn(px * K, py * K)


Overlay = MainWindow  # compatibility


class _Capture:
    """Captures the print() output of the download scripts (no console in the .exe)."""
    def __init__(self):
        self.last = ""

    def write(self, txt):
        txt = txt.strip()
        if txt:
            self.last = txt.splitlines()[-1]

    def flush(self):
        pass


def first_run_download(w: "MainWindow"):
    """First launch without maps: offers to download them inside the app."""
    from PySide6.QtWidgets import QMessageBox
    import threading
    r = QMessageBox.question(
        w, APP_NAME,
        "The maps are not downloaded yet.\n\n"
        "Download them now? (only once, a few minutes; "
        "after that the app works offline)")
    if r != QMessageBox.Yes:
        return
    cap = _Capture()
    state = {"done": False, "err": None}

    def job():
        old = sys.stdout
        sys.stdout = cap
        try:
            import setup_maps
            import setup_data
            setup_maps.build([])
            setup_data.main()
        except SystemExit as e:
            state["err"] = str(e)
        except Exception as e:  # noqa: BLE001
            state["err"] = str(e)
        finally:
            sys.stdout = old
            state["done"] = True

    threading.Thread(target=job, daemon=True).start()
    timer = QTimer(w)

    def check():
        w._set_watch("MAPS", "DOWNLOADING", "muted", "Downloading maps… " + cap.last[:80])
        if state["done"]:
            timer.stop()
            if state["err"] and not os.path.exists(os.path.join(CACHE, "maps_index.json")):
                QMessageBox.warning(w, APP_NAME, f"Download failed: {state['err']}")
                return
            w.reload_maps()
            QMessageBox.information(w, APP_NAME, "Maps ready.")

    timer.timeout.connect(check)
    timer.start(500)
    w.proc_timer.stop()


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    app.setWindowIcon(make_icon())
    theme.apply(app)
    w = MainWindow()
    w.show()
    if not w.maps:
        QTimer.singleShot(300, lambda: first_run_download(w))
    else:
        QTimer.singleShot(1500, w.refresh_markers_in_background)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
