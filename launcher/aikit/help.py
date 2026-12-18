"""Help: the guide (docs/GUIDE.md) with its sections on the left, a search box, and the text on the right.
The same guide is what the Agent reads with its about_kit tool, so both always say the same thing."""
from __future__ import annotations

import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QTextBrowser, QVBoxLayout)

from . import KIT

GUIDE = KIT / "docs" / "GUIDE.md"


def sections() -> list[tuple[str, str]]:
    """[(title, markdown body)] from the guide."""
    text = GUIDE.read_text() if GUIDE.exists() else "# AI Kit guide\n\n## Overview\nThe guide is missing.\n"
    parts = re.split(r"^## ", text, flags=re.M)[1:]
    out = []
    for p in parts:
        title, _, body = p.partition("\n")
        out.append((title.strip(), body.strip()))
    return out


def lookup(topic: str = "") -> str:
    """The Agent's view: the section list, or the sections matching a topic (by title, then by words)."""
    secs = sections()
    if not topic.strip():
        return "Sections: " + ", ".join(t for t, _ in secs) + ". Ask for one (or several, comma-separated)."
    hits = []
    for want in [w.strip().lower() for w in topic.split(",") if w.strip()]:
        exact = [s for s in secs if want in s[0].lower()]
        if not exact:
            words = [w for w in re.findall(r"\w+", want) if len(w) > 2]
            scored = sorted(((sum(10 * (w in t.lower()) + b.lower().count(w) for w in words), t, b)
                             for t, b in secs), reverse=True)
            exact = [(t, b) for n, t, b in scored[:2] if n > 0]
        hits += [s for s in exact if s not in hits]
    if not hits:
        return "Nothing about that in the guide. Sections: " + ", ".join(t for t, _ in secs)
    return "\n\n".join(f"## {t}\n{b}" for t, b in hits[:4])


class HelpDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("AI Kit help")
        self.resize(900, 640)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the help…")
        self.search.setClearButtonEnabled(True)
        self.list = QListWidget()
        self.list.setFixedWidth(200)
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(True)
        self.secs = sections()
        for t, _ in self.secs:
            self.list.addItem(QListWidgetItem(t))
        self.list.currentRowChanged.connect(self.show_row)
        self.search.textChanged.connect(self.filter)
        left = QVBoxLayout()
        left.addWidget(self.search)
        left.addWidget(self.list, 1)
        if parent is not None and hasattr(parent, "show_tips"):
            tour = QPushButton("Take the tour")
            tour.setToolTip("A short walk through the window, pointing at each part.")
            tour.clicked.connect(lambda: (self.close(), parent.show_tips()))
            left.addWidget(tour)
        lay = QHBoxLayout(self)
        lay.addLayout(left)
        lay.addWidget(self.view, 1)
        QShortcut(QKeySequence.Find, self, self.search.setFocus)
        self.list.setCurrentRow(0)

    def show_row(self, row: int) -> None:
        if 0 <= row < self.list.count():
            title = self.list.item(row).text()
            body = dict(self.secs).get(title, "")
            md = f"## {title}\n\n" + body
            if title == "Shortcuts":            # one per line reads better here
                md = f"## {title}\n\n" + "\n\n".join(      # a paragraph of keys: one per line
                    "\n".join(f"- {x.strip()}" for x in par.replace("\n", " ").split(" · ")) if " · " in par else par
                    for par in body.strip().split("\n\n"))
            self.view.setMarkdown(md)
            q = self.search.text().strip()
            if q:
                self.view.find(q)

    def filter(self, text: str) -> None:
        q = text.strip().lower()
        first = -1
        for i, (t, b) in enumerate(self.secs):
            hit = not q or q in t.lower() or q in b.lower()
            self.list.item(i).setHidden(not hit)
            if hit and first < 0:
                first = i
        if first >= 0:
            self.list.setCurrentRow(first)

    def open_topic(self, topic: str = "") -> None:
        self.search.clear()
        if topic:
            for i, (t, _) in enumerate(self.secs):
                if topic.lower() in t.lower():
                    self.list.setCurrentRow(i)
                    return

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape and self.search.text():
            self.search.clear()
            return
        super().keyPressEvent(e)
