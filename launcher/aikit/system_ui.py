"""The warning before the Agent may work on the user's own computer (agent/system.py), in plain words."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from . import theme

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
            "&nbsp;⚡ <b>Auto</b>: it works alone. A safety check looks at every change and stops risky ones. The check is an AI "
            "too, so it can miss something.<br>"
            "&nbsp;✋ <b>Manual</b>: you see each command first and press Allow or Don't.<br>"
            "&nbsp;📋 <b>Plan</b>: it only looks, then shows you a plan to approve.")
        text.setWordWrap(True)
        text.setTextFormat(Qt.RichText)
        v.addWidget(text)
        self.admin = QCheckBox("Ask for my password now, so it can also do administrator jobs while I am away")
        self.admin.setToolTip("Installing programs and drivers, or changing system settings, needs your password. Your system asks for it "
                              "in its own window; the AI Kit never sees it.\nUnticked: it asks when a job needs it, once, and "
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
