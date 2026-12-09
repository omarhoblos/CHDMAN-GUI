#!/usr/bin/env python3
"""Writes a Windows .ico with every size Windows asks for (16–256 px), from
assets/icon.png. Used by build_windows.ps1:

    python tools/make_ico.py build/AppIcon.ico
"""
import os
import struct
import sys

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SOURCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "icon.png")


def png_bytes(image, size):
    scaled = image.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    scaled.save(buf, "PNG")
    buf.close()
    return bytes(data)


def main():
    out = sys.argv[1]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QGuiApplication(sys.argv[:1])
    image = QImage(SOURCE)
    if image.isNull():
        sys.exit(f"Couldn't read {SOURCE}")
    images = [png_bytes(image, size) for size in SIZES]
    del app

    # ICONDIR, then one ICONDIRENTRY per image, then the PNG data.
    # PNG-compressed entries are supported since Windows Vista.
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in zip(SIZES, images):
        dim = 0 if size >= 256 else size   # 0 means 256
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "wb") as f:
        f.write(header + entries + blobs)
    print("Saved", out)


if __name__ == "__main__":
    main()
