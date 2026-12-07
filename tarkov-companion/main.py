"""Tarkov Companion: Tarkov Mapper (map) + Shared Quests (quests) in a single window.

Run:     python main.py          (or right-click > Run 'main' in PyCharm)
Build:   build_exe.bat           (creates dist\\TarkovCompanion\\TarkovCompanion.exe)
"""
from __future__ import annotations

import json
import os
import sys

APP_NAME = "Tarkov Companion"
FROZEN = getattr(sys, "frozen", False)
# Data folder: next to the .exe once built, otherwise next to this file.
BASE = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))
MAPPER_DIR = os.path.join(BASE, "tarkov_mapper")
QUESTS_DIR = os.path.join(BASE, "quests")

# Each part keeps its own files (same locations in dev and in the .exe):
#   tarkov_mapper/config.json, tarkov_mapper/maps_cache/   (map)
#   quests/config.json, quests/data/quests.json             (quests)
_OLD_QUESTS_DIR = os.path.join(BASE, "quetes")   # folder name used by older versions
if os.path.isdir(_OLD_QUESTS_DIR) and not os.path.exists(QUESTS_DIR):
    try:
        os.rename(_OLD_QUESTS_DIR, QUESTS_DIR)
    except OSError:
        QUESTS_DIR = _OLD_QUESTS_DIR
for _d in (MAPPER_DIR, QUESTS_DIR):
    try:
        os.makedirs(_d, exist_ok=True)
    except OSError:
        pass
os.environ.setdefault("TM_CACHE", os.path.join(MAPPER_DIR, "maps_cache"))
os.environ.setdefault("TM_CONFIG", os.path.join(MAPPER_DIR, "config.json"))
os.environ.setdefault("TQ_DATA", os.path.join(QUESTS_DIR, "data"))
os.environ.setdefault("TQ_CONFIG", os.path.join(QUESTS_DIR, "config.json"))
COMPANION_CONFIG = os.environ.get("TC_CONFIG", os.path.join(BASE, "companion.json"))
sys.path[:0] = [MAPPER_DIR, QUESTS_DIR]

from PySide6.QtCore import QRect, QSize, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QActionGroup, QColor, QImageReader, QKeySequence, QPainter, QShortcut  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QButtonGroup, QFrame, QHBoxLayout,  # noqa: E402
                               QLabel, QMenu, QPushButton, QScrollArea, QStackedWidget, QSystemTrayIcon,
                               QVBoxLayout, QWidget)

import logo  # noqa: E402
import mapper  # noqa: E402
import quests_app  # noqa: E402
import theme  # noqa: E402

def load_cfg() -> dict:
    try:
        with open(COMPANION_CONFIG, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_cfg(cfg: dict):
    try:
        with open(COMPANION_CONFIG, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=1)
    except OSError:
        pass


class _TallBody(QWidget):
    """Scroll area content that is never shorter than what it holds. (With word-wrapped
    labels inside, QScrollArea trusts heightForWidth, which comes out too short.)"""

    def hasHeightForWidth(self) -> bool:
        return False

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        lay = self.layout()
        if lay is not None and lay.hasHeightForWidth() and self.width() > 0:
            size.setHeight(max(size.height(), lay.totalHeightForWidth(self.width())))
        return size

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if ev.size().width() != ev.oldSize().width():
            self.updateGeometry()     # the height needed depends on the width


class NavButton(QAbstractButton):
    """Rail item: 16px line icon, label, optional count (Plex Mono, sage) on the right.
    Selected = SURFACE_3 background + TEXT_HI; others MUTED, TEXT on hover."""

    def __init__(self, text: str, icon: str, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.icon_name = icon
        self.count: int | None = None
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(36)
        self.setAttribute(Qt.WA_Hover)
        self._font = theme.font(14)
        self._mono = theme.font(12, mono=True)

    def set_count(self, n: int | None):
        self.count = n
        self.update()

    def sizeHint(self):
        return QSize(172, 36)

    def paintEvent(self, _ev):
        p = QPainter(self)
        r = self.rect()
        if self.isChecked():
            p.fillRect(r, QColor(theme.SURFACE_3))
            color = theme.TEXT_HI
        else:
            color = theme.TEXT if self.underMouse() else theme.MUTED
        theme.draw_icon(p, self.icon_name, 10, (r.height() - 16) / 2, color)
        p.setPen(QColor(color))
        p.setFont(self._font)
        p.drawText(r.adjusted(36, 0, -10, 0), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        if self.count:
            p.setPen(QColor(theme.ACCENT))
            p.setFont(self._mono)
            p.drawText(r.adjusted(36, 0, -10, 0), Qt.AlignVCenter | Qt.AlignRight, f"{self.count:02d}")
        p.end()


class Companion(QWidget):
    # One navigation rail for the whole app. Quest tabs are pages of quests_app.Main.
    TABS = ["Map", "My quests", "Shared", "Squad", "Settings"]
    ICONS = ["map", "quests", "shared", "squad", "settings"]
    MAP, MINE, SHARED, SQUAD, SETTINGS = range(5)

    def __init__(self):
        super().__init__()
        self.setObjectName("companion")
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(logo.make_icon())
        self.setMinimumSize(760, 460)
        self.cfg = load_cfg()
        self._syncing = False

        self.map_page = mapper.MainWindow(self)
        self.quests_page = quests_app.Main(self, offer_download=False)
        q = self.quests_page
        q.on_go = self._quests_asked
        q.on_stats = self._quest_stats
        # Their own navigation is replaced by the rail below
        self.map_page.sidebar.hide()
        q.sidebar.hide()

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._rail())

        self._quest_stats(int(q.active_lbl.text() or 0), getattr(q, "logs_text", ""),
                          getattr(q, "logs_state", ""))

        self.stack = QStackedWidget(self)
        self.stack.addWidget(self.map_page)
        self.stack.addWidget(q)
        self.stack.addWidget(self._settings_page())
        outer.addWidget(self.stack, 1)
        # Raid line of the rail footer (from the map's log watcher), every second
        self._rail_timer = QTimer(self, timeout=self._refresh_rail, interval=1000)
        self._rail_timer.start()
        self._refresh_rail()

        mcfg = self.map_page.cfg
        if mcfg.get("always_on_top"):
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setWindowOpacity(float(mcfg.get("opacity", 1.0)))
        self._restore_geometry()
        self.show_tab(int(self.cfg.get("tab", 0)))
        self._setup_tray()

    # ------------------------------------------------------------- rail
    def _rail(self) -> QFrame:
        """Left navigation: logo + wordmark, the five pages, then MODE / LOGS / RAID / MAP."""
        q = self.quests_page
        rail = QFrame(self, objectName="rail")
        rail.setFixedWidth(196)
        v = QVBoxLayout(rail)
        v.setContentsMargins(12, 18, 12, 16)
        v.setSpacing(4)

        head = QHBoxLayout()
        head.setContentsMargins(8, 0, 8, 22)
        head.setSpacing(10)
        ico = QLabel(rail)
        ico.setPixmap(logo.pixmap(26, self.devicePixelRatioF()))
        ico.setFixedSize(26, 26)
        head.addWidget(ico, 0, Qt.AlignVCenter)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addWidget(QLabel("Tarkov", rail, objectName="wordmark1"))
        words.addWidget(QLabel("Companion", rail, objectName="wordmark2"))
        head.addLayout(words)
        head.addStretch(1)
        v.addLayout(head)

        self.tabs = QButtonGroup(self)
        self.tabs.setExclusive(True)
        for i, (name, icon) in enumerate(zip(self.TABS, self.ICONS)):
            b = NavButton(name, icon, rail)
            b.setToolTip(f"Ctrl+{i + 1}")
            self.tabs.addButton(b, i)
            v.addWidget(b)
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda i=i: self.show_tab(i))
        self.tabs.idClicked.connect(self.show_tab)
        v.addStretch(1)

        line = QFrame(rail, objectName="railsep")
        line.setFixedHeight(1)
        v.addWidget(line)
        v.addSpacing(10)
        foot = QVBoxLayout()
        foot.setContentsMargins(8, 0, 8, 0)
        foot.setSpacing(8)

        def row(key: str, value: QWidget):
            h = QHBoxLayout()
            h.setSpacing(8)
            h.addWidget(QLabel(key, rail, objectName="railkey"))
            h.addStretch(1)
            h.addWidget(value)
            foot.addLayout(h)
            return value

        # Game mode (PvP / Seasonal / PvE): click for a small menu; drives the quests' own selector
        self.mode_seg = q.mode_seg
        self.mode_btn = row("MODE", QPushButton("", rail, objectName="railbtn"))
        self.mode_btn.setCursor(Qt.PointingHandCursor)
        self.mode_btn.setToolTip("Game mode of your quests (click to change)")
        self.mode_btn.clicked.connect(self._mode_menu)
        self.mode_seg.changed.connect(lambda *_: self._refresh_mode())
        self.logs_val = row("LOGS", QLabel("—", rail, objectName="railval"))
        self.raid_val = row("RAID", QLabel("—", rail, objectName="railval"))
        self.watch_key = QLabel("MAP", rail, objectName="railkey")
        self.watch_val = QLabel("—", rail, objectName="railval")
        h = QHBoxLayout()
        h.addWidget(self.watch_key)
        h.addStretch(1)
        h.addWidget(self.watch_val)
        foot.addLayout(h)
        v.addLayout(foot)
        self._refresh_mode()
        return rail

    def _mode_menu(self):
        m = QMenu(self)
        grp = QActionGroup(m)
        for i, mode in enumerate(quests_app.MODES):
            a = m.addAction(quests_app.MODE_LABEL[mode])
            a.setCheckable(True)
            a.setChecked(i == self.mode_seg.index())
            grp.addAction(a)
            a.triggered.connect(lambda _=False, i=i: self.mode_seg.group.button(i).click())
        m.exec(self.mode_btn.mapToGlobal(self.mode_btn.rect().bottomLeft()))

    def _refresh_mode(self):
        mode = quests_app.MODES[self.mode_seg.index()]
        self.mode_btn.setText(quests_app.MODE_SHORT[mode].upper())

    @staticmethod
    def _set_val(lbl: QLabel, text: str, state: str = "", tip: str = ""):
        """Rail footer value; state "" / accent / warn / muted (a word, never a coloured dot)."""
        if lbl.text() != text:
            lbl.setText(text)
        lbl.setToolTip(tip)
        if (lbl.property("state") or "") != state:
            lbl.setProperty("state", state)
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)

    def _refresh_rail(self):
        mp = self.map_page
        raid = getattr(getattr(mp, "logwatch", None), "raid", None)
        if raid is not None and raid.state not in (raid.IDLE, raid.ENDED):
            text = mapper.pretty(raid.map).upper() if raid.map else "IN RAID"
            el = raid.elapsed()
            if el is not None:
                m, s = divmod(int(el), 60)
                h, m = divmod(m, 60)
                text += f" {h}:{m:02d}:{s:02d}" if h else f" {m:02d}:{s:02d}"
            self._set_val(self.raid_val, text, "accent", f"Raid {raid.state}")
        else:
            self._set_val(self.raid_val, "—", "muted", "Not in a raid")
        key, val, state, tip = getattr(mp, "watch_state", ("MAP", "—", "muted", ""))
        if self.watch_key.text() != key:
            self.watch_key.setText(key)
        self._set_val(self.watch_val, val, state, tip)

    def _settings_page(self) -> QScrollArea:
        """Map and quest settings on one page: Game logs, Map, Quest data, Privacy."""
        q = self.quests_page
        qs = q.stack.widget(3)          # the quests' own settings page: its cards are moved here
        cards = [c for c in qs.findChildren(QFrame, options=Qt.FindDirectChildrenOnly)
                 if c.objectName() == "card"]
        if not cards:                   # the cards sit in the page's padded top part
            cards = [c for c in qs.findChildren(QFrame) if c.objectName() == "card"]
        order = cards[:1] + [self.map_page.settings_card] + cards[1:]
        body = _TallBody(objectName="scrollbody")
        v = QVBoxLayout(body)
        v.setContentsMargins(28, 22, 28, 22)
        v.setSpacing(14)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(QLabel(f"{APP_NAME.upper()}  ·  MAP  ·  QUESTS  ·  PRIVACY", body,
                                objectName="pagecaption"))
        titles.addWidget(QLabel("Settings", body, objectName="h1"))
        v.addLayout(titles)
        v.addSpacing(4)
        for c in order:
            c.setMaximumWidth(980)
            v.addWidget(c)
        v.addWidget(QLabel("Ctrl+1…5 switch tabs   ·   Ctrl+F search your quests", body, objectName="hint"))
        v.addStretch(1)
        # The map reads the same Tarkov logs folder as the quests (used at the next start)
        q.logs_ed.textChanged.connect(lambda t: self.map_page._set_cfg("logs_dir", t.strip()))
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setWidget(body)
        return area

    def show_tab(self, i: int):
        i = i if 0 <= i < len(self.TABS) else 0
        if i in (self.MINE, self.SHARED, self.SQUAD):
            self._syncing = True
            self.quests_page.go(i - self.MINE)
            self._syncing = False
            self.stack.setCurrentIndex(1)
        else:
            self.stack.setCurrentIndex(0 if i == self.MAP else 2)
        self.tabs.button(i).setChecked(True)
        self.cfg["tab"] = i

    def _quests_asked(self, page: int):
        """A quest page asked to be shown (Ctrl+F, "go to Settings", ...)."""
        if not self._syncing:
            self.show_tab(self.SETTINGS if page == 3 else self.MINE + page)

    def _quest_stats(self, active: int, logs_text: str, state: str):
        """Active count on the "My quests" rail item, logs state in the rail footer."""
        b = self.tabs.button(self.MINE)
        b.set_count(active or None)
        b.setToolTip(f"{active} active quests  ·  {logs_text}\nCtrl+{self.MINE + 1}")
        word, look = {"ok": ("LINKED", ""), "empty": ("NO QUESTS", "muted"),
                      "missing": ("NOT FOUND", "warn")}.get(state, ("—", "muted"))
        self._set_val(self.logs_val, word, look, logs_text)

    # ------------------------------------------------------------- window
    def _restore_geometry(self):
        # First launch: reuse the old Tarkov Mapper window position if there was one
        g = self.cfg.get("geometry") or self.map_page.cfg.get("geometry")
        if g and len(g) == 4:
            rect = QRect(*g)
            if any(sc.availableGeometry().intersects(rect) for sc in QApplication.screens()):
                self.setGeometry(rect)
                return
        sc = QApplication.primaryScreen().availableGeometry()
        w, h = min(1320, sc.width() - 80), min(860, sc.height() - 80)
        self.setGeometry(sc.x() + (sc.width() - w) // 2, sc.y() + (sc.height() - h) // 2, w, h)

    def save_state(self):
        if not self.isMinimized():
            g = self.geometry()
            self.cfg["geometry"] = [g.x(), g.y(), g.width(), g.height()]
        save_cfg(self.cfg)

    def closeEvent(self, ev):
        self.save_state()
        super().closeEvent(ev)

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(logo.make_icon(), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
        menu.addAction("Show", lambda: (self.showNormal(), self.raise_(), self.activateWindow()))
        menu.addSeparator()
        menu.addAction("Quit", QApplication.quit)
        self.tray.setContextMenu(menu)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
        self._tray_menu = menu


def startup(w: Companion):
    """First launch: offers to download what is missing (maps, then quests)."""
    if not w.map_page.maps:
        w.show_tab(0)
        mapper.first_run_download(w.map_page)
    else:
        QTimer.singleShot(1500, w.map_page.refresh_markers_in_background)
    if not w.quests_page.tasks_by_mode:
        w.quests_page.offer_download()


def set_windows_app_id():
    """On Windows, without this the taskbar groups the window under python.exe
    and shows the Python logo instead of the app's."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TarkovCompanion.App")
        except (AttributeError, OSError):
            pass


def main():
    set_windows_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(logo.make_icon())
    theme.apply(app)
    w = Companion()
    app.aboutToQuit.connect(w.save_state)
    w.show()
    if os.environ.get("TC_SELFTEST"):   # .exe check: writes what was loaded, then quits
        def selftest():
            mp = w.map_page
            info = {"frozen": FROZEN, "base": BASE, "maps": len(mp.maps), "markers_src": mp.markers_src,
                    "markers_maps": len(mp.markers), "quest_modes": sorted(w.quests_page.tasks_by_mode),
                    "quests": len(w.quests_page.tasks), "pill": mp.pill_text.text(),
                    "webp": b"webp" in [bytes(f) for f in QImageReader.supportedImageFormats()]}
            with open(os.environ["TC_SELFTEST"], "w", encoding="utf-8") as fh:
                json.dump(info, fh, indent=1, ensure_ascii=False)
            app.quit()
        QTimer.singleShot(1500, selftest)
    else:
        QTimer.singleShot(300, lambda: startup(w))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
