"""Small reusable widgets: mode buttons with input→output icons, toggle switches, badges, dividers."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Property
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QTextTable
from PySide6.QtWidgets import (QAbstractButton, QFrame, QLabel, QPushButton, QScrollArea, QSizePolicy, QSplitter,
                               QSplitterHandle, QTextBrowser)

from . import icons, theme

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
        self.setProperty("agent", not compact)
        self.setMinimumHeight(28 if compact else 54)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def words(self) -> str:
        return self.mode.get("short") or self.mode["title"]

    def words_rect(self):
        return self.rect().adjusted(28, 0, -12 if self.running else -4, 0)

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, h, dpr = self.isChecked(), self.height(), self.devicePixelRatioF()
        name, tint = icons.tool_color(self.mode["id"])
        f = QFont(self.font())
        if self.compact:
            p.drawPixmap(8, (h - 16) // 2, icons.pixmap(name, tint, 16, dpr))
            r, words = self.words_rect(), self.words()
            f.setWeight(QFont.DemiBold if on else QFont.Normal)
            if on and QFontMetrics(f).horizontalAdvance(words) > r.width():
                f.setWeight(QFont.Normal)          # (the whole name, rather than a bold one with its end cut off)
            p.setFont(f)
            p.setPen(QColor(theme.C["text"]))
            p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, p.fontMetrics().elidedText(words, Qt.ElideRight, r.width()))
        else:
            if on:                                 # on the gradient: the tile is a light pane
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 46))
                p.drawRoundedRect(QRectF(10, (h - 36) / 2, 36, 36), 11, 11)
                p.drawPixmap(18, (h - 20) // 2, icons.pixmap(name, "#ffffff", 20, dpr))
            else:
                p.drawPixmap(10, (h - 36) // 2, icons.tile("chat", 36, dpr))
            r = self.rect().adjusted(54, 11, -6, -11)
            f.setWeight(QFont.Bold)
            p.setFont(f)
            p.setPen(QColor("white" if on else theme.C["text"]))
            p.drawText(r, Qt.AlignLeft | Qt.AlignTop, self.mode["title"])
            f.setWeight(QFont.Normal)
            f.setPixelSize(11)
            p.setFont(f)
            p.setPen(QColor(255, 255, 255, 225) if on else QColor(theme.C["muted"]))
            p.drawText(r, Qt.AlignLeft | Qt.AlignBottom, p.fontMetrics().elidedText(self.mode.get("subtitle", ""), Qt.ElideRight, r.width()))
        if self.running:                       # a green dot: this tool is running
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#22c55e"))
            p.drawEllipse(QRectF(self.width() - 10, h / 2 - 3.5, 7, 7) if self.compact else QRectF(self.width() - 20, 12, 8, 8))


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
    """A tinted pill with a dot in the same colour: does it fit?"""
    COLORS = {"gpu": ("#13733f", "#4fd68f"), "split": ("#8a5200", "#f3b14f"), "slow": ("#96451d", "#f59a6b"), "no": ("#b32d3f", "#ff8d9b"),
              "info": ("#55546f", "#b0b2c8")}

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("badge")
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.setContentsMargins(24, 4, 12, 4)
        self.set("info", "–")

    def set(self, level: str, text: str) -> None:
        self.level = level
        self.setText(text)
        self.update()
        if getattr(self, "mirror", None) is not None:      # the same badge in the folded settings line
            self.mirror.set(level, text)

    def paintEvent(self, _e) -> None:
        col = QColor(self.COLORS.get(self.level, self.COLORS["info"])[theme.C["dark"]])
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        soft = QColor(col)
        soft.setAlphaF(0.20 if theme.C["dark"] else 0.13)
        p.setBrush(soft)
        h = self.height()
        p.drawRoundedRect(QRectF(self.rect()), h / 2, h / 2)
        p.setBrush(col)
        p.drawEllipse(QRectF(11, h / 2 - 3.5, 7, 7))
        p.setPen(col)
        f = QFont(self.font())
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.drawText(self.rect().adjusted(24, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft, self.text())


class RoundedView(QTextBrowser):
    """Text with rounded boxes. Qt's rich text knows only square ones, so a box asks for a round one with a colour that is all but
    see-through (its alpha says which kind), and it is painted here, under the text."""
    PLAIN, LINE, PILL, GRID = 1, 2, 3, 4          # a box; a box with a thin edge; a button or chip in the text; a table with lines between its rows

    def __init__(self) -> None:
        super().__init__()
        self._boxes: list | None = None
        self._pills: list = []
        self._draw: list = []
        self._laid = None
        self.document().contentsChanged.connect(self._changed)

    def _changed(self) -> None:
        self._boxes = None

    @staticmethod
    def bubble(color: str, kind: int = 1) -> str:
        """The value for bgcolor or background-color."""
        return f"#0{int(kind)}{color.lstrip('#')}"

    def _find(self) -> None:
        self._boxes, self._pills = [], []
        todo = list(reversed(self.document().rootFrame().childFrames()))
        while todo:                               # (outer boxes first, so that inner ones lie on top)
            f = todo.pop()
            back = f.frameFormat().background()
            if back.style() != Qt.NoBrush and 1 <= back.color().alpha() <= 4:
                self._boxes.append((f, back.color()))
            todo.extend(reversed(f.childFrames()))
        block = self.document().begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                fr = it.fragment()
                back = fr.charFormat().background()
                if back.style() != Qt.NoBrush and back.color().alpha() == self.PILL:
                    last = self._pills[-1] if self._pills else None
                    if last and last[0] == block and last[2] == fr.position() - block.position() and last[3] == back.color():
                        last[2] += fr.length()     # (two pieces of one button)
                    else:
                        self._pills.append([block, fr.position() - block.position(), fr.position() - block.position() + fr.length(), back.color()])
                it += 1
            block = block.next()

    def _measure(self) -> None:
        """Where they all are, once for each layout: asking Qt for hundreds of places at every scroll step is slow."""
        lay = self.document().documentLayout()
        self._draw = []                               # (rectangle, colour, kind, the lines between rows)
        for f, col in self._boxes:
            m = f.format().toTableFormat()
            off = m.cellPadding() + m.cellSpacing() + m.border()      # (Qt gives a table's place with its own first cell's padding added)
            r = lay.frameBoundingRect(f).translated(-off, -off).adjusted(0.5, 0.5, -0.5, -0.5 - m.topMargin() - m.bottomMargin())
            rows = []
            if col.alpha() == self.GRID and isinstance(f, QTextTable):
                rows = [min(lay.blockBoundingRect(f.cellAt(i, k).firstCursorPosition().block()).top() for k in range(f.columns())) - m.cellPadding()
                        for i in range(1, f.rows())]
            self._draw.append((r, QColor(col.red(), col.green(), col.blue()), col.alpha(), rows))
        for block, a, b, col in self._pills:
            br, text = lay.blockBoundingRect(block), block.layout()
            for i in range(text.lineCount()):
                line = text.lineAt(i)
                s, t = max(a, line.textStart()), min(b, line.textStart() + line.textLength())
                if s < t:
                    x1, x2 = line.cursorToX(s)[0], line.cursorToX(t)[0]
                    self._draw.append((QRectF(br.left() + x1 - 2, br.top() + line.y() - 2.5, x2 - x1 + 4, line.height() + 5),
                                       QColor(col.red(), col.green(), col.blue()), self.PILL, []))

    def paintEvent(self, e) -> None:
        if self._boxes is None:
            self._find()
            self._laid = None
        size = self.document().documentLayout().documentSize()
        if self._laid != size:
            self._laid = size
            self._measure()
        if self._draw:
            p = QPainter(self.viewport())
            p.setRenderHint(QPainter.Antialiasing)
            dx, dy = -self.horizontalScrollBar().value(), -self.verticalScrollBar().value()
            p.translate(dx, dy)
            area, edge = QRectF(e.rect()).translated(-dx, -dy), QPen(QColor(theme.C["border"]), 1)
            top, bottom = area.top(), area.bottom()
            for r, col, kind, rows in self._draw:
                if r.bottom() < top or r.top() > bottom:
                    continue
                p.setPen(edge if kind in (self.LINE, self.GRID) else Qt.NoPen)
                p.setBrush(col)
                k = 8 if kind == self.PILL else 13
                p.drawRoundedRect(r, k, k)
                for y in rows:
                    p.drawLine(QPointF(r.left() + 1, y), QPointF(r.right() - 1, y))
            p.end()
        super().paintEvent(e)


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
        line = QColor(theme.C["accent"]) if hot else QColor(0, 0, 0, 0)
        p.setPen(Qt.NoPen)
        p.setBrush(line)
        if vertical_bar:
            p.drawRect(QRectF(c.x() - 0.5, 4, 1, self.height() - 8))
            grip = QRectF(c.x() - 2, c.y() - 16, 4, 32)
        else:
            p.drawRect(QRectF(4, c.y() - 0.5, self.width() - 8, 1))
            grip = QRectF(c.x() - 16, c.y() - 2, 32, 4)
        p.setBrush(QColor(theme.C["accent"] if hot else theme.C["border"]).darker(100 if hot or theme.C["dark"] else 112))
        p.drawRoundedRect(grip, 2, 2)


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
