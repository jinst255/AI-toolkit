"""Read & hear: get the words out of things. The text in pictures, scans and PDFs (OCR), what is said or sung
in recordings and videos (Whisper, with subtitles), and, when the model can see, a description of a picture or
an answer about it. OCR and Whisper run on the CPU, without the chat model."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton)

from .. import DATA, KIT, OUTPUTS, REAL_HOME, env_python, icons
from .base import Panel, Worker, pick, saved_link, show_link, stamp

PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff")
DOCS = (".pdf",)
SOUNDS = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".opus", ".aac")
VIDEOS = (".mp4", ".webm", ".mkv", ".mov", ".avi")


def kind_of(p: Path) -> str:
    s = p.suffix.lower()
    return "picture" if s in PICTURES else "pdf" if s in DOCS else "sound" if s in SOUNDS + VIDEOS else ""


class Drop(QFrame):
    """The file to read: drop it here or press Open."""

    def __init__(self, panel) -> None:
        super().__init__()
        self.panel = panel
        self.setObjectName("dropzone")
        self.setAcceptDrops(True)
        self.setFrameShape(QFrame.StyledPanel)
        lay = QHBoxLayout(self)
        self.label = QLabel("Drop a picture, scan, PDF, recording or video here, or")
        self.label.setWordWrap(True)
        self.openb = QPushButton("Open a file…")
        self.openb.setToolTip("A picture, scan, PDF, recording or video on this computer.")
        self.openb.clicked.connect(panel.choose)
        lay.addWidget(self.label, 1)
        lay.addWidget(self.openb)

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if urls:
            self.panel.set_file(Path(urls[0]))


class ReadPanel(Panel):
    def __init__(self, win, mode: dict) -> None:
        super().__init__(win, mode)
        self.path: Path | None = None
        self.worker = None
        self.result = {}
        self.drop = Drop(self)
        # what to do with it
        row = QHBoxLayout()
        self.readb = QPushButton("Read the text")
        self.readb.setProperty("primary", True)
        self.readb.setToolTip("Pictures and PDFs: the text in them. Recordings and videos: what is said or sung, "
                              "with times (Ctrl+Enter).")
        self.careful = QCheckBox("Careful")
        self.describeb = icons.put(QPushButton("Describe"), "eye")
        self.question = QLineEdit()
        self.question.setPlaceholderText("Ask about the picture (optional), e.g. “what breed is the dog?”")
        self.stopb = QPushButton("Stop")
        for w in (self.readb, self.careful, self.describeb):
            row.addWidget(w)
        row.addWidget(self.question, 1)
        row.addWidget(self.stopb)
        self.status = QLabel()
        self.status.setObjectName("note")
        self.status.setWordWrap(True)
        self.status.linkActivated.connect(show_link)
        self.out = QPlainTextEdit()
        self.out.setPlaceholderText("The words appear here. You can change them before you copy or save them.")
        bottom = QHBoxLayout()
        self.copyb = QPushButton("Copy")
        self.saveb = QPushButton("Save as file")
        self.copyb.setToolTip("Copy all the words.")
        self.saveb.setToolTip("Save the words as a text file.")
        self.srtb = QPushButton("Save subtitles (.srt)")
        self.srtb.setToolTip("Subtitles with times, next to the video in My files → read (most players load a .srt "
                             "with the same name).")
        self.agentb = QPushButton("Continue with the Agent →")
        self.agentb.setToolTip("Give the file and these words to the Agent (translate, summarise, make notes…).")
        self.note = QLabel()
        self.note.setObjectName("note")
        self.note.linkActivated.connect(show_link)
        for b in (self.copyb, self.saveb, self.srtb, self.agentb):
            bottom.addWidget(b)
        bottom.addWidget(self.note, 1)
        self.lay.setSpacing(8)
        self.lay.addWidget(self.drop)
        self.lay.addLayout(row)
        self.lay.addWidget(self.status)
        self.lay.addWidget(self.out, 1)
        self.lay.addLayout(bottom)
        self.readb.clicked.connect(self.read)
        self.describeb.clicked.connect(self.describe)
        self.question.returnPressed.connect(self.describe)
        self.stopb.clicked.connect(self.cancel)
        self.copyb.clicked.connect(lambda: (QApplication.clipboard().setText(self.out.toPlainText()),
                                            self.note.setText("Copied.")))
        self.saveb.clicked.connect(self.save)
        self.srtb.clicked.connect(self.save_srt)
        self.agentb.clicked.connect(self.to_agent)
        self.set_busy(False)

    # ------------------------------------------------------------------ the file
    def choose(self) -> None:
        f = pick(self, "Read a file", self.path.parent if self.path else REAL_HOME / "Documents",
                 filt="Pictures, PDFs, sound and video (" + " ".join(
                     "*" + s for s in PICTURES + DOCS + SOUNDS + VIDEOS) + ");;All files (*)")
        if f:
            self.set_file(Path(f))

    def set_file(self, p: Path) -> None:
        if not p.is_file() or not kind_of(p):
            self.status.setText(f"{p.name}: not a picture, PDF, recording or video.")
            return
        self.path, self.result = p, {}
        self.out.clear()
        self.drop.label.setText(f"<b>{p.name}</b> &nbsp;<span style='color:gray'>{p.parent}</span>")
        self.status.clear()
        self.set_busy(False)

    def careful_ok(self) -> bool:
        k = kind_of(self.path) if self.path else ""
        if k == "sound":
            return (DATA / "models" / "whisper" / "ggml-small.bin").is_file()
        from ..agent.tools import _have
        return _have("glm-ocr")

    def can_see(self) -> bool:
        from ..agent.tools import can_see
        return self.win.model_ready() and can_see(self.win.runtime)

    def set_busy(self, busy: bool) -> None:
        k = kind_of(self.path) if self.path else ""
        self.readb.setVisible(not busy)
        self.stopb.setVisible(busy)
        self.readb.setEnabled(bool(k))
        self.readb.setText("Write down what is said" if k == "sound" else "Read the text")
        self.careful.setEnabled(not busy and bool(k) and self.careful_ok())
        self.careful.setToolTip(
            "The bigger Whisper model: better with music, accents and noise, about 3× slower." if k == "sound" else
            "GLM-OCR: slower, keeps tables, forms and layout." if self.careful_ok() or not k else
            "Careful reading needs GLM-OCR (Downloads).")
        pic = k == "picture" or (k == "sound" and self.path.suffix.lower() in VIDEOS)
        self.describeb.setVisible(pic)
        self.question.setVisible(pic)
        self.describeb.setEnabled(not busy)
        self.describeb.setToolTip("The chat model looks at it and describes it, or answers your question (a video: a "
                                  "few frames). Needs the model loaded with “See pictures” ticked.")
        has = bool(self.out.toPlainText().strip())
        for b in (self.copyb, self.saveb, self.agentb):
            b.setEnabled(has and not busy)
        self.srtb.setVisible(bool(self.result.get("srt")))

    # ------------------------------------------------------------------ work
    def primary(self) -> None:
        self.read()

    def read(self) -> None:
        if not self.path or self.worker:
            return
        p, careful, k = self.path, self.careful.isChecked() and self.careful.isEnabled(), kind_of(self.path)

        def run(emit, w):
            if k == "sound":
                from ..agent import checks
                emit("result", checks.transcribe(p, careful, lambda: w.cancelled))
            else:
                import subprocess
                cmd = [str(env_python("ocr")), str(KIT / "tools/ocr/ocr.py"), str(p)] + \
                    (["--careful"] if careful else [])
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
                if r.returncode != 0:
                    raise RuntimeError((r.stderr or r.stdout).strip()[-300:] or "reading failed")
                emit("result", {"text": r.stdout.strip()})

        self.status.setText(("Listening" if k == "sound" else "Reading") + (" carefully" if careful else "") +
                            " on the CPU…")
        self.start(run)

    def describe(self) -> None:
        if not self.path or self.worker:
            return
        if not self.can_see():
            self.status.setText("To describe pictures, load the model with “See pictures” ticked (model settings "
                                "above). Reading text and speech works without it.")
            return
        p, q = self.path, self.question.text().strip()

        def run(emit, w):
            from ..agent import tools as T
            from .. import audio
            if p.suffix.lower() in VIDEOS:
                secs = audio.duration(p) or 1.0
                pics = [(f"at {secs * (k + .5) / 4:.1f} s:", T.picture_jpeg(p, secs * (k + .5) / 4, 768))
                        for k in range(4)]
            else:
                pics = [(p.name + ":", T.picture_jpeg(p))]
            ask = q or ("Describe this in detail: what is in it, the style, any text (copy it exactly), and "
                        "anything unusual." if len(pics) == 1 else "Describe what happens in this video, frame by "
                        "frame, then in one sentence.")
            import re
            text = T.look(self.win.runtime, ask + " Plain text, no Markdown.", pics, 1200)
            text = re.sub(r"\*\*(.+?)\*\*", r"\1", text).replace("*   ", "• ").replace("* ", "• ")
            emit("result", {"text": text, "described": True})

        self.status.setText("Looking…")
        self.start(run)

    def start(self, run) -> None:
        self.out.clear()
        self.result = {}
        self.worker = Worker(run)
        self.worker.event.connect(self._event)
        self.set_busy(True)
        self.worker.start()

    def _event(self, kind: str, v) -> None:
        if kind == "result":
            self.result = v
            text = v.get("timed") or v.get("text") or ""
            self.out.setPlainText(text or "(nothing found)")
            if v.get("segments") is not None:
                self.status.setText(f"{len(v['segments'])} parts, {v.get('seconds', 0) / 60:.1f} min. Times are "
                                    "minutes:seconds." if v["segments"] else "Nothing said or sung was heard.")
            elif v.get("described"):
                self.status.setText("What the model sees (it can be wrong about small details).")
            elif not text.strip() or text.strip() == "(no text found)":
                self.status.setText("No text found in it.")
            elif self.careful.isChecked():
                self.status.setText("Read carefully.")
            else:
                self.status.setText("Read. Columns close together may run together: " +
                                    ("try Careful." if self.careful_ok() else "Careful reading (GLM-OCR, in Downloads) "
                                     "keeps them apart."))
        elif kind == "error":
            self.status.setText(f"Could not do it: {v}")
        elif kind == "finished":
            self.worker = None
            self.set_busy(False)

    def cancel(self) -> None:
        if self.worker:
            self.worker.cancelled = True
            self.status.setText("Stopping…")

    # ------------------------------------------------------------------ results
    def out_dir(self) -> Path:
        d = OUTPUTS / "read"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def save(self) -> None:
        f = self.out_dir() / f"{self.path.stem if self.path else 'text'}-{stamp()}.txt"
        f.write_text(self.out.toPlainText())
        self.note.setText(saved_link(f))

    def save_srt(self) -> None:
        if self.result.get("srt") and self.path:
            f = self.out_dir() / f"{self.path.stem}.srt"
            f.write_text(self.result["srt"])
            self.note.setText(saved_link(f))

    def to_agent(self) -> None:
        chat = self.win.panels["chat"]
        what = "said in" if self.path and kind_of(self.path) == "sound" else "in"
        chat.input.setPlainText(f"The words {what} {self.path}:\n\n{self.out.toPlainText()[:20000]}\n\nNow: ")
        self.win.select_mode("chat", came_from="read")
        chat.input.setFocus()
        chat.input.moveCursor(QTextCursor.End)

    def draft(self) -> dict:
        return {"file": str(self.path) if self.path else "", "q": self.question.text()}

    def restore(self, d: dict) -> None:
        if d.get("file") and Path(d["file"]).is_file():
            self.set_file(Path(d["file"]))
        self.question.setText(d.get("q", ""))
