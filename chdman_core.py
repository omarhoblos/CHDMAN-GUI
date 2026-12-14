"""Platform and chdman logic for CHDMAN, kept free of any UI code so it can
be tested on its own and shared by every platform the app runs on."""
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zlib
from dataclasses import dataclass

VERSION = "3.1"

IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")
IS_WINDOWS = sys.platform == "win32"

# chdman is a console program: on Windows, starting it from the windowed app
# would flash a console window for every run unless it's told not to.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

DISC_EXTENSIONS = (".cue", ".iso")

# Bundled files (the app icon) live next to this module when run from
# source, and in PyInstaller's resource folder (sys._MEIPASS) when frozen.
RESOURCE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def resource_path(name):
    return os.path.join(RESOURCE_DIR, name)


# ── Locating chdman ───────────────────────────────────────────────────────────
# Apps launched from Finder or a desktop launcher get a minimal PATH that
# leaves out Homebrew and ~/.local/bin, so look in the usual places too. On
# Windows, MAME (which includes chdman.exe) is unpacked into a folder of its
# own and isn't added to PATH, so look in the usual MAME folders.
def _windows_dirs():
    env = os.environ.get
    dirs = ["C:\\MAME"]
    for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        if env(var):
            dirs.append(os.path.join(env(var), "MAME"))
    if env("LOCALAPPDATA"):
        dirs.append(os.path.join(env("LOCALAPPDATA"), "Programs", "MAME"))
    if env("ChocolateyInstall"):
        dirs.append(os.path.join(env("ChocolateyInstall"), "bin"))
    home = os.path.expanduser("~")
    dirs += [os.path.join(home, "scoop", "shims"), os.path.join(home, "MAME")]
    return dirs


EXTRA_BIN_DIRS = _windows_dirs() if IS_WINDOWS else [
    "/opt/homebrew/bin",
    "/usr/local/bin",
    "/usr/bin",
    "/usr/games",  # some Debian-based setups put MAME tools here
    os.path.expanduser("~/.local/bin"),
]

# A chdman the user picked with "Locate chdman…", used ahead of any other.
_chosen_chdman = None


def set_chosen_chdman(path):
    global _chosen_chdman
    _chosen_chdman = path or None


def is_executable(path):
    return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)


def _search_path():
    dirs = os.environ.get("PATH", "").split(os.pathsep) + EXTRA_BIN_DIRS
    seen, out = set(), []
    for d in dirs:
        if d and d not in seen:
            seen.add(d)
            out.append(d)
    return os.pathsep.join(out)


def find_chdman():
    """Absolute path to chdman, or None if it isn't installed: the one the
    user chose if it's still there, else the first found on PATH or in the
    usual install folders."""
    if is_executable(_chosen_chdman):
        return _chosen_chdman
    return shutil.which("chdman", path=_search_path())


def find_homebrew():
    if not IS_MAC:
        return None
    return shutil.which("brew", path=_search_path())


def chdman_version(path):
    """The version chdman reports in its banner, e.g. "0.289", or None."""
    try:
        out = subprocess.run([path], capture_output=True, text=True, timeout=10,
                             stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"manager\s+(\d+\.\d+)", out.stdout + out.stderr)
    return m.group(1) if m else None


# ── Installing chdman ─────────────────────────────────────────────────────────
HOMEBREW_INSTALL = ('/bin/bash -c "$(curl -fsSL '
                    'https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"')


def linux_distro(os_release="/etc/os-release"):
    """'debian', 'fedora', 'arch' or None, from os-release's ID and ID_LIKE,
    so derivatives (Ubuntu, Mint, Nobara, Manjaro, EndeavourOS...) map to
    the family whose package manager they use."""
    ids = []
    try:
        with open(os_release) as f:
            for line in f:
                key, _, value = line.strip().partition("=")
                if key in ("ID", "ID_LIKE"):
                    ids += value.strip('"').lower().split()
    except OSError:
        return None
    for family, members in (("debian", ("debian", "ubuntu")),
                            ("fedora", ("fedora", "rhel", "centos")),
                            ("arch", ("arch", "archlinux"))):
        if any(i in members for i in ids):
            return family
    return None


LINUX_INSTALL = {
    "debian": ("sudo apt install mame-tools",
               "On Ubuntu, mame-tools is in the Universe repository."),
    "fedora": ("sudo dnf install mame-tools", ""),
    "arch":   ("sudo pacman -S mame-tools", ""),
}


def install_instructions():
    """(command, note) to install chdman on this machine. command is None
    when there's no single command to suggest."""
    if IS_MAC:
        if find_homebrew() is None:
            return (HOMEBREW_INSTALL,
                    "chdman is installed with Homebrew. Install Homebrew with this "
                    "command first, then run: brew install mame")
        return ("brew install mame", "")
    if IS_LINUX:
        distro = linux_distro()
        if distro in LINUX_INSTALL:
            return LINUX_INSTALL[distro]
        return (None, "Install your distribution's MAME tools package "
                      "(usually called mame-tools), which provides chdman.")
    if IS_WINDOWS:
        return ("winget install MAMEdev.MAME",
                "chdman.exe comes with MAME. Install it with this command, or "
                "download MAME from mamedev.org and unpack it, then click "
                "Locate chdman… if CHDMAN doesn't find it on its own.")
    return (None, "Install MAME, which includes chdman.")


def check_requirements():
    """List of (name, ok, detail) for the startup check."""
    results = []
    if IS_MAC:
        brew = find_homebrew()
        results.append(("Homebrew", brew is not None, brew or "Not installed"))
    chdman = find_chdman()
    if chdman:
        version = chdman_version(chdman)
        detail = f"{chdman}  (version {version})" if version else chdman
    else:
        detail = "Not installed"
    results.append(("chdman", chdman is not None, detail))
    return results


# ── Disc mode ─────────────────────────────────────────────────────────────────
# "auto": .iso → createdvd (PS2 / PSP and other DVD-based dumps), else createcd
# "cd"  : always createcd (chdman also accepts a 2048-byte .iso as a CD)
# "dvd" : createdvd for .iso; .cue still uses createcd, since createdvd
#         can only read raw ISO data
DISC_MODES = ("auto", "cd", "dvd")


def resolve_command(path, mode):
    """The chdman subcommand to use for a source file."""
    if not path.lower().endswith(".iso"):
        return "createcd"
    return "createcd" if mode == "cd" else "createdvd"


def output_path(source, folder=None):
    """Where the .chd for source goes: folder if given, else beside source."""
    base = os.path.splitext(os.path.basename(source))[0] + ".chd"
    return os.path.join(folder or os.path.dirname(source), base)


def collect_disc_images(paths):
    """Expand dropped or chosen paths into disc images: files are kept if
    they're .cue / .iso, folders are searched recursively."""
    found = []
    for path in paths:
        if os.path.isdir(path):
            for root, dirs, files in os.walk(path):
                dirs.sort()
                for name in sorted(files):
                    if name.lower().endswith(DISC_EXTENSIONS) and not name.startswith("."):
                        found.append(os.path.join(root, name))
        elif path.lower().endswith(DISC_EXTENSIONS):
            found.append(path)
    return found


# ── Multi-disc playlists ──────────────────────────────────────────────────────
# Matches the disc tag in names like "Game (USA) (Disc 2)", "Game [CD1]" or
# "Game (Disk 1 of 3)" (Redump and No-Intro use "(Disc N)").
_DISC_RE = re.compile(r"\s*[(\[]\s*(?:disc|disk|cd)\s*(\d+)(?:\s*of\s*\d+)?\s*[)\]]",
                      re.IGNORECASE)


def _parse_disc_tag(name):
    m = _DISC_RE.search(name)
    if not m:
        return None
    title = " ".join((name[:m.start()] + name[m.end():]).split())
    return (title, int(m.group(1))) if title else None


def disc_info(path):
    """(title, disc number) for a multi-disc image, e.g.
    "Game (USA) (Disc 2).cue" → ("Game (USA)", 2), or None if the name
    has no disc tag. The title keeps every other tag, so different
    regions or revisions stay separate games."""
    return _parse_disc_tag(os.path.splitext(os.path.basename(path))[0])


def _playlist_folder(path, info):
    """Where a disc's playlist goes: beside the disc, or one level up when
    the disc sits in a folder of its own named after it, as in
    "Game (Disc 1)/Game (Disc 1).chd" and "Game (Disc 2)/Game (Disc 2).chd"."""
    folder = os.path.dirname(path)
    if _parse_disc_tag(os.path.basename(folder)) == info:
        return os.path.dirname(folder)
    return folder


def m3u_groups(paths):
    """Group .chd paths into multi-disc games: {m3u path: [.chd paths in
    disc order]}. A game gets a playlist when at least two of its discs
    share a folder, or sit in per-disc folders side by side; the .m3u goes
    in that shared folder."""
    groups = {}
    for path in dict.fromkeys(paths):
        info = disc_info(path)
        if info:
            title, number = info
            key = os.path.join(_playlist_folder(path, info), title + ".m3u")
            groups.setdefault(key, []).append((number, os.path.basename(path), path))
    return {m3u: [p for _, _, p in sorted(discs)]
            for m3u, discs in groups.items()
            if len({n for n, _, _ in discs}) >= 2}


def m3u_text(m3u_path, chd_paths):
    """Playlist contents: one disc per line, as a path relative to the
    playlist (always with "/", which emulators accept on every platform)."""
    base = os.path.dirname(m3u_path)
    return "".join(os.path.relpath(p, base).replace(os.sep, "/") + "\n"
                   for p in chd_paths)


# ── Checksums ─────────────────────────────────────────────────────────────────
HASH_CHUNK = 4 * 1024 * 1024
_CUE_FILE_RE = re.compile(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))\s+\S+', re.IGNORECASE)


def source_files(path):
    """The files that make up a disc image, in Redump dat order: each track
    file a .cue references followed by the .cue itself, or just the .iso."""
    if not path.lower().endswith(".cue"):
        return [path]
    tracks = []
    try:
        with open(path, errors="replace") as f:
            for line in f:
                m = _CUE_FILE_RE.match(line)
                if m:
                    name = m.group(1) or m.group(2)
                    tracks.append(os.path.join(os.path.dirname(path), name))
    except OSError:
        pass
    return tracks + [path]


class Cancelled(Exception):
    pass


def hash_file(path, on_bytes=None, cancelled=None):
    """Size, CRC32, MD5 and SHA-1 of a file, computed in one pass.
    on_bytes(n) is called after each chunk; cancelled() is polled and
    raises Cancelled when it returns True."""
    crc, md5, sha1, size = 0, hashlib.md5(), hashlib.sha1(), 0
    with open(path, "rb") as f:
        while chunk := f.read(HASH_CHUNK):
            if cancelled and cancelled():
                raise Cancelled
            crc = zlib.crc32(chunk, crc)
            md5.update(chunk)
            sha1.update(chunk)
            size += len(chunk)
            if on_bytes:
                on_bytes(len(chunk))
    return {"size": size, "crc32": f"{crc:08x}",
            "md5": md5.hexdigest(), "sha1": sha1.hexdigest()}


# ── Run report ────────────────────────────────────────────────────────────────
def disc_size(path):
    """(total bytes, missing files) for the files that make up a disc image:
    each track a .cue references plus the .cue itself, or just the .iso."""
    total, missing = 0, []
    for f in source_files(path):
        try:
            total += os.path.getsize(f)
        except OSError:
            missing.append(f)
    return total, missing


def format_size(n, binary=IS_WINDOWS):
    """A size in the units the platform's file manager uses: 1024-based on
    Windows, like Explorer, and 1000-based elsewhere, like Finder and
    GNOME Files."""
    sign = "-" if n < 0 else ""
    n = abs(n)
    base = 1024 if binary else 1000
    if n < base:
        return f"{sign}{n} byte{'s' if n != 1 else ''}"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= base
        if n < base or unit == "TB":
            break
    decimals = 2 if n < 10 else 1 if n < 100 else 0
    return f"{sign}{n:.{decimals}f} {unit}"


def format_duration(seconds):
    """e.g. "45s", "3m 05s", "1h 02m"."""
    s = int(round(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    return f"{s // 3600}h {s % 3600 // 60:02d}m"


def format_percent(fraction):
    return f"{fraction * 100:.1f}%"


REPORT_STATUS = {"done": "Converted", "existing": "Already converted",
                 "failed": "Failed"}


@dataclass
class ReportRow:
    """One disc in a run report. status is "done" (converted in this run),
    "existing" (its .chd was already there, so it was skipped) or
    "failed"."""
    source: str
    output: str = ""
    status: str = "done"
    note: str = ""
    source_size: int | None = None
    source_files: int = 1
    missing_files: int = 0
    chd_size: int | None = None
    seconds: float | None = None

    @property
    def ratio(self):
        """CHD size as a fraction of the source size, or None."""
        if self.chd_size is None or not self.source_size or self.missing_files:
            return None
        return self.chd_size / self.source_size

    @property
    def saved(self):
        """Bytes saved by the CHD (negative if it's larger), or None."""
        if self.ratio is None:
            return None
        return self.source_size - self.chd_size


def report_row(source, output, status, note="", seconds=None):
    """A ReportRow with the source and CHD sizes read from disk."""
    size, missing = disc_size(source)
    chd_size = None
    if status in ("done", "existing"):
        try:
            chd_size = os.path.getsize(output)
        except OSError:
            pass
    return ReportRow(source, output, status, note, size,
                     len(source_files(source)), len(missing), chd_size, seconds)


def report_totals(rows):
    """Counts per status, and the sizes summed over the discs converted in
    this run (discs that were already converted aren't counted)."""
    counted = [r for r in rows if r.status == "done" and r.ratio is not None]
    source = sum(r.source_size for r in counted)
    chd = sum(r.chd_size for r in counted)
    return {
        "done": sum(r.status == "done" for r in rows),
        "existing": sum(r.status == "existing" for r in rows),
        "failed": sum(r.status == "failed" for r in rows),
        "counted": len(counted),
        "source_size": source,
        "chd_size": chd,
        "saved": source - chd,
        "ratio": chd / source if source else None,
    }


def _plural(n, word):
    return f"{n} {word}{'s' if n != 1 else ''}"


def report_counts(totals):
    """e.g. "3 converted, 1 already converted, 1 failed"."""
    parts = [f"{totals['done']} converted"]
    if totals["existing"]:
        parts.append(f"{totals['existing']} already converted")
    if totals["failed"]:
        parts.append(f"{totals['failed']} failed")
    return ", ".join(parts)


def report_size_summary(totals):
    """e.g. "2.10 GB → 812 MB (38.6% of the original size), 1.29 GB saved",
    or "" when nothing was converted."""
    if not totals["counted"]:
        return ""
    saved = totals["saved"]
    return (f"{format_size(totals['source_size'])} → {format_size(totals['chd_size'])} "
            f"({format_percent(totals['ratio'])} of the original size), "
            + (f"{format_size(saved)} saved" if saved >= 0
               else f"{format_size(-saved)} larger"))


def report_text(rows, when="", elapsed=None, stopped=False):
    """The report as plain text, for copying or saving."""
    totals = report_totals(rows)
    title = f"CHDMAN {VERSION} run report" + (f", {when}" if when else "")
    lines = [title, "=" * len(title), ""]
    summary = report_counts(totals)
    if elapsed is not None:
        summary += f" in {format_duration(elapsed)}"
    if stopped:
        summary += " (stopped early)"
    lines.append(summary)
    sizes = report_size_summary(totals)
    if sizes:
        lines.append(f"Size: {sizes}")
    for r in rows:
        lines += ["", os.path.splitext(os.path.basename(r.source))[0]]
        files = f"  ({_plural(r.source_files, 'file')})" if r.source_files > 1 else ""
        lines.append(f"  in      {r.source}{files}")
        if r.output:
            lines.append(f"  out     {r.output}")
        if r.ratio is not None:
            saved = r.saved
            lines.append(f"  size    {format_size(r.source_size)} → {format_size(r.chd_size)}"
                         f"  ({format_percent(r.ratio)}, "
                         + (f"{format_size(saved)} saved)" if saved >= 0
                            else f"{format_size(-saved)} larger)"))
        elif r.source_size is not None:
            lines.append(f"  size    {format_size(r.source_size)}")
        if r.missing_files:
            lines.append(f"  note    {_plural(r.missing_files, 'source file')} missing")
        if r.seconds is not None and r.status == "done":
            lines.append(f"  time    {format_duration(r.seconds)}")
        status = REPORT_STATUS.get(r.status, r.status)
        if r.note and r.status == "failed":
            status += f": {r.note}"
        lines.append(f"  status  {status}")
    return "\n".join(lines) + "\n"


def report_csv(rows):
    """The report as CSV, with exact byte counts for spreadsheets."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["Status", "Source", "Output", "Source bytes", "CHD bytes",
                "Ratio (%)", "Saved bytes", "Seconds", "Note"])
    for r in rows:
        w.writerow([
            REPORT_STATUS.get(r.status, r.status), r.source, r.output,
            "" if r.source_size is None else r.source_size,
            "" if r.chd_size is None else r.chd_size,
            "" if r.ratio is None else f"{r.ratio * 100:.2f}",
            "" if r.saved is None else r.saved,
            "" if r.seconds is None else f"{r.seconds:.1f}",
            r.note,
        ])
    return out.getvalue()


# ── chdman output ─────────────────────────────────────────────────────────────
# chdman redraws its progress line in place with "\r", e.g.
#   "Compressing, 82.1% complete... (ratio=45.0%)  \r"
_PROGRESS_RE = re.compile(r"^\s*(\w+), (\d+(?:\.\d+)?)% complete")


def parse_progress(line):
    """(phase, percent) for a chdman progress line, else None."""
    m = _PROGRESS_RE.match(line)
    return (m.group(1), float(m.group(2))) if m else None


def iter_output(stream):
    """Yield text lines from a binary stream, splitting on both "\\n" and
    "\\r" so chdman's in-place progress updates arrive one at a time."""
    buf = b""
    while True:
        chunk = stream.read1(4096) if hasattr(stream, "read1") else stream.read(4096)
        if not chunk:
            break
        buf += chunk
        parts = re.split(rb"\r\n|\r|\n", buf)
        buf = parts.pop()
        for part in parts:
            yield part.decode("utf-8", "replace")
    if buf:
        yield buf.decode("utf-8", "replace")


# ── Settings (persist between launches) ───────────────────────────────────────
def settings_path():
    if IS_MAC:
        base = os.path.expanduser("~/Library/Application Support/CHDMAN")
    elif IS_WINDOWS:
        base = os.path.join(os.environ.get("APPDATA")
                            or os.path.expanduser("~\\AppData\\Roaming"), "CHDMAN")
    else:
        base = os.path.join(os.environ.get("XDG_CONFIG_HOME")
                            or os.path.expanduser("~/.config"), "chdman")
    return os.path.join(base, "settings.json")


def load_settings():
    try:
        with open(settings_path()) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(settings):
    path = settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump(settings, f, indent=2)
    except OSError:
        pass  # non-fatal: the settings just won't stick
