"""What is being generated right now, from anywhere in the kit: the last characters a model wrote, the latest
preview frame of a picture or video, or a moving waveform for music and speech. Sources call text() / frame() /
sound() from any thread; the PeekView in the side bar shows the newest one (it is all local, so it is live)."""
from __future__ import annotations

import math
import random
import time

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPen)
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme


class _Bus(QObject):
    text = Signal(str, str, bool)          # source, new characters, thinking?
    frame = Signal(str, bytes)             # source, an encoded picture (JPEG/PNG)
    sound = Signal(str, float, str)        # source, progress 0..1 (-1: unknown), what it is
    done = Signal(str)                     # source finished


_BUS: _Bus | None = None


def bus() -> _Bus:
    """Made in the GUI thread (app start); signals from other threads arrive there queued."""
    global _BUS
    if _BUS is None:
        _BUS = _Bus()
    return _BUS


def text(source: str, piece: str, thinking: bool = False) -> None:
    if _BUS is not None and piece:
        _BUS.text.emit(source, piece, thinking)


def frame(source: str, data: bytes) -> None:
    if _BUS is not None and data:
        _BUS.frame.emit(source, bytes(data))


def sound(source: str, progress: float, label: str = "") -> None:
    if _BUS is not None:
        _BUS.sound.emit(source, float(progress), label)


def done(source: str) -> None:
    if _BUS is not None:
        _BUS.done.emit(source)


class PeekView(QWidget):
    """A small window: a ticker of the newest characters (sliding in smoothly, with a caret), a preview frame,
    or waveform bars. Fades out a few seconds after the last thing arrived."""
    HOLD = 4.0               # seconds it stays after the last update

    def __init__(self) -> None:
        super().__init__()
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.mode = ""                       # "text" | "frame" | "sound" | ""
        self.source = ""
        self.buf = ""                        # the newest characters
        self.think = False
        self.shift = 0.0                     # pixels the text still has to slide left
        self.img: QImage | None = None
        self.prev_img: QImage | None = None
        self.fade_img = 1.0
        self.progress = -1.0
        self.label = ""
        self.bars = [0.1] * 28
        self.last = 0.0
        self.alpha = 0.0
        self.mono = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        self.timer = QTimer(self, interval=16, timeout=self._tick)          # ~60 frames a second while shown
        b = bus()
        b.text.connect(self.on_text)
        b.frame.connect(self.on_frame)
        b.sound.connect(self.on_sound)
        b.done.connect(lambda s: setattr(self, "last", min(self.last, time.time() - self.HOLD + 1.2)))
        self.setToolTip("What is being made right now: the newest words a model wrote, the latest preview of a "
                        "picture or video, or a moving waveform for music and speech.")
        self.setFixedHeight(0)

    # ------------------------------------------------------------------ input
    def _wake(self, mode: str, source: str) -> None:
        self.mode, self.source, self.last = mode, source, time.time()
        h = {"text": 38, "frame": 132, "sound": 44}[mode]
        if self.height() != h:
            self.setFixedHeight(h)
        if not self.timer.isActive():
            self.timer.start()

    def on_text(self, source: str, piece: str, thinking: bool) -> None:
        if self.mode != "text" or source != self.source or thinking != self.think:
            self.buf, self.shift = "", 0.0
        self.think = thinking
        piece = " ".join(piece.replace("\t", " ").split("\n"))
        if piece:
            self.shift += QFontMetricsF(self.mono).horizontalAdvance(piece)
            self.shift = min(self.shift, self.width())
            self.buf = (self.buf + piece)[-160:]
        self._wake("text", source)

    def on_frame(self, source: str, data: bytes) -> None:
        img = QImage.fromData(data)
        if img.isNull():
            return
        self.prev_img, self.img, self.fade_img = self.img, img, 0.0
        self._wake("frame", source)

    def on_sound(self, source: str, progress: float, label: str) -> None:
        self.progress, self.label = progress, label
        self._wake("sound", source)

    # ------------------------------------------------------------------ animation
    def _tick(self) -> None:
        idle = time.time() - self.last
        target = 1.0 if idle < self.HOLD else 0.0
        self.alpha += (target - self.alpha) * 0.12
        self.shift *= 0.78
        if self.shift < 0.3:
            self.shift = 0.0
        self.fade_img = min(1.0, self.fade_img + 0.08)
        if self.mode == "sound":
            t = time.time()
            for i in range(len(self.bars)):
                goal = 0.25 + 0.7 * abs(math.sin(t * 3.1 + i * 0.55)) * (0.6 + 0.4 * random.random())
                self.bars[i] += (goal - self.bars[i]) * 0.25
        if target == 0.0 and self.alpha < 0.02:
            self.timer.stop()
            self.mode, self.buf, self.img = "", "", None
            self.setFixedHeight(0)
            return
        self.update()

    # ------------------------------------------------------------------ drawing
    NAMES = {"agent": "Agent", "chat": "Chat", "research": "Research", "browser": "Browser", "image": "Picture",
             "video": "Video", "music": "Music", "speech": "Speech", "voice": "Voice clone", "code": "Code"}

    def paintEvent(self, _e) -> None:
        if not self.mode or self.alpha <= 0.01:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setOpacity(self.alpha)
        c = theme.C
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(c["border"]), 1))
        p.setBrush(QColor(c["code"]))
        p.drawRoundedRect(r, 7, 7)
        small = QFont(self.font())
        if small.pointSizeF() > 0:
            small.setPointSizeF(max(7.0, small.pointSizeF() * 0.8))
        p.setFont(small)
        p.setPen(QColor(c["muted"]))
        live = time.time() - self.last < 1.5
        name = self.NAMES.get(self.source, self.source.capitalize())
        what = {"text": "thinking" if self.think else "writing", "frame": "preview", "sound": self.label or "making"}
        head = f"● {name} · {what[self.mode]}" if live else f"{name} · done"
        p.drawText(QRectF(8, 2, r.width() - 16, 14), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(head, Qt.ElideRight, int(r.width() - 16)))
        body = QRectF(8, 17, r.width() - 16, r.height() - 21)
        if self.mode == "text":
            self._text(p, body)
        elif self.mode == "frame":
            self._frame(p, body)
        else:
            self._sound(p, body)

    def _text(self, p: QPainter, r: QRectF) -> None:
        c = theme.C
        f = QFont(self.mono)
        f.setItalic(self.think)
        p.setFont(f)
        fm = p.fontMetrics()
        caret_w = 7
        room = r.width() - caret_w - 2
        text = self.buf
        while text and fm.horizontalAdvance(text) > room + self.shift + 40:
            text = text[1:]
        tw = fm.horizontalAdvance(text)
        x = r.right() - caret_w - 2 - tw + self.shift
        p.save()
        p.setClipRect(r)
        p.setPen(QColor(c["muted"] if self.think else c["text"]))
        p.drawText(QRectF(x, r.y(), tw + 4, r.height()), Qt.AlignLeft | Qt.AlignVCenter, text)
        p.restore()
        # soft fade on the left edge
        g = QLinearGradient(r.x(), 0, r.x() + 26, 0)
        bg = QColor(c["code"])
        g.setColorAt(0, bg)
        bg2 = QColor(bg)
        bg2.setAlpha(0)
        g.setColorAt(1, bg2)
        p.fillRect(QRectF(r.x(), r.y(), 26, r.height()), g)
        if int(time.time() * 2) % 2 == 0 or time.time() - self.last < 0.5:
            p.fillRect(QRectF(r.right() - caret_w + 1, r.center().y() - 7, 2.5, 14), QColor(c["accent"]))

    def _frame(self, p: QPainter, r: QRectF) -> None:
        for img, op in ((self.prev_img, 1.0 - self.fade_img), (self.img, self.fade_img)):
            if img is None or op <= 0:
                continue
            s = min(r.width() / img.width(), r.height() / img.height())
            w, h = img.width() * s, img.height() * s
            dst = QRectF(r.center().x() - w / 2, r.y() + (r.height() - h) / 2, w, h)
            p.save()
            p.setOpacity(self.alpha * op)
            path = QPainterPath()
            path.addRoundedRect(dst, 5, 5)
            p.setClipPath(path)
            p.drawImage(dst, img)
            p.restore()

    def _sound(self, p: QPainter, r: QRectF) -> None:
        c = theme.C
        n = len(self.bars)
        bw = r.width() / n
        done_x = r.x() + r.width() * self.progress if self.progress >= 0 else r.right()
        for i, v in enumerate(self.bars):
            x = r.x() + i * bw
            h = max(2.0, v * r.height())
            col = QColor(c["accent"] if x <= done_x else c["border"])
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(x + bw * 0.2, r.center().y() - h / 2, bw * 0.6, h), 1.5, 1.5)


class Working:
    """with Working("speech", "speaking"): … keeps the waveform moving while a job with no progress of its own
    runs (a single request to the speech worker)."""

    def __init__(self, source: str, label: str) -> None:
        self.source, self.label = source, label
        self.stop = None

    def __enter__(self):
        import threading
        self.stop = threading.Event()

        def ping():
            while not self.stop.wait(0.8):
                sound(self.source, -1, self.label)
        sound(self.source, -1, self.label)
        threading.Thread(target=ping, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        done(self.source)
        return False
