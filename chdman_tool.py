#!/usr/bin/env python3
"""CHDMAN — batch convert .cue / .iso disc images to .chd with chdman.

A Qt (PySide6) app: native controls on macOS, and the desktop's own style on
Linux (GNOME, KDE and the rest). The platform-independent logic lives in
chdman_core.py."""
import getpass
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import (QAbstractTableModel, QByteArray, QEvent, QFileInfo,
                            QModelIndex, QObject, QPoint, QRect, QSize, Qt,
                            QTimer, QUrl, Signal)
from PySide6.QtGui import (QAction, QActionGroup, QColor, QDesktopServices, QFont,
                           QFontDatabase, QGuiApplication, QIcon, QKeySequence,
                           QPainter, QPalette, QPen, QPixmap, QTextCharFormat,
                           QTextCursor)
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox,
                               QComboBox, QDialog, QDialogButtonBox,
                               QFileDialog, QFileIconProvider, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMainWindow, QMenu, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton,
                               QSizePolicy, QSplitter, QStyle,
                               QStyledItemDelegate, QTableView,
                               QTableWidget, QTableWidgetItem, QToolBar,
                               QVBoxLayout, QWidget)

import chdman_core as core
from chdman_core import IS_LINUX, IS_MAC, IS_WINDOWS, VERSION

APP_ID = "io.github.omarhoblos.chdman"
REPO_URL = "https://github.com/omarhoblos/CHDMAN-GUI"
DOCS_URL = "https://docs.mamedev.org/tools/chdman.html"
FILE_MANAGER = "Finder" if IS_MAC else "File Explorer" if IS_WINDOWS else "File Manager"


# ── Look ──────────────────────────────────────────────────────────────────────
def is_dark(palette=None):
    palette = palette or QApplication.palette()
    return palette.color(QPalette.Window).lightness() < 128


def system_color(name):
    """macOS system colours, in their light or dark variant."""
    light, dark = {
        "green":  ("#28A745", "#32D74B"),
        "red":    ("#E0352B", "#FF453A"),
        "orange": ("#E8890C", "#FF9F0A"),
    }[name]
    return QColor(dark if is_dark() else light)


def themed_icon(sf_symbol, freedesktop, fallback=None):
    """An SF Symbol on macOS, the desktop icon theme's icon on Linux."""
    if IS_MAC:
        icon = QIcon.fromTheme(sf_symbol)
        if not icon.isNull():
            return icon
    icon = QIcon.fromTheme(freedesktop)
    if icon.isNull() and fallback is not None:
        icon = QIcon.fromTheme(fallback)
    return icon


def status_icon(status, size=16):
    """Small coloured status badge: hollow circle while waiting, green check
    when done, red cross when failed."""
    dpr = 2.0
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r = QRect(1, 1, size - 2, size - 2)
    grey = QApplication.palette().color(QPalette.PlaceholderText)
    if status == "pending":
        p.setPen(QPen(grey, 1.4))
        p.drawEllipse(r)
    else:
        color = system_color("green" if status == "done" else "red")
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(r)
        pen = QPen(QColor("white"), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        s = size
        if status == "done":
            p.drawPolyline([QPoint(int(s * .30), int(s * .52)),
                            QPoint(int(s * .45), int(s * .66)),
                            QPoint(int(s * .70), int(s * .36))])
        else:
            a, b = int(s * .34), int(s * .66)
            p.drawLine(a, a, b, b)
            p.drawLine(a, b, b, a)
    p.end()
    return QIcon(pm)


# ── Sounds ────────────────────────────────────────────────────────────────────
def play_sound(success):
    """The system's completion or error sound, if the platform has one."""
    try:
        if IS_MAC:
            name = "Glass" if success else "Basso"
            path = f"/System/Library/Sounds/{name}.aiff"
            if os.path.exists(path):
                subprocess.Popen(["afplay", path])
        elif IS_WINDOWS:
            import winsound
            winsound.MessageBeep(winsound.MB_OK if success else winsound.MB_ICONHAND)
        elif IS_LINUX and shutil.which("canberra-gtk-play"):
            subprocess.Popen(["canberra-gtk-play", "-i",
                              "complete" if success else "dialog-error"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def remove_file(path, attempts=10):
    """Delete path if it exists. Windows can keep a file locked for a moment
    after the process writing it is killed, so retry briefly."""
    for _ in range(attempts):
        try:
            os.remove(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.2)


def reveal_in_file_manager(path):
    """Show path selected in Finder / the file manager."""
    if IS_MAC:
        subprocess.Popen(["open", "-R", path])
        return
    if IS_WINDOWS:
        # explorer wants /select,"path" as it is, which list-style
        # arguments would quote the wrong way.
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        return
    if IS_LINUX and shutil.which("gdbus"):
        uri = QUrl.fromLocalFile(path).toString()
        try:
            subprocess.run(
                ["gdbus", "call", "--session",
                 "--dest", "org.freedesktop.FileManager1",
                 "--object-path", "/org/freedesktop/FileManager1",
                 "--method", "org.freedesktop.FileManager1.ShowItems",
                 f"['{uri}']", ""],
                check=True, timeout=5,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except (OSError, subprocess.SubprocessError):
            pass
    QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))


# ═══════════════════════════════════════════════════════════════════════════════
#  QUEUE MODEL
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class Job:
    path: str
    status: str = "pending"   # pending, active, done, failed
    phase: str = ""           # Hashing / Converting / Verifying while active
    percent: float = 0.0      # progress through the current phase
    fraction: float = 0.0     # progress through the whole job, 0–1
    cmd: str = ""
    output: str = ""
    note: str = ""
    in_run: bool = False
    mode: str = ""            # "cd" / "dvd" set for this disc; "" follows Disc type
    started: float = 0.0      # time.monotonic() when its conversion started

    @property
    def is_iso(self):
        return self.path.lower().endswith(".iso")

    @property
    def type_editable(self):
        """Only an .iso can be either type (createdvd can't read a .cue),
        and only before it's converted."""
        return self.is_iso and self.status in ("pending", "failed")


COL_NAME, COL_TYPE, COL_FOLDER, COL_STATUS = range(4)
HEADERS = ("Name", "Type", "Location", "Status")


def short_dir(path):
    d = os.path.dirname(path)
    home = os.path.expanduser("~")
    return "~" + d[len(home):] if d == home or d.startswith(home + os.sep) else d


class JobModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.jobs = []
        self.disc_mode = "auto"
        self._icons = QFileIconProvider()
        self._icon_cache = {}
        self._status_icons = {}

    # Qt model API
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.jobs)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return HEADERS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        job, col = self.jobs[index.row()], index.column()
        if role == Qt.DisplayRole:
            if col == COL_NAME:
                return os.path.basename(job.path)
            if col == COL_TYPE:
                kind = "DVD" if self.command_for(job) == "createdvd" else "CD"
                return f"{kind} ▾" if job.type_editable else kind
            if col == COL_FOLDER:
                return short_dir(job.path)
            if col == COL_STATUS:
                return self.status_text(job)
        elif role == Qt.DecorationRole:
            if col == COL_NAME:
                return self._file_icon(job.path)
            if col == COL_STATUS and job.status != "active":
                return self._status_icon(job.status)
        elif role == Qt.ToolTipRole:
            if col in (COL_NAME, COL_FOLDER):
                return job.path
            if col == COL_TYPE:
                tip = f"chdman {self.command_for(job)}"
                if not job.is_iso:
                    return tip + " (a .cue is always converted as a CD)"
                if job.mode:
                    tip += " (set for this disc)"
                if job.type_editable:
                    tip += "\nClick to choose CD or DVD for this disc"
                return tip
            if col == COL_STATUS and job.note:
                return job.note
        elif role == Qt.ForegroundRole and col in (COL_TYPE, COL_FOLDER):
            if col == COL_TYPE and job.mode:   # chosen for this disc: full colour
                return None
            return QApplication.palette().color(QPalette.PlaceholderText)
        elif role == Qt.TextAlignmentRole and col == COL_TYPE:
            return int(Qt.AlignCenter)
        elif role == Qt.UserRole:
            return job
        return None

    # Helpers
    def command_for(self, job):
        """The chdman command a job uses: fixed once it starts, otherwise
        its own CD/DVD choice, or else the Disc type default."""
        return job.cmd or core.resolve_command(job.path, job.mode or self.disc_mode)

    def default_kind(self, job):
        return "DVD" if core.resolve_command(job.path, self.disc_mode) == "createdvd" else "CD"

    @staticmethod
    def status_text(job):
        if job.status == "active":
            return f"{job.phase} {job.percent:.0f}%" if job.phase else "Starting…"
        if job.status == "done":
            return job.note if job.note == "Already converted" else "Done"
        if job.status == "failed":
            return "Failed"
        return "Waiting"

    def _file_icon(self, path):
        ext = os.path.splitext(path)[1].lower()
        if ext not in self._icon_cache:
            self._icon_cache[ext] = self._icons.icon(QFileInfo(path))
        return self._icon_cache[ext]

    def _status_icon(self, status):
        if status not in self._status_icons:
            self._status_icons[status] = status_icon(status)
        return self._status_icons[status]

    def refresh_style(self):
        """Redraw icons after the system switches light / dark mode."""
        self._status_icons.clear()
        self.refresh_all()

    def add(self, paths):
        known = {j.path for j in self.jobs}
        new = [Job(p) for p in dict.fromkeys(paths) if p not in known]
        if new:
            start = len(self.jobs)
            self.beginInsertRows(QModelIndex(), start, start + len(new) - 1)
            self.jobs.extend(new)
            self.endInsertRows()
        return new

    def remove(self, jobs):
        for job in jobs:
            if job.status == "active" or job not in self.jobs:
                continue
            row = self.jobs.index(job)
            self.beginRemoveRows(QModelIndex(), row, row)
            del self.jobs[row]
            self.endRemoveRows()

    def job_changed(self, job):
        if job in self.jobs:
            row = self.jobs.index(job)
            self.dataChanged.emit(self.index(row, 0), self.index(row, len(HEADERS) - 1))

    def refresh_all(self):
        if self.jobs:
            self.dataChanged.emit(self.index(0, 0),
                                  self.index(len(self.jobs) - 1, len(HEADERS) - 1))

    def count(self, status):
        return sum(1 for j in self.jobs if j.status == status)


class StatusDelegate(QStyledItemDelegate):
    """Draws a native progress bar in the Status cell of the active job."""

    def paint(self, painter, option, index):
        job = index.data(Qt.UserRole)
        if job is None or job.status != "active":
            return super().paint(painter, option, index)

        self.initStyleOption(option, index)
        widget = option.widget
        style = widget.style() if widget else QApplication.style()
        text = option.text
        option.text = ""
        style.drawControl(QStyle.CE_ItemViewItem, option, painter, widget)

        # A slim capsule bar in the accent colour, like Finder's copy progress.
        # (macOS's style can't draw its native bar inside an item view.)
        rect = option.rect.adjusted(6, 0, -6, 0)
        text_w = option.fontMetrics.horizontalAdvance("Converting 100%") + 4
        bar_w = max(30, rect.width() - text_w - 8)
        bar_h = 6
        bar = QRect(rect.left(), rect.center().y() - bar_h // 2 + 1, bar_w, bar_h)

        selected = bool(option.state & QStyle.State_Selected)
        pal = option.palette
        ink = pal.color(QPalette.HighlightedText if selected else QPalette.Text)
        track = QColor(ink)
        track.setAlpha(45)
        fill = ink if selected else pal.color(QPalette.Highlight)

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(bar, bar_h / 2, bar_h / 2)
        done_w = int(bar.width() * max(0.0, min(job.percent, 100.0)) / 100)
        if done_w > 0:
            painter.setBrush(fill)
            painter.drawRoundedRect(QRect(bar.left(), bar.top(), max(done_w, bar_h), bar_h),
                                    bar_h / 2, bar_h / 2)
        painter.setPen(ink)
        painter.drawText(QRect(bar.right() + 8, rect.top(), text_w, rect.height()),
                         Qt.AlignVCenter | Qt.AlignLeft, text)
        painter.restore()


class QueueView(QTableView):
    """The queue table. Accepts dropped files and folders, and shows a hint
    while empty."""
    files_dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_over = False
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setIconSize(QSize(16, 16))
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(26)
        self.horizontalHeader().setHighlightSections(False)
        self.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setItemDelegateForColumn(COL_STATUS, StatusDelegate(self))

    def setup_columns(self):
        h = self.horizontalHeader()
        h.setSectionResizeMode(COL_NAME, QHeaderView.Stretch)
        h.setSectionResizeMode(COL_TYPE, QHeaderView.Fixed)
        h.setSectionResizeMode(COL_FOLDER, QHeaderView.Interactive)
        h.setSectionResizeMode(COL_STATUS, QHeaderView.Fixed)
        self.setColumnWidth(COL_TYPE, 66)
        self.setColumnWidth(COL_FOLDER, 220)
        self.setColumnWidth(COL_STATUS, 200)

    # Drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._set_drag(True)
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragLeaveEvent(self, e):
        self._set_drag(False)

    def dropEvent(self, e):
        self._set_drag(False)
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            e.acceptProposedAction()
            self.files_dropped.emit(paths)

    def _set_drag(self, on):
        self._drag_over = on
        self.viewport().update()

    def paintEvent(self, e):
        super().paintEvent(e)
        empty = self.model() is None or self.model().rowCount() == 0
        if not (empty or self._drag_over):
            return
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.Antialiasing)
        rect = self.viewport().rect()
        pal = self.palette()
        if empty:
            dim = pal.color(QPalette.PlaceholderText)
            icon = themed_icon("opticaldisc", "media-optical", "drive-optical")
            if not icon.isNull():
                size = 48
                pm = icon.pixmap(size, size)
                if IS_MAC:  # SF Symbols are templates: tint to match the text
                    tinted = QPixmap(pm.size())
                    tinted.setDevicePixelRatio(pm.devicePixelRatio())
                    tinted.fill(Qt.transparent)
                    tp = QPainter(tinted)
                    tp.drawPixmap(0, 0, pm)
                    tp.setCompositionMode(QPainter.CompositionMode_SourceIn)
                    tp.fillRect(tinted.rect(), dim)
                    tp.end()
                    pm = tinted
                p.drawPixmap(rect.center().x() - size // 2, rect.center().y() - 70, pm)
            title = QFont(self.font())
            title.setPointSizeF(title.pointSizeF() + 4)
            title.setWeight(QFont.DemiBold)
            p.setFont(title)
            p.setPen(dim)
            p.drawText(rect.adjusted(0, 0, 0, 0).translated(0, 0),
                       Qt.AlignCenter, "Drop .cue or .iso files here")
            p.setFont(self.font())
            p.drawText(rect.translated(0, 28), Qt.AlignCenter,
                       "Folders are searched for disc images. Or click Add Files.")
        if self._drag_over:
            pen = QPen(pal.color(QPalette.Highlight), 3)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(rect.adjusted(3, 3, -3, -3), 6, 6)
        p.end()


# ═══════════════════════════════════════════════════════════════════════════════
#  CONVERSION WORKER
# ═══════════════════════════════════════════════════════════════════════════════

PHASE_WEIGHT = {"Hashing": 1, "Converting": 4, "Verifying": 1}


class Worker(QObject):
    """Converts one job on a background thread. Signals are delivered to the
    main thread, which owns the model."""
    log = Signal(str, str)                # text, kind
    progress = Signal(object)             # job
    finished = Signal(object, str, str)   # job, status, note

    def __init__(self, job, hash_source, verify):
        super().__init__()
        self.job = job
        self.hash_source = hash_source
        self.verify = verify
        self.phases = ((["Hashing"] if hash_source else []) + ["Converting"]
                       + (["Verifying"] if verify else []))
        self._cancel = threading.Event()
        self._proc = None
        self._last_reported = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def wait(self, timeout):
        self._thread.join(timeout)

    def cancel(self):
        self._cancel.set()
        proc = self._proc
        if proc is not None:
            try:
                proc.terminate()
            except OSError:
                pass

    def _cancelled(self):
        return self._cancel.is_set()

    def _report(self, phase, percent):
        key = (phase, round(percent * 2))   # every half percent
        if key == self._last_reported:
            return
        self._last_reported = key
        total = sum(PHASE_WEIGHT[p] for p in self.phases)
        before = sum(PHASE_WEIGHT[p] for p in self.phases[:self.phases.index(phase)])
        self.job.phase = phase
        self.job.percent = percent
        self.job.fraction = (before + PHASE_WEIGHT[phase] * percent / 100) / total
        self.progress.emit(self.job)

    def _run(self):
        job = self.job
        status, note = "done", ""
        created_output = False
        try:
            if self.hash_source:
                self._report("Hashing", 0)
                self._hash_sources()

            if os.path.exists(job.output):
                note = "Already converted"
                self.log.emit(f"Skipped: {job.output} already exists\n", "ok")
            else:
                self._report("Converting", 0)
                out_dir = os.path.dirname(job.output)
                if out_dir:
                    os.makedirs(out_dir, exist_ok=True)
                created_output = True
                code = self._chdman([job.cmd, "-i", job.path, "-o", job.output],
                                    "Converting")
                if code != 0:
                    status, note = "failed", f"chdman exited with code {code}"
                    self.log.emit(f"Failed: chdman exited with code {code}\n", "error")

            if status == "done" and self.verify:
                self._report("Verifying", 0)
                self.log.emit("\nVerifying CHD…\n", "header")
                code = self._chdman(["verify", "-i", job.output], "Verifying")
                if code == 0:
                    self.log.emit("Verified: CHD data matches its SHA-1\n", "ok")
                else:
                    status, note = "failed", "Verification failed. The CHD may be corrupt."
                    self.log.emit(f"Verification failed (exit {code}). "
                                  "The CHD may be corrupt.\n", "error")
            if status == "done":
                self.log.emit("Done\n", "ok")
        except core.Cancelled:
            status = "cancelled"
            self.log.emit("Stopped\n", "error")
        except FileNotFoundError:
            status, note = "failed", "chdman isn't installed"
            self.log.emit("chdman isn't installed. Choose Help ▸ Check Requirements "
                          "to install it.\n", "error")
        except OSError as e:
            status, note = "failed", str(e)
            self.log.emit(f"Error: {e}\n", "error")
        finally:
            self._proc = None
            # Don't leave a half-written .chd behind after Stop.
            if status == "cancelled" and created_output:
                remove_file(job.output)
            self.finished.emit(job, status, note)

    def _chdman(self, args, phase):
        """Run chdman, logging its output and reporting its progress.
        Returns the exit code."""
        chdman = core.find_chdman()
        if chdman is None:
            raise FileNotFoundError("chdman")
        if self._cancelled():
            raise core.Cancelled
        proc = subprocess.Popen([chdman, *args], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                creationflags=core.NO_WINDOW)
        self._proc = proc
        if self._cancelled():
            proc.terminate()
        for line in core.iter_output(proc.stdout):
            progress = core.parse_progress(line)
            if progress:
                self._report(phase, progress[1])
            elif line.strip():
                self.log.emit(line.rstrip() + "\n", "")
        code = proc.wait()
        self._proc = None
        if self._cancelled():
            raise core.Cancelled
        return code

    def _hash_sources(self):
        """Log size / CRC32 / MD5 / SHA-1 for each source file, for matching
        against Redump or No-Intro dats. Missing files are reported, not
        fatal: chdman fails on them with its own error."""
        self.log.emit("Source checksums\n", "header")
        files = core.source_files(self.job.path)
        total = sum(os.path.getsize(f) for f in files if os.path.isfile(f)) or 1
        done = 0

        def on_bytes(n):
            nonlocal done
            done += n
            self._report("Hashing", min(100.0, done * 100 / total))

        for f in files:
            self.log.emit(f"{os.path.basename(f)}\n", "")
            try:
                h = core.hash_file(f, on_bytes, self._cancelled)
            except OSError as e:
                self.log.emit(f"    could not read: {e.strerror}\n", "error")
                continue
            self.log.emit(f"    size   {h['size']}\n"
                          f"    crc32  {h['crc32']}\n"
                          f"    md5    {h['md5']}\n"
                          f"    sha1   {h['sha1']}\n", "dim")
        self.log.emit("\n", "")


# ═══════════════════════════════════════════════════════════════════════════════
#  REQUIREMENTS DIALOG
# ═══════════════════════════════════════════════════════════════════════════════

class RequirementsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Requirements")
        self.setModal(True)
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        self._body = QWidget()
        layout.addWidget(self._body)

        buttons = QDialogButtonBox()
        self._recheck = buttons.addButton("Check Again", QDialogButtonBox.ResetRole)
        self._recheck.clicked.connect(self._populate)
        locate = buttons.addButton("Locate chdman…", QDialogButtonBox.ActionRole)
        locate.setToolTip("Choose the chdman program yourself, if it's installed "
                          "somewhere CHDMAN doesn't look")
        locate.clicked.connect(self._locate)
        ok = buttons.addButton(QDialogButtonBox.Ok)
        ok.clicked.connect(self.accept)
        ok.setDefault(True)
        layout.addWidget(buttons)
        self._populate()

    def _populate(self):
        results = core.check_requirements()
        all_ok = all(ok for _, ok, _ in results)

        old = self._body
        self._body = QWidget()
        self.layout().replaceWidget(old, self._body)
        old.deleteLater()

        outer = QHBoxLayout(self._body)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(16)
        icon = QLabel()
        icon.setPixmap(QApplication.windowIcon().pixmap(64, 64))
        icon.setAlignment(Qt.AlignTop)
        outer.addWidget(icon)

        col = QVBoxLayout()
        col.setSpacing(10)
        outer.addLayout(col, 1)

        title = QLabel("CHDMAN is ready to go." if all_ok
                       else "CHDMAN needs chdman to convert disc images.")
        f = title.font()
        f.setWeight(QFont.Bold)
        f.setPointSizeF(f.pointSizeF() + 1)
        title.setFont(f)
        title.setWordWrap(True)
        col.addWidget(title)

        form = QFormLayout()
        form.setHorizontalSpacing(10)
        form.setFormAlignment(Qt.AlignLeft | Qt.AlignTop)
        for name, ok, detail in results:
            row = QHBoxLayout()
            badge = QLabel()
            badge.setPixmap(status_icon("done" if ok else "failed").pixmap(16, 16))
            row.addWidget(badge)
            text = QLabel(detail)
            text.setTextInteractionFlags(Qt.TextSelectableByMouse)
            row.addWidget(text, 1)
            form.addRow(f"{name}:", row)
        col.addLayout(form)

        if not all_ok:
            command, note = core.install_instructions()
            if note:
                lbl = QLabel(note)
                lbl.setWordWrap(True)
                col.addWidget(lbl)
            if command:
                if not note:
                    col.addWidget(QLabel("Install it by running this in a terminal:"))
                row = QHBoxLayout()
                field = QLineEdit(command)
                field.setReadOnly(True)
                field.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
                field.setCursorPosition(0)
                row.addWidget(field, 1)
                copy = QPushButton("Copy")
                copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(command))
                row.addWidget(copy)
                if IS_MAC or IS_WINDOWS:
                    term = QPushButton("Open in Terminal" if IS_MAC else "Run in PowerShell")
                    term.clicked.connect(lambda: self._open_terminal(command))
                    row.addWidget(term)
                col.addLayout(row)
                hint = QLabel("Then click Check Again.")
                hint.setStyleSheet("color: palette(placeholder-text);")
                col.addWidget(hint)
        self.adjustSize()

    @staticmethod
    def _open_terminal(command):
        if IS_WINDOWS:
            subprocess.Popen(["powershell", "-NoExit", "-Command", command],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
            return
        escaped = command.replace("\\", "\\\\").replace('"', '\\"')
        script = (f'tell application "Terminal"\n activate\n'
                  f' do script "{escaped}"\nend tell')
        subprocess.Popen(["osascript", "-e", script])

    def _locate(self):
        """Let the user pick chdman, check it really is chdman, and remember
        it for next time."""
        found = core.find_chdman()
        if found:
            start = os.path.dirname(found)
        elif IS_WINDOWS and os.path.isdir("C:\\MAME"):
            start = "C:\\MAME"
        else:
            start = os.path.expanduser("~")
        filters = "chdman (chdman.exe);;Programs (*.exe)" if IS_WINDOWS else ""
        path, _ = QFileDialog.getOpenFileName(self, "Locate chdman", start, filters)
        if not path:
            return
        path = os.path.normpath(path)
        if core.chdman_version(path) is None:
            QMessageBox.warning(
                self, "That isn't chdman",
                f"{os.path.basename(path)} didn't answer like chdman does. Choose "
                "the chdman program that comes with MAME.")
            return
        core.set_chosen_chdman(path)
        window = self.parent()
        if isinstance(window, MainWindow):
            window.settings["chdman_path"] = path
            core.save_settings(window.settings)
        self._populate()


# ═══════════════════════════════════════════════════════════════════════════════
#  MAIN WINDOW
# ═══════════════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════════════
#  RUN REPORT
# ═══════════════════════════════════════════════════════════════════════════════

TEXT = object()   # ReportDialog cell sort key: the cell's own text


class SortItem(QTableWidgetItem):
    """A cell that sorts by the key kept in UserRole, so "2.10 GB" sorts
    after "734 MB". Cells with no key ("—") sort first."""
    def __lt__(self, other):
        a, b = self.data(Qt.UserRole), other.data(Qt.UserRole)
        if a is None or b is None:
            return (a is None) and (b is not None)
        return a < b


class ReportDialog(QDialog):
    """Sizes and outcome of every disc in a run, with totals, and the same
    report as text or CSV to copy or save."""
    COLUMNS = ("Input", "Output", "Source Size", "CHD Size", "Ratio", "Saved",
               "Time", "Status")

    def __init__(self, report, parent=None):
        super().__init__(parent)
        self.report = report
        rows = report["rows"]
        self.setWindowTitle("Run Report")
        self.setSizeGripEnabled(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)

        totals = core.report_totals(rows)
        headline = QLabel(core.report_counts(totals))
        font = headline.font()
        font.setPointSizeF(font.pointSizeF() * 1.25)
        font.setBold(True)
        headline.setFont(font)
        layout.addWidget(headline)

        details = []
        sizes = core.report_size_summary(totals)
        if sizes:
            details.append(sizes)
        when = report["when"].strftime("%Y-%m-%d %H:%M")
        took = f"Took {core.format_duration(report['elapsed'])}, started {when}"
        if report["stopped"]:
            took += ". Stopped before the queue finished"
        details.append(took + ".")
        if totals["existing"]:
            details.append("Discs that were already converted aren't counted in the totals.")
        sub = QLabel("\n".join(details))
        sub.setStyleSheet("color: palette(placeholder-text);")
        sub.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(sub)

        table = QTableWidget(len(rows), len(self.COLUMNS))
        table.setHorizontalHeaderLabels(self.COLUMNS)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.verticalHeader().hide()
        right = Qt.AlignRight | Qt.AlignVCenter
        for i, r in enumerate(rows):
            def cell(col, text, sort=TEXT, tip=None, align=None, color=None):
                item = SortItem(text)
                item.setData(Qt.UserRole, text.lower() if sort is TEXT else sort)
                if tip:
                    item.setToolTip(tip)
                if align:
                    item.setTextAlignment(align)
                if color is not None:
                    item.setForeground(color)
                table.setItem(i, col, item)

            def size_cell(col, n):
                if n is None:
                    cell(col, "—", None, align=right)
                else:
                    cell(col, core.format_size(n), n, f"{n:,} bytes", right)

            files = f"\n{r.source_files} files" if r.source_files > 1 else ""
            missing = (f"\n{r.missing_files} missing, so the sizes aren't compared"
                       if r.missing_files else "")
            cell(0, os.path.basename(r.source), tip=r.source + files + missing)
            cell(1, os.path.basename(r.output) if r.output else "—", tip=r.output or None)
            size_cell(2, r.source_size)
            size_cell(3, r.chd_size)
            if r.ratio is None:
                cell(4, "—", None, align=right)
                cell(5, "—", None, align=right)
            else:
                cell(4, core.format_percent(r.ratio), r.ratio,
                     "CHD size as a percentage of the source size", right)
                cell(5, core.format_size(r.saved), r.saved, f"{r.saved:,} bytes", right,
                     system_color("red") if r.saved < 0 else None)
            if r.seconds is not None and r.status == "done":
                cell(6, core.format_duration(r.seconds), r.seconds, align=right)
            else:
                cell(6, "—", None, align=right)
            status = core.REPORT_STATUS.get(r.status, r.status)
            cell(7, status, tip=r.note or None,
                 color=system_color("red") if r.status == "failed" else None)
            # Double-click shows the .chd if there is one, else the source.
            table.item(i, 0).setData(Qt.UserRole + 1,
                                     r.output if r.chd_size is not None else r.source)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Interactive)
        table.resizeColumnsToContents()
        for col in (0, 1):
            table.setColumnWidth(col, min(table.columnWidth(col), 280))
        header.setStretchLastSection(True)
        # No sort column yet, so rows stay in queue order until a header is clicked.
        header.setSortIndicator(-1, Qt.AscendingOrder)
        table.setSortingEnabled(True)
        table.doubleClicked.connect(
            lambda index: reveal_in_file_manager(
                table.item(index.row(), 0).data(Qt.UserRole + 1)))
        table.setToolTip(f"Double-click a disc to show its file in {FILE_MANAGER}")
        self.table = table
        layout.addWidget(table, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        copy = buttons.addButton("Copy", QDialogButtonBox.ActionRole)
        copy.setToolTip("Copy the report as text")
        copy.clicked.connect(self._copy)
        save = buttons.addButton("Save…", QDialogButtonBox.ActionRole)
        save.setToolTip("Save the report as a text or CSV file")
        save.clicked.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        width = sum(table.columnWidth(c) for c in range(len(self.COLUMNS))) + 60
        self.resize(max(640, min(width, 1100)), min(520, 220 + 30 * len(rows)))

    def _text(self):
        r = self.report
        return core.report_text(r["rows"], r["when"].strftime("%Y-%m-%d %H:%M"),
                                r["elapsed"], r["stopped"])

    def _copy(self):
        QGuiApplication.clipboard().setText(self._text())

    def _save(self):
        window = self.parent()
        folder = (window.settings.get("last_report_dir") if window else None) \
            or os.path.expanduser("~")
        name = f"CHDMAN report {self.report['when'].strftime('%Y-%m-%d %H-%M')}.txt"
        csv_filter, txt_filter = "CSV (*.csv)", "Text (*.txt)"
        path, chosen = QFileDialog.getSaveFileName(
            self, "Save Report", os.path.join(folder, name),
            f"{txt_filter};;{csv_filter}")
        if not path:
            return
        as_csv = chosen == csv_filter or path.lower().endswith(".csv")
        if as_csv and not path.lower().endswith(".csv"):
            path = os.path.splitext(path)[0] + ".csv"
        try:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(core.report_csv(self.report["rows"]) if as_csv else self._text())
        except OSError as e:
            QMessageBox.warning(self, "Couldn't save the report",
                                f"{os.path.basename(path)}: {e.strerror}")
            return
        if window:
            window.settings["last_report_dir"] = os.path.dirname(path)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CHDMAN")
        self.settings = core.load_settings()
        core.set_chosen_chdman(self.settings.get("chdman_path"))
        self.model = JobModel(self)
        self.model.disc_mode = self.settings.get("disc_mode", "auto")
        if self.model.disc_mode not in core.DISC_MODES:
            self.model.disc_mode = "auto"
        self.out_folder = self.settings.get("output_folder", "")
        self.use_out_folder = bool(self.settings.get("use_output_folder")) and bool(self.out_folder)
        self.worker = None
        self._stopping = False
        self._shut_down = False
        self._run_rows = []
        self._run_started = 0.0
        self._run_when = None
        self.last_report = None
        self._report_dialog = None

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_central()
        self._build_statusbar()
        self._restore_layout()
        self._update_state()

        self.setAcceptDrops(True)
        QTimer.singleShot(250, self._startup_check)

    # ── Actions ───────────────────────────────────────────────────────────────
    def _action(self, text, slot, shortcut=None, icon=None, tip=None, checkable=False):
        a = QAction(text, self)
        if icon is not None and not icon.isNull():
            a.setIcon(icon)
        if shortcut is not None:
            if isinstance(shortcut, list):
                a.setShortcuts(shortcut)
            else:
                a.setShortcut(shortcut)
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        a.setCheckable(checkable)
        # Checkable actions follow toggled, so setChecked() and accessibility
        # presses (which don't emit triggered) also take effect.
        (a.toggled if checkable else a.triggered).connect(slot)
        return a

    def _build_actions(self):
        self.act_add = self._action(
            "Add Files…", self._add_files, QKeySequence.Open,
            themed_icon("plus", "list-add"), "Add .cue or .iso files to the queue")
        self.act_add_folder = self._action(
            "Add Folder…", self._add_folder, QKeySequence("Ctrl+Shift+O"),
            themed_icon("folder.badge.plus", "folder-new", "folder"),
            "Add every .cue and .iso file in a folder")
        self.act_remove = self._action(
            "Remove", self._remove_selected,
            [QKeySequence(Qt.Key_Backspace), QKeySequence(QKeySequence.Delete)],
            themed_icon("minus", "list-remove"), "Remove the selected files from the queue")
        self.act_clear = self._action(
            "Clear Finished", self._clear_finished, QKeySequence("Ctrl+Shift+K"),
            themed_icon("checkmark.circle", "edit-clear-all", "edit-clear"),
            "Remove converted and failed files from the queue")
        self.act_retry = self._action(
            "Retry Failed", self._retry_failed, None, None,
            "Put failed files back in the queue")
        self.act_convert = self._action(
            "Convert", self._start, QKeySequence("Ctrl+R"),
            themed_icon("play.fill", "media-playback-start"), "Convert all waiting files")
        self.act_stop = self._action(
            "Stop", self._stop, QKeySequence("Ctrl+."),
            themed_icon("stop.fill", "media-playback-stop", "process-stop"),
            "Stop after cancelling the current file")
        self.act_report = self._action(
            "Show Run Report", self._show_report, QKeySequence("Ctrl+Shift+R"), None,
            "Show the sizes and results of the last run")
        self.act_log = self._action(
            "Show Log", self._toggle_log, QKeySequence("Ctrl+L"),
            themed_icon("text.alignleft", "utilities-terminal", "text-x-generic"),
            "Show or hide chdman's output", checkable=True)
        self.act_check = self._action(
            "Check Requirements…", lambda: RequirementsDialog(self).exec())
        self.act_about = self._action("About CHDMAN", self._about)
        self.act_about.setMenuRole(QAction.AboutRole)
        self.act_quit = self._action("Exit" if IS_WINDOWS else "Quit CHDMAN", self.close,
                                     QKeySequence("Alt+F4") if IS_WINDOWS else QKeySequence.Quit)
        self.act_quit.setMenuRole(QAction.QuitRole)

    def _build_menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&File")
        m.addActions([self.act_add, self.act_add_folder])
        m.addSeparator()
        m.addAction(self.act_quit)

        m = mb.addMenu("&Edit")
        m.addActions([self.act_remove, self.act_clear, self.act_retry])
        m.addSeparator()
        select_all = self._action("Select All", lambda: self.table.selectAll(),
                                  QKeySequence.SelectAll)
        m.addAction(select_all)

        m = mb.addMenu("&Queue")
        m.addActions([self.act_convert, self.act_stop])
        m.addSeparator()
        m.addAction(self.act_report)

        m = mb.addMenu("&View")
        m.addAction(self.act_log)

        m = mb.addMenu("&Help")
        m.addAction(self.act_check)
        m.addSeparator()
        m.addAction(self._action("chdman Documentation",
                                 lambda: QDesktopServices.openUrl(QUrl(DOCS_URL))))
        m.addAction(self._action("CHDMAN on GitHub",
                                 lambda: QDesktopServices.openUrl(QUrl(REPO_URL))))
        m.addAction(self._action("Report an Issue…",
                                 lambda: QDesktopServices.openUrl(QUrl(REPO_URL + "/issues/new/choose"))))
        m.addSeparator()
        m.addAction(self.act_about)

    def _build_toolbar(self):
        tb = QToolBar("Toolbar", self)
        tb.setObjectName("main-toolbar")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setContextMenuPolicy(Qt.PreventContextMenu)
        tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        tb.setIconSize(QSize(18, 18) if IS_MAC else QSize(22, 22))
        tb.addActions([self.act_add, self.act_add_folder, self.act_remove, self.act_clear])
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        tb.addAction(self.act_log)
        tb.addSeparator()
        # One toolbar button that reads Convert while idle and Stop while running.
        self.act_run = self._action("Convert", self._run_clicked)
        tb.addAction(self.act_run)
        self.addToolBar(tb)
        self.setUnifiedTitleAndToolBarOnMac(True)

    def _build_central(self):
        self.table = QueueView()
        self.table.setModel(self.model)
        self.table.setup_columns()
        self.table.files_dropped.connect(self.add_paths)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.doubleClicked.connect(self._open_job)
        self.table.clicked.connect(self._cell_clicked)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._update_state())
        self.model.rowsInserted.connect(lambda *_: self._update_state())
        self.model.rowsRemoved.connect(lambda *_: self._update_state())

        # Options
        options = QWidget()
        form = QFormLayout(options)
        form.setContentsMargins(16, 12, 16, 12)
        form.setFieldGrowthPolicy(QFormLayout.FieldsStayAtSizeHint)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setVerticalSpacing(8)

        self.out_combo = QComboBox()
        self.out_combo.setMinimumWidth(260)
        self.out_combo.activated.connect(self._output_chosen)
        self._fill_output_combo()
        form.addRow("Save to:", self.out_combo)

        mode_row = QHBoxLayout()
        self.mode_combo = QComboBox()
        for mode, label in (("auto", "Automatic"), ("cd", "CD"), ("dvd", "DVD")):
            self.mode_combo.addItem(label, mode)
        self.mode_combo.setCurrentIndex(core.DISC_MODES.index(self.model.disc_mode))
        self.mode_combo.currentIndexChanged.connect(self._mode_changed)
        mode_row.addWidget(self.mode_combo)
        self.mode_hint = QLabel()
        self.mode_hint.setStyleSheet("color: palette(placeholder-text);")
        mode_row.addWidget(self.mode_hint)
        mode_row.addStretch(1)
        form.addRow("Disc type:", mode_row)

        self.hash_check = QCheckBox("Log source checksums (CRC32, MD5, SHA-1)")
        self.hash_check.setToolTip("Hash every source file before converting, for "
                                   "matching against Redump or No-Intro dats")
        self.hash_check.setChecked(bool(self.settings.get("hash_source")))
        self.verify_check = QCheckBox("Verify each CHD after converting")
        self.verify_check.setToolTip("Run chdman verify on every finished .chd and "
                                     "mark it failed if the data doesn't check out")
        self.verify_check.setChecked(bool(self.settings.get("verify_chd")))
        checks = QVBoxLayout()
        checks.setSpacing(4)
        checks.addWidget(self.hash_check)
        checks.addWidget(self.verify_check)
        self.m3u_check = QCheckBox("Create .m3u playlists for multi-disc games")
        self.m3u_check.setToolTip(
            "For games named like “Game (Disc 1)”, “Game (Disc 2)”, write "
            "“Game.m3u” beside the .chd files once every disc is converted, "
            "so emulators such as RetroArch can swap discs")
        self.m3u_check.setChecked(bool(self.settings.get("make_m3u")))
        checks.addWidget(self.m3u_check)
        self.report_check = QCheckBox("Show a report when the run finishes")
        self.report_check.setToolTip(
            "List every disc's input and output files, source and CHD sizes, "
            "compression ratio and space saved once the queue finishes. "
            "Queue ▸ Show Run Report opens the last one at any time")
        self.report_check.setChecked(bool(self.settings.get("show_report")))
        checks.addWidget(self.report_check)
        form.addRow("Options:", checks)
        self._mode_changed()

        top = QWidget()
        top_layout = QVBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(0)
        top_layout.addWidget(self.table, 1)
        top_layout.addWidget(options)

        # Log
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setUndoRedoEnabled(False)
        self.log.setMaximumBlockCount(20000)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        font.setPointSizeF(max(10.0, font.pointSizeF() - 1))
        self.log.setFont(font)
        self.log.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.log.setPlaceholderText("chdman's output appears here.")
        self.log.document().setDocumentMargin(8)

        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(top)
        self.splitter.addWidget(self.log)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.setCentralWidget(self.splitter)

    def _build_statusbar(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.summary = QLabel()
        self.summary.setContentsMargins(8, 0, 0, 0)
        sb.addWidget(self.summary, 1)
        self.overall = QProgressBar()
        self.overall.setRange(0, 1000)
        self.overall.setTextVisible(False)
        self.overall.setFixedWidth(180)
        self.overall.setMaximumHeight(14)
        holder = QWidget()
        hl = QHBoxLayout(holder)
        hl.setContentsMargins(0, 0, 10, 0)
        hl.addWidget(self.overall)
        sb.addPermanentWidget(holder)
        self.overall.hide()

    def _restore_layout(self):
        geometry = self.settings.get("geometry")
        if geometry:
            self.restoreGeometry(QByteArray.fromHex(geometry.encode()))
        else:
            self.resize(900, 600)
        sizes = self.settings.get("splitter")
        show_log = bool(self.settings.get("show_log", False))
        self.log.setVisible(show_log)
        self.act_log.setChecked(show_log)
        if isinstance(sizes, list) and len(sizes) == 2:
            self.splitter.setSizes(sizes)
        else:
            self.splitter.setSizes([420, 180])

    def _save_settings(self):
        s = self.settings
        for old in ("skip_preflight", "music"):  # 2.x settings that no longer apply
            s.pop(old, None)
        s["geometry"] = bytes(self.saveGeometry().toHex()).decode()
        sizes = self.splitter.sizes()
        if self.act_log.isChecked() and len(sizes) == 2 and sizes[1] > 60:
            s["splitter"] = sizes
        s["show_log"] = self.act_log.isChecked()
        s["disc_mode"] = self.model.disc_mode
        s["hash_source"] = self.hash_check.isChecked()
        s["verify_chd"] = self.verify_check.isChecked()
        s["make_m3u"] = self.m3u_check.isChecked()
        s["show_report"] = self.report_check.isChecked()
        s["output_folder"] = self.out_folder
        s["use_output_folder"] = self.use_out_folder
        core.save_settings(s)

    # ── Output folder ─────────────────────────────────────────────────────────
    def _fill_output_combo(self):
        c = self.out_combo
        c.blockSignals(True)
        c.clear()
        provider = QFileIconProvider()
        c.addItem(provider.icon(QFileIconProvider.Folder), "Same Folder as Source", "same")
        if self.out_folder:
            c.addItem(provider.icon(QFileInfo(self.out_folder)),
                      os.path.basename(self.out_folder.rstrip(os.sep)) or self.out_folder,
                      "folder")
            c.setItemData(1, self.out_folder, Qt.ToolTipRole)
        c.insertSeparator(c.count())
        c.addItem("Choose Folder…", "choose")
        c.setCurrentIndex(1 if self.use_out_folder and self.out_folder else 0)
        c.setToolTip(self.out_folder if self.use_out_folder else
                     "Each .chd is saved next to its .cue or .iso")
        c.blockSignals(False)

    def _output_chosen(self, index):
        choice = self.out_combo.itemData(index)
        if choice == "choose":
            folder = QFileDialog.getExistingDirectory(
                self, "Choose Output Folder", self.out_folder or os.path.expanduser("~"))
            if folder:
                self.out_folder = folder
                self.use_out_folder = True
        else:
            self.use_out_folder = choice == "folder"
        self._fill_output_combo()

    # ── Disc mode ─────────────────────────────────────────────────────────────
    def _mode_changed(self, *_):
        mode = self.mode_combo.currentData()
        self.model.disc_mode = mode
        self.mode_hint.setText({
            "auto": ".cue as CD, .iso as DVD (PS2, PSP)",
            "cd":   "Everything as CD (createcd)",
            "dvd":  ".iso as DVD; .cue is always CD",
        }[mode] + " · click a disc's Type to change it")
        self.model.refresh_all()

    # ── Adding and removing ───────────────────────────────────────────────────
    def _add_files(self):
        start = self.settings.get("last_dir") or os.path.expanduser("~")
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add Disc Images", start,
            "Disc images (*.cue *.iso *.CUE *.ISO);;All files (*)")
        if paths:
            self.settings["last_dir"] = os.path.dirname(paths[0])
            self.add_paths(paths)

    def _add_folder(self):
        start = self.settings.get("last_dir") or os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, "Add Folder", start)
        if folder:
            self.settings["last_dir"] = folder
            self.add_paths([folder])

    def add_paths(self, paths):
        images = core.collect_disc_images(paths)
        new = self.model.add(images)
        if self.worker is not None:
            for job in new:
                job.in_run = True
        if paths and not images:
            self.statusBar().showMessage("No .cue or .iso files found.", 4000)
        self._update_state()

    def _selected_jobs(self):
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        return [self.model.jobs[r] for r in rows]

    def _remove_selected(self):
        self.model.remove(self._selected_jobs())

    def _clear_finished(self):
        self.model.remove([j for j in self.model.jobs if j.status in ("done", "failed")])

    def _retry_failed(self, jobs=None):
        for job in jobs or [j for j in self.model.jobs if j.status == "failed"]:
            if job.status == "failed":
                self._reset(job)
                if self.worker is not None:
                    job.in_run = True
        self._update_state()

    def _reset(self, job):
        job.status, job.phase, job.percent, job.fraction = "pending", "", 0.0, 0.0
        job.cmd, job.note = "", ""
        self.model.job_changed(job)

    def _context_menu(self, pos):
        index = self.table.indexAt(pos)
        if not index.isValid():
            return
        if not self.table.selectionModel().isRowSelected(index.row()):
            self.table.selectRow(index.row())
        jobs = self._selected_jobs()
        job = self.model.jobs[index.row()]
        menu = QMenu(self)
        menu.addAction(f"Show in {FILE_MANAGER}", lambda: reveal_in_file_manager(job.path))
        if job.status == "done" and os.path.exists(job.output):
            menu.addAction(f"Show CHD in {FILE_MANAGER}",
                           lambda: reveal_in_file_manager(job.output))
        failed = [j for j in jobs if j.status == "failed"]
        if failed:
            menu.addAction("Retry", lambda: self._retry_failed(failed))
        editable = [j for j in jobs if j.type_editable]
        if editable:
            menu.addSeparator()
            self._add_type_choices(menu.addMenu("Convert As"), editable)
        menu.addSeparator()
        remove = menu.addAction("Remove from Queue", self._remove_selected)
        remove.setEnabled(any(j.status != "active" for j in jobs))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    # ── Per-disc CD / DVD ─────────────────────────────────────────────────────
    def _add_type_choices(self, menu, jobs):
        """Default / CD / DVD items that set the type of jobs, checked to
        show their current choice when they all agree."""
        modes = {j.mode for j in jobs}
        defaults = {self.model.default_kind(j) for j in jobs}
        default_label = f"Default ({defaults.pop()})" if len(defaults) == 1 else "Default"
        group = QActionGroup(menu)
        for mode, label in (("", default_label), ("cd", "CD (createcd)"),
                            ("dvd", "DVD (createdvd)")):
            action = menu.addAction(label, lambda m=mode: self._set_disc_type(jobs, m))
            action.setCheckable(True)
            action.setChecked(modes == {mode})
            group.addAction(action)

    def _set_disc_type(self, jobs, mode):
        for job in jobs:
            if job.type_editable:
                job.mode = mode
                self.model.job_changed(job)

    def _cell_clicked(self, index):
        job = self.model.jobs[index.row()]
        if index.column() != COL_TYPE or not job.type_editable:
            return
        menu = QMenu(self)
        self._add_type_choices(menu, [job])
        rect = self.table.visualRect(index)
        menu.exec(self.table.viewport().mapToGlobal(rect.bottomLeft()))

    def _open_job(self, index):
        job = self.model.jobs[index.row()]
        target = job.output if job.status == "done" and os.path.exists(job.output) else job.path
        reveal_in_file_manager(target)

    # ── Window-wide drop (the toolbar and options accept drops too) ───────────
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            e.acceptProposedAction()
            self.add_paths(paths)

    # ── Converting ────────────────────────────────────────────────────────────
    def _start(self):
        if self.worker is not None or not self.model.count("pending"):
            return
        if core.find_chdman() is None:
            RequirementsDialog(self).exec()
            if core.find_chdman() is None:
                return
        for job in self.model.jobs:
            job.in_run = job.status == "pending"
        self._stopping = False
        self._run_rows = []
        self._run_started = time.monotonic()
        self._run_when = datetime.now()
        self.log.clear()
        self.overall.setValue(0)
        self.overall.show()
        self._next()

    def _run_clicked(self):
        self._stop() if self.worker is not None else self._start()

    def _stop(self):
        if self.worker is not None:
            self._stopping = True
            self.act_stop.setEnabled(False)
            self.worker.cancel()

    def _next(self):
        job = next((j for j in self.model.jobs
                    if j.status == "pending" and j.in_run), None)
        if job is None or self._stopping:
            self._finish()
            return
        job.status = "active"
        job.cmd = core.resolve_command(job.path, job.mode or self.model.disc_mode)
        job.output = core.output_path(
            job.path, self.out_folder if self.use_out_folder else None)
        job.phase, job.percent, job.fraction, job.note = "", 0.0, 0.0, ""
        job.started = time.monotonic()
        self.model.job_changed(job)

        if not self.log.document().isEmpty():
            self._log("\n")
        self._log(f"{os.path.basename(job.path)}\n", "title")
        self._log(f"  in   {job.path}\n  out  {job.output}\n  cmd  chdman {job.cmd}\n\n", "dim")

        self.worker = Worker(job, self.hash_check.isChecked(), self.verify_check.isChecked())
        self.worker.log.connect(self._log)
        self.worker.progress.connect(self._job_progress)
        self.worker.finished.connect(self._job_finished)
        self._update_state()
        self.worker.start()

    def _job_progress(self, job):
        self.model.job_changed(job)
        self._update_overall()

    def _job_finished(self, job, status, note):
        self.worker = None
        if status == "cancelled":
            self._reset(job)   # back in the queue, ready for next time
        else:
            job.status, job.note = status, note
            job.phase, job.percent, job.fraction = "", 100.0, 1.0
            self.model.job_changed(job)
            existing = status == "done" and note == "Already converted"
            self._run_rows.append(core.report_row(
                job.path, job.output, "existing" if existing else status, note,
                time.monotonic() - job.started))
        if status == "failed":
            self.act_log.setChecked(True)   # shows the log
        self._update_overall()
        self._next()

    def _finish(self):
        ran = [j for j in self.model.jobs if j.in_run]
        done = sum(1 for j in ran if j.status == "done")
        failed = sum(1 for j in ran if j.status == "failed")
        playlists = self._write_playlists() if self.m3u_check.isChecked() else 0
        for job in self.model.jobs:
            job.in_run = False
        self.overall.hide()
        stopped = self._stopping
        self._stopping = False
        new_report = bool(self._run_rows)
        if new_report:
            self.last_report = {"rows": self._run_rows, "when": self._run_when,
                                "elapsed": time.monotonic() - self._run_started,
                                "stopped": stopped}
            self._run_rows = []
            self._log_summary()
        self._update_state()

        if stopped:
            msg = f"Stopped. {done} converted." if done else "Stopped."
        elif failed:
            msg = f"{done} converted, {failed} failed."
        else:
            msg = f"Converted {done} file{'s' if done != 1 else ''}."
        if playlists:
            msg += f" Created {playlists} playlist{'s' if playlists != 1 else ''}."
        self.statusBar().showMessage(msg, 10000)
        if not stopped and (done or failed):
            play_sound(failed == 0)
            QApplication.alert(self)
        if new_report and self.report_check.isChecked():
            self._show_report()

    def _log_summary(self):
        totals = core.report_totals(self.last_report["rows"])
        self._log("\nSummary\n", "header")
        self._log(core.report_counts(totals) + "\n", "")
        sizes = core.report_size_summary(totals)
        if sizes:
            self._log(sizes + "\n", "")

    def _show_report(self):
        if self.last_report is None:
            return
        if self._report_dialog is not None:
            try:
                self._report_dialog.close()
            except RuntimeError:
                pass   # already closed and deleted
        dialog = ReportDialog(self.last_report, self)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        self._report_dialog = dialog

    def _write_playlists(self):
        """Write an .m3u for each multi-disc game in this run whose discs
        are all converted. An existing playlist is never overwritten.
        Returns how many were written."""
        folder = self.out_folder if self.use_out_folder else None
        by_output = {}
        for job in self.model.jobs:
            out = job.output if job.status == "done" and job.output else \
                core.output_path(job.path, folder)
            by_output[out] = job

        written, header = 0, False
        for m3u, chds in core.m3u_groups(by_output).items():
            jobs = [by_output[c] for c in chds]
            if not any(j.in_run for j in jobs):
                continue   # nothing about this game changed in this run
            if not header:
                self._log("\nPlaylists\n", "header")
                header = True
            name = os.path.basename(m3u)
            if any(j.status != "done" for j in jobs):
                self._log(f"Skipped {name}: not every disc was converted\n", "dim")
                continue
            text = core.m3u_text(m3u, chds)
            try:
                if os.path.exists(m3u):
                    with open(m3u, encoding="utf-8", errors="replace") as f:
                        same = f.read() == text
                    self._log(f"{name} is already up to date\n" if same else
                              f"Skipped {name}: a different playlist with that "
                              "name already exists\n", "dim")
                    continue
                with open(m3u, "w", encoding="utf-8") as f:
                    f.write(text)
            except OSError as e:
                self._log(f"Couldn't write {name}: {e.strerror}\n", "error")
                continue
            self._log(f"Created {name} ({len(chds)} discs)\n", "ok")
            written += 1
        return written

    def _update_overall(self):
        ran = [j for j in self.model.jobs if j.in_run]
        if not ran:
            return
        total = sum(1.0 if j.status in ("done", "failed") else j.fraction for j in ran)
        self.overall.setValue(int(total / len(ran) * 1000))

    def _log(self, text, kind=""):
        # Follow new output only if the user hasn't scrolled up to read.
        bar = self.log.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 4
        cursor = QTextCursor(self.log.document())
        cursor.movePosition(QTextCursor.End)
        fmt = QTextCharFormat()
        if kind in ("title", "header"):
            fmt.setFontWeight(QFont.Bold)
        if kind == "error":
            fmt.setForeground(system_color("red"))
        elif kind == "ok":
            fmt.setForeground(system_color("green"))
        elif kind == "dim":
            fmt.setForeground(self.palette().color(QPalette.PlaceholderText))
        cursor.insertText(text, fmt)
        if at_bottom:
            bar.setValue(bar.maximum())

    # ── State ─────────────────────────────────────────────────────────────────
    def _update_state(self):
        running = self.worker is not None
        jobs = self.model.jobs
        pending = self.model.count("pending")
        done = self.model.count("done")
        failed = self.model.count("failed")
        selected = self._selected_jobs()

        self.act_convert.setEnabled(not running and pending > 0)
        self.act_stop.setEnabled(running and not self._stopping)
        src = self.act_stop if running else self.act_convert
        self.act_run.setText(src.text())
        self.act_run.setIcon(src.icon())
        self.act_run.setToolTip(src.toolTip())
        self.act_run.setEnabled(src.isEnabled())
        self.act_remove.setEnabled(any(j.status != "active" for j in selected))
        self.act_clear.setEnabled(done + failed > 0)
        self.act_retry.setEnabled(failed > 0)
        for w in (self.out_combo, self.mode_combo, self.hash_check, self.verify_check,
                  self.m3u_check, self.report_check):
            w.setEnabled(not running)
        self.act_report.setEnabled(self.last_report is not None)

        if not jobs:
            text = "No files in the queue"
        else:
            parts = [f"{len(jobs)} file{'s' if len(jobs) != 1 else ''}"]
            if pending:
                parts.append(f"{pending} waiting")
            if done:
                parts.append(f"{done} done")
            if failed:
                parts.append(f"{failed} failed")
            text = " · ".join(parts)
        self.summary.setText(text)
        self.table.viewport().update()

    # ── View ──────────────────────────────────────────────────────────────────
    def _toggle_log(self, on):
        if not on and self.log.isVisible():
            self.settings["splitter"] = self.splitter.sizes()
        self.log.setVisible(on)
        if on:
            sizes = self.settings.get("splitter")
            if not (isinstance(sizes, list) and len(sizes) == 2 and sizes[1] > 60):
                total = max(self.splitter.height(), 400)
                sizes = [total - 200, 200]
            self.splitter.setSizes(sizes)

    def _about(self):
        QMessageBox.about(
            self, "About CHDMAN",
            f"<h3>CHDMAN {VERSION}</h3>"
            "<p>Batch converts .cue and .iso disc images to .chd with "
            f"<a href='{DOCS_URL}'>chdman</a> from MAME.</p>"
            f"<p><a href='{REPO_URL}'>{REPO_URL.removeprefix('https://')}</a></p>")

    def _startup_check(self):
        if core.find_chdman() is None:
            RequirementsDialog(self).exec()

    def changeEvent(self, e):
        if e.type() in (QEvent.PaletteChange, QEvent.ApplicationPaletteChange,
                        QEvent.ThemeChange):
            self.model.refresh_style()
        super().changeEvent(e)

    def closeEvent(self, e):
        if self.worker is not None:
            answer = QMessageBox.question(
                self, "Stop converting?",
                "A conversion is in progress. If you quit now, the file being "
                "converted is discarded.",
                QMessageBox.Cancel | QMessageBox.Discard, QMessageBox.Cancel)
            if answer != QMessageBox.Discard:
                e.ignore()
                return
        self.shutdown()
        e.accept()

    def shutdown(self):
        """Stop any conversion and save settings. Safe to call more than
        once."""
        if self._shut_down:
            return
        self._shut_down = True
        if self.worker is not None:
            self._stopping = True
            worker, self.worker = self.worker, None
            for sig in (worker.log, worker.progress, worker.finished):
                sig.disconnect()
            worker.cancel()
            worker.wait(5)   # lets it delete the half-written .chd
        self._save_settings()


class App(QApplication):
    """Queues files opened from Finder or the Dock (\"Open With\", or a drop
    on the app icon) once the window exists."""
    def __init__(self, argv):
        super().__init__(argv)
        self.window = None
        self._early = []

    def event(self, e):
        if e.type() == QEvent.FileOpen and e.file():
            if self.window is not None:
                self.window.add_paths([e.file()])
            else:
                self._early.append(e.file())
            return True
        return super().event(e)

    def set_window(self, window):
        self.window = window
        if self._early:
            window.add_paths(self._early)
            self._early = []


# ── Single instance (Windows and Linux) ───────────────────────────────────────
# Explorer's "Open with" starts the app once per selected file, and a desktop
# launcher can start a second copy. A new launch hands its files to the
# window that's already open and exits. (macOS does this itself.)
def _instance_name():
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return f"{APP_ID}-{user}"


def hand_off_to_running_instance(paths):
    """Send paths to an already running CHDMAN. True if one took them."""
    sock = QLocalSocket()
    sock.connectToServer(_instance_name())
    if not sock.waitForConnected(500):
        return False
    sock.write(json.dumps(paths).encode("utf-8"))
    sock.flush()
    sock.waitForBytesWritten(1000)
    sock.disconnectFromServer()
    return True


def listen_for_other_instances(window):
    """Accept files from later launches: queue them and bring the window
    to the front."""
    name = _instance_name()
    server = QLocalServer(window)
    if not server.listen(name):
        QLocalServer.removeServer(name)   # left behind by a crash
        if not server.listen(name):
            return None

    def on_connection():
        sock = server.nextPendingConnection()
        if sock is None:
            return
        data = bytearray()

        def read():
            data.extend(bytes(sock.readAll()))

        def done():
            read()
            try:
                paths = json.loads(data.decode("utf-8")) if data else []
            except ValueError:
                paths = []
            if paths:
                window.add_paths([p for p in paths if isinstance(p, str)])
            if window.isMinimized():
                window.showNormal()
            window.raise_()
            window.activateWindow()
            sock.deleteLater()

        sock.readyRead.connect(read)
        sock.disconnected.connect(done)

    server.newConnection.connect(on_connection)
    return server


def main():
    QApplication.setApplicationName("CHDMAN")
    QApplication.setApplicationDisplayName("CHDMAN")
    QApplication.setApplicationVersion(VERSION)
    QApplication.setOrganizationName("CHDMAN")
    QGuiApplication.setDesktopFileName(APP_ID)
    app = App(sys.argv)
    # Files given on the command line (and by "Open with": Linux's %F, or one
    # file per launch on Windows)
    paths = [os.path.abspath(a) for a in sys.argv[1:] if os.path.exists(a)]
    if not IS_MAC and hand_off_to_running_instance(paths):
        return 0
    app.setWindowIcon(QIcon(core.resource_path(os.path.join("assets", "icon.png"))))
    window = MainWindow()
    # Quitting from the Dock or at logout may skip the window's close event.
    app.aboutToQuit.connect(window.shutdown)
    window.show()
    app.set_window(window)
    if not IS_MAC:
        app.instance_server = listen_for_other_instances(window)
    if paths:
        window.add_paths(paths)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
