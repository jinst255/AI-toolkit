"""Help: the guide (docs/GUIDE.md) with its sections on the left, a search box, and the text on the right.
The same guide is what the Agent reads with its about_kit tool, so both always say the same thing."""
from __future__ import annotations

import re

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QTextBrowser, QVBoxLayout)

from . import KIT, icons, theme

GUIDE = KIT / "docs" / "GUIDE.md"
# section -> its icon; for a section about a page of the app, that page (its colour, and a button that opens it)
ICON = {"Start here": "play", "What it can do": "wand-sparkles", "The window": "panel-left", "What it can't do": "triangle-alert", "The memory ring": "gauge",
        "Auto, Manual and Plan": "zap", "Tools the Agent may use": "list-checks", "Apps, games and phones": "code-xml", "Programs and small boards": "cpu",
        "Rewind and edit": "undo-2", "Memory": "brain", "Skills": "book-open", "Scheduled jobs": "alarm-clock", "Results panel": "panel-right",
        "Permissions": "lock", "Work on my computer": "monitor-cog", "Privacy": "eye-off", "Sign-ins": "key-round", "My Chrome": "globe", "Players": "headphones",
        "Model settings": "sliders-horizontal", "Other media models": "plus", "Downloads": "download", "Benchmark": "gauge", "Updates": "refresh-cw",
        "Shortcuts": "square-terminal", "Layout": "maximize-2", "Files": "folder-open", "On Windows": "panel-left", "Troubleshooting": "circle-help",
        "Disclaimer": "triangle-alert"}
PAGE = {"Agent": "chat", "Code": "code", "Research": "research", "Browse for me": "browser", "Picture": "image", "Video": "video", "Music": "music",
        "Read aloud": "speak", "Voice cloning": "clone", "Read & hear": "read"}


def grouped() -> list[tuple[str, str, str]]:
    """[(group, title, markdown body)]: "# Group" lines hold "## Section" ones."""
    text = GUIDE.read_text() if GUIDE.exists() else "# Start\n\n## Start here\nThe guide is missing.\n"
    out, group = [], ""
    for part in re.split(r"^(?=##? )", text, flags=re.M):
        head, _, body = part.partition("\n")
        if head.startswith("## "):
            out.append((group, head[3:].strip(), body.strip()))
        elif head.startswith("# "):
            group = head[2:].strip()
    return out


def sections() -> list[tuple[str, str]]:
    """[(title, markdown body)] from the guide."""
    return [(t, b) for _g, t, b in grouped()]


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
        self.resize(980, 700)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the help…")
        self.search.setClearButtonEnabled(True)
        self.list = QListWidget()
        self.list.setObjectName("helpList")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setIconSize(QSize(17, 17))
        self.list.setFixedWidth(250)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self.follow)
        self.view.document().setDocumentMargin(14)
        self.view.setFrameShape(QFrame.NoFrame)
        self.pic, self.title, self.group = QLabel(), QLabel(), QLabel()
        self.title.setObjectName("helpTitle")
        self.group.setObjectName("note")
        self.open_b = icons.put(QPushButton("Open this page"), "chevron-right")
        self.open_b.clicked.connect(self.open_page)
        self.tries: list[str] = []
        self.none = QLabel("Nothing about that here. The Agent may know: ask it.")
        self.none.setWordWrap(True)
        self.none.setObjectName("note")
        self.none.hide()
        self.bodies: dict[str, str] = {}
        self.groups: dict[str, str] = {}
        self.heads: list[QListWidgetItem] = []
        last = None
        for g, title, body in grouped():
            if g != last:
                last = g
                h = QListWidgetItem(g.upper())
                h.setFlags(Qt.NoItemFlags)                  # a heading: cannot be chosen
                f = h.font()
                f.setBold(True)
                f.setPointSizeF(f.pointSizeF() * 0.85)
                h.setFont(f)
                h.setSizeHint(QSize(10, 32))
                h.setTextAlignment(Qt.AlignLeft | Qt.AlignBottom)
                self.list.addItem(h)
                self.heads.append(h)
            it = QListWidgetItem(title)
            it.setSizeHint(QSize(10, 30))
            it.setToolTip(title)
            self.list.addItem(it)
            self.bodies[title], self.groups[title] = body, g
        self.list.currentRowChanged.connect(self.show_row)
        self.search.textChanged.connect(self.filter)
        left = QVBoxLayout()
        left.addWidget(self.search)
        left.addWidget(self.none)
        left.addWidget(self.list, 1)
        if parent is not None and hasattr(parent, "show_tips"):
            tour = QPushButton("Take the tour")
            tour.setToolTip("A short walk through the window, pointing at each part.")
            tour.clicked.connect(lambda: (self.close(), parent.show_tips()))
            left.addWidget(tour)
        lay = QHBoxLayout(self)
        lay.addLayout(left)
        head = QHBoxLayout()
        head.setContentsMargins(16, 12, 12, 0)
        head.setSpacing(12)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(self.title)
        names.addWidget(self.group)
        head.addWidget(self.pic)
        head.addLayout(names, 1)
        head.addWidget(self.open_b)
        card = QFrame()
        card.setObjectName("helpCard")
        right = QVBoxLayout(card)
        right.setContentsMargins(4, 4, 4, 4)
        right.addLayout(head)
        right.addWidget(self.view, 1)
        lay.addWidget(card, 1)
        QShortcut(QKeySequence.Find, self, self.search.setFocus)
        self.restyle()
        self.list.setCurrentRow(1)

    def restyle(self) -> None:
        """The icons in the colours of the look in use."""
        for i in range(self.list.count()):
            it = self.list.item(i)
            if (t := it.text()) in self.bodies:
                name, col = icons.tool_color(PAGE[t]) if t in PAGE else (ICON.get(t, "circle-help"), "muted")
                it.setIcon(icons.icon(name, col))
        if (it := self.list.currentItem()) and it.text() in self.bodies:
            self.show_head(it.text())

    def show_head(self, title: str) -> None:
        self.pic.setPixmap(icons.tile(PAGE[title], 38, self.devicePixelRatioF()) if title in PAGE else
                           icons.pixmap(ICON.get(title, "circle-help"), theme.C["accent"], 26, self.devicePixelRatioF()))
        self.title.setText(title)
        self.group.setText(self.groups[title])
        self.open_b.setVisible(title in PAGE and hasattr(self.parent(), "select_mode"))

    def open_page(self) -> None:
        title = self.title.text()
        self.close()
        self.parent().select_mode(PAGE[title])

    def follow(self, url: QUrl) -> None:
        """A link to the web, or an example: that one goes into the Agent's box (not sent)."""
        if url.scheme() != "try":
            QDesktopServices.openUrl(url)
        elif hasattr(self.parent(), "select_mode"):
            text = self.tries[int(url.path())]
            self.close()
            self.parent().select_mode("chat")
            box = self.parent().panels["chat"].input
            box.setPlainText(text)
            box.setFocus()

    def linked(self, m: re.Match) -> str:
        self.tries.append(m[1])
        return f"- [{m[1]}](try:{len(self.tries) - 1})"

    def show_row(self, row: int) -> None:
        if not 0 <= row < self.list.count():
            return
        title = self.list.item(row).text()
        if title not in self.bodies:
            return
        body = self.bodies[title]
        if title == "Shortcuts":            # "key what · key what": one per line reads better here
            body = "\n\n".join("\n".join(f"- {x.strip()}" for x in par.replace("\n", " ").split(" · ")) if " · " in par else par
                               for par in body.split("\n\n"))
        self.tries = []
        self.show_head(title)
        self.view.setMarkdown(re.sub(r'(?m)^- "(.+?)"(?=$| ·)', self.linked, body))
        q = self.search.text().strip()
        if q:
            self.view.find(q)

    def filter(self, text: str) -> None:
        """Only the sections with all these words; the one with a match in its name first in line."""
        words = text.lower().split()
        best, score = -1, 0
        for i in range(self.list.count()):
            it = self.list.item(i)
            title = it.text()
            if title not in self.bodies:
                it.setHidden(bool(words))
                continue
            low = self.bodies[title].lower()
            hit = all(w in title.lower() or w in low for w in words)
            it.setHidden(not hit)
            s = 1 + sum(50 * (w in title.lower()) + min(9, low.count(w)) for w in words) if hit else 0
            if words and s > score:
                best, score = i, s
        self.none.setVisible(bool(words) and best < 0)
        if best >= 0:
            self.list.setCurrentRow(best)

    def open_topic(self, topic: str = "") -> None:
        self.search.clear()
        for i in range(self.list.count()) if topic else ():
            title = self.list.item(i).text()
            if title in self.bodies and topic.lower() in title.lower():
                self.list.setCurrentRow(i)
                return

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape and self.search.text():
            self.search.clear()
            return
        super().keyPressEvent(e)
