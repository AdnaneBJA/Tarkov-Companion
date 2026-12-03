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
from PySide6.QtGui import QFont, QFontDatabase, QImageReader  # noqa: E402
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMenu,  # noqa: E402
                               QPushButton, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

import logo  # noqa: E402
import mapper  # noqa: E402
import quests_app  # noqa: E402

ACCENT = "#E8C547"
STYLE = f"""
QWidget#companion {{ background:#141518; }}
QFrame#companionbar {{ background:#1b1d21; border-bottom:1px solid #2a2d33; }}
QLabel#companiontitle {{ color:#f0ead6; font-weight:700; font-size:14px; letter-spacing:1px; }}
QPushButton#tab {{ background:transparent; color:#8d8878; border:none; border-bottom:2px solid transparent;
                   padding:6px 16px; font-size:14px; }}
QPushButton#tab:hover {{ color:#f0ead6; }}
QPushButton#tab:checked {{ color:#f0ead6; border-bottom:2px solid {ACCENT}; }}
QFrame#pill {{ background:#24272c; border:1px solid #33373e; border-radius:11px; }}
QLabel#pilltext {{ color:#c9c3b0; font-size:11px; }}
"""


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


class Companion(QWidget):
    TABS = ["Map", "Quests"]

    def __init__(self):
        super().__init__()
        self.setObjectName("companion")
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(logo.make_icon())
        self.setMinimumSize(640, 420)
        self.setStyleSheet(STYLE)
        self.cfg = load_cfg()

        self.map_page = mapper.MainWindow(self)
        self.quests_page = quests_app.Main(self, offer_download=False)
        self.quests_page.on_go = lambda: self.show_tab(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        bar = QFrame(self, objectName="companionbar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(12, 4, 12, 0)
        bl.setSpacing(10)
        ico = QLabel(bar)
        ico.setPixmap(logo.make_icon().pixmap(20, 20))
        bl.addWidget(ico)
        bl.addWidget(QLabel(APP_NAME.upper(), bar, objectName="companiontitle"))
        bl.addSpacing(18)
        self.tabs = QButtonGroup(self)
        self.tabs.setExclusive(True)
        for i, name in enumerate(self.TABS):
            b = QPushButton(name, bar, objectName="tab", checkable=True)
            b.setCursor(Qt.PointingHandCursor)
            self.tabs.addButton(b, i)
            bl.addWidget(b, 0, Qt.AlignBottom)
        self.tabs.idClicked.connect(self.show_tab)
        bl.addStretch(1)
        # The mapper's status pill (screenshots / Tarkov running): visible on both tabs
        bl.addWidget(self.map_page.status_pill, 0, Qt.AlignVCenter)
        outer.addWidget(bar)

        self.stack = QStackedWidget(self)
        self.stack.addWidget(self.map_page)
        self.stack.addWidget(self.quests_page)
        outer.addWidget(self.stack, 1)

        mcfg = self.map_page.cfg
        if mcfg.get("always_on_top"):
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setWindowOpacity(float(mcfg.get("opacity", 1.0)))
        self._restore_geometry()
        self.show_tab(int(self.cfg.get("tab", 0)))
        self._setup_tray()

    def show_tab(self, i: int):
        i = 0 if i not in (0, 1) else i
        self.stack.setCurrentIndex(i)
        self.tabs.button(i).setChecked(True)
        self.cfg["tab"] = i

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
    fams = set(QFontDatabase.families())
    f = QFont(quests_app.UI_FONT if quests_app.UI_FONT in fams else "Segoe UI")
    f.setPointSize(10)
    app.setFont(f)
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
