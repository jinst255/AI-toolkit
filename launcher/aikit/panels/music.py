"""Music: write a song, then build on it. The waveform shows the song you picked; from there you can
continue it, redo a part you select, make a cover in another style, or do quick edits (keep a part,
cut a part out, fade out, make it louder). Every result is a new file: nothing is overwritten."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from PySide6.QtCore import Qt, QSize
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QVBoxLayout, QWidget)

from .. import OUTPUTS, REAL_HOME, audio, desk, icons
from ..audioview import AudioView, clock
from ..comfy import KEYS
from ..widgets import Elided, Splitter
from .base import Panel, Worker, pick
from .make import MEDIA_LOG, media_history

MUSIC = OUTPUTS / "media" / "music"
SOUNDS = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".opus")
LANGS = [("English", "en"), ("Spanish", "es"), ("French", "fr"), ("German", "de"), ("Italian", "it"),
         ("Portuguese", "pt"), ("Dutch", "nl"), ("Swedish", "sv"), ("Polish", "pl"), ("Russian", "ru"),
         ("Ukrainian", "uk"), ("Turkish", "tr"), ("Arabic", "ar"), ("Hindi", "hi"), ("Japanese", "ja"),
         ("Korean", "ko"), ("Chinese", "zh"), ("Other", "unknown")]
CONTEXT = 45.0          # seconds of a long song that Continue works from
SECTIONS = ["Intro", "Verse", "Pre-chorus", "Chorus", "Bridge", "Outro"]
WHAT = {"make": "New song", "continue": "Continued", "redo": "Part redone", "remix": "Cover", "keep": "Part kept",
        "cut": "Part cut out", "fade": "Faded out", "louder": "Louder", "mine": "Your audio"}


def log(entry: dict) -> None:
    try:
        MEDIA_LOG.parent.mkdir(parents=True, exist_ok=True)
        with MEDIA_LOG.open("a") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass


class MusicPanel(Panel):
    def __init__(self, win, mode: dict) -> None:
        super().__init__(win, mode)
        self.mode, self.kind = mode, "music"
        # --- words
        self.prompt = QPlainTextEdit()
        self.prompt.setMinimumHeight(40)
        self.prompt.setPlaceholderText("Describe the style, e.g. 'upbeat indie pop, female vocals, guitar, drums'")
        lyr = QWidget()
        ll = QVBoxLayout(lyr)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(3)
        tags = QHBoxLayout()
        tags.setSpacing(4)
        tags.addWidget(QLabel("Lyrics"))
        for s in SECTIONS:
            b = QPushButton(f"+ {s}")
            b.setObjectName("smallButton")
            b.setToolTip(f"Start a {s.lower()} at the cursor. The song follows these parts in order.")
            b.clicked.connect(lambda _=False, s=s: self.add_section(s))
            tags.addWidget(b)
        tags.addStretch(1)
        self.instrumental = QCheckBox("No singing")
        self.instrumental.setToolTip("Make it instrumental (the lyrics are kept, but not used).")
        self.instrumental.toggled.connect(lambda on: self.lyrics.setEnabled(not on))
        tags.addWidget(self.instrumental)
        self.lyrics = QPlainTextEdit()
        self.lyrics.setMinimumHeight(40)
        self.lyrics.setPlaceholderText("[verse]\nWrite the words here, one line per sung line.\n\n[chorus]\n…\n"
                                       "Empty = instrumental.")
        ll.addLayout(tags)
        ll.addWidget(self.lyrics, 1)
        # --- song details
        self.length = QComboBox()
        self.length.setToolTip("How long a new song is, or how much Continue adds.")
        for secs, t in ((15, "15 s"), (30, "30 s"), (45, "45 s"), (60, "1 min"), (90, "1:30"),
                        (120, "2 min"), (150, "2:30"), (180, "3 min"), (240, "4 min"), (300, "5 min")):
            self.length.addItem(t, secs)
        self.length.setEditable(False)
        self.length.setCurrentIndex(1)              # 30 s
        self.bpm = QComboBox()
        self.bpm.setEditable(True)               # pick one, or type any number
        for n, t in ((70, "70 · slow ballad"), (90, "90 · hip-hop"), (100, "100 · relaxed"), (120, "120 · pop"),
                     (128, "128 · dance"), (140, "140 · upbeat"), (170, "170 · drum & bass")):
            self.bpm.addItem(t, n)
        self.bpm.setCurrentIndex(3)
        self.bpm.setMinimumWidth(150)
        self.bpm.setToolTip("Tempo in beats per minute: pick one, or type a number (40–220).")
        self.key = QComboBox()
        self.key.addItems(KEYS)
        self.key.setToolTip("The key. Minor keys sound sadder or darker.")
        self.beats = QComboBox()
        for t, v in (("4/4", "4"), ("3/4 (waltz)", "3"), ("6/8", "6"), ("2/4", "2")):
            self.beats.addItem(t, v)
        self.beats.setToolTip("Beats per bar. Almost all pop is 4/4.")
        self.lang = QComboBox()
        for t, v in LANGS:
            self.lang.addItem(t, v)
        self.lang.setToolTip("The language of the lyrics.")
        det = QHBoxLayout()
        for lab, w in (("Length", self.length), ("Tempo", self.bpm), ("Key", self.key), ("Beat", self.beats),
                       ("Sung in", self.lang)):
            det.addWidget(QLabel(lab))
            det.addWidget(w)
            det.addSpacing(6)
        det.addStretch(1)
        # --- make it
        self.go = QPushButton("Make a new song")
        self.go.setProperty("primary", True)
        self.go.setMinimumWidth(150)
        self.go.setToolTip("Write a new song from the style, lyrics and details above (Ctrl+Enter).")
        self.stopb = QPushButton("Stop")
        self.stopb.setToolTip("Stop making this one (Esc).")
        self.stopb.setEnabled(False)
        self.seed = QLineEdit()
        self.seed.setPlaceholderText("seed: random")
        self.seed.setFixedWidth(160)
        self.seed.setToolTip("The seed: the same words with the same seed give the same song. Empty = a new random one each time.")
        self.bar = QProgressBar()
        self.bar.setObjectName("thinBar")
        self.bar.setRange(0, 0)
        self.bar.hide()
        row = QHBoxLayout()
        row.addWidget(self.go)
        row.addWidget(self.stopb)
        row.addWidget(self.seed)
        row.addWidget(self.bar, 1)
        row.addStretch(0)
        self.status = Elided()
        self.status.setObjectName("note")
        # --- the song you picked, and what to do with it
        self.view = AudioView()
        self.view.setFocusPolicy(Qt.ClickFocus)
        self.view.loaded.connect(self.update_buttons)
        self.view.selectionChanged.connect(self.update_buttons)
        self.cont = QPushButton("Continue")
        self.cont.setToolTip("Add more to the end of this song (as long as Length). "
                             "Uses the style and lyrics above: add the next verse to the lyrics first.")
        self.redo = QPushButton("Redo part")
        self.redo.setToolTip("Make the part you selected on the waveform again, keeping the rest of the song.")
        self.cover = QPushButton("Cover")
        self.cover.setToolTip("A new version that follows this song's melody and structure, in the style "
                              "(and with the lyrics) written above.")
        self.closeness = QComboBox()
        for t, v in (("close to it", 0.7), ("a bit freer", 0.85), ("free", 1.0)):
            self.closeness.addItem(t, v)
        self.closeness.setCurrentIndex(1)
        self.closeness.setToolTip("How far the cover may move away from the song.")
        self.keep_b = QPushButton("Keep part")
        self.cut_b = QPushButton("Cut part")
        self.fade_b = QPushButton("Fade out")
        self.loud_b = QPushButton("Louder")
        self.keep_b.setToolTip("A new file with just the part you selected.")
        self.cut_b.setToolTip("A new file without the part you selected.")
        self.fade_b.setToolTip("Fade out the end (or the selected part, then cut after it).")
        self.loud_b.setToolTip("Even out and raise the loudness, like a finished track.")
        # one row: AI tools (the model makes music) | quick edits (cut and fade, done at once on this computer)
        tools = QHBoxLayout()
        tools.setSpacing(4)
        ai_l = QLabel("AI:")
        ai_l.setToolTip("These use the music model (a few seconds to a minute).")
        ed_l = QLabel("Edit:")
        ed_l.setToolTip("Quick edits, done at once without AI. They make a new file; the original is kept.")
        tools.addWidget(ai_l)
        for w in (self.cont, self.redo, self.cover, self.closeness):
            tools.addWidget(w)
        tools.addSpacing(14)
        tools.addWidget(ed_l)
        for w in (self.keep_b, self.cut_b, self.fade_b, self.loud_b):
            tools.addWidget(w)
        tools.addStretch(1)
        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(0, 0, 0, 0)
        ml.addLayout(det)
        ml.addLayout(row)
        ml.addWidget(self.status)
        ml.addWidget(self.view, 1)
        ml.addLayout(tools)
        # --- your songs
        self.recent = QListWidget()
        self.recent.setIconSize(QSize(16, 16))
        self.recent.setViewMode(QListWidget.ListMode)
        self.recent.setFlow(QListWidget.LeftToRight)
        self.recent.setWrapping(True)
        self.recent.setSpacing(4)
        self.recent.setMinimumHeight(60)
        self.recent.setToolTip("Your songs, newest first. Click one to see and play it, and to build on it.")
        self.recent.currentItemChanged.connect(lambda it, _: it and self.show_result(it.data(Qt.UserRole)))
        self.recent.itemDoubleClicked.connect(lambda it: self.view.play(0.0))
        self.reuse = QPushButton("Reuse prompt && seed")
        self.reuse.setToolTip("Put the style, lyrics, details and seed of this song back, to change a little and "
                              "try again.")
        self.mine = QPushButton("Use my own audio…")
        self.mine.setToolTip("Bring in a song or recording of your own (mp3, wav, flac…) to continue, cover or edit it.")
        self.shown = self.view.folder_btn
        self.shown.show()
        self.shown.setToolTip("Open the folder with this song selected, to keep or share it.")
        side = QVBoxLayout()
        side.setSpacing(4)
        for w in (self.reuse, self.mine):
            side.addWidget(w)
        side.addStretch(1)
        resw = QWidget()
        rl = QHBoxLayout(resw)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.recent, 1)
        rl.addLayout(side)
        self.split = Splitter(Qt.Vertical, win.state, "media.music", grow=2,
                              default=[60, 90, None, 112]).add(self.prompt, lyr, mid, resw)
        self.lay.addWidget(self.split, 1)
        # --- wiring
        self.go.clicked.connect(lambda: self.make("make"))
        self.stopb.clicked.connect(self.cancel)
        self.cont.clicked.connect(lambda: self.make("continue"))
        self.redo.clicked.connect(lambda: self.make("redo"))
        self.cover.clicked.connect(lambda: self.make("remix"))
        for b, how in ((self.keep_b, "keep"), (self.cut_b, "cut"), (self.fade_b, "fade"), (self.loud_b, "louder")):
            b.clicked.connect(lambda _=False, how=how: self.quick_edit(how))
        self.reuse.clicked.connect(self.reuse_words)
        self.mine.clicked.connect(self.bring_in)
        self.shown.clicked.connect(lambda: desk.show_in_folder(self.last) if self.last else desk.open_path(MUSIC))
        self.worker, self.last = None, None
        self.fill_recent()
        self.update_buttons()

    # ------------------------------------------------------------------ words
    def add_section(self, name: str) -> None:
        self.instrumental.setChecked(False)
        c = self.lyrics.textCursor()
        before = self.lyrics.toPlainText()[:c.position()]
        lead = "" if not before or before.endswith("\n\n") else ("\n" if before.endswith("\n") else "\n\n")
        c.insertText(f"{lead}[{name.lower()}]\n")
        self.lyrics.setTextCursor(c)
        self.lyrics.setFocus()

    def song(self) -> dict:
        return {"bpm": self.bpm_value(), "key": self.key.currentText(), "beats": self.beats.currentData(),
                "language": self.lang.currentData()}

    def words(self) -> str:
        return "" if self.instrumental.isChecked() else self.lyrics.toPlainText().strip()

    # ------------------------------------------------------------------ songs list
    def fill_recent(self, select: str | None = None) -> None:
        files = sorted((f for f in MUSIC.glob("*.*") if f.suffix.lower() in SOUNDS),
                       key=lambda f: f.stat().st_mtime, reverse=True)[:40] if MUSIC.is_dir() else []
        hist = media_history()
        self.recent.blockSignals(True)
        self.recent.clear()
        for f in files:
            h = hist.get(str(f), {})
            it = QListWidgetItem(icons.icon("music", icons.tool_color("music")[1]), f.stem.replace("_", " ").strip())
            it.setData(Qt.UserRole, str(f))
            tip = WHAT.get(h.get("op", "make"), "") if h else f.name
            if h.get("prompt"):
                tip += f": {h['prompt'][:200]}"
            if h.get("from"):
                tip += f"\n(from {Path(h['from']).name})"
            it.setToolTip(tip)
            self.recent.addItem(it)
            if select == str(f):
                self.recent.setCurrentItem(it)
        self.recent.blockSignals(False)
        self.recent.setEnabled(bool(files))
        if select is None and not self.last and files:
            self.recent.setCurrentRow(0)
        elif select:
            self.show_result(select)

    def show_result(self, path: str) -> None:
        if path == self.last and self.view.path == path:
            return
        self.last = path
        self.view.load(path)
        h = media_history().get(path)
        if not self.worker:
            if h:
                bits = [WHAT.get(h.get("op", "make"), "")]
                if h.get("prompt"):
                    bits.append(f"“{h['prompt'][:110]}”")
                if h.get("seed") is not None:
                    bits.append(f"seed {h['seed']}")
                self.status.setText(" · ".join(b for b in bits if b))
            else:
                self.status.setText(Path(path).name)
        self.update_buttons()

    def update_buttons(self) -> None:
        have = bool(self.last) and self.view.length > 0
        sel = self.view.selection() is not None
        busy = self.worker is not None
        for b in (self.cont, self.cover, self.fade_b, self.loud_b):
            b.setEnabled(have and not busy)
        for b in (self.redo, self.keep_b, self.cut_b):
            b.setEnabled(have and sel and not busy)
        self.closeness.setEnabled(have and not busy)
        self.go.setEnabled(not busy)
        self.stopb.setEnabled(busy)
        self.reuse.setEnabled(bool(self.last) and self.last in media_history())
        if have and not sel:
            self.redo.setToolTip("Select a part first: drag across the waveform.")
        else:
            self.redo.setToolTip("Make the part you selected on the waveform again, keeping the rest of the song.")

    def reuse_words(self) -> None:
        h = media_history().get(self.last or "")
        if not h:
            return
        self.prompt.setPlainText(h.get("prompt", ""))
        self.lyrics.setPlainText(h.get("lyrics", ""))
        self.instrumental.setChecked(False)
        if h.get("seed") is not None:
            self.seed.setText(str(h["seed"]))
        s = h.get("song") or {}
        self.set_bpm(int(s.get("bpm", 120)))
        self.key.setCurrentText(s.get("key", "C major"))
        self.beats.setCurrentIndex(max(0, self.beats.findData(s.get("beats", "4"))))
        self.lang.setCurrentIndex(max(0, self.lang.findData(s.get("language", "en"))))
        if h.get("op", "make") == "make" and h.get("length"):
            self.set_length(int(h["length"]))
        i = self.win.preset_cb.findData(h.get("preset"))
        if i >= 0 and self.win.mode["id"] == self.kind:
            self.win.preset_cb.setCurrentIndex(i)

    def bring_in(self) -> None:
        f = pick(self, "A song or recording", REAL_HOME / "Music",
                 filt="Sound files (" + " ".join("*" + s for s in SOUNDS) + ")")
        if not f:
            return
        MUSIC.mkdir(parents=True, exist_ok=True)
        stem = "".join(ch if ch.isalnum() or ch in "-" else "-" for ch in Path(f).stem)[:40].strip("-") or "audio"
        dst = audio.free_name(MUSIC, f"mine-{stem}", Path(f).suffix.lower())
        shutil.copy2(f, dst)
        dst.touch()                         # newest first in the list
        log({"file": str(dst), "mode": "music", "op": "mine", "prompt": "", "lyrics": "", "from": f})
        self.fill_recent(select=str(dst))
        self.status.setText(f"Brought in {Path(f).name}. Write a style above, then Continue or Cover it, "
                            "or use the quick edits.")

    # ------------------------------------------------------------------ AI jobs
    def primary(self) -> None:
        self.make()

    def make(self, op: str = "make") -> None:
        from .. import comfy
        if self.worker:
            return
        style = self.prompt.toPlainText().strip()
        h = media_history().get(self.last or "", {}) if op != "make" else {}
        if not style and h.get("prompt"):           # building on a song: its own words, unless new ones are written
            style = h["prompt"]
            self.prompt.setPlainText(style)
            if not self.lyrics.toPlainText().strip() and h.get("lyrics"):
                self.lyrics.setPlainText(h["lyrics"])
        if not style:
            QMessageBox.information(self, "Style", "Describe the style first, e.g. 'upbeat indie pop, female vocals, "
                                    "guitar, drums'.")
            return
        if self.seed.text().strip() and not self.seed.text().strip().isdigit():
            QMessageBox.information(self, "Seed", "The seed is a whole number (or leave it empty for a random one).")
            return
        sel = self.view.selection()
        if op == "redo" and not sel:
            QMessageBox.information(self, "Redo a part", "Drag across the waveform to select the part to make again.")
            return
        if op != "make" and not (self.last and Path(self.last).is_file()):
            return
        if op != "make" and self.win.workflow():
            QMessageBox.information(self, "Music", "Continue, Redo and Cover work with the kit's own music model. Choose it above under Model.")
            return
        if not self.win.offer_download():
            return
        if not self.ready(lambda: self.make(op)):
            return
        s = self.win.current_settings()
        seed = int(self.seed.text()) if self.seed.text().strip().isdigit() else None
        job = dict(mode="music", op=op, prompt=style, lyrics=self.words(), seed=seed, preset=s["preset"],
                   song=self.song(), image=None, workflow=s.get("workflow") if op == "make" else None)
        if self.length.currentData():
            job["seconds"] = self.length.currentData()
        if op != "make":
            job["source"] = self.last
            job["source_seconds"] = self.view.length
        if op == "continue":
            end = self.view.music_end if self.view.music_end > 1 else self.view.length
            # Only the last part of a long song goes in (the planning time grows with the whole length: a 4-minute
            # song took 8 minutes); the start is joined back on afterwards. Silence at the end is left out.
            job["start"] = round(max(0.0, end - CONTEXT), 2) if end > CONTEXT + 15 else 0.0
            job["source_seconds"] = round(end - job["start"], 2)
            job["seconds"] = self.length.currentData() or 30
        elif op == "redo":
            job["start"], job["end"] = round(sel[0], 2), round(sel[1], 2)
        elif op == "remix":
            job["change"] = self.closeness.currentData()
        what = {"make": "Writing a new song", "continue": "Continuing the song", "redo": "Redoing the selected part",
                "remix": "Making a cover"}[op]
        self.status.setText(what + "…")
        self.bar.show()
        t0 = time.time()
        def run(emit, w):
            def relay(kind, v=None):
                if kind == "result" and op == "continue" and job.get("start"):
                    emit("step", "Joining the start of the song back on")
                    part = Path(v)
                    v = str(audio.splice(job["source"], job["start"], part,
                                         audio.free_name(part.parent, "song-continue", ".mp3")))
                    part.unlink(missing_ok=True)
                emit(kind, v)
            comfy.run_job(job, relay, w)

        self.worker = Worker(run)
        self.worker.event.connect(lambda k, v: self._event(k, v, t0, job))
        self.update_buttons()
        self.worker.start()

    def _event(self, kind, v, t0, job) -> None:
        if kind == "step":
            self.status.setText(f"{v} · {int(time.time() - t0)} s")
        elif kind == "progress":
            self.bar.setRange(0, 100)
            self.bar.setValue(int(v * 100))
        elif kind == "result":
            secs = int(time.time() - t0)
            log({"file": v, "mode": "music", "op": job["op"], "prompt": job["prompt"], "lyrics": job["lyrics"],
                 "image": None, "preset": job["preset"], "seed": job.get("seed_used"), "seconds": secs,
                 "song": job["song"], "length": job.get("seconds"), "from": job.get("source"),
                 "part": [job["start"], job["end"]] if job["op"] == "redo" else None})
            self.last = None
            self.fill_recent(select=v)
            self.status.setText(f"{WHAT[job['op']]} in {secs} s · seed {job.get('seed_used')} · {Path(v).name}. "
                                "Press play to listen.")
            self.win.finished_job("Song ready", job["prompt"][:120], secs)
        elif kind == "error":
            self.status.setText("Stopped." if v == "stopped" else f"Error: {v}")
        elif kind == "finished":
            self.worker = None
            self.bar.hide()
            self.bar.setRange(0, 0)
            self.update_buttons()

    def cancel(self) -> None:
        if self.worker:
            self.worker.cancelled = True
            self.status.setText("Stopping…")
        else:
            self.view.stop()

    # ------------------------------------------------------------------ quick edits (no AI)
    def quick_edit(self, how: str) -> None:
        if self.worker or not self.last:
            return
        if not audio.available():
            QMessageBox.information(self, "Quick edits", "Quick edits need ffmpeg (sudo apt install ffmpeg).")
            return
        sel = self.view.selection()
        if how in ("keep", "cut") and not sel:
            QMessageBox.information(self, "Select a part", "Drag across the waveform to select a part first.")
            return
        a, b = sel or (0.0, 0.0)
        src = self.last
        self.status.setText({"keep": "Keeping the selection", "cut": "Cutting the selection out", "fade": "Fading out",
                             "louder": "Making it louder"}[how] + "…")

        def run(emit, w):
            emit("done", str(audio.edit(src, how, a, b)))

        def event(k, v):
            if k == "done":
                h = media_history().get(src, {})
                log(dict(h, file=v, op=how, **{"from": src}))
                self.last = None
                self.fill_recent(select=v)
                extra = f" ({clock(a)}–{clock(b)})" if sel else ""
                self.status.setText(f"{WHAT[how]}{extra}: {Path(v).name}. The original is kept.")
            elif k == "error":
                self.status.setText(f"Error: {v}")
            elif k == "finished":
                self.worker = None
                self.update_buttons()
        self.worker = Worker(run)
        self.worker.event.connect(event)
        self.update_buttons()
        self.worker.start()

    # ------------------------------------------------------------------ keep what was typed
    def restyle(self) -> None:
        self.view.restyle()

    def bpm_value(self) -> int:
        import re as _re
        m = _re.match(r"\s*(\d+)", self.bpm.currentText())
        return max(40, min(220, int(m.group(1)))) if m else 120

    def set_bpm(self, n: int) -> None:
        i = self.bpm.findData(n)
        if i >= 0:
            self.bpm.setCurrentIndex(i)
        else:
            self.bpm.setEditText(str(n))

    def set_length(self, secs: int) -> None:
        secs = secs or 30
        i = self.length.findData(secs)
        if i < 0:                       # an unusual length (from an old song): add it
            self.length.addItem(f"{secs // 60}:{secs % 60:02d}" if secs >= 60 else f"{secs} s", secs)
            i = self.length.count() - 1
        self.length.setCurrentIndex(i)

    def draft(self) -> dict:
        return {"prompt": self.prompt.toPlainText(), "lyrics": self.lyrics.toPlainText(),
                "instrumental": self.instrumental.isChecked(), "song": self.song(), "length": self.length.currentData()}

    def restore(self, d: dict) -> None:
        self.prompt.setPlainText(d.get("prompt", ""))
        self.lyrics.setPlainText(d.get("lyrics", ""))
        self.instrumental.setChecked(bool(d.get("instrumental")))
        s = d.get("song") or {}
        if s:
            self.set_bpm(int(s.get("bpm", 120)))
            self.key.setCurrentText(s.get("key", "C major"))
            self.beats.setCurrentIndex(max(0, self.beats.findData(s.get("beats", "4"))))
            self.lang.setCurrentIndex(max(0, self.lang.findData(s.get("language", "en"))))
        self.set_length(int(d.get("length") or 0))

    def shutdown(self) -> None:
        super().shutdown()
        self.view.stop()

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        if not e.spontaneous():     # switching to another tool stops the music (minimising the window does not)
            self.view.stop()
