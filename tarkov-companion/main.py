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

from PySide6.QtCore import QRect, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QImageReader, QKeySequence, QShortcut  # noqa: E402
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMenu,  # noqa: E402
                               QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QSystemTrayIcon,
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


class Companion(QWidget):
    # One tab bar for the whole app. Quest tabs are pages of quests_app.Main.
    TABS = ["Map", "My quests", "Shared", "Squad", "Settings"]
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
        # Their own navigation is replaced by the tab bar below
        self.map_page.sidebar.hide()
        q.sidebar.hide()
        for t in q._titles:
            t.hide()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        bar = QFrame(self, objectName="companionbar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 0, 14, 0)
        bl.setSpacing(0)
        ico = QLabel(bar)
        ico.setPixmap(logo.make_icon().pixmap(22, 22))
        bl.addWidget(ico)
        bl.addSpacing(10)
        bl.addWidget(QLabel(APP_NAME, bar, objectName="companiontitle"))
        bl.addSpacing(26)
        self.tabs = QButtonGroup(self)
        self.tabs.setExclusive(True)
        for i, name in enumerate(self.TABS):
            b = QPushButton(name, bar, objectName="tab", checkable=True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(f"Ctrl+{i + 1}")
            self.tabs.addButton(b, i)
            bl.addWidget(b, 0, Qt.AlignBottom)
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda i=i: self.show_tab(i))
        self.tabs.idClicked.connect(self.show_tab)
        bl.addStretch(1)
        # Game mode (quest tabs only)
        self.mode_seg = q.mode_seg
        for b in self.mode_seg.group.buttons():
            b.setStyleSheet("")
            b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        bl.addWidget(self.mode_seg, 0, Qt.AlignVCenter)
        bl.addSpacing(14)
        # The mapper's status pill (screenshots / Tarkov running): visible on every tab
        bl.addWidget(self.map_page.status_pill, 0, Qt.AlignVCenter)
        bar.setFixedHeight(50)
        outer.addWidget(bar)

        self._quest_stats(int(q.active_lbl.text() or 0), getattr(q, "logs_text", ""), "")

        self.stack = QStackedWidget(self)
        self.stack.addWidget(self.map_page)
        self.stack.addWidget(q)
        self.stack.addWidget(self._settings_page())
        outer.addWidget(self.stack, 1)

        mcfg = self.map_page.cfg
        if mcfg.get("always_on_top"):
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setWindowOpacity(float(mcfg.get("opacity", 1.0)))
        self._restore_geometry()
        self.show_tab(int(self.cfg.get("tab", 0)))
        self._setup_tray()

    def _settings_page(self) -> QScrollArea:
        """Map and quest settings on one page: Game logs, Map, Quest data, Privacy."""
        q = self.quests_page
        qs = q.stack.widget(3)          # the quests' own settings page: its cards are moved here
        cards = [c for c in qs.findChildren(QFrame, options=Qt.FindDirectChildrenOnly)
                 if c.objectName() == "card"]
        order = cards[:1] + [self.map_page.settings_card] + cards[1:]
        body = _TallBody(objectName="scrollbody")
        v = QVBoxLayout(body)
        v.setContentsMargins(28, 22, 28, 22)
        v.setSpacing(14)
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
        self.mode_seg.setVisible(i in (self.MINE, self.SHARED, self.SQUAD))
        self.cfg["tab"] = i

    def _quests_asked(self, page: int):
        """A quest page asked to be shown (Ctrl+F, "go to Settings", ...)."""
        if not self._syncing:
            self.show_tab(self.SETTINGS if page == 3 else self.MINE + page)

    def _quest_stats(self, active: int, logs_text: str, _color: str):
        b = self.tabs.button(self.MINE)
        b.setText(f"My quests  {active}" if active else "My quests")
        b.setToolTip(f"{active} active quests  ·  {logs_text}\nCtrl+{self.MINE + 1}")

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
