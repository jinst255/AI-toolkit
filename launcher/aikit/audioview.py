"""See and play a sound or a video: the picture (video), a timeline with the waveform, play/pause, the time,
speed and volume, and a part you can select by dragging. Used by Music ("redo this part", quick edits),
Read aloud / Voice cloning, the Video page and the results panel next to the Agent (where a selected part
can be added to the chat, so the Agent knows exactly which seconds you mean)."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider, QToolButton,
                               QVBoxLayout, QWidget)

from . import audio, icons, theme
from .media import HAVE_QT, Player

SPEEDS = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]


def play_icon(pause: bool) -> QIcon:
    """▶ or ⏸ drawn in the theme's text colour (the style's own icons are dark on the dark look)."""
    pm = QPixmap(32, 32)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(theme.C["text"]))
    if pause:
        p.drawRoundedRect(QRectF(8, 6, 6, 20), 1.5, 1.5)
        p.drawRoundedRect(QRectF(18, 6, 6, 20), 1.5, 1.5)
    else:
        p.drawPolygon(QPolygonF([QPointF(9, 5), QPointF(26, 16), QPointF(9, 27)]))
    p.end()
    return QIcon(pm)


def clock(s: float) -> str:
    s = max(0, int(round(s)))
    return f"{s // 60}:{s % 60:02d}"


def clock1(s: float) -> str:
    """0:04.5 (tenths): for selections, where a second matters."""
    s = max(0.0, s)
    return f"{int(s // 60)}:{s % 60:04.1f}"


class Wave(QWidget):
    """The timeline. Click: jump there. Drag: select a part. Double-click: play from there."""
    seek = Signal(float)
    selected = Signal()
    play_from = Signal(float)

    def __init__(self) -> None:
        super().__init__()
        self.bars: list[float] = []
        self.length = 0.0
        self.ready = False              # read: draw the bars (or a plain track when there is no sound)
        self.cursor = 0.0
        self.sel: tuple[float, float] | None = None
        self._press: float | None = None
        self.setMinimumHeight(40)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.IBeamCursor)
        self.setToolTip("Click to jump there. Drag to select a part. Double-click to play from there.")

    def t_at(self, x: float) -> float:
        return max(0.0, min(self.length, x / max(1, self.width()) * self.length))

    def x_at(self, t: float) -> float:
        return t / self.length * self.width() if self.length else 0.0

    def mousePressEvent(self, e) -> None:
        if self.ready and self.length:          # (nothing to select while it is still being read)
            self._press = self.t_at(e.position().x())

    def mouseMoveEvent(self, e) -> None:
        if self._press is not None:
            t = self.t_at(e.position().x())
            if abs(self.x_at(t) - self.x_at(self._press)) > 4:
                self.sel = (min(t, self._press), max(t, self._press))
                self.update()

    def mouseReleaseEvent(self, e) -> None:
        if self._press is None:
            return
        t = self.t_at(e.position().x())
        if abs(self.x_at(t) - self.x_at(self._press)) <= 4:      # a click, not a drag
            self.sel = None
            self.seek.emit(t)
        self._press = None
        self.update()
        self.selected.emit()

    def mouseDoubleClickEvent(self, e) -> None:
        if self.ready and self.length:
            self.play_from.emit(self.t_at(e.position().x()))

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = theme.C
        r = self.rect()
        p.setPen(QColor(c["border"]))
        p.setBrush(QColor(c["surface"]))
        p.drawRoundedRect(QRectF(r).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        if self.sel:
            a, b = self.x_at(self.sel[0]), self.x_at(self.sel[1])
            sel = QColor(c["accent"])
            sel.setAlpha(60)
            p.fillRect(QRectF(a, 1, b - a, r.height() - 2), sel)
            p.setPen(QColor(c["accent"]))
            p.drawLine(int(a), 1, int(a), r.height() - 1)
            p.drawLine(int(b), 1, int(b), r.height() - 1)
        if not self.ready:
            p.setPen(QColor(c["muted"]))
            p.drawText(r, Qt.AlignCenter, "Reading…" if self.length else "Nothing to play yet")
            return
        mid = r.height() / 2
        px = self.x_at(self.cursor)
        played = QColor(c["accent"])
        rest = QColor(c["accent"])
        rest.setAlphaF(0.45)
        rest.setAlpha(150)
        p.setPen(Qt.NoPen)
        if self.bars:
            n = len(self.bars)
            w = r.width() / n
            for i, v in enumerate(self.bars):
                x = i * w
                h = max(1.0, v * (r.height() - 8))
                p.setBrush(played if x < px else rest)
                p.drawRect(QRectF(x, mid - h / 2, max(1.0, w - 1), h))
        else:                                   # a video without sound: a plain track
            p.setBrush(rest)
            p.drawRoundedRect(QRectF(4, mid - 2, r.width() - 8, 4), 2, 2)
            p.setBrush(played)
            p.drawRoundedRect(QRectF(4, mid - 2, max(0.0, px - 4), 4), 2, 2)
        p.setPen(QColor(c["text"]))
        p.drawLine(int(px), 2, int(px), r.height() - 2)


class AudioView(QWidget):
    """Timeline + ▶/⏸ + time + speed + volume (+ the picture, for a video).
    load(path) shows a file; play() plays it (from the cursor, or the selected part)."""
    loaded = Signal()
    selectionChanged = Signal()
    add_to_chat = Signal(float, float)            # the selected part, for the Agent
    _peaks_ready = Signal(str, list, float, float)
    _level_ready = Signal(str, float)
    _louder_done = Signal(str, str)
    made_file = Signal(str)                       # a new file was made here (e.g. a louder copy)

    def __init__(self, video: bool = False, chat: bool = False) -> None:
        super().__init__()
        self.video = video
        self.player = Player()
        self.path: str | None = None
        self.music_end = 0.0
        self.wave = Wave()
        self.screen = None
        if video and HAVE_QT:
            from PySide6.QtMultimediaWidgets import QVideoWidget
            self.screen = QVideoWidget()
            self.screen.setMinimumHeight(120)
            self.screen.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            self.player.set_video_output(self.screen)
            self.wave.setMaximumHeight(46)
        self.playb = QToolButton()
        self.playb.setToolTip("Play / pause (Space). ← → jump 5 seconds.")
        self.playb.setFixedSize(36, 32)
        self.time = QLabel("0:00 / 0:00")
        self.time.setObjectName("note")
        self.time.setMinimumWidth(84)
        self.speed = QComboBox()
        for s in SPEEDS:
            self.speed.addItem(f"{s:g}×", s)
        self.speed.setCurrentIndex(SPEEDS.index(1.0))
        self.speed.setToolTip("Playback speed (the pitch stays the same).")
        self.speed.currentIndexChanged.connect(lambda _: self.player.set_rate(self.speed.currentData()))
        self.speed.setEnabled(HAVE_QT)
        vol_icon = icons.label("volume-2")
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(80)
        self.vol.setFixedWidth(80)
        self.vol.setToolTip("Volume")
        self.vol.valueChanged.connect(lambda v: self.player.set_volume(v / 100))
        self.vol.setEnabled(HAVE_QT)
        self.sel_label = QLabel()
        self.sel_label.setObjectName("note")
        self.clear_sel = icons.put(QToolButton(), "x", "muted", 14)
        self.clear_sel.setToolTip("Clear the selection.")
        self.clear_sel.clicked.connect(self.select_none)
        self.chat_b = QPushButton("Add to chat")
        self.chat_b.setToolTip("Add the selected part to your message, so the Agent knows exactly which seconds "
                               "you mean. You can add several parts (and text) to one message.")
        self.chat_b.clicked.connect(lambda: self.wave.sel and self.add_to_chat.emit(*self.wave.sel))
        self.chat_b.setVisible(False)
        self.chat = chat
        self.quiet_b = icons.put(QPushButton("Quiet file · Make louder"), "volume-2")
        self.quiet_b.setToolTip("This recording is much quieter than normal music or speech. Makes a copy at "
                                "normal loudness next to it (the original is kept).")
        self.quiet_b.clicked.connect(self.make_louder)
        self.quiet_b.hide()
        self._level_ready.connect(self._got_level)
        self._louder_done.connect(self._louder_finished)
        self.folder_btn = icons.put(QToolButton(), "folder-open", "muted")        # (pages that want it show it)
        self.folder_btn.setToolTip("Show in folder.")
        self.folder_btn.hide()
        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(6)
        controls.addWidget(self.playb)
        controls.addWidget(self.time)
        controls.addStretch(1)
        controls.addWidget(self.speed)
        controls.addWidget(vol_icon)
        controls.addWidget(self.vol)
        controls.addWidget(self.folder_btn)
        selrow = QHBoxLayout()
        selrow.setContentsMargins(0, 0, 0, 0)
        selrow.addWidget(self.quiet_b)
        selrow.addWidget(self.sel_label, 1)
        selrow.addWidget(self.clear_sel)
        selrow.addWidget(self.chat_b)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        if self.screen is not None:
            lay.addWidget(self.screen, 1)
        lay.addWidget(self.wave, 0 if self.screen is not None else 1)
        lay.addLayout(selrow)
        lay.addLayout(controls)
        self.playb.clicked.connect(self.toggle)
        self.wave.seek.connect(self.jump)
        self.wave.play_from.connect(self._play_from)
        self.wave.selected.connect(self._sel_changed)
        self._peaks_ready.connect(self._got_peaks)
        self.timer = QTimer(self, interval=50, timeout=self._tick)
        self.setFocusPolicy(Qt.ClickFocus)
        self._sel_changed()
        self._buttons()

    # -------------------------------------------------------------- file
    def load(self, path: str | None) -> None:
        self.stop()
        self.path = path
        self.wave.bars, self.wave.sel, self.wave.cursor, self.wave.ready = [], None, 0.0, False
        self.wave.length = 0.0
        self.music_end = 0.0
        self._sel_changed()
        self.wave.update()
        if not path:
            self.player.release()
            self.time.setText("0:00 / 0:00")
            return
        self.quiet_b.hide()
        self.wave.length = 1.0          # shows "Reading…" while it is read
        if self.screen is not None:     # the first frame, without playing
            self.player.play(path)
            self.player.pause()

        def work(p=path):
            try:
                a = audio.samples(p)
                result = (p, audio.peaks(a, 600), len(a) / audio.RATE, audio.music_end(a)) if a else \
                    (p, [], audio.duration(p), 0.0)
            except Exception:  # noqa: BLE001
                result = (p, [], audio.duration(p), 0.0)
            try:
                self._peaks_ready.emit(*result)
            except RuntimeError:                 # the window was closed meanwhile
                return
            m = audio.lufs(p) if result[2] and result[2] < 3 * 3600 else None
            try:
                self._level_ready.emit(p, m["I"] if m else 0.0)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _got_level(self, path: str, i: float) -> None:
        if path != self.path:
            return
        quiet = -70 < i < audio.QUIET_LUFS
        self.quiet_b.setVisible(quiet)
        if quiet:
            self.quiet_b.setEnabled(True)
            self.quiet_b.setText(f"Quiet ({i:.0f} LUFS) · Make louder")

    def make_louder(self) -> None:
        src = Path(self.path or "")
        if not src.is_file():
            return
        out = audio.free_name(src.parent, f"{src.stem.split('_')[0]}-louder", src.suffix)
        self.quiet_b.setEnabled(False)
        self.quiet_b.setText("Making it louder…")

        def work():
            try:
                audio.level_up(src, out)
                r = str(out) if out.exists() else ""
            except Exception:  # noqa: BLE001
                r = ""
            try:
                self._louder_done.emit(str(src), r)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _louder_finished(self, src: str, out: str) -> None:
        if not out:
            self.quiet_b.setText("Could not make it louder")
            return
        self.made_file.emit(out)
        if self.path == src:
            self.load(out)

    def _got_peaks(self, path: str, bars: list, length: float, end: float) -> None:
        if path != self.path:            # an older file finished reading after a newer one was picked
            return
        top = max(bars) if bars else 1.0
        self.wave.bars = [b / top for b in bars] if top > 0 else bars
        self.wave.length = length
        self.wave.ready = True
        self.wave.sel = None
        self._sel_changed()
        self.music_end = end
        self._show_time()
        self.wave.update()
        self.loaded.emit()

    @property
    def length(self) -> float:
        return self.wave.length if self.wave.ready else 0.0

    # -------------------------------------------------------------- selection
    def selection(self) -> tuple[float, float] | None:
        return self.wave.sel

    def select(self, a: float, b: float) -> None:
        self.wave.sel = (max(0.0, a), min(self.wave.length, b))
        self.wave.update()
        self._sel_changed()

    def select_none(self) -> None:
        self.wave.sel = None
        self.wave.update()
        self._sel_changed()

    def _sel_changed(self) -> None:
        s = self.wave.sel
        self.sel_label.setText(f"Selected {clock1(s[0])} – {clock1(s[1])}  ({s[1] - s[0]:.1f} s)" if s else
                               ("Drag across the timeline to select a part." if self.wave.ready else ""))
        self.clear_sel.setVisible(bool(s))
        self.chat_b.setVisible(bool(s) and self.chat)
        self.selectionChanged.emit()

    # -------------------------------------------------------------- playing
    def toggle(self) -> None:
        if self.player.paused():
            self.player.resume()
            self.timer.start()
        elif self.player.playing():
            self.player.pause()
        else:
            self.play()
        self._buttons()

    def _play_from(self, t: float) -> None:
        self.wave.cursor = t
        self.play(t)

    def play(self, start: float | None = None) -> None:
        if not self.path:
            return
        if start is None:
            start = self.wave.sel[0] if self.wave.sel else self.wave.cursor
            if self.length and start >= self.length - 0.2:
                start = 0.0
        self.player.play(self.path, video=self.video, start=start)
        self.timer.start()
        self._buttons()

    def jump(self, t: float) -> None:
        self.wave.cursor = t
        self.wave.update()
        if self.player.playing() and not self.player.paused():
            self.play(t)
        elif self.screen is not None and self.path:      # show that frame
            self.player.seek(t)
        self._show_time()

    def stop(self) -> None:
        self.player.stop()
        self.timer.stop()
        self._buttons()

    def _tick(self) -> None:
        if not self.player.playing():
            self.timer.stop()
            self.wave.cursor = 0.0 if self.wave.cursor >= self.wave.length - 0.3 else self.wave.cursor
            self._buttons()
        elif not self.player.paused():
            self.wave.cursor = min(self.player.position(), self.wave.length)
            s = self.wave.sel                       # playing a selection stops at its end
            if s and self.player.offset >= s[0] - 0.05 and self.wave.cursor >= s[1]:
                self.player.pause()
                self.wave.cursor = s[0]
                self.player.seek(s[0])
                self._buttons()
        self.wave.update()
        self._show_time()

    def _show_time(self) -> None:
        self.time.setText(f"{clock(self.wave.cursor)} / {clock(self.wave.length)}")

    def _buttons(self) -> None:
        on = self.player.playing() and not self.player.paused()
        self.playb.setIcon(play_icon(on))

    def restyle(self) -> None:
        self._buttons()
        self.wave.update()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Space:
            self.toggle()
        elif e.key() in (Qt.Key_Left, Qt.Key_Right) and self.length:
            self.jump(max(0.0, min(self.length, self.wave.cursor + (5 if e.key() == Qt.Key_Right else -5))))
        else:
            super().keyPressEvent(e)
