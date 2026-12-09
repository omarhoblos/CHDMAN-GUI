# CHDMAN — Batch Disc Image Converter

A retro PS1-themed macOS app for batch converting `.cue` and `.iso` disc images to `.chd` format using [chdman](https://docs.mamedev.org/tools/chdman.html).

![CHDMAN Banner](Picture.jpg)

---

## Preview

![CHDMAN Demo](ScreenRecording2026-06-01at16.06.44-ezgif.com-speed.gif)

---

## Download

👉 **[Download latest release (DMG)](https://github.com/omarhoblos/CHDMAN-Mac/releases/latest)**

Open the `.dmg` and drag **CHDMAN.app** into your Applications folder. No Python install needed — Python, Tk, Pillow and drag & drop support are bundled inside the app. Requires an Apple silicon Mac on macOS 14 Sonoma or later.

You still need **chdman** itself, which comes from Homebrew: `brew install mame`.

**First launch:** the app isn't signed with an Apple Developer ID, so macOS blocks it the first time. Open it once, then go to **System Settings → Privacy & Security** and click **Open Anyway**. Or run this once in Terminal:
```bash
xattr -dr com.apple.quarantine /Applications/CHDMAN.app
```

The app includes a pre-flight check on startup that will guide you if `chdman` is missing. Once everything passes, you can tick **Don't show again when all checks pass** to skip it on future launches. It still reappears on its own if a requirement goes missing, and you can run it any time from **CHDMAN → Run Pre-flight Check…** in the menu bar.

---

## Features

- Batch queue — add multiple files at once
- Drag & drop support for `.cue` and `.iso` files
- PS1-style UI with custom gradient widgets and glow effects
- Crash Bandicoot theme music with mute toggle
- Pre-flight system check (Homebrew + chdman) on startup, with an option to skip it once all checks pass (saved in `~/Library/Application Support/CHDMAN/settings.json`); rerun it from **CHDMAN → Run Pre-flight Check…**
- One-click install shortcut if chdman is missing
- Console output log for each conversion
- Saves `.chd` next to the source file, or to a custom output folder
- **Disc mode** toggle — `AUTO`, `CD` (`chdman createcd`) or `DVD` (`chdman createdvd`); each queued file shows which one it will use
- **Hash source** — logs size, CRC32, MD5 and SHA-1 of every source file (each track `.bin` plus the `.cue`, or the `.iso`) for matching against Redump / No-Intro dats
- **Verify CHD** — runs `chdman verify` on each finished `.chd` and marks the job failed if the data doesn't check out

---

## Supported formats

| Format | Description |
|---|---|
| `.cue` | CUE sheet + associated audio/data tracks |
| `.iso` | Standard ISO disc image |

**Disc mode:** `AUTO` converts `.cue` files with `createcd` and `.iso` files with `createdvd` (right for PS2, PSP and other DVD-based dumps). Use `CD` to force `createcd` for CD-based ISOs. `createdvd` can only read raw ISO data, so `.cue` files always use `createcd`.

Output is always `.chd` (Compressed Hunks of Data) — a lossless compressed format commonly used in emulators like RetroArch and MAME.

---

## Build it yourself

If you prefer to run from source:

**Requirements:**
- macOS
- Python 3.13 — [python.org](https://www.python.org/downloads/)
- Homebrew — [brew.sh](https://brew.sh)
- chdman: `brew install mame`
- Python packages (only for Options B and C): `pip3 install pillow tkinterdnd2`

**Option A — Build the standalone .app and DMG**
```bash
git clone https://github.com/omarhoblos/CHDMAN-Mac.git
cd CHDMAN-Mac
bash build_app.sh
```
This sets up a private build environment in `build/` (PyInstaller plus the pinned packages in `requirements-build.txt`), then generates a self-contained `CHDMAN.app` and `CHDMAN-<version>.dmg` in the folder. Drag the app to `/Applications` to install. Pass `--no-dmg` to skip the DMG. To build with a Python other than python.org's 3.13, set `PYTHON=/path/to/python3`.

**Option B — Run directly from Terminal**
```bash
python3 chdman_tool.py
```

**Option C — Double-click launcher**
Double-click `chdman_tool.command` in Finder.

---

## Project structure

```
CHDMAN/
├── chdman_tool.py           # Main application source
├── build_app.sh             # Builds the standalone .app and DMG
├── CHDMAN.spec              # PyInstaller spec used by build_app.sh
├── requirements-build.txt   # Pinned build dependencies
├── chdman_tool.command      # Double-click Terminal launcher
├── Picture.jpg              # Banner image used in the UI
└── Crash Bandicoot ....mp3  # Background music
```

---

## Contributing

Bug reports, ideas and pull requests are welcome. Open an [issue](https://github.com/omarhoblos/CHDMAN-Mac/issues) or see [CONTRIBUTING.md](CONTRIBUTING.md) for how to set up, test and submit a change.

---

## License

Personal use. chdman is part of [MAME](https://www.mamedev.org/) and subject to its own license.
