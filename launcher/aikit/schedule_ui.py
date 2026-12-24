"""Scheduled jobs: see them, run one now, pause, resume or cancel."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout)

from . import icons, scheduler


class ScheduleDialog(QDialog):
    def __init__(self, parent, run_now) -> None:
        super().__init__(parent)
        self.run_now = run_now
        self.setWindowTitle("Scheduled jobs")
        self.resize(640, 420)
        lay = QVBoxLayout(self)
        intro = QLabel("Jobs the Agent runs later or again and again, while the AI Kit is open. Ask for one in the "
                       "chat, e.g. <i>“check the weather every 30 minutes and tell me if it will rain”</i> or "
                       "<i>“when I'm done gaming, make 10 wallpapers”</i>.")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        lay.addWidget(intro)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.currentItemChanged.connect(self.sel)
        lay.addWidget(self.list, 1)
        self.free = QLabel()
        self.free.setObjectName("muted")
        lay.addWidget(self.free)
        row = QHBoxLayout()
        self.nowb = icons.put(QPushButton("Run now"), "play", "text", 14)
        self.pauseb = QPushButton("Pause")
        self.delb = QPushButton("Cancel job")
        self.clearb = QPushButton("Remove finished")
        for b in (self.nowb, self.pauseb, self.delb, self.clearb):
            row.addWidget(b)
        row.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        row.addWidget(bb)
        lay.addLayout(row)
        self.nowb.clicked.connect(self.now)
        self.pauseb.clicked.connect(self.pause)
        self.delb.clicked.connect(self.delete)
        self.clearb.clicked.connect(self.clear_done)
        self.fill()

    def fill(self) -> None:
        cur = self.current()
        self.list.clear()
        for j in scheduler.load():
            last = (f"\n    last run {time.strftime('%d %b %H:%M', time.localtime(j['last_run']))}: "
                    f"{' '.join(j['last_result'].split())[:110]}" if j["last_run"] else "\n    not run yet")
            it = QListWidgetItem(f"{'⏸ ' if j.get('paused') else '✓ ' if j.get('done') else '⏰ '}{j['title']}\n"
                                 f"    {scheduler.describe(j)} · ran {j['runs']}×{last}")
            it.setData(Qt.UserRole, j["id"])
            it.setToolTip(j["request"])
            if j.get("done") or j.get("paused"):
                it.setForeground(Qt.gray)
            self.list.addItem(it)
            if j["id"] == cur:
                self.list.setCurrentItem(it)
        if not self.list.count():
            self.list.addItem("No scheduled jobs.")
        waiting = [j for j in scheduler.active() if j["when_free"] and not j.get("paused")]
        self.free.setText(f"{len(waiting)} job(s) wait for the computer to be free (no game running, the "
                          "graphics card not busy, for 2 minutes)." if waiting else "")
        self.clearb.setEnabled(any(j.get("done") for j in scheduler.load()))
        self.sel()

    def current(self) -> str | None:
        it = self.list.currentItem() if hasattr(self, "list") else None
        return it.data(Qt.UserRole) if it else None

    def job(self) -> dict | None:
        sid = self.current()
        return next((j for j in scheduler.load() if j["id"] == sid), None)

    def sel(self, *_a) -> None:
        j = self.job()
        for b in (self.nowb, self.pauseb, self.delb):
            b.setEnabled(j is not None and not j.get("done"))
        self.pauseb.setText("Resume" if j and j.get("paused") else "Pause")

    def now(self) -> None:
        j = self.job()
        if j:
            self.run_now(j["id"])
            self.accept()

    def pause(self) -> None:
        j = self.job()
        if j:
            scheduler.update(j["id"], paused=not j.get("paused"))
            self.fill()

    def delete(self) -> None:
        j = self.job()
        if j:
            scheduler.remove(j["id"])
            self.fill()

    def clear_done(self) -> None:
        scheduler.save([j for j in scheduler.load() if not j.get("done")])
        self.fill()
