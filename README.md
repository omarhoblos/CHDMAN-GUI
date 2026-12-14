# CHDMAN — Batch Disc Image Converter

A desktop app for macOS, Windows and Linux that batch converts `.cue` and `.iso` disc images to `.chd` with [chdman](https://docs.mamedev.org/tools/chdman.html).

![CHDMAN converting a queue of disc images](assets/screenshot.png)

It's built with Qt, so it uses native controls on macOS and Windows (with dark mode) and the look of your desktop on Linux (GNOME, KDE and others).

---

## Download

### macOS

👉 **[Download latest release (DMG)](https://github.com/omarhoblos/CHDMAN-GUI/releases/latest)**

Open the `.dmg` and drag **CHDMAN.app** into your Applications folder. Python and Qt are bundled inside the app. Requires an Apple silicon Mac on macOS 14 Sonoma or later.

You still need **chdman** itself, which comes from Homebrew: `brew install mame`.

**First launch:** the app isn't signed with an Apple Developer ID, so macOS blocks it the first time. Open it once, then go to **System Settings → Privacy & Security** and click **Open Anyway**. Or run this once in Terminal:
```bash
xattr -dr com.apple.quarantine /Applications/CHDMAN.app
```

### Linux (Ubuntu, Fedora, Arch)

Install chdman from your distribution, which packages it as `mame-tools`:

| Distribution | Command |
|---|---|
| Ubuntu / Debian (and Mint, Pop!_OS…) | `sudo apt install mame-tools` |
| Fedora | `sudo dnf install mame-tools` |
| Arch (and Manjaro, EndeavourOS…) | `sudo pacman -S mame-tools` |

Then download the Linux build from the [latest release](https://github.com/omarhoblos/CHDMAN-GUI/releases/latest): `CHDMAN-<version>-linux-x86_64.tar.gz` for most PCs (Ubuntu 22.04+, Fedora 35+, Arch), or `-linux-aarch64` for ARM machines (Ubuntu 24.04+, Fedora 40+, Arch). Unpack it and run its installer:
```bash
tar xzf CHDMAN-3.1-linux-x86_64.tar.gz
CHDMAN-3.1-linux-x86_64/install.sh
```
This installs it for your user only, with no root needed. It adds CHDMAN to your applications menu and puts `chdman-gui` on your PATH. Run `install.sh --uninstall` to remove it. Or [run it from source](#run-from-source).

### Windows 10 and 11

Download from the [latest release](https://github.com/omarhoblos/CHDMAN-GUI/releases/latest), picking `x64` for most PCs or `arm64` for Windows on ARM (Snapdragon):

- **Installer:** `CHDMAN-<version>-windows-x64-setup.exe`. It installs for your user only (no admin needed), adds CHDMAN to the Start menu, and offers it under **Open with** for `.cue` and `.iso` files.
- **Portable:** `CHDMAN-<version>-windows-x64.zip`. Unzip it anywhere and run `CHDMAN.exe`.

You also need **chdman**, which comes with MAME. Install MAME with `winget install MAMEdev.MAME`, or download it from [mamedev.org](https://www.mamedev.org/release.html) and unpack it. CHDMAN finds `chdman.exe` in `C:\MAME` and `Program Files\MAME`. If yours is somewhere else, click **Locate chdman…** in the requirements window that opens on launch.

**First launch:** the app isn't code-signed, so Windows SmartScreen may say "Windows protected your PC". Click **More info → Run anyway**.

---

## Using it

1. Drag `.cue` / `.iso` files or whole folders onto the window, or click **Add Files** / **Add Folder**. Folders are searched for disc images.
2. Pick where to save: next to each source file, or a folder of your choice.
3. Click **Convert**. Each file shows its progress, and **Stop** cancels the current file without leaving a half-written `.chd` behind.

If chdman isn't installed, CHDMAN tells you on launch and shows the install command for your system. If chdman is installed somewhere CHDMAN doesn't look, click **Locate chdman…** there to choose it; CHDMAN remembers it. You can rerun the check any time from **Help → Check Requirements…**.

## Features

- Batch queue with per-file and overall progress
- Drag & drop of files and folders (also onto the Dock icon on macOS, or **Open with** on Windows and Linux, which adds them to the window that's already open)
- Save each `.chd` next to its source, or to an output folder
- **Disc type**: `Automatic`, `CD` (`chdman createcd`) or `DVD` (`chdman createdvd`) as the default, which you can change per disc. Click an `.iso`'s **Type** in the queue, or right-click a selection → **Convert As**, to pick CD or DVD for just those discs.
- **Log source checksums**: logs size, CRC32, MD5 and SHA-1 of every source file (each track `.bin` plus the `.cue`, or the `.iso`) for matching against Redump / No-Intro dats
- **Verify each CHD**: runs `chdman verify` on each finished `.chd` and marks the file failed if the data doesn't check out
- **Create .m3u playlists for multi-disc games**: for games named like `Game (USA) (Disc 1)`, `Game (USA) (Disc 2)`, writes `Game (USA).m3u` once every queued disc has converted. Emulators such as RetroArch load the `.m3u` to swap discs. The playlist goes beside the `.chd` files. If each disc is in a folder of its own named after it (`Game (USA) (Disc 1)/…`), it goes in the folder above, with relative paths. An existing playlist is never overwritten.
- **Show a report when the run finishes**: lists every disc's input and output files, source size (all of a `.cue`'s tracks plus the sheet, or the `.iso`), `.chd` size, compression ratio (the `.chd` as a percentage of the source), space saved and time taken, with totals for the run. Discs whose `.chd` already existed are listed but not counted in the totals. **Copy** puts the report on the clipboard as text, and **Save…** writes it as a `.txt` or a `.csv` with exact byte counts for spreadsheets. **Queue → Show Run Report** (Ctrl+Shift+R, ⌘⇧R on macOS) opens the last run's report even with the option off, and the totals are also written at the end of the log.
- Log panel with chdman's full output (**View → Show Log**). It opens on its own when a file fails.
- Right-click a file to show it or its `.chd` in Finder / File Explorer / your file manager, or to retry a failed file
- Remembers your options and window layout between launches

## Supported formats

| Format | Description |
|---|---|
| `.cue` | CUE sheet + associated audio/data tracks |
| `.iso` | Standard ISO disc image |

**Disc type:** `Automatic` converts `.cue` files with `createcd` and `.iso` files with `createdvd` (right for PS2, PSP and other DVD-based dumps). Use `CD` to force `createcd` for CD-based ISOs. Some emulators only load CHDs made with `createcd`, even for DVD games; for those, set the disc (or the default) to `CD`. `createdvd` can only read raw ISO data, so `.cue` files always use `createcd`.

Output is always `.chd` (Compressed Hunks of Data), a lossless compressed format used by emulators like RetroArch and MAME.

---

## Run from source

Needs Python 3.10 or later and chdman (see above).

```bash
git clone https://github.com/omarhoblos/CHDMAN-GUI.git
cd CHDMAN-GUI
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python chdman_tool.py
```

On Windows, use `py -m venv .venv`, `.venv\Scripts\pip install -r requirements.txt` and `.venv\Scripts\python chdman_tool.py` instead. On macOS you can then double-click `chdman_tool.command` in Finder.

On Linux under X11, Qt also needs the `xcb-cursor` library: `sudo apt install libxcb-cursor0` (Ubuntu), `sudo dnf install xcb-util-cursor` (Fedora) or `sudo pacman -S xcb-util-cursor` (Arch). Wayland sessions don't need it.

## Build it yourself

**macOS: app and DMG**
```bash
bash build_app.sh
```
This sets up a private build environment in `build/` (PyInstaller plus the pinned packages in `requirements-build.txt`), then generates a self-contained `CHDMAN.app` and `CHDMAN-<version>.dmg`. Pass `--no-dmg` to skip the DMG. It uses python.org's Python 3.13 by default; set `PYTHON=/path/to/python3` to use another.

**Linux: installable tarball**
```bash
sh build_linux.sh
```
This builds `CHDMAN-<version>-linux-<arch>.tar.gz`, containing the app, a menu entry, icons and `install.sh`. The build only runs on distributions whose glibc is at least as new as the build machine's, so build on the oldest one you want to support. Ubuntu 22.04 covers current Ubuntu, Fedora and Arch. On Debian/Ubuntu you may need `sudo apt install python3-venv` first.

**Windows: portable zip and installer**
```powershell
powershell -ExecutionPolicy Bypass -File build_windows.ps1
```
This builds `CHDMAN-<version>-windows-<arch>.zip` and, if [Inno Setup 6](https://jrsoftware.org/isdl.php) is installed (`winget install JRSoftware.InnoSetup`), the `-setup.exe` installer, for the machine's architecture (x64 or arm64). Pass `-NoInstaller` to skip the installer.

**Releases** don't need any of these except the macOS DMG. The **Release builds** GitHub Actions workflow builds the Linux and Windows packages:
- Linux x86_64 is built on Ubuntu 22.04, and aarch64 on Ubuntu 24.04, because Qt's ARM packages need its newer glibc.
- Windows x64 and arm64 are built on Windows runners.

It installs and starts each package as a check. When a `vX.Y` tag is pushed, it attaches them to that release; the tag must match `VERSION` in `chdman_core.py`. If the release doesn't exist yet, it creates a draft one for you to add the macOS DMG to before publishing. It also runs on pull requests that change the app or packaging.

When the release is published, the **Publish to winget** workflow opens a pull request at [microsoft/winget-pkgs](https://github.com/microsoft/winget-pkgs) with the new version's installers, so `winget install OmarHoblos.CHDMAN` picks it up once Microsoft merges it. It needs a `WINGET_TOKEN` repository secret: a classic personal access token with the `public_repo` and `workflow` scopes. To resubmit a release, run the workflow from the Actions tab with its tag.

---

## Project structure

```
CHDMAN-GUI/
├── chdman_tool.py           # The app's window and UI (Qt / PySide6)
├── chdman_core.py           # chdman, checksum, settings and platform logic (no UI)
├── tests/                   # Unit tests for chdman_core
├── assets/                  # App icon and README screenshot
├── tools/make_icon.py       # Draws assets/icon.png
├── tools/make_ico.py        # Makes the Windows .ico from it
├── build_app.sh             # Builds the macOS .app and DMG
├── build_linux.sh           # Builds the Linux tarball
├── build_windows.ps1        # Builds the Windows zip and installer
├── packaging/linux/         # Linux menu entry and installer
├── packaging/windows/       # Windows installer script (Inno Setup)
├── .github/workflows/       # CI: builds the Linux and Windows releases
├── CHDMAN.spec              # PyInstaller spec used by all three build scripts
├── requirements.txt         # What's needed to run from source
├── requirements-build.txt   # Pinned build dependencies
└── chdman_tool.command      # Double-click launcher for macOS
```

---

## Contributing

Bug reports, ideas and pull requests are welcome. Open an [issue](https://github.com/omarhoblos/CHDMAN-GUI/issues) or see [CONTRIBUTING.md](CONTRIBUTING.md) for how to set up, test and submit a change.

---

## Credits

CHDMAN started as a fork of [bumsar1/CHDMAN-Mac](https://github.com/bumsar1/CHDMAN-Mac), a Tk app for macOS by bumsar1. Version 3.0 rewrote it with Qt, and it now runs on macOS, Windows and Linux.

---

## License

CHDMAN is released under the [MIT License](LICENSE).

chdman itself is part of [MAME](https://www.mamedev.org/) and subject to its own license. CHDMAN doesn't include it; it runs the copy you install.
