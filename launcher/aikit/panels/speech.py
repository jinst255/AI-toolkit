"""Read aloud (Kokoro) and Voice cloning (Chatterbox): type or open a text, hear it, and find your earlier
recordings in the list below the player."""
from __future__ import annotations

import json
import re
import time
import urllib.request
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QPlainTextEdit, QPushButton, QToolButton, QVBoxLayout, QWidget)

from .. import DATA, OUTPUTS, PORTS, REAL_HOME, desk, icons, peek
from ..audioview import AudioView
from ..media import Recorder
from ..widgets import Elided, Splitter
from .base import Panel, Worker, _post, pick

SPEECH = OUTPUTS / "speech"
SPEECH_LOG = SPEECH / "history.jsonl"        # the text and voice of every recording
VOICES = DATA / "home" / "voices"


def speech_history() -> dict:
    out = {}
    try:
        for line in SPEECH_LOG.read_text().splitlines():
            try:
                j = json.loads(line)
                out[j["file"]] = j
            except (ValueError, KeyError):
                pass
    except OSError:
        pass
    return out


# ============================================================================ speech
DISCLAIMER = ("<p><b>Voice cloning</b> makes speech in the voice of a short recording (10–20 seconds of clear "
              "speech).</p><p>From the makers of Chatterbox (Resemble AI): <i>“Don't use this model to do bad "
              "things.”</i> Every clip it makes carries an inaudible watermark (Perth) that marks it as AI-made.</p>"
              "<p>Only clone a voice when you have the person's permission. More: "
              "<a href='https://github.com/resemble-ai/chatterbox#disclaimer'>github.com/resemble-ai/chatterbox</a></p>")


def voice_label(vid: str) -> str:
    """Kokoro's 'bf_emma' -> 'Emma (British, woman)'."""
    if len(vid) > 3 and vid[2] == "_" and vid[0] in "ab" and vid[1] in "fm":
        return (f"{vid[3:].capitalize()} ({'American' if vid[0] == 'a' else 'British'}, "
                f"{'woman' if vid[1] == 'f' else 'man'})")
    return vid.capitalize()



class SpeechPanel(Panel):
    def __init__(self, win, mode: dict) -> None:
        super().__init__(win, mode)
        self.mode = mode
        self.clone = mode["id"] == "clone"
        self.rec = Recorder()
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        if self.clone:
            r = QHBoxLayout()
            self.name = QLineEdit()
            self.name.setPlaceholderText("Name for a new voice")
            self.name.setFixedWidth(200)
            self.recb = QPushButton("● Record")
            self.recb.setCheckable(True)
            self.recb.setToolTip("Record 10–20 seconds of clear speech from the microphone; press again to stop.")
            self.recb.toggled.connect(self.record)
            self.fileb = QPushButton("Use an audio file…")
            self.fileb.setToolTip("Make a voice from a recording you have (WAV, MP3, FLAC…; 10–20 s of one "
                                  "person speaking clearly works best).")
            self.fileb.clicked.connect(self.voice_from_file)
            r.addWidget(QLabel("New voice:"))
            r.addWidget(self.name)
            r.addWidget(self.recb)
            r.addWidget(self.fileb)
            r.addStretch(1)
            tl.addLayout(r)
        r2 = QHBoxLayout()
        self.voice = QComboBox()
        self.voice.setToolTip("Which voice reads the text.")
        r2.addWidget(QLabel("Voice:"))
        r2.addWidget(self.voice, 1)
        if not self.clone:                     # speed: one control instead of presets
            from PySide6.QtWidgets import QSlider
            self.rate = QSlider(Qt.Horizontal)
            self.rate.setRange(50, 200)
            self.rate.setSingleStep(5)
            self.rate.setPageStep(10)
            self.rate.setValue(int(win.state.get("speak.speed", 1.0) * 100))
            self.rate.setFixedWidth(140)
            self.rate.setToolTip("How fast it reads (the voice stays natural). Double-click the number to reset.")
            self.rate_l = QLabel()
            self.rate_l.setMinimumWidth(44)
            self.rate.valueChanged.connect(self._speed_changed)
            self._speed_changed(self.rate.value())
            r2.addSpacing(8)
            r2.addWidget(QLabel("Reading speed:"))
            r2.addWidget(self.rate)
            r2.addWidget(self.rate_l)
        if self.clone:
            self.hear = QToolButton(text="Hear the recording")
            self.hear.setToolTip("Play the recording this voice was made from.")
            self.hear.clicked.connect(self.hear_sample)
            self.forget = QToolButton(text="Delete this voice")
            self.forget.setToolTip("Delete the recording of this voice from the kit.")
            self.forget.clicked.connect(self.delete_voice)
            r2.addWidget(self.hear)
            r2.addWidget(self.forget)
        self.openb = QToolButton(text="Open a text file…")
        self.openb.setToolTip("Read a .txt or .md file into the box.")
        self.openb.clicked.connect(self.open_text)
        r2.addWidget(self.openb)
        tl.addLayout(r2)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Text to read aloud (Ctrl+Enter reads it)")
        self.text.textChanged.connect(self.count)
        tl.addWidget(self.text, 1)
        row = QHBoxLayout()
        self.go = QPushButton("Speak")
        self.go.setProperty("primary", True)
        self.go.setToolTip("Read the text aloud (Ctrl+Enter).")
        self.stopb = QPushButton("Stop")
        self.stopb.setToolTip("Stop playing (Esc).")
        self.size = QLabel()
        self.size.setObjectName("note")
        self.status = Elided()
        row.addWidget(self.go)
        row.addWidget(self.stopb)
        row.addWidget(self.size)
        row.addWidget(self.status, 1)
        tl.addLayout(row)
        # the recording: waveform player, then your earlier recordings
        self.view = AudioView()
        self.view.folder_btn.show()
        self.view.setFocusPolicy(Qt.ClickFocus)
        self.autoplay: str | None = None          # play this file as soon as its waveform is read
        self.view.loaded.connect(self._loaded)
        self.view.folder_btn.clicked.connect(lambda: desk.show_in_folder(self.last) if self.last
                                             else desk.open_path(SPEECH))
        self.recent = QListWidget()
        self.recent.setIconSize(QSize(16, 16))
        self.recent.setMinimumHeight(50)
        self.recent.setToolTip("Your earlier recordings, newest first. Click one to play it; "
                               "double-click to put its text back in the box.")
        self.recent.currentItemChanged.connect(lambda it, _: it and self.show_result(it.data(Qt.UserRole)))
        self.recent.itemDoubleClicked.connect(self.reuse_text)
        self.split = Splitter(Qt.Vertical, win.state, f"speech.{mode['id']}", grow=0,
                              default=[None, 110, 110]).add(top, self.view, self.recent)
        self.lay.addWidget(self.split, 1)
        self.go.clicked.connect(self.speak)
        self.stopb.clicked.connect(self.cancel)
        self.last, self.worker = None, None
        self.fill_recent()
        self.count()
        self.refresh_voices()             # the voices are listed before the tool is started

    # ------------------------------------------------------------------ recordings
    def fill_recent(self, select: str | None = None) -> None:
        hist = speech_history()
        engine = "chatterbox" if self.clone else "kokoro"
        files = sorted((f for f in SPEECH.glob("*.wav") if engine in f.name), key=lambda f: f.stat().st_mtime,
                       reverse=True)[:30] if SPEECH.is_dir() else []
        self.recent.blockSignals(True)
        self.recent.clear()
        for f in files:
            h = hist.get(str(f), {})
            words = " ".join(h.get("text", "").split())
            when = time.strftime("%d %b %H:%M", time.localtime(f.stat().st_mtime))
            it = QListWidgetItem(icons.icon("volume-2", icons.tool_color("speak")[1]), f"{when}  ·  " + (words[:90] + ("…" if len(words) > 90 else "") if words
                                                     else f.name))
            it.setData(Qt.UserRole, str(f))
            it.setToolTip((voice_label(h["voice"]) + ": " if h.get("voice") else "") + (words[:400] or f.name))
            self.recent.addItem(it)
            if select == str(f):
                self.recent.setCurrentItem(it)
        self.recent.blockSignals(False)
        if select:
            self.show_result(select)
        elif files and not self.last:
            self.recent.setCurrentRow(0)

    def show_result(self, path: str) -> None:
        if path == self.last and self.view.path == path:
            return
        self.last = path
        self.view.load(path)

    def reuse_text(self, it) -> None:
        h = speech_history().get(it.data(Qt.UserRole))
        if h and h.get("text"):
            self.text.setPlainText(h["text"])
            i = self.voice.findData(h.get("voice"))
            if i >= 0:
                self.voice.setCurrentIndex(i)

    def count(self) -> None:
        words = len(self.text.toPlainText().split())
        mins = words / 150
        if not words:
            self.size.setText("")
        elif mins < 1:
            self.size.setText(f"{words} words · about {max(1, round(mins * 60))} s")
        else:
            self.size.setText(f"{words} words · about {mins:.0f} min")

    def open_text(self) -> None:
        f = pick(self, "A text to read", REAL_HOME / "Documents", filt="Text (*.txt *.md *.markdown *.text)")
        if not f:
            return
        from .chat import plain
        try:
            self.text.setPlainText(plain(Path(f).read_text(errors="replace")))
        except OSError as e:
            QMessageBox.information(self, "Open", str(e))

    # ------------------------------------------------------------------ voices
    def on_started(self) -> None:
        self.refresh_voices()

    def refresh_voices(self) -> None:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORTS['speech']}/voices?engine="
                                        f"{'chatterbox' if self.clone else 'kokoro'}", timeout=5) as r:
                voices = json.load(r)["voices"]
        except Exception:                 # not started yet: the voice files are known anyway
            from ..agent.tools import kokoro_voices
            voices = sorted(f.stem for f in VOICES.glob("*.wav")) if self.clone else kokoro_voices()
        cur = self.voice.currentData() or ("" if self.clone else "af_heart")
        self.voice.clear()
        for v in voices:
            self.voice.addItem(voice_label(v), v)
        if self.clone and not voices:
            self.voice.addItem("(make a voice first)", None)
        elif not voices:
            self.voice.addItem("(no voices found: get Kokoro in Downloads)", None)
        i = self.voice.findData(cur)
        if i >= 0:
            self.voice.setCurrentIndex(i)
        if self.clone:
            for b in (self.hear, self.forget):
                b.setEnabled(bool(voices))

    def hear_sample(self) -> None:
        v = self.voice.currentData()
        f = VOICES / f"{v}.wav" if v else None
        if f and f.exists():
            self.last = None
            self.autoplay = str(f)
            self.view.load(str(f))
        else:
            self.status.setText("Make a voice first.")

    def _loaded(self) -> None:
        if self.autoplay and self.view.path == self.autoplay:
            self.autoplay = None
            self.view.play(0.0)

    def _speed_changed(self, v: int) -> None:
        self.rate_l.setText(f"{v / 100:.2f}×")
        self.win.state["speak.speed"] = v / 100

    def showEvent(self, e) -> None:
        super().showEvent(e)
        if self.clone and not self.win.state.get("clone.disclaimer_ok"):
            QTimer.singleShot(150, self.disclaimer)

    def disclaimer(self) -> None:
        if self.win.state.get("clone.disclaimer_ok") or not self.isVisible():
            return
        box = QMessageBox(self)
        box.setWindowTitle("Voice cloning")
        box.setTextFormat(Qt.RichText)
        box.setText(DISCLAIMER)
        box.setTextInteractionFlags(Qt.TextBrowserInteraction)
        again = QCheckBox("Don't show this again")
        again.setChecked(True)
        box.setCheckBox(again)
        box.addButton("I understand", QMessageBox.AcceptRole)
        box.exec()
        if again.isChecked():
            self.win.state["clone.disclaimer_ok"] = True

    def voice_from_file(self) -> None:
        import subprocess
        name = self.name.text().strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            QMessageBox.information(self, "Voice cloning", "Type a name for the voice first (letters, digits, - or _; "
                                    "no spaces).")
            return
        f = pick(self, "A recording of the voice", REAL_HOME / "Music",
                 filt="Audio (*.wav *.mp3 *.flac *.ogg *.m4a *.opus *.webm *.mp4)")
        if not f:
            return
        VOICES.mkdir(parents=True, exist_ok=True)
        out = VOICES / f"{name.lower()}.wav"
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f, "-t", "30", "-ac", "1", "-ar", "24000", str(out)],
                           capture_output=True, text=True)
        if r.returncode != 0 or not out.exists():
            QMessageBox.information(self, "Voice cloning", f"Could not read that file: {r.stderr[-300:]}")
            return
        self.status.setText(f"Saved the voice '{out.stem}' (the first 30 s of the file at most).")
        self.refresh_voices()
        self.voice.setCurrentIndex(max(0, self.voice.findData(out.stem)))

    def delete_voice(self) -> None:
        v = self.voice.currentData()
        if not v:
            return
        if QMessageBox.question(self, "Delete voice", f"Delete the voice '{v}'? Recordings already made with it "
                                "are kept.") != QMessageBox.Yes:
            return
        (VOICES / f"{v}.wav").unlink(missing_ok=True)
        self.voice.removeItem(self.voice.currentIndex())
        if self.voice.count() == 0:
            self.voice.addItem("(make a voice first)", None)
            self.hear.setEnabled(False)
            self.forget.setEnabled(False)
        self.status.setText(f"Deleted the voice '{v}'.")

    def record(self, on: bool) -> None:
        voices = VOICES
        voices.mkdir(parents=True, exist_ok=True)
        if on:
            if not re.fullmatch(r"[A-Za-z0-9_-]+", self.name.text().strip()):
                QMessageBox.information(self, "Voice cloning", "Type a name for the voice first (letters, digits, "
                                        "- or _; no spaces).")
                self.recb.blockSignals(True)
                self.recb.setChecked(False)
                self.recb.blockSignals(False)
                return
            self._rec_path = voices / f"{self.name.text().strip().lower()}.wav"
            self.rec.start(self._rec_path)
            self.recb.setText("■ Stop recording")
            self.status.setText("Recording… speak clearly for 10–20 seconds, then press Stop recording.")
        else:
            self.rec.stop()
            self.recb.setText("● Record")
            if getattr(self, "_rec_path", None) and self._rec_path.exists():
                import wave
                try:
                    with wave.open(str(self._rec_path)) as wf:
                        secs = wf.getnframes() / wf.getframerate()
                except (wave.Error, EOFError, OSError):   # header not finished: judge by size (24 kHz, 16 bit)
                    secs = max(0, self._rec_path.stat().st_size - 44) / 48000
                if secs < 5:
                    self._rec_path.unlink(missing_ok=True)
                    self.status.setText(f"That recording was only {secs:.0f} s. Speak for 10–20 s and try again.")
                    return
                self.status.setText(f"Saved voice '{self._rec_path.stem}' ({secs:.0f} s).")
                self.refresh_voices()
                self.voice.setCurrentIndex(max(0, self.voice.findData(self._rec_path.stem)))

    def speak(self) -> None:
        text = self.text.toPlainText().strip()
        if not text or self.worker:
            return
        if not self.ready(self.speak):
            return
        if not self.voice.currentData():
            QMessageBox.information(self, "No voice yet", "Make a voice first: type a name, then Record or Use an "
                                    "audio file." if self.clone else "No voices found: press Start again.")
            return
        if len(text) > 5000:
            QMessageBox.information(self, "Long text", "Only the first 5000 characters will be read.")
            text = text[:5000]
        s = self.win.current_settings()
        body = {"engine": "chatterbox" if self.clone else "kokoro", "text": text, "voice": self.voice.currentData(),
                "speed": (self.rate.value() / 100) if not self.clone else 1.0, "exaggeration": s.get("exaggeration", 0.5), "cfg": s.get("cfg", 0.5)}
        t0 = time.time()

        def run(emit, w):
            with peek.Working("voice" if self.clone else "speech", f"“{text[:40]}…”"), \
                    _post(f"http://127.0.0.1:{PORTS['speech']}/speak", body, 900) as r:
                emit("result", json.load(r))

        self.status.setText("Working…")
        self.go.setEnabled(False)
        self.worker = Worker(run)
        self.worker.event.connect(lambda k, v: self._event(k, v, t0, body))
        self.worker.start()

    def _event(self, kind, v, t0, body) -> None:
        if kind == "result":
            if v.get("error"):
                self.status.setText("Error: " + v["error"])
            else:
                try:
                    SPEECH_LOG.parent.mkdir(parents=True, exist_ok=True)
                    with SPEECH_LOG.open("a") as f:
                        f.write(json.dumps({"file": v["path"], "text": body["text"], "voice": body["voice"],
                                            "engine": body["engine"]}) + "\n")
                except OSError:
                    pass
                self.last = None
                self.autoplay = v["path"]
                self.fill_recent(select=v["path"])
                self.status.setText(f"{v['seconds']:.0f} s of speech in {time.time() - t0:.0f} s")
                self.win.finished_job("Speech ready", Path(v["path"]).name, time.time() - t0)
        elif kind == "error":
            self.status.setText(f"Error: {v}")
        elif kind == "finished":
            self.worker = None
            self.go.setEnabled(True)

    def primary(self) -> None:
        self.speak()

    def cancel(self) -> None:
        self.view.stop()

    def shutdown(self) -> None:
        super().shutdown()
        self.view.stop()
        self.rec.stop()

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        if not e.spontaneous():
            self.view.stop()

    def restyle(self) -> None:
        self.view.restyle()

    def draft(self) -> dict:
        return {"text": self.text.toPlainText(), "voice": self.voice.currentData() or "",
                "name": self.name.text() if self.clone else ""}

    def restore(self, d: dict) -> None:
        self.text.setPlainText(d.get("text", ""))
        if d.get("voice") and self.voice.findData(d["voice"]) >= 0:
            self.voice.setCurrentIndex(self.voice.findData(d["voice"]))
        elif d.get("voice") and not self.clone:                   # the full list arrives after Start
            self.voice.clear()
            self.voice.addItem(voice_label(d["voice"]), d["voice"])
        if self.clone:
            self.name.setText(d.get("name", ""))
