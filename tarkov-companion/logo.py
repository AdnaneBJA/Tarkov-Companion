"""Logo de Tarkov Companion, dessiné en code (net à toutes les tailles, aucun fichier à fournir).

- make_icon()  : QIcon pour la fenêtre, la barre des tâches et la zone de notification.
- python logo.py : régénère icon.ico (utilisé par build_exe.bat pour l'icône du .exe).

Le dessin : la flèche de navigation jaune (la carte) et un badge bleu coché (les quêtes),
dans un carré sombre arrondi bordé de jaune.
"""
from __future__ import annotations

import os
import struct
import sys

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform

YELLOW = "#E8C547"
ARROW = "#FFD400"
BG = "#1b1d21"
BLUE = "#6fb3ff"
CREAM = "#f4efe0"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
HERE = os.path.dirname(os.path.abspath(__file__))
ICO_PATH = os.path.join(HERE, "icon.ico")


def draw(size: int) -> QImage:
    """Le logo à une taille donnée (en pixels). En dessous de 28 px, dessin simplifié."""
    img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 100.0, size / 100.0)           # on dessine sur une grille de 100 x 100
    small = size < 28

    # Fond : carré arrondi sombre, bord jaune
    bw = 7 if small else 5
    p.setPen(QPen(QColor(YELLOW), bw))
    p.setBrush(QColor(BG))
    m = bw / 2 + 1
    p.drawRoundedRect(QRectF(m, m, 100 - 2 * m, 100 - 2 * m), 22, 22)

    # Flèche de navigation (celle qui montre ta position sur la carte)
    arrow = QPolygonF([QPointF(0, -34), QPointF(24, 30), QPointF(0, 17), QPointF(-24, 30)])
    tr = QTransform()
    if small:
        tr.translate(50, 52)
        tr.scale(1.12, 1.12)
    else:
        tr.translate(43, 50)
        tr.scale(0.98, 0.98)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(ARROW))
    p.drawPolygon(tr.map(arrow))

    # Badge « quête terminée » : rond bleu + coche (absent en très petit, illisible)
    if not small:
        c, r = QPointF(73, 73), 16
        p.setPen(QPen(QColor(BG), 5))              # liseré sombre qui détache le badge de la flèche
        p.setBrush(QColor(BLUE))
        p.drawEllipse(c, r, r)
        check = QPainterPath(QPointF(c.x() - 8, c.y() + 0.5))
        check.lineTo(c.x() - 2.5, c.y() + 6.5)
        check.lineTo(c.x() + 8.5, c.y() - 6.5)
        pen = QPen(QColor(CREAM), 5)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(check)
    p.end()
    return img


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
    """Fichier .ico multi-tailles (images PNG, format accepté par Windows Vista et +)."""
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
