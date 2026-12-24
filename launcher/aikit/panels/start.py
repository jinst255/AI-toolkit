"""The Agent's empty page: what it is for, and examples to click."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from .. import icons


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(wrap)
    w.setAttribute(Qt.WA_TransparentForMouseEvents)
    return w


class Example(QPushButton):
    """A card: the tool's tile, a name, and the beginning of the request."""

    def __init__(self, tool: str, name: str, text: str) -> None:
        super().__init__()
        self.setObjectName("startCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(f"{name}: {text}")
        self.setToolTip(text)
        self.setMinimumHeight(112)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)      # (all cards of a row are as high as the highest)
        self.tool, self.pic = tool, _label("", "startPic")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self.pic)
        row.addWidget(_label(name, "startName"), 1)
        lay.addLayout(row)
        self.words = _label(text if len(text) <= 104 else text[:104].rsplit(" ", 1)[0] + " …", "startText", True)
        lay.addWidget(self.words, 1, Qt.AlignTop)
        self.restyle()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)                       # as high as its words need at this width
        self.setMinimumHeight(max(112, 66 + self.words.heightForWidth(max(80, self.width() - 28))))

    def restyle(self) -> None:
        self.pic.setPixmap(icons.tile(self.tool, 30, self.devicePixelRatioF()))


class StartPage(QScrollArea):
    chosen = Signal(int)

    def __init__(self, examples) -> None:
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)
        lay.addStretch(2)
        self.logo = _label("", "startLogo")
        lay.addWidget(self.logo, 0, Qt.AlignHCenter)
        self.title, self.text = _label("", "startTitle"), _label("", "startText", True)
        for w in (self.title, self.text):
            w.setAlignment(Qt.AlignCenter)
            lay.addWidget(w)
        self.box = QWidget()
        self.grid = QGridLayout(self.box)
        self.grid.setContentsMargins(0, 12, 0, 6)
        self.grid.setSpacing(10)
        self.cards = [Example(tool, name, text) for tool, name, text in examples]
        for i, b in enumerate(self.cards):
            b.clicked.connect(lambda _=False, i=i: self.chosen.emit(i))
        self.box.setMaximumWidth(960)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.box, 20)
        row.addStretch(1)
        lay.addLayout(row)
        self.hint = _label("", "startHint", True)
        self.hint.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.hint)
        lay.addStretch(3)
        self.setWidget(page)
        self.cols = 0
        self.restyle()

    def show_for(self, tools: bool, instructions: bool) -> None:
        """tools: any tool is ticked (else it is a plain chat)."""
        self.box.setVisible(tools)
        self.title.setText("What should I do?" if tools else "Ask anything.")
        self.text.setText("Give it a whole job: it plans, uses the tools ticked on the left, checks its work and tells you when it is done "
                          "(you can leave it for hours). Or just ask a question." if tools else "Plain chat: no tools are ticked on the left.")
        self.hint.setText(("Click an example to put it in the box · Results open on the right · Select part of a result and “Add to chat” to say "
                           "exactly what to change" if tools else "") + (" · Your standing instructions are on" if instructions else ""))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        w = self.viewport().width()
        cols = 3 if w >= 700 else 2 if w >= 430 else 1
        if cols != self.cols:
            self.cols = cols
            for b in self.cards:
                self.grid.removeWidget(b)
            for i, b in enumerate(self.cards):
                self.grid.addWidget(b, i // cols, i % cols)
            for k in range(3):
                self.grid.setColumnStretch(k, 1 if k < cols else 0)

    def restyle(self) -> None:
        self.logo.setPixmap(icons.tile("chat", 48, self.devicePixelRatioF()))
        for b in self.cards:
            b.restyle()
