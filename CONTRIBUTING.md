# Contributing to CHDMAN

Thanks for helping out! Bug reports, fixes and new features are all welcome.

## Reporting bugs and asking for features

Open an [issue](https://github.com/omarhoblos/CHDMAN-GUI/issues/new/choose) and pick the bug report or feature request template. For bugs, please include:

- your CHDMAN version (shown in **About CHDMAN**) and your operating system: macOS version and chip (Apple silicon or Intel), Windows version (10 or 11, x64 or ARM), or Linux distribution and desktop (GNOME, KDE…; X11 or Wayland)
- your chdman version (`chdman --help | head -1`)
- the log from the app (**View → Show Log**), and the `.cue` sheet if the bug involves a specific disc (please don't attach disc images)

## Development setup

The app is two Python files:

- `chdman_core.py`: everything that isn't UI (finding and running chdman, checksums, settings, install instructions per platform). It doesn't import Qt.
- `chdman_tool.py`: the window, built with Qt through [PySide6](https://doc.qt.io/qtforpython-6/).

1. Install Python 3.10 or later. On macOS, [python.org's 3.13](https://www.python.org/downloads/) is what releases are built with.
2. Install chdman: `brew install mame` on macOS, your distribution's `mame-tools` package on Linux, or MAME on Windows (`winget install MAMEdev.MAME`, which includes `chdman.exe`).
3. Set up a virtual environment and run the app:
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   .venv/bin/python chdman_tool.py
   ```
   You can pass files or folders on the command line to queue them: `.venv/bin/python chdman_tool.py ~/roms/psx`.

To build the standalone app the way releases are built, run `bash build_app.sh` on macOS, `sh build_linux.sh` on Linux, or `build_windows.ps1` in PowerShell on Windows. They use PyInstaller in a private environment under `build/` and don't touch your global Python packages. On Windows the commands above use `.venv\Scripts\` instead of `.venv/bin/`.

## Making a change

1. Fork the repo and create a branch from `main` (for example `fix/iso-hash-crash` or `feature/batch-rename`).
2. Keep each pull request to one change. Small PRs get reviewed faster.
3. Keep the app looking native: use standard Qt widgets and let the platform style draw them. No hard-coded colours, fonts or stylesheets, apart from the status colours in `system_color()`. For toolbar and menu icons, use `themed_icon()`, which picks an SF Symbol on macOS and the desktop's icon theme on Linux.
4. Platform-specific code belongs behind `IS_MAC` / `IS_LINUX` / `IS_WINDOWS` and needs to work on all three. If you can't test one, say so in the PR. CI builds and starts the app on Linux and Windows.
5. Put logic that doesn't need the UI in `chdman_core.py` and add a test for it in `tests/`.
6. If you change what the app does, update `README.md` to match.
7. Open a pull request against `main` and fill in the template.

## Testing

Run the unit tests:

```bash
python3 -m unittest discover tests
```

Then check by hand the parts of the app your change touches:

- the app starts, and the window and toolbar look right in light and dark mode
- with chdman missing, the requirements dialog shows the right install command (and with chdman installed, it doesn't appear on launch)
- a `.cue` and an `.iso` both convert, in `Automatic`, `CD` and `DVD` mode where it applies
- changing one `.iso`'s **Type** to CD or DVD only changes that disc, and `.cue` rows can't be changed
- **Log source checksums** and **Verify each CHD** still log correctly, and **Create .m3u playlists** writes one playlist per multi-disc game
- **Show a report when the run finishes** opens a report whose sizes match the files, and **Copy** / **Save…** (text and CSV) work
- dragging files and folders onto the window adds them to the queue
- **Stop** cancels the current file and leaves no partial `.chd` behind
- your options are remembered after quitting and reopening

If your change affects packaging, also build the app and launch the result: the DMG on macOS, the tarball's `install.sh` on Linux, or the zip or installer on Windows.

Pull requests that change the app or packaging also run the **Release builds** workflow. It builds the Linux and Windows packages, runs the unit tests and checks that the app installs and starts; on Windows it also checks that a second launch hands its file to the window that's open, and that uninstalling cleans up. Its results appear on the PR.

## Licensing

CHDMAN is released under the [MIT License](LICENSE). By contributing, you agree that your contributions are licensed under it too.
