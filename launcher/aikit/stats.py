"""The live panel in the side bar: the model's writing speed (now, average, a small graph of the last
minute) and, for each graphics card, its memory, load and temperature, then RAM and CPU, as bars."""
from __future__ import annotations

from collections import deque

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme

ROW = 16          # one bar row
GAP = 6


def short_gpu(name: str) -> str:
    return name.replace("NVIDIA GeForce ", "").replace("NVIDIA ", "")


def heat(c: int) -> str:
    """Temperature colour: fine, warm, hot."""
    return theme.C["on"] if c < 65 else "#d99a2b" if c < 80 else theme.C["danger"]


def load_colour(frac: float) -> str:
    return theme.C["accent"] if frac < 0.85 else "#d99a2b" if frac < 0.95 else theme.C["danger"]


class LivePanel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.model = ""                    # "" = no model loaded
        self.tps: float | None = None
        self.history: deque[float] = deque(maxlen=60)       # one sample a second
        self.total, self.samples = 0.0, 0                    # for the average while writing
        self.gpus: list = []
        self.ram = (0.0, 1.0)
        self.cpu = 0.0
        self.runtime = None                # set by the window: which processes are the kit's
        self.hits: list[tuple[QRectF, tuple]] = []     # (row, ("vram", card) | ("ram",)) for clicks
        self.setMouseTracking(True)
        self.setToolTip("How fast the model writes, and how busy each graphics card, the RAM and the CPU are. "
                        "Click a VRAM or RAM bar for what is using it.")

    # ------------------------------------------------------------------ data
    def update_stats(self, model: str, tps: float | None, gpus: list, ram_used: float, ram_total: float,
                     cpu: float, reading: dict | None = None) -> None:
        if model != self.model:            # another model: start the average and the graph again
            self.history.clear()
            self.total, self.samples = 0.0, 0
        self.model, self.tps = model, tps
        was = getattr(self, "reading", None)
        self.reading = reading if model and not tps else None
        if bool(was) != bool(self.reading) or self.reading:
            self.setToolTip(self.tip())
        if model:
            self.history.append(tps or 0.0)
            if tps:
                self.total += tps
                self.samples += 1
        self.gpus = gpus
        self.ram = (ram_used, max(ram_total, 0.1))
        self.cpu = cpu
        h = self.sizeHint().height()
        if self.height() != h:
            self.setFixedHeight(h)
        self.update()

    def tip(self) -> str:
        base = ("How fast the model writes, and how busy each graphics card, the RAM and the CPU are. "
                "Click a VRAM or RAM bar for what is using it.")
        r = self.reading
        if not r:
            return base
        reused = f" {r['reused']:,} tokens it had read before are reused, so only the rest is read now." \
            if r.get("reused") else ""
        return ("Reading: before it writes a word, the model reads everything it is given (your message, earlier "
                "messages, files, pages and tool results). The graphics card works at full speed meanwhile, but "
                "no words come out yet. Long conversations and big files take longer; a shorter chat (New, or "
                "Compact) reads faster." + reused + "\n\n" + base)

    def average(self) -> float | None:
        return self.total / self.samples if self.samples else None

    def sizeHint(self):
        from PySide6.QtCore import QSize
        speed = 70 if self.model else 26
        return QSize(200, speed + len(self.gpus) * (18 + 2 * (ROW + 2) + GAP) + 2 * (ROW + 2) + 8)

    # ------------------------------------------------------------------ drawing
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = theme.C
        w = self.width()
        base = QFont(self.font())
        small = QFont(base)
        small.setPointSizeF(max(7.0, base.pointSizeF() * 0.85)) if base.pointSizeF() > 0 else small.setPixelSize(11)
        bold = QFont(base)
        bold.setBold(True)
        y = 0.0
        self.hits = []
        # --- the model's speed
        if self.model:
            big = QFont(bold)
            if big.pointSizeF() > 0:
                big.setPointSizeF(big.pointSizeF() * 1.6)
            else:
                big.setPixelSize(int(big.pixelSize() * 1.6))
            p.setFont(big)
            r = getattr(self, "reading", None)
            p.setPen(QColor(c["text"] if self.tps else c["accent"] if r else c["muted"]))
            now = f"{self.tps:.1f}" if self.tps else "reading…" if r else "idle"
            p.drawText(QRectF(0, y, w * 0.5, 26), Qt.AlignLeft | Qt.AlignVCenter, now)
            nw = p.fontMetrics().horizontalAdvance(now)
            p.setFont(small)
            p.setPen(QColor(c["muted"]))
            if self.tps:
                p.drawText(QRectF(nw + 5, y, 60, 26), Qt.AlignLeft | Qt.AlignVCenter, "tokens/s")
            avg = self.average()
            if not r:
                p.drawText(QRectF(0, y, w, 26), Qt.AlignRight | Qt.AlignVCenter,
                           f"avg {avg:.1f}" if avg else "avg –")
            else:
                p.drawText(QRectF(nw + 5, y, w - nw - 5, 26), Qt.AlignLeft | Qt.AlignVCenter, "the conversation")
            y += 26
            if r:
                self._reading_bar(p, QRectF(0, y + 2, w, 22), r, small)
            else:
                self._spark(p, QRectF(0, y + 2, w, 22))
            y += 28
            p.setFont(small)
            p.setPen(QColor(c["muted"]))
            p.drawText(QRectF(0, y, w, 14), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(self.model, Qt.ElideRight, int(w)))
            y += 16
        else:
            p.setFont(small)
            p.setPen(QColor(c["muted"]))
            p.drawText(QRectF(0, y, w, 20), Qt.AlignLeft | Qt.AlignVCenter, "No model loaded")
            y += 26
        # --- each graphics card
        for g in self.gpus:
            p.setFont(bold)
            p.setPen(QColor(c["text"]))
            p.drawText(QRectF(0, y, w - 50, 16), Qt.AlignLeft | Qt.AlignVCenter, short_gpu(g.name))
            if g.temp:
                p.setFont(small)
                col = QColor(heat(g.temp))
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawEllipse(QRectF(w - 46, y + 5, 7, 7))
                p.setPen(col)
                p.drawText(QRectF(w - 36, y, 36, 16), Qt.AlignRight | Qt.AlignVCenter, f"{g.temp}°C")
            y += 18
            self._bar(p, y, "VRAM", g.used_gb / max(g.total_gb, 0.1), f"{g.used_gb:.1f} / {g.total_gb:.0f} GB")
            self.hits.append((QRectF(0, y - 1, w, ROW + 2), ("vram", g)))
            y += ROW + 2
            self._bar(p, y, "Load", g.util / 100, f"{g.util}%")
            y += ROW + 2 + GAP
        # --- RAM and CPU
        used, total = self.ram
        self._bar(p, y, "RAM", used / total, f"{used:.1f} / {total:.0f} GB")
        self.hits.append((QRectF(0, y - 1, w, ROW + 2), ("ram",)))
        y += ROW + 2
        self._bar(p, y, "CPU", self.cpu / 100, f"{self.cpu:.0f}%")

    def _reading_bar(self, p: QPainter, rect: QRectF, r: dict, font: QFont) -> None:
        """How far the model has read the prompt: a bar when it says, words otherwise."""
        c = theme.C
        read, total, rate = r.get("read"), r.get("total"), r.get("rate")
        frac = read / total if read is not None and total else None
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["border"]))
        p.drawRoundedRect(QRectF(rect.x(), rect.y() + 1, rect.width(), 5), 2.5, 2.5)
        if frac is not None:
            p.setBrush(QColor(c["accent"]))
            p.drawRoundedRect(QRectF(rect.x(), rect.y() + 1, max(5.0, rect.width() * min(1.0, frac)), 5), 2.5, 2.5)
        p.setFont(font)
        p.setPen(QColor(c["muted"]))
        new_tokens = total - (r.get("reused") or 0) if total else 0
        if r.get("estimate"):
            text = f"{new_tokens:,} new tokens" + (f" · about {r['left']:.0f} s left" if r["left"] >= 1 else
                                                   " · almost done")
        elif frac is not None:
            text = f"{read:,} of {total:,} tokens" + (f" · {rate:,.0f}/s" if rate else "")
        elif total:
            text = f"{new_tokens:,} new tokens to read"
        else:
            text = "before it writes (hover for why)"
        p.drawText(QRectF(rect.x(), rect.y() + 8, rect.width(), 14), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(text, Qt.ElideRight, int(rect.width())))

    def _hit(self, pos):
        return next((what for r, what in self.hits if r.contains(pos)), None)

    def mouseMoveEvent(self, e) -> None:
        self.setCursor(Qt.PointingHandCursor if self._hit(e.position()) else Qt.ArrowCursor)

    def mousePressEvent(self, e) -> None:
        what = self._hit(e.position()) if e.button() == Qt.LeftButton else None
        if what:
            pop = MemoryPopup(self, what)
            pt = self.mapToGlobal(self.rect().topRight())
            pop.move(pt.x() + 12, max(0, pt.y() - 40))
            pop.show()

    def _bar(self, p: QPainter, y: float, label: str, frac: float, value: str) -> None:
        c = theme.C
        w = self.width()
        frac = max(0.0, min(1.0, frac))
        small = QFont(self.font())
        small.setPointSizeF(max(7.0, small.pointSizeF() * 0.85)) if small.pointSizeF() > 0 else small.setPixelSize(11)
        p.setFont(small)
        lw, vw = 38, 78
        p.setPen(QColor(c["muted"]))
        p.drawText(QRectF(0, y, lw, ROW), Qt.AlignLeft | Qt.AlignVCenter, label)
        p.setPen(QColor(c["text"]))
        p.drawText(QRectF(w - vw, y, vw, ROW), Qt.AlignRight | Qt.AlignVCenter, value)
        track = QRectF(lw, y + ROW / 2 - 3, max(10, w - lw - vw - 6), 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["border"]))
        p.drawRoundedRect(track, 3, 3)
        if frac > 0:
            p.setBrush(QColor(load_colour(frac)))
            p.drawRoundedRect(QRectF(track.x(), track.y(), max(6, track.width() * frac), track.height()), 3, 3)

    def _spark(self, p: QPainter, r: QRectF) -> None:
        """The last minute of writing speed, as a small filled line."""
        c = theme.C
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["border"]).lighter(105) if not c["dark"] else QColor(c["border"]))
        p.drawRoundedRect(r, 4, 4)
        pts = list(self.history)
        if len(pts) < 2 or max(pts) <= 0:
            return
        top = max(pts) * 1.15
        step = r.width() / (self.history.maxlen - 1)
        x0 = r.right() - step * (len(pts) - 1)
        line = QPainterPath()
        for i, v in enumerate(pts):
            pt = (x0 + i * step, r.bottom() - 2 - (r.height() - 4) * v / top)
            line.moveTo(*pt) if i == 0 else line.lineTo(*pt)
        fill = QPainterPath(line)
        fill.lineTo(r.right(), r.bottom())
        fill.lineTo(x0, r.bottom())
        fill.closeSubpath()
        acc = QColor(c["accent"])
        acc.setAlpha(60)
        p.setBrush(acc)
        p.drawPath(fill)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(c["accent"]), 1.6))
        p.drawPath(line)


class ContextRing(QWidget):
    """How full the model's memory (context) is: a small ring and "13% · 4.4k / 32k". Click it for what
    fills it (instructions, tool descriptions, your messages, files, replies, tool calls and results)."""

    def __init__(self) -> None:
        super().__init__()
        self.used, self.size_, self.parts = 0, 0, []
        self.cache: dict | None = None             # the last request: {"prompt", "reused", "read", "ms"}
        self.on_compact = None                     # "Condense now"
        self.short = False                         # only "13%", where there is little room
        self.bare = False                          # only the ring, where there is hardly any
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setToolTip("How much of the model's memory (context) this chat uses. Click for what fills it.")
        self.hide()

    def set(self, used: int, size: int, parts: list | None = None) -> None:
        self.used, self.size_ = used, size
        if parts is not None:
            self.parts = parts
        self.setVisible(bool(used and size))
        self.setFixedSize(self.sizeHint())
        self.update()

    def clear(self) -> None:
        self.used, self.parts = 0, []
        self.hide()

    def frac(self) -> float:
        return min(1.0, self.used / self.size_) if self.size_ else 0.0

    def room(self) -> int:
        """How long its words are when nothing is left out (0: not shown)."""
        return 0 if self.isHidden() else len(self.words())

    def label(self) -> str:
        if self.bare:
            return ""
        if self.short:
            return f"{self.frac() * 100:.0f}%"
        return self.words()

    def words(self) -> str:
        return f"{self.frac() * 100:.0f}% · {self.used / 1000:.1f}k / {self.size_ // 1000}k"

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(28 + self.fontMetrics().horizontalAdvance(self.label()) + 6, 26)

    def colour(self) -> QColor:
        f = self.frac()
        return QColor(theme.C["accent"] if f < 0.6 else "#d99a2b" if f < 0.8 else theme.C["danger"])

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(3, 3, 20, 20)
        p.setPen(QPen(QColor(theme.C["border"]), 3.2))
        p.drawEllipse(r)
        pen = QPen(self.colour(), 3.2)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(r, 90 * 16, -int(self.frac() * 360 * 16))
        p.setPen(QColor(theme.C["danger"] if self.frac() >= 0.8 else theme.C["muted"]))
        p.drawText(QRectF(28, 0, self.width() - 28, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.label())

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            pop = ContextPopup(self)
            pop.adjustSize()
            pt = self.mapToGlobal(self.rect().topLeft())
            pop.move(pt.x() + self.width() - pop.width(), pt.y() - pop.height() - 6)
            pop.show()


class ContextPopup(QWidget):
    """The breakdown: one stacked bar, then each part with its tokens and share, and what is still free."""

    def __init__(self, ring: ContextRing) -> None:
        super().__init__(ring, Qt.Popup)
        self.ring = ring
        self.setAttribute(Qt.WA_DeleteOnClose)
        n = len(ring.parts)
        self.extra = (24 if ring.cache else 0) + (44 if ring.on_compact else 0)
        self.setFixedSize(360, 136 + 22 * (n + 1) + (18 if ring.frac() >= 0.8 else 0) + self.extra)
        if ring.on_compact:
            from PySide6.QtWidgets import QPushButton
            b = QPushButton("Condense now", self)
            b.setToolTip("Make room: the model writes short notes of the older part and works from those "
                         "(like /compact). A running task does it at its next step. Typing /compact does the same.")
            b.adjustSize()
            b.move(16, self.height() - b.height() - 12)
            b.clicked.connect(lambda: (self.close(), ring.on_compact()))

    def paintEvent(self, _e) -> None:
        c = theme.C
        ring = self.ring
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(c["border"]), 1))
        p.setBrush(QColor(c["surface"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        w = self.width() - 32
        x, y = 16.0, 14.0
        bold = QFont(self.font())
        bold.setBold(True)
        p.setFont(bold)
        p.setPen(QColor(c["text"]))
        p.drawText(QRectF(x, y, w, 20), Qt.AlignLeft | Qt.AlignVCenter, "Model memory (context)")
        p.setFont(self.font())
        p.setPen(QColor(c["muted"]))
        p.drawText(QRectF(x, y, w, 20), Qt.AlignRight | Qt.AlignVCenter,
                   f"{ring.used:,} of {ring.size_:,} tokens")
        y += 30
        # the stacked bar
        bar = QRectF(x, y, w, 12)
        path = QPainterPath()
        path.addRoundedRect(bar, 6, 6)
        p.setClipPath(path)
        p.fillRect(bar, QColor(c["border"]))
        bx = x
        for _k, _label, colour, t in ring.parts:
            bw = w * t / max(ring.size_, 1)
            p.fillRect(QRectF(bx, y, bw, 12), QColor(colour))
            bx += bw
        p.setClipping(False)
        y += 24
        # the parts
        rows = [(label, colour, t) for _k, label, colour, t in ring.parts]
        rows.append(("Free", c["border"], max(0, ring.size_ - ring.used)))
        for label, colour, t in rows:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(colour))
            p.drawRoundedRect(QRectF(x, y + 6, 10, 10), 3, 3)
            p.setPen(QColor(c["text"]))
            p.drawText(QRectF(x + 18, y, w - 120, 22), Qt.AlignLeft | Qt.AlignVCenter, label)
            p.setPen(QColor(c["muted"]))
            p.drawText(QRectF(x, y, w, 22), Qt.AlignRight | Qt.AlignVCenter,
                       f"{t / 1000:.1f}k  ·  {t / max(ring.size_, 1) * 100:4.1f}%")
            y += 22
        if ring.cache:
            k = ring.cache
            share = k["reused"] / max(1, k["prompt"])
            p.setPen(QColor(c["text"] if share >= 0.5 or k["prompt"] < 6000 else c["danger"]))
            p.drawText(QRectF(x, y + 2, w, 22), Qt.AlignLeft | Qt.AlignVCenter,
                       f"Prompt cache: {share:.0%} reused · {k['read'] / 1000:.1f}k read in {k['ms'] / 1000:.1f} s")
            y += 24
        y += 6
        p.setPen(QColor(c["muted"]))
        note = ("Measured by the model server; the parts are split by their length. Pictures, songs and videos "
                "are not put in the model's memory: it gets their file names and check results.")
        if ring.frac() >= 0.8:
            note = "Almost full: start a New chat (the Agent condenses older steps of long tasks by itself). " + note
        small = QFont(self.font())
        if small.pointSizeF() > 0:
            small.setPointSizeF(small.pointSizeF() * 0.85)
        p.setFont(small)
        p.drawText(QRectF(x, y, w, self.height() - y - 8 - (44 if ring.on_compact else 0)),
                   Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, note)


class MemoryPopup(QWidget):
    """What uses a card's memory or the RAM, measured when it opens (a stacked bar and one row per part)."""

    def __init__(self, panel: LivePanel, what: tuple) -> None:
        super().__init__(panel, Qt.Popup)
        from .panels.base import Worker

        self.setAttribute(Qt.WA_DeleteOnClose)
        self.panel, self.what = panel, what
        self.rows: list | None = None
        if what[0] == "vram":
            g = what[1]
            self.title, self.used, self.total = f"Graphics memory · {short_gpu(g.name)}", g.used_gb, g.total_gb
        else:
            self.title, (self.used, self.total) = "RAM (system memory)", panel.ram
        self.setFixedSize(360, 120)

        used, total = self.used, self.total

        def measure(emit, _w) -> None:
            from . import meminfo as memory
            try:
                rows = (memory.vram(panel.runtime, what[1].index, used, total) if what[0] == "vram"
                        else memory.ram(panel.runtime))
            except Exception as e:  # noqa: BLE001
                rows = [(f"Could not measure: {e}", theme.C["muted"], 0.0)]
            emit("rows", rows)

        # Not a child of the popup: the popup is deleted as soon as it closes, and the measurement
        # may still be running then (closing it within half a second used to crash the launcher).
        job = Worker(measure)
        job.event.connect(self._got)       # disconnected by Qt when the popup is deleted
        job.start()

    def _got(self, kind: str, rows) -> None:
        if kind != "rows":
            return
        self.rows = rows
        self.setFixedSize(360, 118 + 22 * (len(rows) + 1))
        self.update()

    def paintEvent(self, _e) -> None:
        c = theme.C
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(c["border"]), 1))
        p.setBrush(QColor(c["surface"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        w = self.width() - 32
        x, y = 16.0, 14.0
        bold = QFont(self.font())
        bold.setBold(True)
        p.setFont(bold)
        p.setPen(QColor(c["text"]))
        p.drawText(QRectF(x, y, w, 20), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(self.font())
        p.setPen(QColor(c["muted"]))
        p.drawText(QRectF(x, y, w, 20), Qt.AlignRight | Qt.AlignVCenter, f"{self.used:.1f} of {self.total:.0f} GB")
        y += 30
        if self.rows is None:
            p.drawText(QRectF(x, y, w, 20), Qt.AlignLeft | Qt.AlignVCenter, "Measuring…")
            return
        bar = QRectF(x, y, w, 12)
        path = QPainterPath()
        path.addRoundedRect(bar, 6, 6)
        p.setClipPath(path)
        p.fillRect(bar, QColor(c["border"]))
        bx = x
        for _label, colour, gb in self.rows:
            bw = w * gb / max(self.total, 0.1)
            p.fillRect(QRectF(bx, y, bw, 12), QColor(colour))
            bx += bw
        p.setClipping(False)
        y += 24
        for label, colour, gb in list(self.rows) + [("Free", c["border"], max(0.0, self.total - self.used))]:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(colour))
            p.drawRoundedRect(QRectF(x, y + 6, 10, 10), 3, 3)
            p.setPen(QColor(c["text"]))
            p.drawText(QRectF(x + 18, y, w - 110, 22), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(label, Qt.ElideRight, int(w - 110)))
            p.setPen(QColor(c["muted"]))
            p.drawText(QRectF(x, y, w, 22), Qt.AlignRight | Qt.AlignVCenter,
                       f"{gb:.2f} GB  ·  {gb / max(self.total, 0.1) * 100:4.1f}%")
            y += 22
        small = QFont(self.font())
        if small.pointSizeF() > 0:
            small.setPointSizeF(small.pointSizeF() * 0.85)
        p.setFont(small)
        p.setPen(QColor(c["muted"]))
        note = ("Each kit part counts its share of shared memory once." if self.what[0] == "ram" else
                "Measured by the NVIDIA driver, per program.")
        p.drawText(QRectF(x, y + 4, w, self.height() - y - 8), Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignTop, note)
