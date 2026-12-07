"""Shared Quests: your Tarkov quests by trader or by map, and the ones you have
in common with your friends.

- Reads Tarkov's local logs, read-only (quests started / completed).
- No connection while in use: quests come from data/quests.json
  (downloaded once from tarkov.dev).
- Sharing works through a copy-pasted "progress code".
"""
from __future__ import annotations

import html as _html
import json
import os
import sys
import threading
import time
from collections import Counter
from datetime import datetime

from PySide6.QtCore import QDate, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (QAction, QBrush, QColor, QDesktopServices, QFont, QFontMetrics, QGuiApplication,
                           QIcon, QImage, QImageReader, QKeySequence, QPainter, QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QDateEdit, QDialog, QFileDialog, QFrame, QGraphicsScene,
    QGraphicsView, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLayout, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
    QSizePolicy, QSplitter, QSplitterHandle, QStackedWidget, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(1, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # theme.py
import quests_core as qc  # noqa: E402
import theme  # noqa: E402
import setup_quests  # noqa: E402
import wiki_guides  # noqa: E402

VERSION = "0.2"
HERE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
RES = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.environ.get("TQ_CONFIG", os.path.join(HERE, "config.json"))
QUESTS_FILE = setup_quests.QUESTS_FILE

# --- Colors (see theme.py) -----------------------------------------------------
BG, PANEL, PANEL2, LINE = theme.BG, theme.SURFACE, theme.SURFACE_2, theme.LINE
TEXT, TEXT_HI, TEXT_2, MUTED, DIM = theme.TEXT, theme.TEXT_HI, theme.TEXT_2, theme.MUTED, theme.DIM
ACCENT, WARN = theme.ACCENT, theme.WARN

# Status = a small square tag (Plex Mono 10px, 1px border), never a coloured dot.
# kind -> (text, border, fill, text colour)
TAG = {
    qc.ACTIVE: ("ACTIVE", theme.ACCENT, None, theme.ACCENT_SOFT),
    qc.AVAILABLE: ("READY", theme.LINE_3, None, theme.TEXT_2),
    qc.DONE: ("DONE", theme.LINE, None, theme.DIM),
    qc.LOCKED: ("LOCKED", theme.LINE, None, theme.DIM),
    qc.FAILED: ("FAILED", theme.WARN_EDGE, None, theme.WARN),
    "": ("—", theme.LINE, None, theme.DIM),                                # friend: not active / ready
    "raid": ("IN RAID", None, theme.ACCENT, theme.ON_ACCENT),
    "edge": ("", theme.ACCENT_EDGE, None, theme.EDGE_TEXT),                 # outlined tag, detail panel
}
NAME_COLOR = {qc.ACTIVE: theme.TEXT_HI, qc.AVAILABLE: theme.TEXT, qc.DONE: theme.DIM,
              qc.LOCKED: theme.LOCKED_TEXT, qc.FAILED: theme.TEXT_2}
STATUS_ROLE = Qt.UserRole + 2    # this cell shows a status tag
COUNT_ROLE = Qt.UserRole + 3     # group header: count on the right
PIN_ROLE = Qt.UserRole + 4       # quest picked for this raid: sage bar on the row's left edge
EDIT_ROLE = Qt.UserRole + 5      # status corrected by hand: small EDIT next to the tag
MODE_LABEL = {"regular": "PvP", "seasonal": "PvP seasonal", "pve": "PvE"}
MODE_SHORT = {"regular": "PvP", "seasonal": "Seasonal", "pve": "PvE"}   # sidebar buttons
MODES = list(MODE_LABEL)
# tarkov.dev has no separate list for seasonal PvP: same quests as PvP,
# but separate progress (logs, corrections and raid specific to the mode).
QUEST_DATA_MODE = {"seasonal": "regular"}
ANY_MAP, MULTI_MAP, RAID_GROUP = "__any__", "__multi__", "__raid__"

UI_FONT, HEAD_FONT, MONO_FONT = theme.UI_FONT, theme.HEAD_FONT, theme.MONO_FONT


# --- Tags and boxes, drawn in code (list delegate and detail panel share them) ------
def tag_font() -> QFont:
    return theme.font(10, mono=True)


def tag_size(text: str, fm: QFontMetrics) -> QSize:
    return QSize(fm.horizontalAdvance(text) + 12, fm.height() + 6)


def paint_tag(p: QPainter, x: float, y: float, text: str, kind: str, font: QFont) -> int:
    """Square tag with its top-left corner at (x, y); returns its width."""
    _t, edge, fill, fg = TAG.get(kind, TAG[""])
    sz = tag_size(text, QFontMetrics(font))
    r = QRectF(x, y, sz.width(), sz.height())
    p.save()
    p.setRenderHint(QPainter.Antialiasing, False)
    if fill:
        p.fillRect(r, QColor(fill))
    if edge:
        p.setPen(QPen(QColor(edge), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(r.adjusted(0, 0, -1, -1))
    p.setPen(QColor(fg))
    p.setFont(font)
    p.drawText(r, Qt.AlignCenter, text)
    p.restore()
    return sz.width()


def tag_image(text: str, kind: str, dpr: float, gap: int = 6) -> QImage:
    """A tag as an image for the detail panel (a transparent gap on its right)."""
    f = tag_font()
    sz = tag_size(text, QFontMetrics(f))
    img = QImage(int((sz.width() + gap) * dpr), int(sz.height() * dpr), QImage.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    img.fill(Qt.transparent)
    p = QPainter(img)
    paint_tag(p, 0, 0, text, kind, f)
    p.end()
    return img


def box_image(state: str, dpr: float) -> QImage:
    """Objective box, 12px square: done = sage fill + check, active = sage border, else LINE_3."""
    w, h = 22, 18
    img = QImage(int(w * dpr), int(h * dpr), QImage.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    img.fill(Qt.transparent)
    p = QPainter(img)
    r = QRectF(0, 3, 12, 12)
    if state == "done":
        p.fillRect(r, QColor(ACCENT))
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(theme.ON_ACCENT), 1.5)
        p.setPen(pen)
        p.drawPolyline([QPointF(2.8, 9.2), QPointF(5.2, 11.6), QPointF(9.4, 6.6)])
    else:
        p.setPen(QPen(QColor(ACCENT if state == "active" else theme.LINE_3), 1))
        p.drawRect(r.adjusted(0, 0, -1, -1))
    p.end()
    return img


class QuestDelegate(QStyledItemDelegate):
    """Quest lists: group headers (Plex Mono label left, count right, LINE under it), 38px rows
    with a LINE_ROW separator, status cells drawn as tags, the raid pin as a 3px sage bar."""

    def __init__(self, tree: QTreeWidget, label_x: int):
        super().__init__(tree)
        self.tree = tree
        self.label_x = label_x            # group label lines up with the quest names
        self.mono = theme.font(11, mono=True)
        self.tagf = tag_font()
        self.tag_fm = QFontMetrics(self.tagf)

    @staticmethod
    def is_group(index) -> bool:
        return not index.parent().isValid() and index.data(Qt.UserRole + 1) is not None

    def sizeHint(self, option, index):
        s = super().sizeHint(option, index)
        if self.is_group(index):
            return QSize(s.width(), 34)
        st = index.data(STATUS_ROLE)
        if st is not None:
            w = tag_size(TAG.get(st, TAG[""])[0], self.tag_fm).width() + 14
            if index.data(EDIT_ROLE):
                w += self.tag_fm.horizontalAdvance("EDIT") + 8
            s.setWidth(w)
        return QSize(s.width(), 38)

    def paint(self, p: QPainter, option, index):
        r = option.rect
        if self.is_group(index):
            if option.state & QStyle.State_Selected:
                p.fillRect(r, QColor(theme.SURFACE_3))
            p.save()
            p.setFont(self.mono)
            p.setPen(QColor(MUTED))
            text_r = r.adjusted(self.label_x, 6, -28, 0)
            p.drawText(text_r, Qt.AlignVCenter | Qt.AlignLeft, str(index.data(Qt.DisplayRole) or "").upper())
            count = str(index.data(COUNT_ROLE) or "")
            p.drawText(text_r, Qt.AlignVCenter | Qt.AlignRight, count.upper())
            # collapse chevron, right edge
            cx, cy = r.right() - 16, r.center().y() + 3
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(DIM), 1.2))
            if self.tree.isExpanded(index):
                p.drawPolyline([QPointF(cx - 3.5, cy - 2), QPointF(cx, cy + 1.5), QPointF(cx + 3.5, cy - 2)])
            else:
                p.drawPolyline([QPointF(cx - 1.5, cy - 4), QPointF(cx + 2, cy - 0.5), QPointF(cx - 1.5, cy + 3)])
            p.restore()
            p.fillRect(r.left(), r.bottom(), r.width(), 1, QColor(LINE))
            return
        st = index.data(STATUS_ROLE)
        if st is not None:
            opt = QStyleOptionViewItem(option)
            self.initStyleOption(opt, index)
            opt.text = ""
            style = opt.widget.style() if opt.widget else QApplication.style()
            style.drawPrimitive(QStyle.PE_PanelItemViewItem, opt, p, opt.widget)
            text = TAG.get(st, TAG[""])[0]
            h = tag_size(text, self.tag_fm).height()
            x = r.left() + 6
            x += paint_tag(p, x, r.top() + (r.height() - h) // 2, text, st, self.tagf)
            if index.data(EDIT_ROLE):
                p.save()
                p.setFont(self.tagf)
                p.setPen(QColor(DIM))
                p.drawText(QRect(x + 8, r.top(), 60, r.height()), Qt.AlignVCenter | Qt.AlignLeft, "EDIT")
                p.restore()
        else:
            super().paint(p, option, index)
        if index.column() == 0 and index.data(PIN_ROLE):
            p.fillRect(r.left(), r.top(), 3, r.height(), QColor(ACCENT))
        p.fillRect(r.left(), r.bottom(), r.width(), 1, QColor(theme.LINE_ROW))


class QuestTree(QTreeWidget):
    """Flat quest list: no indentation, no branch arrows (a click on a group header folds it)."""

    def __init__(self, label_x: int = 10):
        super().__init__()
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setExpandsOnDoubleClick(False)
        self.setUniformRowHeights(False)
        self.setItemDelegate(QuestDelegate(self, label_x))
        self.itemClicked.connect(self._fold)

    def _fold(self, it: QTreeWidgetItem, _col: int):
        if it.parent() is None and it.data(0, Qt.UserRole + 1) is not None:
            it.setExpanded(not it.isExpanded())


class _LineHandle(QSplitterHandle):
    """Splitter handle drawn as the detail panel's 1px left border (the rest stays BG)."""

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(BG))
        p.fillRect(self.width() - 1, 0, 1, self.height(), QColor(LINE))
        p.end()


class LineSplitter(QSplitter):
    def createHandle(self):
        return _LineHandle(self.orientation(), self)


def load_config() -> dict:
    cfg = {"name": "", "level": 1, "faction": "", "mode": "regular",
           "manual": {m: {} for m in MODES}, "since": 0, "logs_dir": "", "friends": [],
           "view": 0, "kappa": False, "common_available": True, "group_by": 0, "filters": {},
           "raid": {m: [] for m in MODES}, "raid_only": False}
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    for m in MODES:
        cfg.setdefault("manual", {}).setdefault(m, {})
        cfg.setdefault("raid", {}).setdefault(m, [])
    cfg.setdefault("filters", {})
    return cfg


def fmt_date(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else "?"


def esc(s) -> str:
    return _html.escape(str(s or ""))


# --- A quest's maps -------------------------------------------------------------
def task_maps(t: qc.Task) -> list[dict]:
    """Main map + objective maps, without duplicates ({en, fr})."""
    out, seen = [], set()
    cand = ([t.map] if t.map else []) + [m for o in t.objectives for m in (o.get("maps") or [])]
    for m in cand:
        k = (m or {}).get("en")
        if k and k not in seen:
            seen.add(k)
            out.append(m)
    return out


def map_group(t: qc.Task) -> str:
    """Group-by-map key: the main map, otherwise the objectives' only map."""
    if t.map and t.map.get("en"):
        return t.map["en"]
    ms = task_maps(t)
    return ms[0]["en"] if len(ms) == 1 else (MULTI_MAP if ms else ANY_MAP)


class Downloader(QThread):
    progress = Signal(str)
    done = Signal(bool)

    def run(self):
        ok = setup_quests.download(log=self.progress.emit)
        self.done.emit(ok)


class GuideSignals(QObject):
    """Bridges between the download threads and the UI."""
    page = Signal(str, object)          # quest, partial guide (text + images not there yet)
    image = Signal(str, int, str)       # quest, image number, file path
    done = Signal(str, object, str)     # quest, full guide (or None), error
    prefetched = Signal(str)            # quest downloaded in the background


class GuideLoader:
    """Downloads the wiki guides.
    - fetch(): the clicked quest, right away and progressively (text, then each image).
    - prefetch(): background queue (active then available quests), 3 quests at a time,
      so the guides are already on disk when you click.
    Daemon threads: closing the app mid-download is fine."""

    PREFETCH_WORKERS = 3

    def __init__(self):
        self.sig = GuideSignals()
        self.busy: set[str] = set()      # quests being downloaded
        self._queue: list[tuple[str, str]] = []
        self._queued: set[str] = set()
        self._lock = threading.Lock()
        self._wake = threading.Event()
        for _ in range(self.PREFETCH_WORKERS):
            threading.Thread(target=self._prefetch_loop, daemon=True, name="guide-prefetch").start()

    def fetch(self, qid: str, wiki: str) -> bool:
        with self._lock:
            if qid in self.busy:
                return False
            self.busy.add(qid)
        threading.Thread(target=self._fetch, args=(qid, wiki), daemon=True, name="guide-fetch").start()
        return True

    def _fetch(self, qid: str, wiki: str):
        g, err = None, ""
        try:
            g = wiki_guides.fetch_guide(qid, wiki, on_page=lambda pg: self.sig.page.emit(qid, pg),
                                        on_image=lambda n, path: self.sig.image.emit(qid, n, path))
        except Exception as e:  # noqa: BLE001
            err = str(e)[:300]
        finally:
            with self._lock:
                self.busy.discard(qid)
        self.sig.done.emit(qid, g, err)

    def prefetch(self, items: list[tuple[str, str]]):
        with self._lock:
            for qid, wiki in items:
                if wiki and qid not in self._queued:
                    self._queued.add(qid)
                    self._queue.append((qid, wiki))
        self._wake.set()

    def _prefetch_loop(self):
        time.sleep(3)                    # let the app start up quietly
        fails = 0
        while True:
            self._wake.wait()
            with self._lock:
                if not self._queue:
                    self._wake.clear()
                    continue
                qid, wiki = self._queue.pop(0)
                if qid in self.busy:
                    continue
                self.busy.add(qid)
            try:
                if not wiki_guides.is_cached(qid):
                    wiki_guides.fetch_guide(qid, wiki)
                    self.sig.prefetched.emit(qid)
                    fails = 0
                    time.sleep(0.2)      # stay polite with the wiki
            except Exception:  # noqa: BLE001
                fails += 1
            finally:
                with self._lock:
                    self.busy.discard(qid)
            if fails >= 3:               # no network? try again later
                time.sleep(120)
                fails = 0


class DetailBrowser(QTextBrowser):
    """Quest detail panel. Draws the guide images ("guideimg:quest/n/width" links)
    at the panel's width, and redraws them when the panel is resized."""

    def __init__(self):
        super().__init__()
        self.qid = None
        self.paths: list[str] = []     # images of the displayed guide (index = number in the guide)
        self.img_w = 0
        self.on_link = None            # fn(browser, QUrl)
        self.on_rewidth = None         # fn(browser)
        self.btn_bar = None            # "Mark completed" / "Wiki guide" under the panel
        self.done_btn = None
        self.wiki_btn = None
        self._cache: dict[str, QImage] = {}
        self.document().setDocumentMargin(4)
        self.setOpenLinks(False)
        self.anchorClicked.connect(lambda u: self.on_link and self.on_link(self, u))
        self._rt = QTimer(self)
        self._rt.setSingleShot(True)
        self._rt.setInterval(200)
        self._rt.timeout.connect(self._rewidth)

    def target_width(self) -> int:
        return max(160, min(1100, self.viewport().width() - 44))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._rt.start()

    def _rewidth(self):
        if self.paths and abs(self.target_width() - self.img_w) > 24 and self.on_rewidth:
            self.on_rewidth(self)

    def _placeholder(self, w: int, h: int) -> QImage:
        """Placeholder frame saying "Loading picture…", at the image's size, until it arrives."""
        dpr = self.devicePixelRatioF()
        img = QImage(int(w * dpr), int(h * dpr), QImage.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        img.fill(QColor(PANEL2))
        p = QPainter(img)
        p.setPen(QColor(MUTED))
        p.setFont(theme.font(13))
        p.drawText(QRect(0, 0, w, h), Qt.AlignCenter, "Loading picture…")
        p.end()
        return img

    def loadResource(self, rtype, url):
        if url.scheme() in ("tctag", "tcbox"):     # status tags and objective boxes, drawn in code
            key = f"{url.toString()}@{self.devicePixelRatioF()}"
            if key not in self._cache:
                dpr = self.devicePixelRatioF()
                if url.scheme() == "tcbox":
                    self._cache[key] = box_image(url.path(), dpr)
                else:
                    kind, _sep, text = url.path().partition("/")
                    self._cache[key] = tag_image(text.replace("_", " "), kind, dpr)
            return self._cache[key]
        if url.scheme() != "guideimg":
            return super().loadResource(rtype, url)
        key = url.toString()
        if key not in self._cache:
            img = QImage()
            try:
                _qid, n, w, h, ready = url.path().split("/")
                if ready != "1":
                    img = self._placeholder(int(w), int(h))
                else:
                    # Decode straight at the displayed size (much faster than full size + downscale)
                    dpr = self.devicePixelRatioF()
                    tw = int(int(w) * dpr)
                    reader = QImageReader(self.paths[int(n)])
                    sz = reader.size()
                    if sz.width() > tw:
                        reader.setScaledSize(QSize(tw, max(1, round(sz.height() * tw / sz.width()))))
                    img = reader.read()
                    if not img.isNull():
                        if img.width() != tw:
                            img = img.scaledToWidth(tw, Qt.SmoothTransformation)
                        img.setDevicePixelRatio(dpr)
            except (ValueError, IndexError):
                pass
            if len(self._cache) > 40:
                self._cache.clear()
            self._cache[key] = img
        return self._cache[key]


class ZoomView(QGraphicsView):
    """Image view: wheel = zoom, drag = pan, double-click = fit."""

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))   # parent = the view, otherwise Python destroys the scene
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor(BG))
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)

    def wheelEvent(self, ev):
        f = 1.25 if ev.angleDelta().y() > 0 else 0.8
        z = self.transform().m11() * f
        if 0.05 < z < 12:
            self.scale(f, f)

    def mouseDoubleClickEvent(self, ev):
        self.fit()

    def fit(self):
        r = self.scene().sceneRect()
        if r.width() > 0:
            self.resetTransform()
            self.fitInView(r, Qt.KeepAspectRatio)


class ImageViewer(QDialog):
    """Guide image window. Can stay open next to the game if you want (non-modal).
    ←/→: previous/next image · wheel: zoom · double-click: fit · Esc: close."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"QDialog {{ background:{BG}; }}")
        self.images: list[tuple[str, str]] = []
        self.i = 0
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)
        self.view = ZoomView()
        v.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.prev_b = QPushButton("◀  Previous")
        self.prev_b.clicked.connect(lambda: self.show_image(self.i - 1))
        self.next_b = QPushButton("Next  ▶")
        self.next_b.clicked.connect(lambda: self.show_image(self.i + 1))
        self.caption = QLabel()
        self.caption.setWordWrap(True)
        self.caption.setTextFormat(Qt.PlainText)
        self.caption.setStyleSheet(f"font-size:15px; color:{TEXT};")
        self.count = label("", "hint")
        fit_b = QPushButton("Fit")
        fit_b.clicked.connect(self.view.fit)
        row.addWidget(self.prev_b)
        row.addWidget(self.caption, 1)
        row.addWidget(self.count)
        row.addWidget(fit_b)
        row.addWidget(self.next_b)
        v.addLayout(row)
        QShortcut(QKeySequence(Qt.Key_Left), self, activated=lambda: self.show_image(self.i - 1))
        QShortcut(QKeySequence(Qt.Key_Right), self, activated=lambda: self.show_image(self.i + 1))
        sc = (parent.screen() if parent else QGuiApplication.primaryScreen()).availableGeometry()
        self.resize(int(sc.width() * 0.8), int(sc.height() * 0.85))

    def show_images(self, title: str, images: list[tuple[str, str]], start: int = 0):
        self.setWindowTitle(f"{title}  ·  guide")
        self.images = images
        self.show()
        self.raise_()
        self.activateWindow()
        self.show_image(start)

    def show_image(self, i: int):
        if not self.images:
            return
        self.i = max(0, min(len(self.images) - 1, i))
        path, cap = self.images[self.i]
        sc = self.view.scene()
        sc.clear()
        it = sc.addPixmap(QPixmap(path))
        it.setTransformationMode(Qt.SmoothTransformation)
        sc.setSceneRect(it.boundingRect())
        self.caption.setText(cap or "")
        self.count.setText(f"{self.i + 1} / {len(self.images)}")
        self.prev_b.setEnabled(self.i > 0)
        self.next_b.setEnabled(self.i < len(self.images) - 1)
        QTimer.singleShot(0, self.view.fit)


# --- Small widgets -------------------------------------------------------------
def caps(text: str, obj: str = "caption", _spacing: float = 0) -> QLabel:
    """Small label in front of a control ("TRADER", "GROUP BY"): Plex Mono, uppercase."""
    lb = QLabel(text.upper())
    lb.setObjectName(obj)
    return lb


def label(text: str, obj: str = "") -> QLabel:
    lb = QLabel(text)
    if obj:
        lb.setObjectName(obj)
    return lb


def sep() -> QFrame:
    f = QFrame()
    f.setObjectName("sep")
    f.setFixedHeight(1)
    return f


def card() -> tuple[QFrame, QVBoxLayout]:
    c = QFrame()
    c.setObjectName("card")
    v = QVBoxLayout(c)
    v.setContentsMargins(20, 18, 20, 18)
    v.setSpacing(12)
    return c, v


class FlowLayout(QLayout):
    """Layout that wraps onto new lines (for the filter chips)."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, r):
        super().setGeometry(r)
        self._do(r, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, rect, test):
        x, y, lh, sp = rect.x(), rect.y(), 0, self.spacing()
        for it in self._items:
            w = it.sizeHint()
            nx = x + w.width() + sp
            if nx - sp > rect.right() + 1 and lh > 0:
                x, y, lh = rect.x(), y + lh + sp, 0
                nx = x + w.width() + sp
            if not test:
                it.setGeometry(QRect(QPoint(x, y), w))
            x, lh = nx, max(lh, w.height())
        return y + lh - rect.y()


class Segmented(QWidget):
    """Joined buttons, only one selected (e.g. PvP | PvE)."""
    changed = Signal(int)

    def __init__(self, items: list[str], index: int = 0):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for i, txt in enumerate(items):
            b = QPushButton(txt)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("pos", "only" if len(items) == 1 else "first" if i == 0
                          else "last" if i == len(items) - 1 else "mid")
            self.group.addButton(b, i)
            h.addWidget(b)
        self.setIndex(index)
        self.group.idClicked.connect(self.changed.emit)

    def index(self) -> int:
        return max(0, self.group.checkedId())

    def setIndex(self, i: int):
        b = self.group.button(i) or self.group.button(0)
        if b:
            b.setChecked(True)


class ChipBar(QWidget):
    """Row of clickable chips: "All" + one chip per trader / map, with the number of quests.
    Several chips can be picked; they are kept in the order they were picked."""
    changed = Signal()

    def __init__(self, title: str):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        t = caps(title)
        t.setFixedWidth(62)
        t.setContentsMargins(0, 7, 0, 0)
        h.addWidget(t, 0, Qt.AlignTop)
        self.box = QWidget()
        self.box.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.flow = FlowLayout(self.box, 6)
        h.addWidget(self.box, 1)
        self.group = QButtonGroup(self)
        self.group.setExclusive(False)
        self.group.idClicked.connect(self._clicked)
        self._keys: list[str] = []
        self._labels: dict[str, str] = {}
        self._sig = None
        self.values: list[str] = []
        self.added = False          # last click picked a chip (rather than removed one)

    def set_items(self, items: list[tuple[str, str, int]], total: int):
        known = {k for k, _l, _n in items}
        items = items + [(k, self._labels.get(k, k), 0) for k in self.values if k not in known]
        sig = (tuple(self.values), total, tuple(items))
        if sig == self._sig:
            return
        self._sig = sig
        for b in self.group.buttons():
            self.group.removeButton(b)
        while self.flow.count():
            it = self.flow.takeAt(0)
            wd = it.widget()
            if wd:
                wd.hide()
                wd.setParent(None)
                wd.deleteLater()
        self._keys = []
        self._labels.update({k: lab for k, lab, _n in items})
        for i, (k, lab, n) in enumerate([("", "All", total)] + items):
            b = QPushButton(f"{lab.upper()}  {n}")
            b.setObjectName("chip")
            b.setFixedHeight(28)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(k in self.values if k else not self.values)
            if k and len(self.values) > 1 and k in self.values:
                b.setToolTip(f"Shown in position {self.values.index(k) + 1}. Click again to remove it.")
            self.group.addButton(b, i)
            self.flow.addWidget(b)
            self._keys.append(k)
        self.box.updateGeometry()

    def _clicked(self, i: int):
        k = self._keys[i] if i < len(self._keys) else ""
        self.added = bool(k) and k not in self.values
        if not k:
            self.values = []                  # "All"
        elif k in self.values:
            self.values.remove(k)             # clicking a picked chip again removes it
        else:
            self.values.append(k)
        self._sig = None                      # redraw the checked states
        self.changed.emit()


class FilterBar(QWidget):
    """Search + Kappa + grouping + Trader / Map chips (several can be picked). Remembers its settings."""
    changed = Signal()

    def __init__(self, cfg: dict, key: str, extra: str = ""):
        super().__init__()
        self.cfg, self.key = cfg, key
        st = cfg["filters"].get(key) or {}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        # The search box goes in the page header (the page places it); the chips and options here
        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Search quests, traders, maps")
        self.search.setToolTip("Search quests, traders or maps (Ctrl+F)")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedSize(260, 34)
        self.search.addAction(theme.line_icon("search", MUTED, 14), QLineEdit.LeadingPosition)
        self.search.textChanged.connect(lambda _text: self.changed.emit())

        self.traders = ChipBar("Trader")
        self.traders.values = self._picked(st, "traders", "trader")
        self.traders.changed.connect(lambda: self._chip_clicked(self.traders, 0))
        v.addWidget(self.traders)
        self.maps = ChipBar("Map")
        self.maps.values = self._picked(st, "maps", "map")
        self.maps.changed.connect(lambda: self._chip_clicked(self.maps, 1))
        v.addWidget(self.maps)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addSpacing(72)                     # lines up with the chips
        self.kappa = QPushButton("KAPPA")
        self.kappa.setObjectName("chip")
        self.kappa.setCheckable(True)
        self.kappa.setFixedHeight(28)
        self.kappa.setCursor(Qt.PointingHandCursor)
        self.kappa.setChecked(bool(st.get("kappa")))
        self.kappa.setToolTip(
            "Quests needed for the Kappa container (the Collector quest), as listed by tarkov.dev.\n"
            "Since patch 1.1 Collector needs level 40, loyalty level 4 with every trader, Fence\n"
            "reputation 3 and only a few quest chains (Chemical, Sew it Good, The Tarkov Shooter,\n"
            "Shooter Born in Heaven): most side quests are no longer required.")
        self.kappa.toggled.connect(self._save)
        row.addWidget(self.kappa)
        vs = QFrame()
        vs.setObjectName("vsep")
        vs.setFixedSize(1, 28)
        row.addSpacing(6)
        row.addWidget(vs)
        row.addSpacing(6)
        row.addWidget(caps("Group by"))
        row.addSpacing(4)
        self.group = Segmented(["TRADER", "MAP"], int(st.get("group", 0)))
        self.group.changed.connect(self._save)
        row.addWidget(self.group)
        self.extra = None
        if extra:
            row.addSpacing(14)
            self.extra = QCheckBox(extra)
            self.extra.setChecked(bool(st.get("extra", True)))
            self.extra.toggled.connect(self._save)
            row.addWidget(self.extra)
        row.addStretch(1)
        self.opts = row                        # pages add their own options on the right
        v.addLayout(row)

    @staticmethod
    def _picked(st: dict, key: str, old_key: str) -> list[str]:
        vals = st.get(key)
        if not isinstance(vals, list):
            vals = [st[old_key]] if st.get(old_key) else []     # older versions: a single chip
        out = []
        for x in vals:
            x = qc.MAP_ALIASES.get(x, x) if isinstance(x, str) else ""   # "Night Factory" -> "Factory"
            if x and x not in out:
                out.append(x)
        return out

    def _chip_clicked(self, bar: ChipBar, group: int):
        # The filter picked first gives the group headers: pick Prapor then Customs and the list
        # stays grouped by trader (Customs only narrows it down), and the other way round.
        other = self.maps if bar is self.traders else self.traders
        if bar.added and not other.values:
            self.group.setIndex(group)
        elif not bar.values and other.values:
            self.group.setIndex(1 - group)    # the first filter was cleared: the other one leads
        self._save()

    def pick_rank(self, t: qc.Task, by_map: bool) -> int:
        """Inside a group: quests of the first picked map (or trader) first, then the next one..."""
        if by_map:
            vals = self.traders.values
            return vals.index(t.trader) if t.trader in vals else len(vals)
        vals = self.maps.values
        ms = {m["en"] for m in task_maps(t)}
        return min((i for i, k in enumerate(vals) if k in ms or (k == ANY_MAP and not ms)), default=len(vals))

    def _save(self, *_):
        self.cfg["filters"][self.key] = {
            "group": self.group.index(), "kappa": self.kappa.isChecked(),
            "extra": self.extra.isChecked() if self.extra else True,
            "traders": list(self.traders.values), "maps": list(self.maps.values)}
        self.changed.emit()

    def apply(self, pairs: list, lang: str) -> list:
        """Filters [(quest, x)] and updates the chips (counts based on the other filters)."""
        q = self.search.text().strip().lower()
        base = []
        for t, p in pairs:
            if self.kappa.isChecked() and not t.kappa:
                continue
            if q and q not in t.label(lang).lower() and q not in t.maps_label(lang).lower() \
                    and q not in t.trader_label(lang).lower():
                continue
            base.append((t, p, {m["en"] for m in task_maps(t)}))
        tr, mp = set(self.traders.values), set(self.maps.values)

        def ok_tr(t):
            return not tr or t.trader in tr

        def ok_mp(ms):
            if not mp:
                return True
            return bool(ms & mp) if ms else ANY_MAP in mp

        tcount, tlab = Counter(), {}
        mcount, mlab = Counter(), {ANY_MAP: "Anywhere"}
        for t, _p, ms in base:
            if ok_mp(ms):
                tcount[t.trader] += 1
                tlab[t.trader] = t.trader_label(lang)
            if ok_tr(t):
                for m in task_maps(t):
                    mcount[m["en"]] += 1
                    mlab[m["en"]] = m.get(lang) or m["en"]
                if not ms:
                    mcount[ANY_MAP] += 1
        n_tr = sum(1 for _t, _p, ms in base if ok_mp(ms))
        n_mp = sum(1 for t, _p, _ms in base if ok_tr(t))
        tkeys = sorted(set(tcount) | set(self.traders.values), key=qc.trader_sort_key)   # picked: keep its place
        self.traders.set_items([(k, tlab.get(k) or self.traders._labels.get(k, k), tcount[k]) for k in tkeys], n_tr)
        mk = sorted((k for k in mcount if k != ANY_MAP), key=lambda k: (-mcount[k], mlab[k]))
        if mcount[ANY_MAP]:
            mk.append(ANY_MAP)
        self.maps.set_items([(k, mlab[k], mcount[k]) for k in mk], n_mp)
        return [(t, p) for t, p, ms in base if ok_tr(t) and ok_mp(ms)]


# --- Main window ---------------------------------------------------------------
class Main(QWidget):
    PAGES = ["My quests", "Shared", "Squad", "Settings"]

    def __init__(self, parent=None, offer_download: bool = True):
        # parent=None: standalone window. Otherwise: the Quests tab of Tarkov Companion.
        super().__init__(parent)
        self.embedded = parent is not None
        self.on_go = None     # on_go(page): a page is requested (Tarkov Companion then shows its tab)
        self.on_stats = None  # on_stats(active, logs_text): called when the numbers change
        self._titles: list[QLabel] = []   # page titles (hidden in Tarkov Companion: the tab says it)
        self.setObjectName("root")
        self.setWindowTitle("Shared Quests")
        ico = os.path.join(RES, "icon.ico")
        if os.path.exists(ico):
            self.setWindowIcon(QIcon(ico))
        first_run = not os.path.exists(CONFIG)
        self.cfg = load_config()
        self.scanner = qc.LogScanner()
        self.events: list[qc.QuestEvent] = []
        self.tasks_by_mode: dict[str, dict[str, qc.Task]] = {}
        self.quests_meta = {}
        self.status: dict[str, str] = {}
        self.log_status: dict[str, tuple[str, float]] = {}
        self.my_code = ""
        self.friends: list[tuple[dict, qc.Shared]] = []
        self._loading = True
        self._sig = None
        self.guides: dict[str, dict] = {}          # wiki guides already loaded (quest id -> guide)
        self.guide_errors: dict[str, str] = {}
        self.partial_guides: dict[str, dict] = {}   # guides being downloaded (shown as they arrive)
        wiki_guides.drop_stale_guides()   # empty guides from older versions: download again
        self.loader = GuideLoader()
        self.loader.sig.page.connect(self._guide_page)
        self.loader.sig.image.connect(self._guide_image)
        self.loader.sig.done.connect(self._guide_done)
        self.loader.sig.prefetched.connect(self._guide_prefetched)
        self._rerender: set[str] = set()
        self._files_ok: set[str] = set()
        self._ratios: dict[str, float] = {}
        self._rerender_timer = QTimer(self)
        self._rerender_timer.setSingleShot(True)
        self._rerender_timer.setInterval(80)
        self._rerender_timer.timeout.connect(self._do_rerender)
        self._viewer = None

        # First launch: pick the mode (PvP / seasonal / PvE) most present in the logs
        if first_run:
            ev = self.scanner.scan(self.logs_dirs())
            modes = Counter(e.mode for e in ev if e.mode in MODES)
            if modes:
                self.cfg["mode"] = modes.most_common(1)[0][0]

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.sidebar = self._sidebar()
        lay.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._page_mine())
        self.stack.addWidget(self._page_common())
        self.stack.addWidget(self._page_friends())
        self.stack.addWidget(self._page_settings())
        lay.addWidget(self.stack, 1)
        self.go(0)

        if not self.embedded:   # Tarkov Companion has its own Ctrl+1…5
            for i in range(4):
                QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, activated=lambda i=i: self.go(i))
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)

        self.load_quests()
        self.load_friends()
        self._loading = False
        self.refresh_logs(force=True)
        if first_run:
            self.save_config()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_logs)
        self.timer.start(10_000)
        if not self.embedded:
            self.resize(1320, 840)
        if offer_download and not self.tasks_by_mode:
            QTimer.singleShot(300, self.offer_download)

    # ------------------------------------------------------------ sidebar
    def _sidebar(self):
        sb = QFrame()
        sb.setObjectName("sidebar")
        sb.setFixedWidth(236)
        v = QVBoxLayout(sb)
        v.setContentsMargins(0, 22, 0, 16)
        v.setSpacing(0)

        logo = QHBoxLayout()
        logo.setContentsMargins(20, 0, 20, 0)
        logo.setSpacing(6)
        logo.addWidget(label("SHARED", "logo1"))
        logo.addWidget(label("QUESTS", "logo2"))
        logo.addStretch(1)
        v.addLayout(logo)
        tg = label("Tarkov squad quest tracker", "tagline")
        tg.setContentsMargins(21, 0, 20, 0)
        v.addWidget(tg)
        v.addSpacing(22)

        box = QVBoxLayout()
        box.setContentsMargins(20, 0, 20, 0)
        box.setSpacing(6)
        box.addWidget(caps("Game mode"))
        self.mode_seg = Segmented([MODE_SHORT[m] for m in MODES], MODES.index(self.cfg["mode"])
                                  if self.cfg["mode"] in MODES else 0)
        for m, b in zip(MODES, self.mode_seg.group.buttons()):
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setStyleSheet("padding:6px 4px;")   # 3 buttons across the sidebar width
            b.setToolTip(MODE_LABEL[m])
        self.mode_seg.changed.connect(self._mode_changed)
        box.addWidget(self.mode_seg)
        v.addLayout(box)
        v.addSpacing(20)

        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for i, name in enumerate(self.PAGES):
            b = QPushButton(name)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(f"Ctrl+{i + 1}")
            self.nav.addButton(b, i)
            v.addWidget(b)
        self.nav.idClicked.connect(self.go)
        v.addStretch(1)

        # Number of active quests
        stats = QVBoxLayout()
        stats.setContentsMargins(20, 0, 20, 0)
        stats.setSpacing(0)
        self.active_lbl = label("0", "statnum")
        stats.addWidget(self.active_lbl)
        stats.addWidget(caps("Active quests", "statlbl", 1.2))
        v.addLayout(stats)
        v.addSpacing(16)
        v.addWidget(sep())
        v.addSpacing(12)
        self.logs_lbl = label("", "hint")         # logs state, in words (standalone window only)
        self.logs_lbl.setContentsMargins(20, 0, 20, 0)
        self.logs_lbl.setWordWrap(True)
        v.addWidget(self.logs_lbl)
        return sb

    def go(self, i: int):
        if self.on_go:
            self.on_go(i)
        self.stack.setCurrentIndex(i)
        b = self.nav.button(i)
        if b:
            b.setChecked(True)

    def _focus_search(self):
        fb = {0: self.mine_fb, 1: self.common_fb}.get(self.stack.currentIndex())
        if fb is None:
            self.go(0)
            fb = self.mine_fb
        fb.search.setFocus()
        fb.search.selectAll()

    # --------------------------------------------------------------- pages
    def _page(self, title: str, sub_attr: str, bleed: bool = False):
        """Page: Plex Mono caption above a 26px title (the caption is the page's "sub" label),
        then the page's content. bleed=True: the caller adds a full-width list under the header."""
        w = QWidget()
        w.setObjectName("page")
        outer = QVBoxLayout(w)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        top = QWidget()
        top.setObjectName("pagetop")
        v = QVBoxLayout(top)
        v.setContentsMargins(28, 22, 28, 14 if bleed else 20)
        v.setSpacing(14)
        head = QHBoxLayout()
        head.setSpacing(16)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        sub = label("", "pagecaption")
        setattr(self, sub_attr, sub)
        titles.addWidget(sub)
        h1 = label(title, "h1")
        self._titles.append(h1)
        titles.addWidget(h1)
        head.addLayout(titles)
        head.addStretch(1)
        v.addLayout(head)
        outer.addWidget(top, 0 if bleed else 1)
        w.outer = outer
        return w, v

    def _quest_tree(self, headers, map_col: int = 1, checks: bool = False):
        tr = QuestTree(label_x=30 if checks else 10)
        tr.setHeaderLabels([h.upper() for h in headers])
        tr.setAlternatingRowColors(False)
        tr.header().setStretchLastSection(False)
        tr.header().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        tr.setTextElideMode(Qt.ElideRight)
        if checks:   # first header label over the quest names (after the tick box)
            tr.header().setStyleSheet("QHeaderView::section:first { padding-left:29px; }")
        self._cols(tr, map_col)
        return tr

    def _cols(self, tr: QTreeWidget, map_col: int):
        """Wide Quest column, stretchy Map/Trader column (text elided "…"), the rest fitted to content."""
        hd = tr.header()
        for i in range(tr.columnCount()):
            hd.setSectionResizeMode(i, QHeaderView.Stretch if i in (0, map_col) else QHeaderView.ResizeToContents)

    def _detail(self, placeholder: str) -> QTextBrowser:
        d = DetailBrowser()
        d.setObjectName("detail")
        d.on_link = self._detail_link
        d.on_rewidth = lambda b: b.qid and self.render_detail(b.qid, b)
        d.setPlaceholderText(placeholder)
        d.setMinimumWidth(300)
        return d

    def _detail_panel(self, browser: DetailBrowser, mark_done: bool) -> QFrame:
        """Detail panel (SURFACE): the quest text, then "Mark completed" / "Wiki guide" at the bottom."""
        panel = QFrame()
        panel.setObjectName("detailpanel")
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(0)
        pv.addWidget(browser, 1)
        bar = QWidget()
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(26, 12, 26, 22)
        bl.setSpacing(8)
        if mark_done:
            b = QPushButton("Mark completed")
            b.setObjectName("primary")
            b.setFixedHeight(36)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip("Mark completed (and its prerequisites): a manual correction, like the right-click menu")
            b.clicked.connect(lambda: browser.qid and self.set_manual(browser.qid, qc.MANUAL_DONE))
            bl.addWidget(b)
            browser.done_btn = b
        b = QPushButton("Wiki guide")
        b.setObjectName("secondary")
        b.setFixedHeight(36)
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip("Open this quest on the wiki")
        b.clicked.connect(lambda: self._open_wiki(browser.qid))
        bl.addWidget(b)
        bl.addStretch(1)
        browser.wiki_btn = b
        browser.btn_bar = bar
        bar.hide()                       # shown with a quest
        pv.addWidget(bar)
        panel.setMinimumWidth(300)
        return panel

    def _open_wiki(self, qid):
        t = self.tasks.get(qid) if qid else None
        if t and t.wiki:
            QDesktopServices.openUrl(QUrl(t.wiki))

    def _splitter(self, a, b):
        sp = LineSplitter(Qt.Horizontal)
        sp.setHandleWidth(5)
        sp.setChildrenCollapsible(False)
        sp.addWidget(a)
        sp.addWidget(b)
        sp.setStretchFactor(0, 1)
        sp.setStretchFactor(1, 0)
        sp.setSizes([10_000, 400])   # detail panel: 400px to start with, drag to widen
        return sp

    def _list_area(self, page: QWidget, tree: QTreeWidget, panel: QFrame, hint: str = ""):
        """Full-width list + detail panel under the page header, with a LINE on top."""
        line = sep()
        page.outer.addWidget(line)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(0)
        lv.addWidget(tree, 1)
        if hint:
            h = label(hint, "footnote")
            h.setWordWrap(True)
            h.setContentsMargins(28, 8, 28, 10)
            lv.addWidget(h)
        page.outer.addWidget(self._splitter(left, panel), 1)

    def _page_mine(self):
        w, v = self._page("My quests", "mine_sub", bleed=True)
        head = v.itemAt(0).layout()
        self.mine_fb = FilterBar(self.cfg, "mine")
        if not self.cfg["filters"].get("mine"):   # carry over the v0.1 settings
            self.mine_fb.kappa.setChecked(bool(self.cfg.get("kappa")))
        self.mine_fb.changed.connect(self._filters_changed)
        head.addWidget(self.mine_fb.search, 0, Qt.AlignBottom)
        self.raid_only = QCheckBox("This raid only")
        self.raid_only.setChecked(bool(self.cfg.get("raid_only")))
        self.raid_only.setToolTip("Hide everything except the quests you ticked for this raid")
        self.raid_only.toggled.connect(self._raid_only_changed)
        self.mine_fb.opts.addWidget(self.raid_only)
        self.mine_fb.opts.addSpacing(10)
        self.raid_clear = QPushButton("Clear raid")
        self.raid_clear.setObjectName("secondary")
        self.raid_clear.setFixedHeight(28)
        self.raid_clear.setStyleSheet("padding:0 12px;")
        self.raid_clear.setToolTip("Untick every quest of this raid")
        self.raid_clear.clicked.connect(self.clear_raid)
        self.mine_fb.opts.addWidget(self.raid_clear)
        v.addWidget(self.mine_fb)
        self.mine_tree = self._quest_tree(["Quest", "Map", "Lvl", "Status"], map_col=1, checks=True)
        self.mine_tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.mine_tree.customContextMenuRequested.connect(self._mine_menu)
        self.mine_tree.currentItemChanged.connect(lambda cur, _p: self.show_detail(cur, self.mine_detail))
        self.mine_tree.itemChanged.connect(self._mine_item_changed)
        self._filling = False
        self.mine_detail = self._detail("Select a quest to see its objectives.\n\n"
                                        "Tick a quest to add it to this raid.\n"
                                        "Right-click a quest to mark it completed, active or to do.")
        self._list_area(w, self.mine_tree, self._detail_panel(self.mine_detail, mark_done=True),
                        "Tick a quest (or press Space) to add it to this raid: it gets a sage bar and is pinned "
                        "at the top.   Right-click to correct a status.   EDIT = your manual correction.")
        return w

    def _page_common(self):
        w, v = self._page("Shared", "common_sub", bleed=True)
        head = v.itemAt(0).layout()
        self.common_summary = label("", "banner")
        self.common_summary.setWordWrap(True)
        v.addWidget(self.common_summary)
        self.common_fb = FilterBar(self.cfg, "common", extra="Include quests not started yet")
        if not self.cfg["filters"].get("common"):
            self.common_fb.extra.setChecked(bool(self.cfg.get("common_available", True)))
            self.common_fb.group.setIndex(int(self.cfg.get("group_by", 0)))
        self.common_fb.changed.connect(self._filters_changed)
        head.addWidget(self.common_fb.search, 0, Qt.AlignBottom)
        v.addWidget(self.common_fb)
        self.common_tree = self._quest_tree(["Quest", "Map", "Me"])
        self.common_tree.currentItemChanged.connect(lambda cur, _p: self.show_detail(cur, self.common_detail))
        self.common_detail = self._detail("Select a quest to see its objectives and everyone's status.")
        self._list_area(w, self.common_tree, self._detail_panel(self.common_detail, mark_done=False))
        return w

    def _page_friends(self):
        w, v = self._page("Squad", "friends_sub")
        row = QHBoxLayout()
        row.setSpacing(14)

        c, cv = card()
        cv.addWidget(caps("Step 1"))
        cv.addWidget(label("Send your code", "h2"))
        hint = label("It only contains your name and your quest progress. "
                     "Paste it in Discord; your friend does the same.", "hint")
        hint.setWordWrap(True)
        cv.addWidget(hint)
        r = QHBoxLayout()
        r.addWidget(label("Your name", "hint"))
        self.name_ed = QLineEdit(self.cfg.get("name", ""))
        self.name_ed.setPlaceholderText("Nickname your friends will see")
        self.name_ed.editingFinished.connect(self._profile_changed)
        r.addWidget(self.name_ed, 1)
        cv.addLayout(r)
        self.code_box = QPlainTextEdit()
        self.code_box.setReadOnly(True)
        self.code_box.setFixedHeight(76)
        self.code_box.setObjectName("code")
        cv.addWidget(self.code_box)
        r = QHBoxLayout()
        b = QPushButton("Copy my code")
        b.setObjectName("primary")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(self.copy_code)
        r.addWidget(b)
        b = QPushButton("Save to file…")
        b.clicked.connect(self.save_code_file)
        r.addWidget(b)
        r.addSpacing(8)
        self.copied_lbl = label("", "hint")
        r.addWidget(self.copied_lbl, 1)
        cv.addLayout(r)
        cv.addStretch(1)
        row.addWidget(c, 1)

        c, cv = card()
        cv.addWidget(caps("Step 2"))
        cv.addWidget(label("Add a friend's code", "h2"))
        hint = label("Paste the code you received. Adding the same friend again updates them.", "hint")
        hint.setWordWrap(True)
        cv.addWidget(hint)
        self.paste_box = QPlainTextEdit()
        self.paste_box.setPlaceholderText("TQ2.…")
        self.paste_box.setFixedHeight(76)
        self.paste_box.setObjectName("code")
        cv.addWidget(self.paste_box)
        r = QHBoxLayout()
        b = QPushButton("Add / update")
        b.setObjectName("primary")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(self.add_friend_from_box)
        r.addWidget(b)
        b = QPushButton("Open a file…")
        b.clicked.connect(self.add_friend_from_file)
        r.addWidget(b)
        r.addStretch(1)
        cv.addLayout(r)
        cv.addStretch(1)
        row.addWidget(c, 1)
        v.addLayout(row)

        head = QHBoxLayout()
        head.addWidget(label("Your squad", "h2"))
        head.addSpacing(10)
        head.addWidget(label("Checked friends are compared in “Shared”", "hint"), 0, Qt.AlignBottom)
        head.addStretch(1)
        b = QPushButton("Remove selected")
        b.clicked.connect(self.remove_friend)
        head.addWidget(b)
        v.addSpacing(6)
        v.addLayout(head)
        self.friends_tree = QTreeWidget()
        self.friends_tree.setObjectName("squad")
        self.friends_tree.setHeaderLabels(["FRIEND", "MODE", "ACTIVE", "READY", "DONE", "CODE FROM"])
        self.friends_tree.setRootIsDecorated(False)
        self.friends_tree.setAlternatingRowColors(False)
        self.friends_tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for i in range(1, 6):
            self.friends_tree.header().setSectionResizeMode(i, QHeaderView.ResizeToContents)
        self.friends_tree.header().setStretchLastSection(False)
        self.friends_tree.header().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.friends_tree.itemChanged.connect(self._friend_toggled)
        v.addWidget(self.friends_tree, 1)
        return w

    def _page_settings(self):
        w, v = self._page("Settings", "settings_sub")
        c, cv = card()
        cv.addWidget(label("Game logs", "h2"))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(10)
        g.addWidget(label("Tarkov Logs folder"), 0, 0)
        self.logs_ed = QLineEdit(self.cfg.get("logs_dir", ""))
        self.logs_ed.setPlaceholderText("Automatic detection")
        self.logs_ed.editingFinished.connect(self._logs_dir_changed)
        g.addWidget(self.logs_ed, 0, 1)
        b = QPushButton("Browse…")
        b.clicked.connect(self._browse_logs)
        g.addWidget(b, 0, 2)
        self.logs_info = label("", "hint")
        self.logs_info.setWordWrap(True)
        g.addWidget(self.logs_info, 1, 1, 1, 2)
        self.since_cb = QCheckBox("Ignore logs from before")
        self.since_cb.setChecked(bool(self.cfg.get("since")))
        g.addWidget(label("Last wipe"), 2, 0)
        self.since_de = QDateEdit()
        self.since_de.setCalendarPopup(True)
        self.since_de.setDisplayFormat("yyyy-MM-dd")
        s = self.cfg.get("since") or time.time()
        self.since_de.setDate(QDate.fromString(datetime.fromtimestamp(s).strftime("%Y-%m-%d"), "yyyy-MM-dd"))
        self.since_de.setEnabled(self.since_cb.isChecked())
        self.since_cb.toggled.connect(self._since_changed)
        self.since_de.dateChanged.connect(self._since_changed)
        self.since_de.setMinimumWidth(150)
        r = QHBoxLayout()
        r.setSpacing(10)
        r.addWidget(self.since_cb)
        r.addWidget(self.since_de)
        r.addStretch(1)
        g.addLayout(r, 2, 1)
        b = QPushButton("Re-read logs now")
        b.clicked.connect(lambda: self.refresh_logs(force=True))
        g.addWidget(b, 3, 1, Qt.AlignLeft)
        g.setColumnStretch(1, 1)
        g.setColumnMinimumWidth(0, 220)
        cv.addLayout(g)
        v.addWidget(c)

        c, cv = card()
        cv.addWidget(label("Quest data", "h2"))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(10)
        g.addWidget(label("Quest list"), 0, 0)
        self.data_info = label("")
        g.addWidget(self.data_info, 0, 1)
        self.dl_btn = QPushButton("Update from tarkov.dev")
        self.dl_btn.setObjectName("primary")
        self.dl_btn.clicked.connect(self.download_quests)
        g.addWidget(self.dl_btn, 0, 2)
        b = QPushButton("Clear all my manual corrections")
        b.clicked.connect(self.clear_manual)
        g.addWidget(b, 1, 1, Qt.AlignLeft)
        g.setColumnStretch(1, 1)
        g.setColumnMinimumWidth(0, 220)
        cv.addLayout(g)
        self.dl_log = label("", "hint")
        self.dl_log.setWordWrap(True)
        cv.addWidget(self.dl_log)
        v.addWidget(c)

        c, cv = card()
        cv.addWidget(label("Privacy", "h2"))
        note = label(
            "The app only reads Tarkov's log files (read-only), never touches the game or its memory, "
            "and only goes online to download public data: the quest list (when you click “Update”) and the "
            "wiki guide pictures of your active and available quests (fetched once in the background, then "
            "kept offline). Nothing about you is sent: sharing only happens through "
            "the code you copy.\n\nLimitation: Tarkov only records quests started, completed or failed during "
            "sessions whose logs are still on your PC. Older quests are inferred from prerequisites; fix the "
            "rest with a right-click in “My quests”.", "hint")
        note.setWordWrap(True)
        cv.addWidget(note)
        v.addWidget(c)
        v.addStretch(1)
        self.settings_footer = label(f"Shared Quests v{VERSION}   ·   Ctrl+1…4 to switch pages   ·   "
                                     "Ctrl+F to search", "hint")
        v.addWidget(self.settings_footer, 0, Qt.AlignRight)
        return w

    # ------------------------------------------------------------- data
    @property
    def mode(self) -> str:
        return MODES[self.mode_seg.index()]

    @property
    def lang(self) -> str:
        return "en"

    @property
    def tasks(self) -> dict[str, qc.Task]:
        return (self.tasks_by_mode.get(QUEST_DATA_MODE.get(self.mode, self.mode))
                or self.tasks_by_mode.get("regular") or {})

    @property
    def manual(self) -> dict:
        return self.cfg["manual"].setdefault(self.mode, {})

    @property
    def raid(self) -> list:
        """Quests ticked for the current raid (per game mode, in the order they were ticked)."""
        return self.cfg["raid"].setdefault(self.mode, [])

    def faction(self) -> str:
        """USEC / BEAR inferred from faction quests seen in the logs (otherwise the old setting, otherwise none)."""
        for qid in self.log_status:
            t = self.tasks.get(qid)
            if t and (t.faction or "").upper() in ("USEC", "BEAR"):
                return t.faction.upper()
        return self.cfg.get("faction") or ""

    def save_config(self):
        try:
            with open(CONFIG + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=1)
            os.replace(CONFIG + ".tmp", CONFIG)
        except OSError:
            pass

    def load_quests(self):
        self.tasks_by_mode = {}
        try:
            with open(QUESTS_FILE, encoding="utf-8") as f:
                data = json.load(f)
            for mode, lst in (data.get("modes") or {}).items():
                self.tasks_by_mode[mode] = qc.load_tasks(lst)
            self.quests_meta = data
        except (OSError, ValueError):
            self.quests_meta = {}
        if self.tasks_by_mode:
            n = len(self.tasks)
            self.data_info.setText(f"{n} quests ({MODE_LABEL.get(self.mode)}), downloaded on "
                                   f"{fmt_date(self.quests_meta.get('fetched', 0))}")
        else:
            self.data_info.setText("Not downloaded yet")

    def logs_dirs(self) -> list[str]:
        return qc.find_logs_dirs([self.cfg.get("logs_dir", "")])

    def refresh_logs(self, force: bool = False):
        dirs = self.logs_dirs()
        self.events = self.scanner.scan(dirs)
        sig = (len(self.events), self.events[-1].ts if self.events else 0)
        if dirs:
            old = f", oldest event: {fmt_date(self.scanner.oldest)}" if self.scanner.oldest else ""
            self.logs_info.setText(f"Found: {'; '.join(dirs)}. {self.scanner.files_read} notification "
                                   f"files, {len(self.events)} quest events{old}.")
        else:
            self.logs_info.setText("Logs folder not found. Set it with “Browse…” "
                                   "(e.g. C:\\Battlestate Games\\EFT\\Logs).")
        if force or sig != self._sig:
            self._sig = sig
            self.recompute()

    def recompute(self):
        if self._loading:
            return
        since = self.cfg.get("since") or 0
        self.log_status = qc.latest_from_events(self.events, self.mode, since)
        fac = self.faction()
        # No level to enter anymore: a quest is "ready" as soon as its prerequisites are done.
        self.status = qc.compute_statuses(self.tasks, self.log_status, self.manual, level=99, faction=fac)
        self.my_code = qc.encode_code(self.cfg.get("name") or "Me", 0, fac,
                                      self.mode, self.status) if self.tasks else ""
        self.code_box.setPlainText(self.my_code or "(download the quest list in Settings first)")
        if self.tasks:   # a completed (or failed) quest leaves the raid list on its own
            keep = [q for q in self.raid if q in self.tasks and self.status.get(q) not in (qc.DONE, qc.FAILED)]
            if keep != self.raid:
                self.raid[:] = keep
                self.save_config()
        self.active_lbl.setText(str(sum(1 for s in self.status.values() if s == qc.ACTIVE)))
        n_logs = len(self.log_status)
        state = "ok" if n_logs else ("empty" if self.events else "missing")
        m = MODE_LABEL.get(self.mode)
        txt = (f"{n_logs} quests read from {m} logs" if n_logs else
               f"No {m} quests in your logs yet" if self.events else "Tarkov logs not found")
        self.logs_text, self.logs_state = txt, state
        self.logs_lbl.setText(txt)
        self.logs_lbl.setStyleSheet(f"color:{WARN}" if state == "missing" else "")
        if self.on_stats:
            self.on_stats(int(self.active_lbl.text()), txt, state)
        self.fill_mine()
        self.fill_common()
        self._queue_prefetch()

    # ------------------------------------------------------- My quests
    def _status_item(self, item: QTreeWidgetItem, col: int, st: str, manual: bool = False):
        """Status cell: drawn as a tag by QuestDelegate (EDIT next to it = corrected by hand)."""
        item.setText(col, "")
        item.setData(col, STATUS_ROLE, st or "")
        item.setData(col, EDIT_ROLE, bool(manual))
        item.setToolTip(col, qc.STATUS_LABEL.get(st, "Not active or ready")
                        + ("  (corrected by hand)" if manual else ""))

    def _group_item(self, tree, key: str, title: str, count: str, collapsed: set) -> QTreeWidgetItem:
        # Drawn by QuestDelegate: Plex Mono label on the left, count on the right
        g = QTreeWidgetItem([title])
        g.setData(0, COUNT_ROLE, count)
        g.setToolTip(0, f"{title}  ·  {count}   (click to fold)")
        g.setData(0, Qt.UserRole, None)
        g.setData(0, Qt.UserRole + 1, key)
        tree.addTopLevelItem(g)
        g.setFirstColumnSpanned(True)
        g.setExpanded(key not in collapsed)
        return g

    def _collapsed(self, tree) -> set:
        out = set()
        for i in range(tree.topLevelItemCount()):
            it = tree.topLevelItem(i)
            if not it.isExpanded():
                out.add(it.data(0, Qt.UserRole + 1))
        return out

    def _group_label(self, key: str, t: qc.Task, by_map: bool, lang: str) -> str:
        if not by_map:
            return t.trader_label(lang)
        if key == ANY_MAP:
            return "Anywhere"
        if key == MULTI_MAP:
            return "Several maps"
        for m in task_maps(t):
            if m["en"] == key:
                return m.get(lang) or key
        return key

    def _group(self, pairs, by_map: bool, lang: str, fb: "FilterBar"):
        """[(key, label, [(quest, x)])]. Picked maps (or traders) give one group each, in the
        order they were picked; a quest on two picked maps is listed under both."""
        picked = fb.maps.values if by_map else fb.traders.values
        groups: dict[str, list] = {}
        labels: dict[str, str] = {}
        for t, p in pairs:
            if by_map and picked:
                ms = {m["en"] for m in task_maps(t)}
                keys = [k for k in picked if k in ms or (k == ANY_MAP and not ms)] or [map_group(t)]
            else:
                keys = [map_group(t) if by_map else t.trader]
            for key in keys:
                labels.setdefault(key, self._group_label(key, t, by_map, lang))
                groups.setdefault(key, []).append((t, p))
        if picked:
            bar = fb.maps if by_map else fb.traders
            for k in picked:      # a picked trader / map with no quest left still shows its header
                if k not in groups:
                    groups[k] = []
                    labels[k] = "Anywhere" if k == ANY_MAP else bar._labels.get(k, k)
            keys = list(picked) + [k for k in groups if k not in picked]
        elif by_map:
            keys = sorted(groups, key=lambda k: (k in (ANY_MAP, MULTI_MAP), k == ANY_MAP,
                                                 -len(groups[k]), labels[k]))
        else:
            keys = sorted(groups, key=qc.trader_sort_key)
        return [(k, labels[k], groups[k]) for k in keys]

    def _mine_row(self, t: qc.Task, st: str, by_map: bool, lang: str, raid: set) -> QTreeWidgetItem:
        # Status as a tag (EDIT next to it = status corrected by hand); raid pin = sage bar on the left
        second = t.trader_label(lang) if by_map else t.maps_label(lang)
        manual = t.id in self.manual
        it = QTreeWidgetItem([t.label(lang), second, str(t.min_level or ""), ""])
        it.setData(0, Qt.UserRole, t.id)
        it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
        on = t.id in raid
        it.setCheckState(0, Qt.Checked if on else Qt.Unchecked)
        it.setToolTip(0, t.label(lang) + ("\nStatus corrected by hand" if manual else "")
                      + ("\nUntick to remove it from this raid" if on else "\nTick to add it to this raid"))
        it.setToolTip(1, t.maps_label(lang))
        it.setForeground(0, QBrush(QColor(NAME_COLOR.get(st, TEXT))))
        if st == qc.DONE:
            f = it.font(0)
            f.setStrikeOut(True)
            it.setFont(0, f)
        it.setForeground(1, QBrush(QColor(MUTED)))
        it.setForeground(2, QBrush(QColor(MUTED)))
        it.setFont(2, theme.font(12, mono=True))
        it.setData(0, PIN_ROLE, on)        # raid quest: sage bar wherever it appears
        self._status_item(it, 3, st, manual)
        return it

    def fill_mine(self):
        tree = self.mine_tree
        collapsed = self._collapsed(tree)
        cur_it = tree.currentItem()
        cur = cur_it.data(0, Qt.UserRole) if cur_it else None
        cur_g = cur_it.parent().data(0, Qt.UserRole + 1) if cur_it and cur_it.parent() else None
        scroll = tree.verticalScrollBar().value()
        self._filling = True
        tree.clear()
        if not self.tasks:
            self._filling = False
            self.mine_sub.setText("")
            self._show_empty(self.mine_detail, "No quest list yet",
                             "Go to <b>Settings</b> and click “Update from tarkov.dev”.")
            return
        fb = self.mine_fb
        lang = self.lang
        pairs = [(t, self.status.get(t.id, qc.LOCKED)) for t in self.tasks.values()]
        pairs = [(t, s) for t, s in pairs if s == qc.ACTIVE]          # only the active quests
        rows = fb.apply(pairs, lang)
        by_map = fb.group.index() == 1
        tree.setHeaderLabels(["QUEST", "TRADER" if by_map else "MAP", "LVL", "STATUS"])
        order = {qc.ACTIVE: 0, qc.AVAILABLE: 1, qc.FAILED: 2, qc.LOCKED: 3, qc.DONE: 4}
        raid_ids = [q for q in self.raid if q in self.tasks]
        raid = set(raid_ids)
        sel, sel_any = None, None

        def add(g, key, t, st):
            nonlocal sel, sel_any
            it = self._mine_row(t, st, by_map, lang, raid)
            g.addChild(it)
            if t.id == cur:
                sel_any = sel_any or it
                if key == cur_g:
                    sel = it

        # "This raid": always at the top, whatever the filters
        n = len(raid_ids)
        g = self._group_item(tree, RAID_GROUP, "This raid",
                             str(n) if n else "tick quests below to plan your raid", collapsed)
        for qid in raid_ids:
            add(g, RAID_GROUP, self.tasks[qid], self.status.get(qid, qc.LOCKED))
        if not self.raid_only.isChecked():
            for key, lab, lst in self._group(rows, by_map, lang, fb):
                na = sum(1 for _t, s in lst if s == qc.ACTIVE)
                g = self._group_item(tree, key, lab, str(na), collapsed)
                for t, st in sorted(lst, key=lambda x: (order.get(x[1], 9), fb.pick_rank(x[0], by_map),
                                                        x[0].min_level, x[0].label(lang))):
                    add(g, key, t, st)
        self._filling = False
        shown = n if self.raid_only.isChecked() else len(rows)
        cap = [MODE_LABEL.get(self.mode, ""), self.faction(), f"{shown} shown"]
        self.mine_sub.setText("  ·  ".join(c for c in cap if c).upper())
        self.raid_clear.setEnabled(bool(n))
        tree.verticalScrollBar().setValue(scroll)
        if sel or sel_any:
            tree.setCurrentItem(sel or sel_any)
        elif n == 0 and not rows:
            self._show_empty(self.mine_detail, "Nothing here", "No quests match these filters.")

    # ------------------------------------------------------- This raid
    def _mine_item_changed(self, it: QTreeWidgetItem, col: int):
        qid = it.data(0, Qt.UserRole)
        if self._filling or col != 0 or not qid:
            return
        on = it.checkState(0) == Qt.Checked
        if on != (qid in self.raid):
            # rebuild the list after the signal (the ticked item is deleted by fill_mine)
            QTimer.singleShot(0, lambda: self.set_raid(qid, on))

    def set_raid(self, qid: str, on: bool):
        r = self.raid
        if on and qid not in r:
            r.append(qid)
        elif not on and qid in r:
            r.remove(qid)
        self.save_config()
        self.fill_mine()

    def clear_raid(self):
        self.raid.clear()
        self.save_config()
        self.fill_mine()

    def _raid_only_changed(self, on: bool):
        self.cfg["raid_only"] = bool(on)
        self.save_config()
        self.fill_mine()

    def _mine_menu(self, pos):
        it = self.mine_tree.itemAt(pos)
        qid = it.data(0, Qt.UserRole) if it else None
        if not qid:
            return
        m = QMenu(self)
        on = qid in self.raid
        a = QAction("Remove from this raid" if on else "Add to this raid", m)
        a.triggered.connect(lambda: self.set_raid(qid, not on))
        m.addAction(a)
        m.addSeparator()
        acts = [("Mark completed (and its prerequisites)", qc.MANUAL_DONE),
                ("Mark active", qc.MANUAL_ACTIVE),
                ("Reset to to-do", qc.MANUAL_TODO)]
        for text, val in acts:
            a = QAction(text, m)
            a.triggered.connect(lambda _=False, v=val: self.set_manual(qid, v))
            m.addAction(a)
        if qid in self.manual:
            a = QAction("Remove my correction (back to logs)", m)
            a.triggered.connect(lambda: self.set_manual(qid, None))
            m.addAction(a)
        t = self.tasks.get(qid)
        if t and t.wiki:
            m.addSeparator()
            a = QAction("Open the wiki", m)
            a.triggered.connect(lambda: QDesktopServices.openUrl(QUrl(t.wiki)))
            m.addAction(a)
        m.exec(self.mine_tree.viewport().mapToGlobal(pos))

    def set_manual(self, qid: str, val):
        if val is None:
            self.manual.pop(qid, None)
        else:
            self.manual[qid] = val
        self.save_config()
        self.recompute()

    def clear_manual(self):
        if QMessageBox.question(self, "Corrections", "Clear all your manual corrections "
                                f"({MODE_LABEL.get(self.mode)})?") == QMessageBox.Yes:
            self.manual.clear()
            self.save_config()
            self.recompute()

    def _empty(self, title: str, text: str) -> str:
        return (f"<div style=\"font-family:'{UI_FONT}';font-size:14px\"><p style='color:{TEXT};font-size:20px;"
                f"font-weight:600'>{title}</p><p style='color:{MUTED}'>{text}</p></div>")

    def _show_empty(self, browser: DetailBrowser, title: str, text: str):
        browser.setHtml(self._empty(title, text))
        if browser.btn_bar:
            browser.btn_bar.hide()

    @staticmethod
    def _tag_html(text: str, kind: str) -> str:
        """A tag in the detail panel (an image drawn by DetailBrowser.loadResource)."""
        return f"<img src='tctag:{kind}/{esc(text.replace(' ', '_'))}' align='middle'>"

    def _caption_html(self, text: str, extra_html: str = "") -> str:
        """Section label (OBJECTIVES, UNLOCKS…): Plex Mono 11px, uppercase; extra_html follows it as is."""
        return (f"<p style=\"margin-top:22px;margin-bottom:8px;color:{MUTED};font-family:'{MONO_FONT}';"
                f"font-size:11px\">{esc(text.upper())}{extra_html}</p>")

    def show_detail(self, item, browser: DetailBrowser):
        qid = item.data(0, Qt.UserRole) if item else None
        if qid:
            self.render_detail(qid, browser)

    def _unlocks(self, qid: str) -> list[str]:
        """Quests that need this one (from the prerequisites of the quest list)."""
        out = [t for t in self.tasks.values() if any(r and r[0] == qid for r in t.reqs)]
        return [t.label(self.lang) for t in sorted(out, key=lambda t: (t.min_level, t.label(self.lang)))]

    def render_detail(self, qid: str, browser: DetailBrowser):
        t = self.tasks.get(qid)
        if not t:
            return
        lang = self.lang
        st = self.status.get(qid, qc.LOCKED)
        if qid in self.manual:
            src = "corrected manually"
        elif qid in self.log_status:
            src = f"read from logs on {fmt_date(self.log_status[qid][1])}"
        elif st in (qc.DONE, qc.FAILED, qc.ACTIVE):
            src = "inferred from later quests"
        else:
            src = "computed from prerequisites"
        mono = f"font-family:'{MONO_FONT}'"
        cap = f"{t.trader_label(lang)}  ·  {t.maps_label(lang)}  ·  LVL {t.min_level or 1}".upper()
        tags = []
        if qid in self.raid:
            tags.append(self._tag_html("IN RAID", "raid"))
        tags.append(self._tag_html(TAG.get(st, TAG[""])[0], "edge" if st in (qc.ACTIVE, qc.AVAILABLE) else st))
        if t.kappa:
            tags.append(self._tag_html("KAPPA", "edge"))
        if t.lightkeeper:
            tags.append(self._tag_html("LIGHTKEEPER", "edge"))
        if t.faction not in ("Any", ""):
            tags.append(self._tag_html(t.faction.upper(), "edge"))
        h = [f"<div style=\"font-family:'{UI_FONT}';font-size:14px;color:{TEXT}\">",
             f"<p style=\"margin:0;{mono};font-size:11px;color:{MUTED}\">{esc(cap)}</p>",
             f"<p style='margin-top:4px;margin-bottom:0;font-size:24px;font-weight:600;color:{TEXT}'>"
             f"{esc(t.label(lang))}</p>",
             f"<p style='margin-top:10px;margin-bottom:0'>{''.join(tags)}</p>"]
        # Objectives: a 12px square box each (sage when in progress, filled when done)
        box = "done" if st == qc.DONE else "active" if st == qc.ACTIVE else "idle"
        h.append(self._caption_html("Objectives"))
        h.append("<table cellspacing='0' cellpadding='0' width='100%'>")
        for o in t.objectives:
            d = o["desc"].get(lang) or o["desc"].get("en")
            opt = f" <span style='color:{DIM}'>(optional)</span>" if o.get("optional") else ""
            maps = ", ".join(m.get(lang) or m.get("en") for m in o.get("maps") or [] if m)
            maps = f"<br><span style='color:{MUTED};font-size:13px'>{esc(maps)}</span>" if maps else ""
            h.append(f"<tr><td width='22' valign='top'><img src='tcbox:{box}'></td>"
                     f"<td valign='top' style='padding-bottom:9px'>{esc(d)}{opt}{maps}</td></tr>")
        h.append("</table>")
        unlocks = self._unlocks(qid)
        if unlocks:
            more = f", +{len(unlocks) - 12} more" if len(unlocks) > 12 else ""
            h.append(self._caption_html("Unlocks"))
            h.append(f"<p style='margin:0;color:#c9c8bb'>{esc(', '.join(unlocks[:12]) + more)}</p>")
        # Status: me (and where it comes from), then the friends compared in "Shared"
        h.append(self._caption_html("Status"))
        h.append("<table cellspacing='0' cellpadding='0'>")
        rows = [("Me", st, src)] + [(f.name, f.status_of(qid), "") for _c, f in self.active_friends()]
        for name, s_, note in rows:
            h.append(f"<tr><td style='padding:0 14px 6px 0;color:{TEXT_2}'>{esc(name)}</td>"
                     f"<td style='padding:0 8px 6px 0'>{self._tag_html(TAG.get(s_, TAG[''])[0], s_)}</td>"
                     f"<td style='padding:0 0 6px 0;color:{DIM};font-size:12px'>{esc(note)}</td></tr>")
        h.append("</table>")
        h.append(self._guide_html(t, browser))
        h.append("</div>")
        same = browser.qid == qid          # same quest redrawn: keep the scroll position
        pos = browser.verticalScrollBar().value()
        browser.qid = qid
        browser.setHtml("".join(h))
        if browser.btn_bar:
            browser.btn_bar.show()
            browser.wiki_btn.setEnabled(bool(t.wiki))
            if browser.done_btn:
                browser.done_btn.setEnabled(st != qc.DONE)
        if same:
            QTimer.singleShot(0, lambda: browser.verticalScrollBar().setValue(pos))

    # ------------------------------------------------------ Wiki guide
    def get_guide(self, qid: str):
        g = self.guides.get(qid)
        if g is None:
            g = wiki_guides.load_guide(qid)
            if g is not None:
                self.guides[qid] = g
        return g

    def _guide_html(self, t: qc.Task, browser: DetailBrowser) -> str:
        browser.paths = []
        if not t.wiki:
            return ""
        qid = t.id
        link = f"style=\"color:{DIM};text-decoration:none;font-family:'{MONO_FONT}'\""
        g = self.get_guide(qid)
        loading = qid in self.loader.busy
        refresh = (f"&nbsp;&nbsp;&nbsp;<a {link} href='guidefetch:{qid}'>REFRESH</a>"
                   if g is not None and not loading else "")
        h = [self._caption_html("Guide", refresh)]
        if g is None:
            g = self.partial_guides.get(qid)
        if g is None:
            if qid in self.guide_errors and not loading:
                h.append(f"<p style='color:{WARN}'>Couldn't load the guide from the wiki.<br>"
                         f"<span style='color:{DIM};font-size:12px'>{esc(self.guide_errors[qid])}</span></p>"
                         f"<p><a style='color:{ACCENT};text-decoration:none' href='guidefetch:{qid}'>"
                         "Try again</a></p>")
            else:
                if not loading:
                    self.loader.fetch(qid, t.wiki)
                h.append(f"<p style='color:{MUTED}'>Loading the guide from the wiki…</p>")
            return "".join(h)
        browser.paths = [im.get("path", "") for im in g.get("images", [])]
        w = browser.img_w = browser.target_width()
        shown = 0
        for kind, val in g.get("blocks", []):
            if kind == "h":
                h.append(f"<p style='margin-top:16px;margin-bottom:2px;color:{TEXT};font-weight:600'>{esc(val)}</p>")
            elif kind == "p":
                h.append(f"<p style='margin-top:4px;margin-bottom:4px;color:{TEXT}'>{esc(val)}</p>")
            elif kind == "img" and val < len(browser.paths):
                im = g["images"][val]
                path = browser.paths[val]
                ready = bool(path) and self._file_exists(path)
                if not ready and (im.get("error") or qid not in self.partial_guides):
                    continue                                   # image not found: skip it
                hh = max(40, int(w * self._img_ratio(im, path if ready else "")))
                img = f"<img src='guideimg:{qid}/{val}/{w}/{hh}/{int(ready)}' width='{w}' height='{hh}'>"
                if ready:
                    img = f"<a href='guide:{qid}/{val}' title='Click to enlarge'>{img}</a>"
                h.append(f"<p style='margin-top:12px;margin-bottom:2px'>{img}</p>")
                if im.get("caption"):
                    h.append(f"<p style='margin-top:2px;color:{MUTED};font-size:13px'>{esc(im['caption'])}</p>")
                shown += 1
        if not g.get("blocks"):
            h.append(f"<p style='color:{MUTED}'>The wiki has no guide for this quest.</p>")
        elif shown:
            h.append(f"<p style='color:{DIM};font-size:12px'>Click a picture to enlarge it.</p>")
        return "".join(h)

    def _file_exists(self, path: str) -> bool:
        if path in self._files_ok:
            return True
        ok = os.path.exists(path)
        if ok:
            self._files_ok.add(path)
        return ok

    def _img_ratio(self, im: dict, path: str) -> float:
        """Height / width: given by the wiki, otherwise read once from the file (slow: ~5 ms)."""
        if im.get("ratio"):
            return float(im["ratio"])
        if path and path not in self._ratios:
            sz = QImageReader(path).size()
            self._ratios[path] = sz.height() / sz.width() if sz.width() > 0 else 0.5625
        return self._ratios.get(path, 0.5625)

    def _queue_prefetch(self):
        """Downloads the guides of active, then available quests in the background."""
        order = {qc.ACTIVE: 0, qc.AVAILABLE: 1}
        todo = []
        for qid, st in self.status.items():
            t = self.tasks.get(qid)
            if st in order and t and t.wiki and not wiki_guides.is_cached(qid):
                todo.append((order[st], t.min_level or 0, qid, t.wiki))
        self.loader.prefetch([(qid, wiki) for _o, _l, qid, wiki in sorted(todo)])

    def _schedule_rerender(self, qid: str):
        self._rerender.add(qid)
        self._rerender_timer.start()

    def _do_rerender(self):
        qids, self._rerender = self._rerender, set()
        for b in (self.mine_detail, self.common_detail):
            if b.qid in qids:
                self.render_detail(b.qid, b)

    def _guide_page(self, qid: str, g):
        for im in g.get("images", []):
            im["path"] = ""
        self.partial_guides[qid] = g
        self._schedule_rerender(qid)

    def _guide_image(self, qid: str, n: int, path: str):
        g = self.partial_guides.get(qid)
        if g and n < len(g["images"]):
            g["images"][n]["path"] = path
            self._schedule_rerender(qid)

    def _guide_done(self, qid: str, g, err: str):
        self.partial_guides.pop(qid, None)
        if g is not None:
            self.guides[qid] = g
            self.guide_errors.pop(qid, None)
        else:
            self.guide_errors[qid] = err
        self._schedule_rerender(qid)

    def _guide_prefetched(self, qid: str):
        self.guides.pop(qid, None)        # re-read from disk on next display
        self._schedule_rerender(qid)

    def _detail_link(self, browser: DetailBrowser, url: QUrl):
        scheme = url.scheme()
        if scheme == "guide":
            qid, n = url.path().split("/")
            self.open_guide_image(qid, int(n))
        elif scheme == "guidefetch":
            qid = url.path()
            t = self.tasks.get(qid)
            if t and t.wiki and qid not in self.loader.busy:
                self.guides.pop(qid, None)
                self.guide_errors.pop(qid, None)
                self.loader.fetch(qid, t.wiki)
                self.render_detail(qid, browser)
        else:
            QDesktopServices.openUrl(url)

    def open_guide_image(self, qid: str, n: int):
        g = self.get_guide(qid) or self.partial_guides.get(qid)
        t = self.tasks.get(qid)
        if not g or not t:
            return
        imgs, start = [], 0
        for i, im in enumerate(g.get("images", [])):
            if im.get("path") and os.path.exists(im["path"]):
                if i == n:
                    start = len(imgs)
                imgs.append((im["path"], im.get("caption", "")))
        if not imgs:
            return
        if self._viewer is None:
            self._viewer = ImageViewer(self)
        self._viewer.show_images(t.label(self.lang), imgs, start)

    # ------------------------------------------------------------ Squad
    def load_friends(self):
        self.friends = []
        for fcfg in self.cfg.get("friends", []):
            try:
                self.friends.append((fcfg, qc.decode_code(fcfg["code"])))
            except (ValueError, KeyError):
                continue
        self.fill_friends()

    def fill_friends(self):
        self.friends_tree.blockSignals(True)
        self.friends_tree.clear()
        for i, (fcfg, f) in enumerate(self.friends):
            it = QTreeWidgetItem([f.name, MODE_LABEL.get(f.mode, f.mode), str(len(f.active)),
                                  str(len(f.available)), str(f.done_count), fmt_date(f.created)])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked if fcfg.get("on", True) else Qt.Unchecked)
            it.setData(0, Qt.UserRole, i)
            mono = theme.font(13, mono=True)
            for col, color in ((2, TEXT), (3, TEXT_2), (4, DIM), (5, MUTED)):   # numbers in Plex Mono
                it.setForeground(col, QBrush(QColor(color)))
                it.setFont(col, mono)
            it.setForeground(1, QBrush(QColor(TEXT_2)))
            self.friends_tree.addTopLevelItem(it)
        self.friends_tree.blockSignals(False)
        n = len(self.friends)
        self.friends_sub.setText(f"{n} FRIEND{'' if n == 1 else 'S'}  ·  SWAP CODES ON DISCORD TO COMPARE PROGRESS")

    def active_friends(self):
        return [(c, f) for c, f in self.friends if c.get("on", True)]

    def _add_friend_code(self, text: str):
        try:
            f = qc.decode_code(text)
        except ValueError as e:
            QMessageBox.warning(self, "Invalid code", str(e))
            return
        code = qc.CODE_PREFIX + text.split(qc.CODE_PREFIX, 1)[1]
        code = "".join(code.split())
        for fcfg, old in self.friends:
            if old.name.lower() == f.name.lower():
                fcfg["code"] = code
                break
        else:
            self.cfg.setdefault("friends", []).append({"code": code, "on": True})
        self.save_config()
        self.load_friends()
        self.paste_box.clear()
        if f.mode != self.mode:
            QMessageBox.information(self, "Different mode",
                                    f"{f.name}'s code is for {MODE_LABEL.get(f.mode, f.mode)}, "
                                    f"you are on {MODE_LABEL.get(self.mode)}. Each game mode has its own "
                                    "progress: switch modes to compare the same one.")
        self.fill_common()
        self.go(1)

    def add_friend_from_box(self):
        self._add_friend_code(self.paste_box.toPlainText())

    def add_friend_from_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Progress code", "", "Code (*.txt);;All (*.*)")
        if path:
            try:
                with open(path, encoding="utf-8") as fh:
                    self._add_friend_code(fh.read())
            except OSError as e:
                QMessageBox.warning(self, "File", str(e))

    def remove_friend(self):
        it = self.friends_tree.currentItem()
        if not it:
            return
        i = it.data(0, Qt.UserRole)
        fcfg = self.friends[i][0]
        self.cfg["friends"] = [c for c in self.cfg["friends"] if c is not fcfg]
        self.save_config()
        self.load_friends()
        self.fill_common()

    def _friend_toggled(self, it, col):
        i = it.data(0, Qt.UserRole)
        if i is None or col != 0:
            return
        self.friends[i][0]["on"] = it.checkState(0) == Qt.Checked
        self.save_config()
        self.fill_common()

    def copy_code(self):
        if self.my_code:
            QGuiApplication.clipboard().setText(self.my_code)
            self.copied_lbl.setText(f"✔ Copied ({len(self.my_code)} characters)")

    def save_code_file(self):
        if not self.my_code:
            return
        name = (self.cfg.get("name") or "me").replace(" ", "_")
        path, _ = QFileDialog.getSaveFileName(self, "Save my code", f"quests_{name}.txt", "Code (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.my_code + "\n")
            self.copied_lbl.setText(f"✔ Saved: {path}")

    # --------------------------------------------------------- Shared
    def fill_common(self):
        tree = self.common_tree
        friends = self.active_friends()
        names = ["Me"] + [f.name for _c, f in friends]
        fb = self.common_fb
        by_map = fb.group.index() == 1
        tree.setColumnCount(3 + len(friends) + 1)
        tree.setHeaderLabels([h.upper() for h in ["Quest", "Trader" if by_map else "Map"] + names + ["Lvl"]])
        self._cols(tree, 1)
        collapsed = self._collapsed(tree)
        tree.clear()
        if not self.tasks:
            self.common_summary.setText("Download the quest list first (Settings).")
            self.common_sub.setText("")
            return
        if not friends:
            self.common_summary.setText("Add a friend's code in <b>Squad</b> to see the quests "
                                        "you can do together.")
            self.common_sub.setText("")
            fb.apply([], self.lang)
            return
        me = qc.decode_code(self.my_code)
        players = [me] + [f for _c, f in friends]
        rows = qc.common_quests(self.tasks, players, include_available=fb.extra.isChecked())
        lang = self.lang
        rows = fb.apply(rows, lang)
        n_all_active = sum(1 for _t, sts in rows if all(s == qc.ACTIVE for s in sts))
        warn = ""
        if len({f.mode for f in players}) > 1:
            warn += f"<br><span style='color:{WARN}'>Warning: you are not all on the same game mode.</span>"
        stale = [f.name for _c, f in friends if f.created and time.time() - f.created > 3 * 86400]
        if stale:
            warn += (f"<br><span style='color:{WARN}'>The code from {esc(', '.join(stale))} is more than "
                     "3 days old: ask for a new one.</span>")
        num = f"font-family:'{MONO_FONT}';font-weight:500"
        self.common_summary.setText(
            f"<span style=\"{num};color:{TEXT_HI}\">{len(rows)}</span> quests in common with "
            f"<b style='color:{TEXT}'>{esc(', '.join(names[1:]))}</b>  ·  "
            f"<span style=\"{num};color:{ACCENT}\">{n_all_active}</span> already active for everyone.{warn}")
        self.common_sub.setText(f"{MODE_LABEL.get(self.mode)}  ·  {len(friends)} "
                                f"FRIEND{'' if len(friends) == 1 else 'S'}  ·  {len(rows)} SHOWN".upper())
        for key, lab, lst in self._group(rows, by_map, lang, fb):
            g = self._group_item(tree, key, lab, str(len(lst)), collapsed)
            for t, sts in lst:
                second = t.trader_label(lang) if by_map else t.maps_label(lang)
                it = QTreeWidgetItem([t.label(lang), second] + [""] * len(sts) + [str(t.min_level or "")])
                it.setData(0, Qt.UserRole, t.id)
                it.setForeground(0, QBrush(QColor(NAME_COLOR.get(sts[0] if sts else "", TEXT))))
                it.setForeground(1, QBrush(QColor(MUTED)))
                it.setForeground(len(sts) + 2, QBrush(QColor(MUTED)))
                it.setFont(len(sts) + 2, theme.font(12, mono=True))
                for i, s in enumerate(sts):
                    self._status_item(it, 2 + i, s)
                g.addChild(it)

    def _filters_changed(self):
        self.save_config()
        self.fill_mine()
        self.fill_common()

    # --------------------------------------------------------- Settings
    def _profile_changed(self):
        self.cfg["name"] = self.name_ed.text().strip()
        self.save_config()
        self.recompute()

    def _mode_changed(self, *_):
        self.cfg["mode"] = self.mode
        self.save_config()
        self.load_quests()
        self.recompute()

    def _since_changed(self):
        self.since_de.setEnabled(self.since_cb.isChecked())
        if self.since_cb.isChecked():
            d = self.since_de.date()
            self.cfg["since"] = datetime(d.year(), d.month(), d.day()).timestamp()
        else:
            self.cfg["since"] = 0
        self.save_config()
        self.recompute()

    def _logs_dir_changed(self):
        self.cfg["logs_dir"] = self.logs_ed.text().strip()
        self.save_config()
        self.refresh_logs(force=True)

    def _browse_logs(self):
        d = QFileDialog.getExistingDirectory(self, "Tarkov Logs folder", self.logs_ed.text() or "C:\\")
        if d:
            self.logs_ed.setText(os.path.normpath(d))
            self._logs_dir_changed()

    def offer_download(self):
        r = QMessageBox.question(self, "Quest list",
                                 "The quest list has not been downloaded yet.\n\n"
                                 "Download it now from tarkov.dev (public data, "
                                 "nothing about you is sent)?")
        if r == QMessageBox.Yes:
            self.go(3)
            self.download_quests()

    def download_quests(self):
        self.dl_btn.setEnabled(False)
        self.dl_log.setText("Downloading…")
        self.dl = Downloader(self)
        self.dl.progress.connect(self.dl_log.setText)
        self.dl.done.connect(self._download_done)
        self.dl.start()

    def _download_done(self, ok: bool):
        self.dl_btn.setEnabled(True)
        if ok:
            self.dl_log.setText("✔ Quest list up to date.")
            self.load_quests()
            self.recompute()
        else:
            err = "\n".join(setup_quests.LAST_ERRORS) or "unknown error"
            self.dl_log.setText("Download failed. Send this message to Claude:\n" + err)
            self.dl_log.setTextInteractionFlags(Qt.TextSelectableByMouse)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Shared Quests")
    theme.apply(app)
    w = Main()
    w.show()
    if os.environ.get("TQ_SCREENSHOT"):   # screenshots for tests
        def snap():
            w.go(int(os.environ.get("TQ_TAB", "0")))
            if os.environ.get("TQ_MAP"):
                fb = w.mine_fb if w.stack.currentIndex() == 0 else w.common_fb
                fb.maps.values = os.environ["TQ_MAP"].split(",")
                fb.changed.emit()
            if os.environ.get("TQ_SELECT"):
                tr = w.mine_tree if w.stack.currentIndex() == 0 else w.common_tree
                g = tr.topLevelItem(0)
                if g and g.childCount():
                    tr.setCurrentItem(g.child(0))
            QTimer.singleShot(400, lambda: (w.grab().save(os.environ["TQ_SCREENSHOT"]), app.quit()))
        QTimer.singleShot(600, snap)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
