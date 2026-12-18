"""What every page has: the Panel base class, the background Worker and small helpers."""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFileDialog, QVBoxLayout, QWidget

from .. import OUTPUTS, REAL_HOME, desk


_LIVE: set = set()   # started workers, held until their thread has really ended


class Worker(QThread):
    """Runs fn(emit) in a thread; emit(kind, value) arrives as the signal `event`.
    A started Worker keeps itself alive until its thread has ended, so dropping the last reference
    (a page clearing self.worker, a popup closing) can never destroy a running thread, which Qt
    answers by aborting the whole program."""
    event = Signal(str, object)

    def __init__(self, fn) -> None:
        super().__init__()
        self.fn = fn
        self.cancelled = False
        self.finished.connect(self._ended)

    def start(self, *a) -> None:
        _LIVE.add(self)
        super().start(*a)

    def _ended(self) -> None:
        self.wait()              # 'finished' comes just before the thread exits: let it exit first
        _LIVE.discard(self)

    def run(self) -> None:
        try:
            self.fn(lambda k, v=None: self.event.emit(k, v), self)
        except Exception as e:  # shown in the panel
            self.event.emit("error", str(e))
        self.event.emit("finished", None)


def pick(parent, title: str, start: Path, folder: bool = False, filt: str = "") -> str:
    """A file or folder picker that starts in the user's own folders (HOME points into the kit, so the
    usual 'Home' would be the kit's private settings folder)."""
    from PySide6.QtCore import QUrl
    d = QFileDialog(parent, title, str(start if start.exists() else REAL_HOME))
    d.setOption(QFileDialog.DontUseNativeDialog, True)
    places = [REAL_HOME] + [REAL_HOME / n for n in ("Desktop", "Documents", "Pictures", "Downloads")] + [OUTPUTS]
    d.setSidebarUrls([QUrl.fromLocalFile(str(x)) for x in places if x.exists()])
    if folder:
        d.setFileMode(QFileDialog.Directory)
        d.setOption(QFileDialog.ShowDirsOnly, True)
    else:
        d.setFileMode(QFileDialog.ExistingFile)
        d.setNameFilter(filt)
    return d.selectedFiles()[0] if d.exec() and d.selectedFiles() else ""


def _post(url: str, body: dict, timeout: float = 600):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def markdown(md: str) -> str:
    """Markdown for Qt, which strikes out the words between two single tildes: "~$25 … ~$30" means "about". Only
    ~~two~~ strike out here. Code is left as it is."""
    parts = re.split(r"(?s)(```.*?(?:```|\Z)|`[^`\n]*`)", md)
    return "".join(p if i % 2 else re.sub(r"(?<![~\\])~(?!~)", r"\\~", p) for i, p in enumerate(parts))


def saved_link(path: Path) -> str:
    """'Saved: <name>' as a link that shows the file in the file manager."""
    return f"Saved: <a href='{path.as_uri()}'>{path.name}</a>"


def show_link(url: str) -> None:
    desk.show_in_folder(urllib.parse.unquote(url.removeprefix("file://")))


def stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


class Panel(QWidget):
    """Base: a panel gets the main window (for settings, status, live speed)."""
    speed = Signal(object)  # words per second while it writes, None when idle

    def __init__(self, win, mode: dict | None = None) -> None:
        super().__init__()
        self.win = win
        self.mode_id = mode["id"] if mode else ""
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        for key in ("Ctrl+Return", "Ctrl+Enter"):      # the main button of the panel, from the keyboard
            QShortcut(QKeySequence(key), self, self.primary, context=Qt.WidgetWithChildrenShortcut)

    def ready(self, action) -> bool:
        """True when this panel's tool is running; otherwise offer to start it and run `action` after."""
        return self.win.ensure_running(self.mode_id, action)

    def primary(self) -> None:
        pass

    def cancel(self) -> None:
        pass

    def restyle(self) -> None:
        """The light/dark look changed."""

    def draft(self) -> dict:
        """What the user typed, kept for next time."""
        return {}

    def restore(self, d: dict) -> None:
        pass

    def on_started(self) -> None:
        pass

    def on_stopped(self) -> None:
        pass

    def shutdown(self) -> None:
        """The launcher is closing: stop what this panel is doing."""
        w = getattr(self, "worker", None)
        if w is not None:
            w.cancelled = True

    def closed(self) -> None:
        """Everything has stopped; the program ends right after this."""
