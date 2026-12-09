#!/usr/bin/env python3
"""Draws the CHDMAN app icon (a compact disc on a rounded square) and saves
it as assets/icon.png at 1024×1024. The PNG is committed, so this only needs
rerunning when the design changes:

    python3 tools/make_icon.py
"""
import os
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QConicalGradient, QFont, QGuiApplication,
                           QImage, QLinearGradient, QPainter, QPainterPath,
                           QRadialGradient)

SIZE = 1024
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "icon.png")


def draw(p):
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)

    # Rounded-square body on the macOS icon grid (824pt inside 1024).
    body = QRectF(100, 100, 824, 824)
    path = QPainterPath()
    path.addRoundedRect(body, 185, 185)

    # Soft drop shadow
    for i, alpha in enumerate((18, 14, 10, 6)):
        shadow = QPainterPath()
        shadow.addRoundedRect(body.adjusted(-i * 3, i * 4 + 6, i * 3, i * 6 + 10), 190, 190)
        p.fillPath(shadow, QColor(0, 0, 0, alpha))

    bg = QLinearGradient(body.topLeft(), body.bottomLeft())
    bg.setColorAt(0.0, QColor("#3B3F9E"))
    bg.setColorAt(1.0, QColor("#16133F"))
    p.fillPath(path, bg)

    # Disc
    c = QPointF(512, 470)
    r = 300
    p.setPen(Qt.NoPen)
    rim = QRadialGradient(c, r)
    rim.setColorAt(0.0, QColor("#F4F6FA"))
    rim.setColorAt(1.0, QColor("#C9CED8"))
    p.setBrush(rim)
    p.drawEllipse(c, r, r)

    # Iridescent sheen
    sheen = QConicalGradient(c, 35)
    stops = ["#FFFFFF", "#FFD3E8", "#D7C8FF", "#BFE8FF", "#C9FFE3",
             "#FFFFFF", "#FFF0B8", "#FFD3E8", "#D7C8FF", "#FFFFFF"]
    for i, col in enumerate(stops):
        color = QColor(col)
        color.setAlpha(150)
        sheen.setColorAt(i / (len(stops) - 1), color)
    p.setBrush(sheen)
    p.drawEllipse(c, r - 8, r - 8)

    # Data area edge and clamping ring
    p.setBrush(Qt.NoBrush)
    p.setPen(QColor(255, 255, 255, 120))
    p.drawEllipse(c, r - 30, r - 30)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 210))
    p.drawEllipse(c, 92, 92)
    p.setBrush(QColor("#AEB4C2"))
    p.drawEllipse(c, 62, 62)

    # Hole shows the background through
    hole = QPainterPath()
    hole.addEllipse(c, 40, 40)
    p.fillPath(hole, bg)

    # "CHD" label pill
    pill = QRectF(312, 735, 400, 130)
    p.setBrush(QColor("#FF7A1A"))
    p.drawRoundedRect(pill, 65, 65)
    font = QFont("Helvetica Neue")
    font.setPixelSize(92)
    font.setWeight(QFont.Black)
    font.setLetterSpacing(QFont.AbsoluteSpacing, 6)
    p.setFont(font)
    p.setPen(QColor("#FFFFFF"))
    p.drawText(pill, Qt.AlignCenter, "CHD")


def main():
    app = QGuiApplication(sys.argv)  # needed for font rendering
    img = QImage(SIZE, SIZE, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    draw(p)
    p.end()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    img.save(OUT)
    del app
    print("Saved", os.path.normpath(OUT))


if __name__ == "__main__":
    main()
