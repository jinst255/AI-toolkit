"""The Updates window (update.py does the work): look for a new version, see what is new, install it, go back."""
from __future__ import annotations

import os
import shlex
import subprocess
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QTextBrowser, QVBoxLayout

from . import KIT, update
from .panels.base import Worker

EVERY = 24 * 3600                  # look by itself at most once a day, and only while the Internet switch is on


def date(iso: str) -> str:
    return time.strftime("%d %b %Y", time.localtime(update._when(iso))) if iso else ""


class Watcher:
    """Looks for a new version once a day and turns the header's button into "Update" when there is one."""

    def __init__(self, win) -> None:
        self.win, self.info, self.worker = win, None, None

    def tick(self) -> None:
        w = self.win
        if self.worker or not w.runtime.switches.get("internet") or time.time() - w.state.get("update.looked", 0) < EVERY:
            return
        w.state["update.looked"] = time.time()
        self.worker = Worker(lambda emit, _w: emit("info", update.check()))
        self.worker.event.connect(self._event)
        self.worker.start()

    def _event(self, kind: str, v) -> None:           # (no network, a private page…: stay quiet, it was not asked for)
        if kind == "info":
            self.found(v)
        elif kind == "finished":
            self.worker = None

    def found(self, info: dict) -> None:
        self.info = info
        self.win.show_update_button(info["state"] == "new" and info["commit"] != update.went_back_from())


class UpdateDialog(QDialog):
    def __init__(self, win) -> None:
        super().__init__(win)
        self.win, self.worker, self.installed = win, None, False
        self.info = win.updates.info if win.updates.info and win.updates.info["state"] == "new" else None
        self.setWindowTitle("Updates")
        self.setWindowModality(Qt.WindowModal)
        self.resize(600, 460)
        v = QVBoxLayout(self)
        self.head = QLabel()
        self.head.setWordWrap(True)
        self.head.setStyleSheet("font-size: 17px; font-weight: 700;")
        v.addWidget(self.head)
        self.text = QLabel()
        self.text.setWordWrap(True)
        v.addWidget(self.text)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(False)
        v.addWidget(self.notes, 1)
        self.bar = QProgressBar()
        self.bar.setObjectName("thinBar")
        self.bar.setRange(0, 0)
        self.bar.hide()
        v.addWidget(self.bar)
        row = QHBoxLayout()
        self.back_b = QPushButton("Go back a version…")
        self.back_b.setToolTip("Put back the version from before the last update. Your models, chats and files stay.")
        self.back_b.clicked.connect(self.go_back)
        self.close_b = QPushButton("Close")
        self.close_b.clicked.connect(self.reject)
        self.go_b = QPushButton()
        self.go_b.setProperty("primary", True)
        self.go_b.setDefault(True)
        self.go_b.clicked.connect(self.go)
        row.addWidget(self.back_b)
        row.addStretch(1)
        row.addWidget(self.close_b)
        row.addWidget(self.go_b)
        v.addLayout(row)
        self.show_state()

    def show_state(self) -> None:
        prev = update.can_go_back()
        self.back_b.setVisible(bool(prev))
        mine = f"You have version {update.version() or '?'}."
        if self.info:
            self.head.setText(f"There is a new version: {self.info['version'] or date(self.info['date'])}")
            again = " This is the version you went back from." if self.info["commit"] == update.went_back_from() else ""
            self.text.setText(f"{mine}{again} Installing takes a minute or two, more if it needs new program parts. Your models, chats, "
                              "files and settings stay as they are. If the new version does not open, the old one comes back by itself.")
            self.notes.setMarkdown(self.info["notes"] or f"Small improvements ({date(self.info['date'])}).")
            self.go_b.setText("Install and restart")
        else:
            self.head.setText("Updates")
            self.text.setText(f"{mine} New versions come from github.com/{update.project()['repo']}. The kit looks by itself once a day while "
                              "Internet is allowed; nothing is installed without asking you.")
            try:
                self.notes.setMarkdown((KIT / "CHANGES.md").read_text())
            except OSError:
                self.notes.hide()
            self.go_b.setText("Look for updates")

    def go(self) -> None:
        if self.installed:
            self.restart()
        elif self.info:
            why = self.win.busy_with()
            if why:
                QMessageBox.information(self, "Not now", f"{why} Wait for it or stop it, then install the update.")
                return
            info = self.info
            self.work(lambda emit, _w: emit("done", update.apply(info, lambda s: emit("say", s))), "Installing…")
        else:
            self.work(lambda emit, _w: emit("info", update.check()), "Looking…")

    def go_back(self) -> None:
        prev = update.can_go_back() or {}
        why = self.win.busy_with()
        if why:
            QMessageBox.information(self, "Not now", f"{why} Wait for it or stop it first.")
            return
        if QMessageBox.question(self, "Go back a version?", f"Put back version {prev.get('version') or date(prev.get('date', '')) or 'before this'} "
                                "and restart the AI Kit? Your models, chats and files stay.") == QMessageBox.Yes:
            self.work(lambda emit, _w: emit("back", update.rollback()), "Putting the old version back…")

    def work(self, fn, text: str) -> None:
        for b in (self.go_b, self.close_b, self.back_b):
            b.setEnabled(False)
        self.bar.show()
        self.text.setText(text)
        self.worker = Worker(fn)
        self.worker.event.connect(self.event_)
        self.worker.start()

    def event_(self, kind: str, v) -> None:
        if kind == "say":
            self.text.setText(str(v))
        elif kind == "info":
            self.win.state["update.looked"] = time.time()
            self.win.updates.found(v)
            self.info = v if v["state"] == "new" else None
            self.show_state()
            if not self.info:
                self.head.setText("You have the newest version ✓")
        elif kind in ("done", "back"):
            self.installed = True
            self.head.setText("Installed ✓" if kind == "done" else "The version before is back ✓")
            extra = (" This version also needs other system packages: close the kit and run  bash setup.sh  once, from the kit's folder."
                     if kind == "done" and v.get("setup") else "")
            self.text.setText("Restart the AI Kit to use it." + extra)
            self.go_b.setText("Restart now")
        elif kind == "error":
            self.head.setText("That did not work")
            self.text.setText(str(v))
        elif kind == "finished":
            self.worker = None
            self.bar.hide()
            for b in (self.go_b, self.close_b, self.back_b):
                b.setEnabled(True)
            if self.installed:
                self.back_b.hide()

    def reject(self) -> None:
        if self.worker is None:
            super().reject()

    def closeEvent(self, e) -> None:
        if self.worker is not None:
            e.ignore()
        else:
            super().closeEvent(e)

    def restart(self) -> None:
        """Close as usual (everything stops first), then start again: the new launcher waits for this one to end."""
        env = {k: v for k, v in os.environ.items() if k != "AIKIT_SCOPED"}
        pid = os.getpid()
        app = QApplication.instance()

        def again() -> None:
            subprocess.Popen(["bash", "-c", f"tail --pid={pid} -f /dev/null; exec {shlex.quote(str(KIT / 'start.sh'))}"], env=env,
                             start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        app.aboutToQuit.connect(again)
        self.accept()
        self.win.close()
