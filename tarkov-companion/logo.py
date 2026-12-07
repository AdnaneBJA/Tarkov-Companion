"""Tarkov Companion logo, drawn in code (sharp at every size, no image file needed).

- make_icon()    : QIcon for the window, the taskbar and the system tray.
- pixmap(size)   : the logo for the navigation rail.
- python logo.py : regenerates icon.ico (used by build_exe.bat for the .exe icon).

The drawing (design B "Field"): a stencil monogram, a square outline with "TC" in IBM Plex Mono
Medium, on the olive-black background. Below 24 px the letters can't be read: the square
outline with a filled sage inner square instead.
"""
from __future__ import annotations

import os
import struct
import sys

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPen, QPixmap

INK = "#e4e2d6"      # TEXT
SAGE = "#b4c29a"     # ACCENT
BG = "#121410"       # window background
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
HERE = os.path.dirname(os.path.abspath(__file__))
ICO_PATH = os.path.join(HERE, "icon.ico")
_fonts_loaded = False


def _load_font():
    """The bundled IBM Plex Mono (theme.load_fonts), also when logo.py runs on its own."""
    global _fonts_loaded
    if not _fonts_loaded:
        _fonts_loaded = True
        try:
            sys.path.insert(0, HERE)
            import theme
            theme.load_fonts()
        except Exception:  # noqa: BLE001  (fallback font: still a readable monogram)
            pass


def draw(size: int, background: bool = True) -> QImage:
    """The logo at a given size (in pixels). Below 24 px, the simplified drawing."""
    _load_font()
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    stroke = max(1.0, round(size * 0.06 * 2) / 2)      # ~6 % of the size, on half pixels
    half = stroke / 2
    box = QRectF(half, half, size - stroke, size - stroke)
    if background:
        p.fillRect(QRectF(0, 0, size, size), QColor(BG))
    pen = QPen(QColor(INK), stroke)
    pen.setJoinStyle(Qt.MiterJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawRect(box)
    if size < 24:
        inner = size * 0.4
        o = (size - inner) / 2
        p.fillRect(QRectF(o, o, inner, inner), QColor(SAGE))
    else:
        f = QFont()
        f.setFamilies(["IBM Plex Mono", "Cascadia Mono", "Consolas"])
        f.setWeight(QFont.Medium)
        f.setPixelSize(max(6, round(size * 0.42)))
        f.setLetterSpacing(QFont.PercentageSpacing, 96)
        p.setFont(f)
        p.setPen(QColor(INK))
        p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, "TC")
    p.end()
    return img


def pixmap(size: int, dpr: float = 1.0) -> QPixmap:
    """The logo for the navigation rail (transparent around the square, sharp on high-DPI screens)."""
    px = max(1, round(size * dpr))
    pm = QPixmap.fromImage(draw(px, background=False))
    pm.setDevicePixelRatio(dpr)
    return pm


def make_icon() -> QIcon:
    icon = QIcon()
    for s in SIZES:
        icon.addPixmap(QPixmap.fromImage(draw(s)))
    return icon


def _png(img: QImage) -> bytes:
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def write_ico(path: str = ICO_PATH):
    """Multi-size .ico file (PNG images, a format Windows Vista and later accept)."""
    sizes = (16, 24, 32, 48, 64, 128, 256)
    pngs = [_png(draw(s)) for s in sizes]
    out = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    for s, data in zip(sizes, pngs):
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    with open(path, "wb") as f:
        f.write(out + b"".join(pngs))


if __name__ == "__main__":
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication(sys.argv)
    write_ico()
    print("Written:", ICO_PATH)
