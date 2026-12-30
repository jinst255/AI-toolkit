"""Pictures and video: the prompt, the preview and the strip of last results (music: music.py)."""
from __future__ import annotations

import json
import time

from pathlib import Path

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QToolButton, QVBoxLayout, QWidget)

from .. import OUTPUTS, REAL_HOME, desk, icons
from ..audioview import AudioView
from ..widgets import Splitter
from .base import Panel, Worker, pick


# ============================================================================ pictures / video / music
MEDIA_LOG = OUTPUTS / "media" / "history.jsonl"     # words, seed and preset of every result
MEDIA_DIR = {"image": "pictures", "video": "videos", "music": "music"}
PICTURES = (".png", ".jpg", ".jpeg", ".webp")


def media_history() -> dict:
    out = {}
    try:
        for line in MEDIA_LOG.read_text().splitlines():
            try:
                j = json.loads(line)
                out[j["file"]] = j
            except (ValueError, KeyError):
                pass
    except OSError:
        pass
    return out


class Preview(QLabel):
    """The result picture; double-click opens it in the picture viewer, and a picture can be dropped on it."""
    opened = Signal()
    dropped = Signal(str)

    def mouseDoubleClickEvent(self, e) -> None:
        self.opened.emit()

    def dragEnterEvent(self, e) -> None:
        if any(u.toLocalFile().lower().endswith(PICTURES) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        f = next((u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile().lower().endswith(PICTURES)), "")
        if f:
            self.dropped.emit(f)


class StartPicture(QWidget):
    """'Start from a picture': a button; once one is chosen, its thumbnail and name with ✕."""
    changed = Signal()

    def __init__(self, kind: str) -> None:
        super().__init__()
        self.path = ""
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.add = icons.put(QPushButton("Start from a picture…" if kind == "image" else "Animate a picture…"), "plus")
        self.add.setToolTip(("Edit an existing picture instead of making a new one: choose it, then describe the "
                             "change." if kind == "image" else "Make the clip move this picture instead of starting "
                             "from nothing (needs “Wan 2.2 14B from a picture” from Downloads).") +
                            " You can also drop a picture on the preview.")
        self.thumb = QLabel()
        self.name = QLabel()
        self.name.setObjectName("note")
        self.clear = icons.put(QToolButton(), "x", "muted", 14)
        self.clear.setToolTip("Don't start from a picture.")
        self.clear.clicked.connect(lambda: self.set(""))
        for w in (self.add, self.thumb, self.name, self.clear):
            lay.addWidget(w)
        lay.addStretch(1)
        self.set("")

    def set(self, path: str) -> None:
        self.path = path or ""
        on = bool(self.path)
        if on:
            self.thumb.setPixmap(QPixmap(self.path).scaled(36, 36, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.name.setText(f"Starting from {Path(self.path).name}")
            self.thumb.setToolTip(self.path)
        for w in (self.thumb, self.name, self.clear):
            w.setVisible(on)
        self.add.setText(("Change picture…" if on else "Start from a picture…"))
        self.changed.emit()

    def text(self) -> str:
        return self.path

    def setText(self, path: str) -> None:       # (the old text box's way, for drops)
        self.set(path)


class Viewer(QDialog):
    """A picture, big, inside the kit (Esc or a click closes it)."""

    def __init__(self, parent, path: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(Path(path).name)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        from .results import Shot
        self.shot = Shot()
        self.shot.set(path)
        lay.addWidget(self.shot)
        scr = parent.screen().availableGeometry()
        self.resize(int(scr.width() * 0.8), int(scr.height() * 0.85))

    def mousePressEvent(self, e) -> None:
        self.close()


def video_thumb(f: Path) -> Path | None:
    """A small still of the clip's first frame (made once with ffmpeg, kept in home/thumbs)."""
    import hashlib
    import subprocess
    from .. import DATA
    out = DATA / "home" / "thumbs" / (hashlib.sha1(f"{f}:{f.stat().st_mtime}".encode()).hexdigest()[:16] + ".jpg")
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(f), "-frames:v", "1", "-vf", "scale=320:-2",
                            str(out)], timeout=20, capture_output=True)
        except (OSError, subprocess.TimeoutExpired):
            return None
    return out if out.exists() else None


class Strip(QListWidget):
    """The row of last results; in picture mode the thumbnails grow and shrink with the strip's height."""
    BIG = 192

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if self.viewMode() == QListWidget.IconMode:
            side = max(40, min(self.BIG, self.viewport().height() - 34))
            if side != self.iconSize().width():
                self.setIconSize(QSize(side, side))


class MediaPanel(Panel):
    def __init__(self, win, mode: dict) -> None:
        super().__init__(win, mode)
        self.mode = mode
        self.kind = mode["id"]
        self.prompt = QPlainTextEdit()
        self.prompt.setMinimumHeight(40)
        self.prompt.setPlaceholderText({"image": "Describe the picture, e.g. 'a red fox in fresh snow, morning light'",
                                        "video": "Describe the clip, e.g. 'waves rolling onto a beach at sunset, slow camera pan'",
                                        "music": "Describe the style, e.g. 'upbeat indie pop, female vocals, guitar, 120 bpm'"}[mode["id"]])
        parts = [self.prompt]
        self.lyrics = None              # (music has its own page: music.py)
        self.image = StartPicture(mode["id"])
        mid = QWidget()                 # starting picture, Make it, status and the preview
        self.mid = QVBoxLayout(mid)
        self.mid.setContentsMargins(0, 0, 0, 0)
        if mode["id"] != "music":
            self.image.add.clicked.connect(self.choose)
            self.mid.addWidget(self.image)
        row = QHBoxLayout()
        self.go = QPushButton("Make it")
        self.go.setProperty("primary", True)
        self.go.setMinimumWidth(120)
        self.go.setToolTip("Make it (Ctrl+Enter).")
        self.stopb = QPushButton("Stop")
        self.stopb.setToolTip("Stop making this one (Esc).")
        self.stopb.setEnabled(False)
        self.stopb.clicked.connect(self.cancel)
        self.seed = QLineEdit()
        self.seed.setPlaceholderText("random")
        self.seed.setFixedWidth(110)
        self.seed.setToolTip("The seed: the same description with the same seed gives the same result, so you can "
                             "change one word and compare. Empty = a new random result each time.")
        seed_label = QLabel("Seed")
        seed_label.setObjectName("note")
        self.bar = QProgressBar()
        self.bar.setObjectName("thinBar")
        self.bar.setRange(0, 0)
        self.bar.hide()
        self.status = QLabel()
        self.status.setObjectName("note")
        self.status.setWordWrap(True)
        row.addWidget(self.go)
        row.addWidget(self.stopb)
        row.addSpacing(8)
        row.addWidget(seed_label)
        row.addWidget(self.seed)
        row.addWidget(self.bar, 1)
        row.addStretch(0)       # keeps the buttons their own size while the progress bar is hidden
        self.mid.addLayout(row)
        self.mid.addWidget(self.status)
        self.preview = Preview()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(100 if self.kind == "image" else 40)   # songs and clips show one line
        self.preview.setSizePolicy(self.preview.sizePolicy().horizontalPolicy(),
                                   self.preview.sizePolicy().Policy.Ignored)   # a big picture must not grow the window
        self.preview.setAcceptDrops(self.kind != "music")
        self.preview.setToolTip("Double-click to see it big. Drop a picture here to start from it.")
        self.preview.opened.connect(self.open_last)
        self.preview.dropped.connect(self.image.setText)
        self.pixmap = None
        self.clip = None
        if self.kind == "video":                       # clips play right here
            self.clip = AudioView(video=True)
            self.clip.setAcceptDrops(False)
            self.mid.addWidget(self.clip, 1)
            self.preview.hide()
            edit = QHBoxLayout()
            self.trim_b = QPushButton("Keep selected part")
            self.trim_b.setToolTip("Save only the selected part as a new clip (the original stays). Drag across the "
                                   "timeline to select.")
            self.trim_b.clicked.connect(self.trim)
            self.ask_b = QPushButton("Ask the Agent to change it →")
            self.ask_b.setToolTip("Open the Agent with this clip (or the selected part) in the message, then say "
                                  "what to change.")
            self.ask_b.clicked.connect(self.ask_agent)
            edit.addWidget(QLabel("Edit:"))
            edit.addWidget(self.trim_b)
            edit.addWidget(self.ask_b)
            edit.addStretch(1)
            self.mid.addLayout(edit)
            self.clip.selectionChanged.connect(self._clip_sel)
        else:
            self.mid.addWidget(self.preview, 1)
        # the last results of this kind: click one to see it again, double-click to open/play it
        self.recent = Strip()
        self.recent.setViewMode(QListWidget.IconMode)
        self.recent.setFlow(QListWidget.LeftToRight)
        self.recent.setWrapping(False)
        self.recent.setMovement(QListWidget.Static)
        self.recent.setIconSize(QSize(56, 56))      # pictures grow when the strip is dragged taller
        self.recent.setMinimumHeight(60)
        if self.kind == "music":                       # songs: a list of names, not pictures
            self.recent.setViewMode(QListWidget.ListMode)
            self.recent.setFlow(QListWidget.LeftToRight)
            self.recent.setWrapping(True)
            self.recent.setSpacing(4)
        self.recent.setToolTip("Your last results. Click one to see it again" +
                               (", double-click to see it big." if self.kind == "image" else ", double-click to play it."))
        self.recent.currentItemChanged.connect(lambda it, _: it and self.show_result(it.data(Qt.UserRole)))
        self.recent.itemDoubleClicked.connect(lambda it: self.open_last())
        out = QVBoxLayout()
        out.setSpacing(4)
        self.play = QPushButton("Play")
        self.play.setToolTip("Play the selected result.")
        self.reuse = QPushButton("Reuse prompt && seed")
        self.reuse.setToolTip("Put this result's description, seed and preset back in the boxes, so you can change "
                              "one thing and make it again.")
        self.as_start = QPushButton("Edit this picture")
        self.as_start.setToolTip("Start from this picture: describe the change and press Make it.")
        self.shown = QPushButton("Show in folder")
        self.shown.setToolTip("Open the folder with this result selected.")
        self.play.clicked.connect(self.open_last)
        self.reuse.clicked.connect(self.reuse_words)
        self.as_start.clicked.connect(lambda: self.last and (self.image.set(self.last), self.prompt.setFocus()))
        self.shown.clicked.connect(lambda: desk.show_in_folder(self.last) if self.last
                                   else desk.open_path(OUTPUTS / "media" / MEDIA_DIR[self.kind]))
        for w in (self.play, self.reuse, self.as_start, self.shown):
            out.addWidget(w)
        out.addStretch(1)
        resw = QWidget()
        results = QHBoxLayout(resw)
        results.setContentsMargins(0, 0, 0, 0)
        results.addWidget(self.recent, 1)
        results.addLayout(out)
        # what you write / the preview / your last results, with dividers between them
        parts += [mid, resw]
        grow = parts.index(mid)
        self.split = Splitter(Qt.Vertical, win.state, f"media.{self.kind}", grow=grow,
                              default=[70] * grow + [None, 112]).add(*parts)
        self.lay.addWidget(self.split, 1)
        self.play.setVisible(False)                  # (videos play in the page)
        self.as_start.setVisible(self.kind == "image")
        self.go.clicked.connect(self.make)
        self.worker, self.last = None, None
        self.fill_recent()
        self.update_buttons()

    def update_buttons(self) -> None:
        self._clip_sel()
        for b in (self.play, self.reuse, self.as_start):
            b.setEnabled(bool(self.last))
        known = bool(self.last) and self.last in media_history()
        self.reuse.setEnabled(known)
        self.reuse.setToolTip("Put this result's description, seed and preset back in the boxes, so you can change "
                              "one thing and make it again." if known else
                              "Not available for this one: it was not made on this page (the Agent's results keep "
                              "their description in the results panel).")

    def fill_recent(self, select: str | None = None) -> None:
        folder = OUTPUTS / "media" / MEDIA_DIR[self.kind]
        files = sorted(folder.glob("*.*"), key=lambda f: f.stat().st_mtime, reverse=True)[:12] if folder.is_dir() else []
        hist = media_history()
        self.recent.blockSignals(True)
        self.recent.clear()
        for f in files:
            if self.kind == "image":
                icon = QIcon(QPixmap(str(f)).scaled(Strip.BIG, Strip.BIG, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                it = QListWidgetItem(icon, "")
            elif self.kind == "video" and (thumb := video_thumb(f)):
                it = QListWidgetItem(QIcon(QPixmap(str(thumb))), "")
            else:
                it = QListWidgetItem(icons.icon("clapperboard" if self.kind == "video" else "music", icons.tool_color(self.kind)[1]), f.stem.replace("_", " ").strip())
            it.setData(Qt.UserRole, str(f))
            h = hist.get(str(f))
            it.setToolTip((h["prompt"] + f"\n(seed {h['seed']})") if h else f.name)
            self.recent.addItem(it)
            if select == str(f):
                self.recent.setCurrentItem(it)
        self.recent.blockSignals(False)
        self.recent.setEnabled(bool(files))
        if select is None and not self.last and files:     # the page opens on the newest result
            self.recent.setCurrentRow(0)

    def show_result(self, path: str) -> None:
        self.last = path
        h = media_history().get(path)
        if self.kind == "image":
            self.pixmap = QPixmap(path)
            self.show_pixmap()
        elif self.clip is not None:
            self.clip.load(path)
        else:
            self.preview.setText(f"{Path(path).name}")
        if not self.worker:
            self.status.setText(f"“{h['prompt'][:140]}” · seed {h['seed']}" if h else "")
        self.update_buttons()

    def open_last(self) -> None:
        if not self.last:
            return
        if self.kind == "image":
            Viewer(self, self.last).exec()
        elif self.clip is not None:
            self.clip.play(0.0)

    def reuse_words(self) -> None:
        h = media_history().get(self.last or "")
        if not h:
            return
        self.prompt.setPlainText(h["prompt"])
        self.seed.setText(str(h["seed"]))
        if self.lyrics is not None:
            self.lyrics.setPlainText(h.get("lyrics", ""))
        if self.kind != "music":
            self.image.set(h.get("image") or "")
        i = self.win.preset_cb.findData(h.get("preset"))
        if i >= 0 and self.win.mode["id"] == self.kind:
            self.win.preset_cb.setCurrentIndex(i)

    def choose(self) -> None:
        f = pick(self, "Picture", REAL_HOME / "Pictures", filt="Pictures (*.png *.jpg *.jpeg *.webp)")
        if f:
            self.image.set(f)

    def _clip_sel(self) -> None:
        if self.clip is None:
            return
        sel = self.clip.wave.sel
        self.trim_b.setEnabled(bool(sel and self.last))
        self.ask_b.setEnabled(bool(self.last))
        self.ask_b.setText("Ask the Agent to change this part →" if sel else "Ask the Agent to change it →")

    def trim(self) -> None:
        import subprocess
        sel = self.clip.wave.sel
        if not (sel and self.last):
            return
        src = Path(self.last)
        n = 1
        while (dst := src.with_name(f"{src.stem}-part{n}{src.suffix}")).exists():
            n += 1
        a, b = sel
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.3f}", "-i", str(src), "-t", f"{b - a:.3f}",
                            "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-c:a", "aac", str(dst)],
                           capture_output=True, text=True)
        if r.returncode != 0 or not dst.exists():
            self.status.setText(f"Could not cut it: {r.stderr[-200:]}")
            return
        self.fill_recent(select=str(dst))
        self.show_result(str(dst))
        self.status.setText(f"Saved the part {a:.1f}–{b:.1f} s as {dst.name} (the original is unchanged).")

    def ask_agent(self) -> None:
        from ..chips import Chip
        if not self.last:
            return
        sel = self.clip.wave.sel
        chat = self.win.panels["chat"]
        chip = (Chip("range", self.last, sel[0], sel[1], extra={"length": self.clip.length}) if sel
                else Chip("file", self.last))
        chat.chips.add(chip)
        self.win.select_mode("chat", came_from=self.kind)
        chat.input.setFocus()

    def set_start(self, path: str) -> None:
        self.image.set(path)

    def primary(self) -> None:
        self.make()

    def make(self) -> None:
        from .. import comfy
        text = self.prompt.toPlainText().strip()
        if not text or self.worker:
            return
        img = self.image.text().strip()
        if img and not Path(img).expanduser().is_file():
            QMessageBox.information(self, "Picture not found", f"There is no picture at:\n{img}")
            return
        if self.seed.text().strip() and not self.seed.text().strip().isdigit():
            QMessageBox.information(self, "Seed", "The seed is a whole number (or leave it empty for a random one).")
            return
        wf = self.win.workflow()
        if wf and bool(img) != wf["picture"]:
            QMessageBox.information(self, "Picture", f"{wf['title']} starts from a picture. Choose one with “Start from a picture” first." if wf["picture"] else
                                    f"{wf['title']} works from words only. Remove the picture, or choose another model above.")
            return
        if not self.win.offer_download(picture=bool(img)):      # before anything is loaded or unloaded for it
            return
        if not self.ready(self.make):
            return
        s = self.win.current_settings()
        seed = int(self.seed.text()) if self.seed.text().strip().isdigit() else None
        job = dict(mode=self.mode["id"], prompt=text, image=str(Path(img).expanduser()) if img else None,
                   lyrics=self.lyrics.toPlainText().strip() if self.lyrics else "", seed=seed, preset=s["preset"],
                   workflow=s.get("workflow"))
        self.bar.show()
        self.go.setEnabled(False)
        self.stopb.setEnabled(True)
        self.status.setText("Starting…")
        t0 = time.time()
        self.worker = Worker(lambda emit, w: comfy.run_job(job, emit, w))
        self.worker.event.connect(lambda k, v: self._event(k, v, t0, job))
        self.worker.start()

    def _event(self, kind, v, t0, job) -> None:
        if kind == "step":
            self.status.setText(f"{v} · {int(time.time() - t0)} s")
        elif kind == "progress":
            self.bar.setRange(0, 100)
            self.bar.setValue(int(v * 100))
        elif kind == "result":
            secs = int(time.time() - t0)
            try:
                with MEDIA_LOG.open("a") as f:
                    f.write(json.dumps({"file": v, "mode": job["mode"], "prompt": job["prompt"],
                                        "lyrics": job["lyrics"], "image": job["image"], "preset": job["preset"], "workflow": job["workflow"],
                                        "seed": job.get("seed_used"), "seconds": secs}) + "\n")
            except OSError:
                pass
            self.fill_recent(select=v)
            self.show_result(v)
            self.status.setText(f"Done in {secs} s · seed {job.get('seed_used')} · {Path(v).name}")

            self.win.finished_job({"image": "Picture ready", "video": "Video ready", "music": "Song ready"}[self.kind],
                                  job["prompt"][:120], secs)
        elif kind == "error":
            self.status.setText("Stopped." if v == "stopped" else f"Error: {v}")
        elif kind == "finished":
            self.worker = None
            self.bar.hide()
            self.bar.setRange(0, 0)
            self.go.setEnabled(True)
            self.stopb.setEnabled(False)

    def cancel(self) -> None:
        if self.clip is not None:
            self.clip.stop()
        if self.worker:
            self.worker.cancelled = True
            self.status.setText("Stopping…")

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        if self.clip is not None and not e.spontaneous():
            self.clip.stop()

    def restyle(self) -> None:
        if self.clip is not None:
            self.clip.restyle()

    def show_pixmap(self) -> None:
        if self.pixmap and not self.pixmap.isNull():
            self.preview.setPixmap(self.pixmap.scaled(self.preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.show_pixmap()

    def draft(self) -> dict:
        return {"prompt": self.prompt.toPlainText(), "lyrics": self.lyrics.toPlainText() if self.lyrics else "",
                "image": self.image.text()}

    def restore(self, d: dict) -> None:
        self.prompt.setPlainText(d.get("prompt", ""))
        if self.lyrics is not None:
            self.lyrics.setPlainText(d.get("lyrics", ""))
        img = d.get("image", "")
        self.image.set(img if img and Path(img).exists() else "")
