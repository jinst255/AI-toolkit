"""Small reusable widgets: mode buttons with input→output icons, toggle switches, badges, dividers."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Property
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QFrame, QLabel, QPushButton, QScrollArea, QSizePolicy, QSplitter,
                               QSplitterHandle)

from . import theme

ICON = {"text": "✏️", "folder": "📁", "web": "🌐", "image": "🖼️", "image?": "🖼️", "mic": "🎤", "lyrics?": "📝",
        "code": "💻", "video": "🎬", "music": "🎵", "audio": "🔊", "typing": "⌨️"}
OUT_ICON = dict(ICON, text="💬")


def flow_text(inputs: list[str], output: str) -> str:
    """'✏️ 🖼️ → 🎬'. Optional inputs (ending in ?) are shown in brackets."""
    parts = []
    for i in inputs:
        parts.append(f"({ICON[i]})" if i.endswith("?") else ICON[i])
    return " ".join(parts) + "  →  " + OUT_ICON[output]


class ModeButton(QPushButton):
    """Title on top, a line saying what it does underneath (the Agent). compact: one line, the tool's icon
    and its title (the single tools)."""

    def __init__(self, mode: dict, compact: bool = False) -> None:
        super().__init__()
        self.mode = mode
        self.compact = compact
        self.running = False
        self.setCheckable(True)
        self.setObjectName("modeButton")
        self.setToolTip(mode["tip"] + "\n\n" + "In: " + ", ".join(i.rstrip("?") + (" (optional)" if i.endswith("?") else "")
                                                               for i in mode["inputs"]) + " · Out: " + mode["output"]
                        + ("\n" + flow_text(mode["inputs"], mode["output"]) if compact else ""))
        self.setMinimumHeight(29 if compact else 56)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        col = QColor("white") if self.isChecked() else self.palette().buttonText().color()
        p.setPen(col)
        f = QFont(self.font())
        f.setBold(not self.compact)
        p.setFont(f)
        if self.compact:
            r = self.rect().adjusted(8, 0, -14 if self.running else -4, 0)
            icon = self.mode.get("icon") or OUT_ICON.get(self.mode["output"], "")
            title = self.mode.get("short") or self.mode["title"]
            text = p.fontMetrics().elidedText(f"{icon} {title}", Qt.ElideRight, r.width())
            p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, text)
        else:
            r = self.rect().adjusted(10, 6, -8, -6)
            p.drawText(r, Qt.AlignLeft | Qt.AlignTop, self.mode["title"])
        if self.running:                       # a green dot: this tool is running
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#22c55e"))
            if self.compact:
                p.drawEllipse(QRectF(self.width() - 12, self.height() / 2 - 4, 8, 8))
            else:
                p.drawEllipse(QRectF(self.width() - 22, 11, 10, 10))
            p.setPen(col)
        if self.compact:
            return
        f2 = QFont(self.font())
        f2.setBold(False)
        p.setFont(f2)
        if not self.isChecked():
            p.setPen(QColor(theme.C["muted"]))
        p.drawText(r, Qt.AlignLeft | Qt.AlignBottom, self.mode.get("subtitle", ""))


class Switch(QAbstractButton):
    """An on/off switch: the track is coloured when on. With `states`, the state is also written next
    to the name ("Internet  blocked" / "Internet  allowed"), so it never depends on reading a colour."""

    def __init__(self, text: str, tip: str = "", states: tuple[str, str] | None = None) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setText(text)
        if tip:
            self.setToolTip(tip)
        self.states = states
        self.risky = False             # drawn in the warning colour when on
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)   # not "pos": that is the widget's own place
        self._anim.setDuration(140)
        self.toggled.connect(self._animate)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def set_now(self, on: bool) -> None:
        """Set without the slide (at start)."""
        self.setChecked(on)
        self._anim.stop()
        self._pos = 1.0 if on else 0.0
        self.update()

    def _animate(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def get_pos(self) -> float:
        return self._pos

    def set_pos(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, get_pos, set_pos)

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        w = fm.horizontalAdvance(self.text()) + (fm.horizontalAdvance("  allowed") + 8 if self.states else 0)
        return QSize(52 + w, 30)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = theme.C
        track = QRectF(2, (self.height() - 20) / 2, 38, 20)
        on_colour = c["warn"] if self.risky else c["on"]
        off, on = QColor(c["border"]), QColor(on_colour)
        col = QColor(int(off.red() + (on.red() - off.red()) * self._pos),
                     int(off.green() + (on.green() - off.green()) * self._pos),
                     int(off.blue() + (on.blue() - off.blue()) * self._pos))
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(track, 10, 10)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(track.x() + 3 + self._pos * 18, track.y() + 3, 14, 14))
        if self.underMouse():
            p.setPen(QPen(QColor(c["accent"]), 1.2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(track.adjusted(-1, -1, 1, 1), 11, 11)
        p.setPen(QPen(self.palette().windowText().color()))
        x = 48
        p.drawText(QRectF(x, 0, self.width() - x, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        if self.states:
            x += self.fontMetrics().horizontalAdvance(self.text() + "  ")
            word = self.states[1] if self.isChecked() else self.states[0]
            p.setPen(QColor(on_colour if self.isChecked() else c["muted"]))
            p.drawText(QRectF(x, 0, self.width() - x, self.height()), Qt.AlignVCenter | Qt.AlignLeft, word)
        if self.property("kbfocus"):           # reached with the keyboard (keyboard.py): Space flips it
            p.setPen(QPen(QColor(c["accent"]), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 6, 6)

    def enterEvent(self, e) -> None:
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self.update()
        super().leaveEvent(e)


class Badge(QLabel):
    COLORS = {"gpu": ("#1e7d46", "white"), "split": ("#b7791f", "white"), "slow": ("#a0522d", "white"),
              "no": ("#b03a2e", "white"), "info": ("#4a5568", "white")}

    def __init__(self) -> None:
        super().__init__()
        f = QFont(self.font())
        f.setBold(True)
        self.setFont(f)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.set("info", "–")

    def set(self, level: str, text: str) -> None:
        bg, fg = self.COLORS.get(level, self.COLORS["info"])
        self.level = level
        self.setText(text)
        self.setStyleSheet(f"QLabel{{background:{bg};color:{fg};border-radius:9px;padding:3px 10px;}}")
        if getattr(self, "mirror", None) is not None:      # the same badge in the folded settings line
            self.mirror.set(level, text)


class FitScroll(QScrollArea):
    """Fills the space it has and scrolls only when the content's *minimum* height does not fit (a plain
    resizable scroll area goes by the preferred height, so a chat box would push the window into scrolling)."""

    def __init__(self, inner) -> None:
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidgetResizable(False)
        self.setWidget(inner)
        inner.installEventFilter(self)

    def fit(self) -> None:
        w, vp = self.widget(), self.viewport().size()
        w.resize(vp.width(), max(vp.height(), w.minimumSizeHint().height()))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.fit()

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.widget() and ev.type() == QEvent.LayoutRequest:
            QTimer.singleShot(0, self.fit)
        return False


class Handle(QSplitterHandle):
    """A divider you can see: a thin line with a grip in the middle; it lights up under the mouse.
    Double-click puts it back where it started."""

    def __init__(self, orientation, parent) -> None:
        super().__init__(orientation, parent)
        self.setAttribute(Qt.WA_Hover, True)
        self.setToolTip("Drag to make one side bigger. Double-click to put it back.")

    def mouseDoubleClickEvent(self, e) -> None:
        self.splitter().reset()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hot = self.underMouse()
        c = self.rect().center()
        vertical_bar = self.orientation() == Qt.Horizontal     # a horizontal splitter has an upright divider
        line = QColor(theme.C["accent"] if hot else theme.C["border"])
        p.setPen(Qt.NoPen)
        p.setBrush(line)
        if vertical_bar:
            p.drawRect(QRectF(c.x() - 0.5, 4, 1, self.height() - 8))
            grip = QRectF(c.x() - 2.5, c.y() - 16, 5, 32)
        else:
            p.drawRect(QRectF(4, c.y() - 0.5, self.width() - 8, 1))
            grip = QRectF(c.x() - 16, c.y() - 2.5, 32, 5)
        p.setBrush(QColor(theme.C["accent"] if hot else theme.C["muted"]))
        p.drawRoundedRect(grip, 2.5, 2.5)


class Splitter(QSplitter):
    """Parts of the window with a draggable divider between them. Where the user leaves each divider is kept in
    `store` (the launcher state) under `name`, and comes back next time.

    One part, `grow`, takes up any change in the window size; the others keep the size they were given.
    `default` gives the sizes to start with (or a function returning them); None stands for "the rest"."""

    def __init__(self, orientation, store: dict, name: str, default=None, grow: int = 0) -> None:
        super().__init__(orientation)
        self.store, self.name, self.default, self.grow = store, name, default, grow
        self.setChildrenCollapsible(False)
        self.setHandleWidth(11)
        self.splitterMoved.connect(self._moved)
        self._shown = False

    def createHandle(self) -> QSplitterHandle:
        return Handle(self.orientation(), self)

    def add(self, *widgets) -> "Splitter":
        for w in widgets:
            self.addWidget(w)
        for i in range(self.count()):
            self.setStretchFactor(i, 1 if i == self.grow else 0)
        return self

    def saved(self) -> list[int] | None:
        s = self.store.get("splits", {}).get(self.name)
        return s if isinstance(s, list) and len(s) == self.count() else None

    def _moved(self, *_a) -> None:
        self.store.setdefault("splits", {})[self.name] = self.sizes()

    def _apply(self, sizes: list) -> None:
        """Set the sizes, with the growing part (None) getting whatever room is left."""
        total = sum(self.sizes())
        if total <= 0:
            return
        sizes = list(sizes)
        sizes[self.grow] = None
        rest = total - sum(s for s in sizes if s is not None)
        sizes[self.grow] = max(rest, 0)
        self.setSizes(sizes)

    def restore(self, name: str | None = None) -> None:
        if name:
            self.name = name
        sizes = self.saved()
        if sizes is None:
            sizes = self.default() if callable(self.default) else self.default
        if sizes:
            self._apply(sizes)

    def reset(self) -> None:
        """Forget where the user put the divider and go back to the starting sizes."""
        self.store.get("splits", {}).pop(self.name, None)
        self.restore()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if not self._shown:                    # sizes only mean something once the window is laid out
            self._shown = True
            QTimer.singleShot(0, self.restore)

    def resizeEvent(self, e) -> None:
        """The window changed size: the parts the user sized keep their size, the growing part takes the change
        (when the window grows again after being made small, everything comes back as it was)."""
        super().resizeEvent(e)
        if self._shown and self.saved() is not None:
            QTimer.singleShot(0, self.restore)


class Elided(QLabel):
    """A one-line label that ends in … when the text is too long; the whole text is in its tooltip."""

    def __init__(self, text: str = "") -> None:
        super().__init__()
        self.full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:
        self.full = text
        self.setToolTip(text if len(text) > 60 else "")
        self._fit()

    def text(self) -> str:
        return self.full

    def _fit(self) -> None:
        one = " ".join(self.full.split())
        super().setText(self.fontMetrics().elidedText(one, Qt.ElideRight, max(40, self.width() - 4)))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit()
