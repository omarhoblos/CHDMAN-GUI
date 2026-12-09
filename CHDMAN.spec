# PyInstaller spec for the standalone CHDMAN.app. Run via build_app.sh.
import re

with open("chdman_tool.py", encoding="utf-8") as f:
    VERSION = re.search(r'^VERSION = "([^"]+)"', f.read(), re.M).group(1)

a = Analysis(
    ["chdman_tool.py"],
    datas=[
        ("Picture.jpg", "."),
        ("Crash Bandicoot The Wrath of Cortex Theme.mp3", "."),
    ],
    # tkinterdnd2's own hook (pyinstaller-hooks-contrib) bundles the tkdnd
    # Tcl extension for this platform.
    hiddenimports=["PIL._tkinter_finder"],
    excludes=["numpy", "unittest", "pydoc", "test"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CHDMAN",
    console=False,
    argv_emulation=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="CHDMAN")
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
        # tkinterdnd2's arm64 tkdnd library is built for macOS 14+.
        "LSMinimumSystemVersion": "14.0",
        "NSHighResolutionCapable": True,
    },
)
