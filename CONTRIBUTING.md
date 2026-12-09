# Contributing to CHDMAN

Thanks for helping out! Bug reports, fixes and new features are all welcome.

## Reporting bugs and asking for features

Open an [issue](https://github.com/omarhoblos/CHDMAN-Mac/issues/new/choose) and pick the bug report or feature request template. For bugs, please include:

- your CHDMAN version (shown at the bottom right of the window) and your macOS version
- your Mac's chip (Apple silicon or Intel)
- your chdman version (`chdman --help | head -1`)
- the console log from the app, and the `.cue` sheet if the bug involves a specific disc (please don't attach disc images)

## Development setup

The whole app is one Tkinter script, `chdman_tool.py`.

1. Install [Python 3.13 from python.org](https://www.python.org/downloads/). Its Tk is the version the app is built and tested against.
2. Install chdman: `brew install mame`
3. Install the optional libraries: `pip3 install pillow tkinterdnd2`
4. Run it: `python3 chdman_tool.py`

Without Pillow the app runs with no banner image, and without tkinterdnd2 it runs without drag & drop. Make sure your change still works if either one is missing.

To build the standalone app and DMG the way releases are built:

```bash
bash build_app.sh
```

This uses PyInstaller in a private environment under `build/` and doesn't touch your global Python packages.

## Making a change

1. Fork the repo and create a branch from `main` (for example `fix/iso-hash-crash` or `feature/batch-rename`).
2. Keep each pull request to one change. Small PRs get reviewed faster.
3. Keep the PS1 look: use the colour constants and fonts at the top of `chdman_tool.py` and the existing widgets (`GradientPanel`, `GlowLabel`, `RetroBtn`, `Chip`) rather than plain Tk widgets.
4. If you change what the app does, update `README.md` to match.
5. Open a pull request against `main` and fill in the template.

## Testing

There are no automated tests yet, so please check by hand the parts of the app your change touches:

- the app starts and the window fits the screen, including on a 14" MacBook
- the pre-flight check passes with chdman installed
- a `.cue` and an `.iso` both convert, in `AUTO`, `CD` and `DVD` mode where it applies
- **Hash source** and **Verify CHD** still log correctly
- drag & drop adds files to the queue
- the music starts, the mute toggle works, and the music stops on Cmd+Q and when you close the window

If your change affects packaging, also run `bash build_app.sh` and launch the app from the DMG.

## Licensing

This project doesn't have an open-source license yet (see [License](README.md#license)). Please keep that in mind before contributing larger pieces of work.
