"""Play sound and video inside the launcher (Qt Multimedia, decoded on the CPU so the graphics card
stays free for the AI), and record from the microphone with the system's own tools.

Player keeps the small interface the pages use: play(path, start), pause / resume / stop, position(),
playing() / paused(), plus volume and speed. A video plays in the widget given to set_video_output().
If Qt Multimedia is missing, sound falls back to ffplay (no volume or speed then)."""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from . import plat

os.environ.setdefault("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", "")   # never take graphics memory from the AI
if "qt.multimedia" not in os.environ.get("QT_LOGGING_RULES", ""):     # no FFmpeg banner for every file opened
    os.environ["QT_LOGGING_RULES"] = ";".join(x for x in (os.environ.get("QT_LOGGING_RULES"),
                                                           "qt.multimedia.ffmpeg*=false") if x)

try:
    from PySide6.QtCore import QUrl
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    HAVE_QT = True
except ImportError:          # an older kit without PySide6-Addons
    HAVE_QT = False

MUTED = os.environ.get("AIKIT_MUTE") == "1"      # tests: play silently


class Player:
    def __init__(self) -> None:
        self.path: str | None = None
        self.offset = 0.0              # where the current play started (selections stop at their end)
        self._volume = 0.8
        self._rate = 1.0
        self._video = None
        self.q = None
        self.p: subprocess.Popen | None = None       # ffplay fallback
        self.t0, self.paused_at = 0.0, None
        if HAVE_QT:
            self.q = QMediaPlayer()
            self.out = QAudioOutput()
            self.out.setVolume(0.0 if MUTED else self._volume)
            self.q.setAudioOutput(self.out)
            if hasattr(self.q, "setPitchCompensation"):
                try:
                    self.q.setPitchCompensation(True)      # faster speech without the chipmunk voice
                except Exception:  # noqa: BLE001 - not every backend can
                    pass

    # ------------------------------------------------------------------ settings
    def set_video_output(self, widget) -> None:
        self._video = widget
        if self.q is not None:
            self.q.setVideoOutput(widget)

    def set_volume(self, v: float) -> None:
        self._volume = max(0.0, min(1.0, v))
        if self.q is not None and not MUTED:
            self.out.setVolume(self._volume)

    def volume(self) -> float:
        return self._volume

    def set_rate(self, r: float) -> None:
        self._rate = max(0.25, min(3.0, r))
        if self.q is not None:
            self.q.setPlaybackRate(self._rate)

    def rate(self) -> float:
        return self._rate

    # ------------------------------------------------------------------ playing
    def play(self, path: str | Path, video: bool = False, start: float = 0.0) -> None:
        start = max(0.0, start)
        if self.q is not None:
            if self.path != str(path) or self.q.source().isEmpty():
                self.q.setSource(QUrl.fromLocalFile(str(path)))
            self.path, self.offset = str(path), start
            self.q.setPlaybackRate(self._rate)
            self.q.setPosition(int(start * 1000))
            self.q.play()
            return
        self.stop()
        self.path, self.offset, self.paused_at = str(path), start, None
        if shutil.which("ffplay"):
            args = ["ffplay", "-autoexit", "-loglevel", "quiet"] + (["-ss", f"{start:.2f}"] if start else [])
            args += ["-window_title", Path(path).name] if video else ["-nodisp"]
            self.p = subprocess.Popen(args + [str(path)], stdin=subprocess.DEVNULL, start_new_session=True)
        else:
            plat.open_path(path, Path(os.environ.get("REAL_HOME") or Path.home()))
        self.t0 = time.monotonic()

    def seek(self, t: float) -> None:
        if self.q is not None:
            self.offset = t
            self.q.setPosition(int(max(0.0, t) * 1000))
        elif self.path:
            self.play(self.path, start=t)

    def pause(self) -> None:
        if self.q is not None:
            self.q.pause()
        elif self.playing() and self.paused_at is None:
            plat.pause_group(self.p)
            self.paused_at = time.monotonic()

    def resume(self) -> None:
        if self.q is not None:
            self.q.play()
        elif self.p and self.p.poll() is None and self.paused_at is not None:
            plat.go_on_group(self.p)
            self.t0 += time.monotonic() - self.paused_at
            self.paused_at = None

    def position(self) -> float:
        if self.q is not None:
            return self.q.position() / 1000
        if not self.p:
            return self.offset
        now = self.paused_at if self.paused_at is not None else time.monotonic()
        return self.offset + (now - self.t0)

    def duration(self) -> float:
        return self.q.duration() / 1000 if self.q is not None else 0.0

    def stop(self) -> None:
        if self.q is not None:
            self.q.stop()
            return
        if self.p and self.p.poll() is None:
            try:
                plat.stop_group(self.p)
                plat.go_on_group(self.p)      # a paused player only ends once it runs again
            except ProcessLookupError:
                pass
            try:
                self.p.wait(3)
            except subprocess.TimeoutExpired:
                self.p.kill()
        self.p = None
        self.paused_at = None

    def release(self) -> None:
        """Let go of the file (so it can be replaced or deleted)."""
        self.stop()
        if self.q is not None:
            self.q.setSource(QUrl())
            self.path = None

    def playing(self) -> bool:
        """Playing or paused (not stopped, not at the end)."""
        if self.q is not None:
            return self.q.playbackState() != QMediaPlayer.StoppedState
        return self.p is not None and self.p.poll() is None

    def paused(self) -> bool:
        if self.q is not None:
            return self.q.playbackState() == QMediaPlayer.PausedState
        return self.playing() and self.paused_at is not None


class Recorder:
    """Records the default microphone to a 24 kHz mono WAV file."""

    def __init__(self) -> None:
        self.p: subprocess.Popen | None = None
        self.qt = None                 # (capture session, its input, the recorder) where Qt does the recording

    def _start_qt(self, path: str | Path) -> None:
        from PySide6.QtMultimedia import QAudioInput, QMediaCaptureSession, QMediaFormat, QMediaRecorder
        session, mic, rec = QMediaCaptureSession(), QAudioInput(), QMediaRecorder()
        session.setAudioInput(mic)
        session.setRecorder(rec)
        f = QMediaFormat(QMediaFormat.Wave)
        f.setAudioCodec(QMediaFormat.AudioCodec.Wave)
        rec.setMediaFormat(f)
        rec.setAudioSampleRate(24000)
        rec.setAudioChannelCount(1)
        rec.setOutputLocation(QUrl.fromLocalFile(str(path)))
        self.qt = session, mic, rec
        rec.record()

    def _stop_qt(self) -> None:
        from PySide6.QtCore import QCoreApplication
        from PySide6.QtMultimedia import QMediaRecorder
        rec, t0 = self.qt[2], time.monotonic()
        rec.stop()
        while rec.recorderState() != QMediaRecorder.StoppedState and time.monotonic() - t0 < 5:      # (it finishes the file)
            QCoreApplication.processEvents()
            time.sleep(0.02)
        self.qt = None

    def start(self, path: str | Path) -> None:
        self.stop()
        cmd = plat.recorder(path)
        if cmd is None:
            return self._start_qt(path)
        self.p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL)

    def stop(self) -> None:
        if self.qt:
            self._stop_qt()
        if self.p and self.p.poll() is None:
            plat.interrupt(self.p)
            try:
                self.p.wait(5)
            except subprocess.TimeoutExpired:
                self.p.kill()
        self.p = None
