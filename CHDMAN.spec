# PyInstaller spec for CHDMAN. Run via build_app.sh (macOS → CHDMAN.app) or
# build_linux.sh (Linux → a folder with the chdman-gui executable).
import re
import sys

IS_MAC = sys.platform == "darwin"

with open("chdman_core.py", encoding="utf-8") as f:
    VERSION = re.search(r'^VERSION = "([^"]+)"', f.read(), re.M).group(1)

a = Analysis(
    ["chdman_tool.py"],
    datas=[("assets/icon.png", "assets")],
    # Only QtCore, QtGui and QtWidgets are used; keep the rest of Qt out.
    excludes=["tkinter", "numpy", "unittest", "pydoc", "test",
              "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.QtMultimedia", "PySide6.QtWebEngineCore",
              "PySide6.QtPdf", "PySide6.QtOpenGL", "PySide6.QtSvg"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    # On Linux the binary goes on PATH, so it mustn't be called "chdman".
    name="CHDMAN" if IS_MAC else "chdman-gui",
    console=False,
    argv_emulation=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="CHDMAN")

if IS_MAC:
    app = BUNDLE(
        coll,
        name="CHDMAN.app",
        icon="build/AppIcon.icns",
        bundle_identifier="com.local.chdman-createcd",
        version=VERSION,
        info_plist={
            "CFBundleName": "CHDMAN",
            "CFBundleDisplayName": "CHDMAN",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            # PySide6 6.12's wheels are built for macOS 14+.
            "LSMinimumSystemVersion": "14.0",
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,  # follow Dark Mode
            # Lets disc images be dropped on the Dock icon or opened with
            # Finder's "Open With".
            "CFBundleDocumentTypes": [{
                "CFBundleTypeName": "Disc Image",
                "CFBundleTypeRole": "Viewer",
                "CFBundleTypeExtensions": ["cue", "iso"],
                "LSHandlerRank": "Alternate",
            }],
        },
    )
