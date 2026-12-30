"""Guided tips: a short tour that points at parts of the window. Shown on first start and
replayable any time from Help. Every control also has its own hover tip."""
from __future__ import annotations

import json

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import DATA, theme

SEEN = DATA / "home" / "launcher-tips-seen.json"


class Tour(QWidget):
    """Darkens the window, cuts a hole around one widget and explains it."""

    def __init__(self, window: QWidget, steps: list[tuple[QWidget, str, str]]) -> None:
        super().__init__(window)
        self.window_, self.steps, self.i = window, [s for s in steps if s[0] is not None], 0
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.card = QWidget(self)
        self.card.setObjectName("tipCard")
        self.card.setStyleSheet(f"#tipCard{{background:{theme.C['surface']};border:2px solid {theme.C['accent']};border-radius:14px;}}")
        lay = QVBoxLayout(self.card)
        self.title = QLabel()
        self.title.setStyleSheet("font-weight:bold;font-size:14px;")
        self.body = QLabel()
        self.body.setWordWrap(True)
        self.count = QLabel()
        nav = QHBoxLayout()
        self.skip = QPushButton("Close tips")
        self.back = QPushButton("Back")
        self.next = QPushButton("Next")
        self.next.setDefault(True)
        self.next.setProperty("primary", True)
        for b in (self.skip, self.back, self.next):
            nav.addWidget(b)
        nav.insertWidget(1, self.count, 1)
        lay.addWidget(self.title)
        lay.addWidget(self.body)
        lay.addLayout(nav)
        self.card.setFixedWidth(340)
        self.skip.clicked.connect(self.finish)
        self.back.clicked.connect(lambda: self.go(self.i - 1))
        self.next.clicked.connect(lambda: self.go(self.i + 1))
        window.installEventFilter(self)
        self.setGeometry(window.rect())
        self.show()
        self.raise_()
        self.go(0)

    def eventFilter(self, obj: QObject, ev: QEvent) -> bool:
        if obj is self.window_ and ev.type() == QEvent.Resize:
            self.setGeometry(self.window_.rect())
            self.go(self.i)
        return False

    def target_rect(self) -> QRect:
        w = self.steps[self.i][0]
        tl = w.mapTo(self.window_, QPoint(0, 0))
        return QRect(tl, w.size()).adjusted(-6, -6, 6, 6)

    def go(self, i: int) -> None:
        if i >= len(self.steps):
            return self.finish()
        self.i = max(0, i)
        target, title, text = self.steps[self.i]
        up = target.parentWidget()
        while up is not None and up is not self.window_:      # on a short screen the side bar scrolls
            if isinstance(up, QScrollArea):
                up.ensureWidgetVisible(target, 0, 10)
            up = up.parentWidget()
        self.title.setText(title)
        self.body.setText(text)
        self.count.setText(f"{self.i + 1} / {len(self.steps)}")
        self.back.setEnabled(self.i > 0)
        self.next.setText("Done" if self.i == len(self.steps) - 1 else "Next")
        self.card.adjustSize()
        r = self.target_rect()
        x = r.right() + 12 if r.right() + 360 < self.width() else max(8, r.left() - 352)
        y = min(max(8, r.top()), self.height() - self.card.height() - 8)
        if r.width() > self.width() * 0.6:  # wide targets: put the card below or above
            x = max(8, min(r.left(), self.width() - 352))
            y = r.bottom() + 12 if r.bottom() + self.card.height() + 20 < self.height() else r.top() - self.card.height() - 12
        self.card.move(x, y)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRect(self.rect())
        hole = QPainterPath()
        hole.addRoundedRect(self.target_rect(), 12, 12)
        p.fillPath(path.subtracted(hole), QColor(0, 0, 0, 150))
        p.setPen(QPen(QColor(theme.C["accent"]), 2))
        p.drawRoundedRect(self.target_rect(), 12, 12)

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape:
            self.finish()
        elif e.key() in (Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter):
            self.go(self.i + 1)
        elif e.key() == Qt.Key_Left:
            self.go(self.i - 1)

    def finish(self) -> None:
        SEEN.parent.mkdir(parents=True, exist_ok=True)
        SEEN.write_text(json.dumps({"seen": True}))
        self.window_.removeEventFilter(self)
        self.deleteLater()


def should_show() -> bool:
    return not SEEN.exists()
