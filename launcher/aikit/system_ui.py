"""Working on the user's own computer (agent/system.py): the warning before it, in plain words, and the list of what was
changed, with Undo."""
from __future__ import annotations

import html
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QVBoxLayout,
                               QWidget)

from . import plat, theme
from .agent import system

EXAMPLES = ("“I have Prism Launcher. Install the Photon and BSL shaders for me.”", "“My left mouse button does not work. Find out "
            "why and fix it.”", "“My desktop keeps crashing. Find the cause.”")


class SystemDialog(QDialog):
    """Off → on needs a read warning and a tick; Cancel is the default button."""

    def __init__(self, parent, state: dict, online: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle("Let the Agent work on your computer?")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.setSpacing(10)
        c = theme.C
        head = QLabel("⚠ This is the one risky switch")
        head.setStyleSheet(f"font-size: 17px; font-weight: 700; color: {c['warn']};")
        v.addWidget(head)
        text = QLabel(
            "Normally the AI works in a closed-off folder. With this on, the Agent can look at your <b>real files, "
            "programs and settings</b>, and change them, to do jobs like:<br><br>" + "<br>".join(EXAMPLES) +
            "<br><br><b>What can go wrong:</b> a small AI model makes mistakes. A wrong change can break a program, lose "
            "files, or stop the desktop from starting. Have a backup of what matters to you.<br><br>"
            "<b>What protects you:</b> it never reads saved passwords and keys, and never wipes drives or whole folders. "
            "Copies of changed files are kept, so you can say “undo that”. The rest depends on the mode, the button beside the "
            "message box (you can change it at any time):<br>"
            "&nbsp;<b>Auto</b>: it works alone. A safety check looks at every change and stops risky ones. The check is an AI "
            "too, so it can miss something.<br>"
            "&nbsp;<b>Manual</b>: you see each command first and press Allow or Don't.<br>"
            "&nbsp;<b>Plan</b>: it only looks, then shows you a plan to approve.")
        text.setWordWrap(True)
        text.setTextFormat(Qt.RichText)
        v.addWidget(text)
        self.admin = QCheckBox("Ask for " + ("administrator rights" if plat.WINDOWS else "my password") + " now, so it can also do administrator jobs while I am away")
        self.admin.setToolTip(("Some programs, drivers and system settings need administrator rights. Windows asks you in its own window.\n" if plat.WINDOWS else
                               "Installing programs and drivers, or changing system settings, needs your password. Your system asks for it "
                               "in its own window; the AI Kit never sees it.\n") + "Unticked: it asks when a job needs it, once, and "
                              "waits 10 minutes for you.\nThe rights end when you switch this off or close the AI Kit.")
        self.admin.setChecked(state.get("system.admin", False))
        v.addWidget(self.admin)
        if not online:
            net = QLabel("Installing or downloading something also needs the Internet switch.")
            net.setObjectName("note")
            v.addWidget(net)
        off = QLabel("It switches itself off when you close the AI Kit, and never applies to scheduled jobs.")
        off.setObjectName("note")
        v.addWidget(off)
        self.sure = QCheckBox("I understand that it can change or break things on this computer")
        v.addWidget(self.sure)
        row = QHBoxLayout()
        row.addStretch(1)
        no = QPushButton("Cancel")
        no.setDefault(True)
        no.clicked.connect(self.reject)
        self.yes = QPushButton("Switch it on")
        self.yes.setAutoDefault(False)
        self.yes.setEnabled(False)
        self.sure.toggled.connect(self.yes.setEnabled)
        self.yes.clicked.connect(self.accept)
        row.addWidget(no)
        row.addWidget(self.yes)
        v.addLayout(row)


class ChangesDialog(QDialog):
    """What the Agent changed on this computer, newest first. Undo puts the kept copies back."""

    def __init__(self, win) -> None:
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Changes to this computer")
        self.resize(680, 620)
        self.setAttribute(Qt.WA_DeleteOnClose)
        v = QVBoxLayout(self)
        top = QLabel("Everything the Agent changed on your real system, newest first. <b>Undo</b> puts the files back as they were before "
                     "that change; what is there now is kept as well. Copies are kept for 60 days.")
        top.setWordWrap(True)
        v.addWidget(top)
        self.said = QLabel()
        self.said.setWordWrap(True)
        self.said.setTextFormat(Qt.PlainText)
        self.said.hide()
        v.addWidget(self.said)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.NoFrame)
        v.addWidget(self.area, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        row.addWidget(close)
        v.addLayout(row)
        self.fill()

    def chat(self):
        return self.win.panels["chat"]

    def fill(self) -> None:
        self.rows = system.changes(getattr(self.chat(), "task", None))
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(8)
        if not self.rows:
            lay.addWidget(QLabel("Nothing has been changed on this computer."))
        for r in self.rows[:200]:
            lay.addWidget(self.card(r))
        lay.addStretch(1)
        self.area.setWidget(box)

    def card(self, r: dict) -> QFrame:
        e, c = r["e"], theme.C
        f = QFrame()
        f.setObjectName("card")
        v = QVBoxLayout(f)
        v.setContentsMargins(14, 10, 14, 12)
        v.setSpacing(6)
        head = QHBoxLayout()
        title = QLabel(f"<b>{html.escape(e['why'] or 'A change')}</b>")
        title.setWordWrap(True)
        head.addWidget(title, 1)
        if e.get("undone"):
            head.addWidget(QLabel("↩ undone"))
        elif system.can_undo(e):
            b = QPushButton("Undo")
            b.setToolTip("Put these back: " + ", ".join([p for p, _ in e["saved"]][:6]) if e["saved"] else "Take away what this change added.")
            b.clicked.connect(lambda _=False, r=r: self.undo(r))
            head.addWidget(b)
        elif e["undo"]:
            b = QPushButton("Copy the undo command")
            b.setToolTip(("This was done as administrator, so the kit cannot put it back by itself. " if e["admin"] else "No files were copied for this "
                          "one. ") + f"In a terminal, this reverses it:\n{'sudo ' if e['admin'] else ''}{e['undo']}")
            b.clicked.connect(lambda _=False, e=e: self.copy(e))
            head.addWidget(b)
        v.addLayout(head)
        when = QLabel(time.strftime("%d %b %Y %H:%M", time.localtime(e["t"])) + (" · as administrator" if e["admin"] else "") +
                      ("" if e.get("ok") else " · it reported an error") + f" · {r['tasks'][0].data.get('title', '')}")
        when.setObjectName("note")
        when.setTextFormat(Qt.PlainText)
        when.setWordWrap(True)
        v.addWidget(when)
        what = e["what"].strip()
        cmd = QLabel(what if len(what) < 400 else what[:400] + " …")
        cmd.setTextFormat(Qt.PlainText)
        cmd.setWordWrap(True)
        cmd.setTextInteractionFlags(Qt.TextSelectableByMouse)
        cmd.setStyleSheet(f"font-family: monospace; background: {c['surface']}; padding: 6px; border-radius: 6px;")
        cmd.setToolTip(what[:3000])
        v.addWidget(cmd)
        if e.get("diff"):
            d = QLabel("<pre style='margin:0'>" + "\n".join(
                f"<span style='color:{c['on'] if x.startswith('+') else c['danger'] if x.startswith('-') else c['muted']}'>{html.escape(x[:110])}</span>"
                for x in e["diff"].splitlines()[:14]) + "</pre>")
            d.setToolTip("The lines that changed: red is gone, green is new.")
            v.addWidget(d)
        return f

    def tell(self, text: str) -> None:
        self.said.setText(text)
        self.said.setStyleSheet(f"color: {theme.C['accent']}")
        self.said.show()

    def copy(self, e: dict) -> None:
        QGuiApplication.clipboard().setText(("sudo " if e["admin"] else "") + e["undo"])
        self.tell("Copied. Paste it in a terminal, or ask the Agent to undo it.")

    def undo(self, r: dict) -> None:
        if self.chat().task_running():               # (it keeps its own list of these changes while it works)
            return self.tell("A task is working right now. Press Stop first, or tell the Agent to undo it.")
        later = system.changed_since(r["e"])
        if later:
            q = QMessageBox.question(self, "Undo this change?", "Changed again after that:\n" + "\n".join(later[:8]) +
                                     "\n\nUndo puts back the version from before this change, so the later changes in there go too "
                                     "(a copy of them is kept). Undo it?")
            if q != QMessageBox.Yes:
                return
        try:
            done = system.undo_row(r)
        except OSError as x:
            self.fill()
            return self.tell(f"That did not work completely: {x}")
        self.fill()
        self.tell("Done: " + "; ".join(done[:6]) + (f" and {len(done) - 6} more" if len(done) > 6 else "") + "." if done else "There was nothing left to put back.")
