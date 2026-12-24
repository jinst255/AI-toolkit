"""The first time a switch is used: what it changes, in two short sentences, beside the switch. Once for on and once for off."""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import icons, theme

SAYS = {
    ("internet", True): ("Internet is on", "Research, Browse and the Agent can go online now. Your search words and the pages they open leave this PC."),
    ("internet", False): ("Internet is off", "Nothing the AI uses can go online, and open connections were cut. Only Downloads still can, when you press Get."),
    ("commands", True): ("Commands are on", "The Agent can run programs, locked inside its own job folder. The rest of your files stay out of reach."),
    ("commands", False): ("Commands are off", "The AI can't run programs now. It can still write files, make pictures and answer."),
    ("system", True): ("It can work on your computer", "The Agent can look at your real system and change it. Every change is listed below the switch, with Undo."),
    ("system", False): ("Your computer is off limits again", "The Agent can't see or change your real system. What it changed stays, and can still be undone."),
}


class Note(QFrame):
    """A small card beside a widget, with an arrow's distance to it. It blocks nothing and goes with "Got it" or the next one."""

    def __init__(self, window: QWidget, anchor: QWidget, title: str, text: str) -> None:
        super().__init__(window)
        self.setObjectName("firstNote")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setStyleSheet(f"#firstNote{{background:{theme.C['surface']};border:2px solid {theme.C['accent']};border-radius:14px;}}")
        head = QHBoxLayout()
        head.addWidget(icons.label("info", "accent", 18))
        t = QLabel(title)
        t.setObjectName("startName")
        head.addWidget(t, 1)
        body = QLabel(text)
        body.setWordWrap(True)
        ok = QPushButton("Got it")
        ok.setProperty("primary", True)
        ok.clicked.connect(self.close)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.addLayout(head)
        lay.addWidget(body)
        lay.addWidget(ok, 0, Qt.AlignRight)
        self.setFixedWidth(310)
        self.adjustSize()
        at = anchor.mapTo(window, QPoint(anchor.width() + 14, anchor.height() // 2))
        self.move(min(at.x(), window.width() - self.width() - 8), max(8, min(at.y() - self.height() // 2, window.height() - self.height() - 8)))
        self.show()
        self.raise_()


def tell(window: QWidget, anchor: QWidget, key: str, on: bool, state: dict) -> Note | None:
    told = state.setdefault("told", [])
    name = f"{key}.{'on' if on else 'off'}"
    if name in told or (key, on) not in SAYS:
        return None
    told.append(name)
    old = getattr(window, "first_note", None)
    if old is not None:
        try:
            old.close()
        except RuntimeError:                      # (closed already)
            pass
    window.first_note = Note(window, anchor, *SAYS[key, on])
    return window.first_note
