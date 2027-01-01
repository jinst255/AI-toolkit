"""The results panel beside the Agent's conversation: click anything the Agent made to see it here.

Each file opens in its own tab (Ctrl+Tab / Ctrl+Shift+Tab switch, Ctrl+W closes). It shows nearly everything
in the app itself (viewers.py): web pages, apps and games running live, Mermaid diagrams, 3D models, PDFs,
pictures with zoom, songs and speech with a waveform, videos, tables, JSON, Word documents, ZIPs, code with
colours. Text, code and web pages can be edited and saved. Pictures and PDFs: "Read text" (OCR).
Select part of a song, a video or a text and press "Add to chat": the part goes into your next message as a
chip, spelled out exactly for the Agent. "Ask for a change" does the same for the whole file. "Open in <tool>"
takes it to that tool's own page; "Open ↗" opens it with the computer's own app."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QPlainTextEdit,
                               QPushButton, QSizePolicy, QStackedWidget, QTabBar, QTextBrowser, QToolButton,
                               QVBoxLayout, QWidget)

from .. import desk, icons
from .. import viewers as V
from ..audioview import AudioView
from ..chips import Chip, FlowLayout
from .base import markdown

KIND_ICON = V.ICON
EDITABLE = ("text", "code", "markdown", "web", "diagram")       # can be edited and saved here
SOURCE_VIEWS = {"markdown": ("Read", "Edit"), "web": ("Preview", "Source"), "diagram": ("Diagram", "Source")}


def kind_of(p: Path) -> str:
    k = V.kind_of(p)
    if k in ("web", "diagram", "model3d") and not V.web_available():
        return "code" if k != "model3d" else "other"
    return k


class Shot(QLabel):
    """A picture that fits the space it has."""

    def __init__(self) -> None:
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setMinimumSize(120, 120)
        self.pix = QPixmap()

    def set(self, path: str | None) -> None:
        self.pix = QPixmap(path) if path else QPixmap()
        self._fit()

    def _fit(self) -> None:
        if self.pix.isNull():
            self.clear()
            return
        self.setPixmap(self.pix.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit()


class ResultPane(QFrame):
    add_chip = Signal(object)         # a Chip for the next message
    ask_change = Signal(object)       # "Ask for a change": the Chip of the file (or of what is selected)
    quick_job = Signal(object, str)   # a ready-made job for the Agent on this file: (Chip, what to do)
    open_in = Signal(str, str)        # (mode id, file path)
    navigated = Signal(str)           # a file was shown (for Back / Forward)
    closed = Signal()

    def __init__(self, info) -> None:
        """info(path) -> (how it was made, its automatic check) for a file the Agent made."""
        super().__init__()
        self.setObjectName("resultPane")
        self.info = info
        self.folder: Path | None = None
        self.path: Path | None = None
        self.mtime = 0.0                  # of the file shown: the Agent may make it again while it is open
        self.tool_mode = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(4)
        self.tabs = QTabBar()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setExpanding(False)
        self.tabs.setElideMode(Qt.ElideMiddle)
        self.tabs.setDocumentMode(True)
        self.tabs.setUsesScrollButtons(True)
        self.files_b = QToolButton(text="Open…")
        self.files_b.setToolTip("Open another file from this conversation (Ctrl+O). Caches and libraries are left "
                                "out unless you ask for them.")
        self.files_b.clicked.connect(self.pick_file)
        self.close_b = icons.put(QToolButton(), "x", "muted")
        self.close_b.setToolTip("Close the results panel.")
        top.addWidget(self.tabs, 1)
        top.addWidget(self.files_b)
        top.addWidget(self.close_b)
        lay.addLayout(top)
        self.stack = QStackedWidget()
        self.shot = V.ZoomPicture()
        self.sound = AudioView(chat=True)
        self.video = AudioView(video=True, chat=True)
        for v in (self.sound, self.video):
            v.made_file.connect(lambda _f: self.refresh())
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("(empty)")
        self.colours = V.CodeColours(self.text.document())
        self.md = QTextBrowser()
        self.md.setOpenExternalLinks(True)
        self.table = V.TableViewer()
        self.tree = V.JsonTree()
        self.zip = V.ZipViewer()
        self.other = V.OpenCard()
        self._web: V.WebViewer | None = None       # made the first time a page is shown (it starts Chromium)
        self._pdf: V.PdfViewer | None = None
        for w in (self.shot, self.sound, self.video, self.text, self.md, self.table, self.tree, self.zip, self.other):
            self.stack.addWidget(w)
        lay.addWidget(self.stack, 1)
        # web pages and apps: problems the page reported
        self.webbar = QWidget()
        wb = QHBoxLayout(self.webbar)
        wb.setContentsMargins(0, 0, 0, 0)
        self.web_note = QLabel()
        self.web_note.setObjectName("note")
        self.web_note.setWordWrap(True)
        self.fix_b = QPushButton("Ask the Agent to fix these")
        self.fix_b.setToolTip("Adds the problems to your message as a chip; press Enter to send.")
        self.reload_b = QPushButton("↻ Restart")
        self.reload_b.setToolTip("Load the page again (F5), e.g. after the Agent changed it.")
        wb.addWidget(self.web_note, 1)
        wb.addWidget(self.fix_b)
        wb.addWidget(self.reload_b)
        lay.addWidget(self.webbar)
        self.about = QLabel()
        self.about.setObjectName("note")
        self.about.setWordWrap(True)
        self.about.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(self.about)
        # text: read / edit, save
        self.textbar = QWidget()
        tb = QHBoxLayout(self.textbar)
        tb.setContentsMargins(0, 0, 0, 0)
        self.view_b = QPushButton("Read")
        self.view_b.setCheckable(True)
        self.view_b.setToolTip("Show the Markdown formatted.")
        self.edit_b = QPushButton("Edit")
        self.edit_b.setCheckable(True)
        self.edit_b.setToolTip("Edit the text. Ctrl+S saves, Ctrl+Z / Ctrl+Y undo and redo.")
        self.save_b = QPushButton("Save")
        self.save_b.setToolTip("Save your edits to this file (Ctrl+S).")
        self.revert_b = QPushButton("Discard edits")
        self.revert_b.setToolTip("Go back to the file as it is saved.")
        for w in (self.view_b, self.edit_b):
            tb.addWidget(w)
        tb.addStretch(1)
        tb.addWidget(self.revert_b)
        tb.addWidget(self.save_b)
        lay.addWidget(self.textbar)
        # what to do with it
        bar = QWidget()
        row = FlowLayout(bar, 6)      # wraps to a second line when the pane is narrow, instead of squeezing
        self.change_b = QPushButton("Ask for a change")
        self.change_b.setProperty("primary", True)
        self.change_b.setToolTip("Adds this file (or what you selected in it) to your message: say what to "
                                 "change and press Enter. The Agent works on it in the same folder.")
        self.quote_b = QPushButton("Add selection to chat")
        self.quote_b.setToolTip("Adds the selected text to your message, so the Agent knows exactly which part "
                                "you mean.")
        self.tool_b = QPushButton()
        self.ocr_b = QPushButton("Read text")
        self.ocr_b.setToolTip("Read the text in this picture or PDF (OCR), to copy it or add it to the chat.")
        self.ext_b = QPushButton("Open ↗")
        self.ext_b.setToolTip("Open it with the computer's own app (a browser for web pages).")
        self.more_b = QToolButton(text="⋯")
        self.more_b.setToolTip("More: show in the file manager, export as ZIP, copy the path.")
        self.more_b.setPopupMode(QToolButton.InstantPopup)
        more = QMenu(self.more_b)
        more.addAction("Show in the file manager", lambda: self.path and desk.show_in_folder(str(self.path)))
        more.addAction("Export as ZIP…", self.export_zip)
        more.addAction("Copy the file's path", lambda: self.path and QApplication.clipboard().setText(str(self.path)))
        self.more_b.setMenu(more)
        self.fx_b = icons.put(QToolButton(text="Improve"), "wand-sparkles", "accent")
        self.fx_b.setToolTip("Quick jobs on this file, done by the Agent in this folder (the original stays).")
        self.fx_b.setPopupMode(QToolButton.InstantPopup)
        self.fx_menu = QMenu(self.fx_b)
        self.fx_b.setMenu(self.fx_menu)
        for b in (self.change_b, self.quote_b, self.ocr_b, self.fx_b, self.tool_b, self.ext_b, self.more_b):
            row.addWidget(b)
        lay.addWidget(bar)
        self.setMinimumWidth(300)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.close_b.clicked.connect(self.close_pane)
        self.change_b.clicked.connect(lambda: self.path and self.ask_change.emit(self.selection_chip() or
                                                                                 Chip("file", str(self.path))))
        self.quote_b.clicked.connect(lambda: (c := self.selection_chip()) and self.add_chip.emit(c))
        self.tool_b.clicked.connect(lambda: self.path and self.open_in.emit(self.tool_mode, str(self.path)))
        self.save_b.clicked.connect(self.save)
        self.ext_b.clicked.connect(self.open_outside)
        self.other.open_it.connect(self.open_outside)
        self.other.show_it.connect(lambda: self.path and desk.show_in_folder(str(self.path)))
        self.ocr_b.clicked.connect(self.read_text)
        self.zip.extract.connect(self.unzip)
        self.reload_b.clicked.connect(lambda: self._web and self._web.reload())
        self.fix_b.clicked.connect(self._ask_fix)
        self.revert_b.clicked.connect(lambda: self.path and self.show_file(self.path, force=True))
        self.view_b.clicked.connect(lambda: self.set_md(True))
        self.edit_b.clicked.connect(lambda: self.set_md(False))
        self.text.modificationChanged.connect(self._edited)
        self.text.selectionChanged.connect(self._sel)
        self.md.selectionChanged.connect(self._sel)
        for v in (self.sound, self.video):
            v.selectionChanged.connect(self._sel)
        for v in (self.sound, self.video):
            v.add_to_chat.connect(lambda a, b, v=v: self.path and self.add_chip.emit(
                Chip("range", str(self.path), a, b, extra={"length": v.length})))
        QShortcut(QKeySequence.Save, self, self.save, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+W"), self, lambda: self.close_tab(self.tabs.currentIndex()),
                  context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+O"), self, self.pick_file, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("F5"), self, lambda: self._web and self.stack.currentWidget() is self._web and
                  self._web.reload(), context=Qt.WidgetWithChildrenShortcut)

    # ------------------------------------------------------------------ tabs
    def tab_paths(self) -> list[str]:
        return [self.tabs.tabData(i) for i in range(self.tabs.count())]

    def _add_tab(self, p: Path) -> int:
        paths = self.tab_paths()
        if str(p) in paths:
            return paths.index(str(p))
        i = self.tabs.addTab(f"{KIND_ICON[kind_of(p)]} {p.name}")
        self.tabs.setTabData(i, str(p))
        self.tabs.setTabToolTip(i, self.rel(p))
        return i

    def _tab_changed(self, i: int) -> None:
        if i >= 0 and self.tabs.tabData(i) and Path(self.tabs.tabData(i)) != self.path:
            self.show_file(Path(self.tabs.tabData(i)))

    def close_tab(self, i: int) -> None:
        if i < 0:
            return
        if self.tabs.tabData(i) == str(self.path):
            self._keep_edits()
        self.tabs.removeTab(i)
        if self.tabs.count() == 0:
            self.close_pane()

    def cycle(self, d: int) -> None:
        n = self.tabs.count()
        if n > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + d) % n)

    # ------------------------------------------------------------------ which file
    def rel(self, p: Path) -> str:
        try:
            return p.relative_to(self.folder).as_posix() if self.folder else p.name
        except ValueError:
            return str(p)

    def pick_file(self) -> None:
        d = V.QuickOpen(self.window(), self.folder, self.path)
        if d.exec() and d.chosen:
            self.show_file(d.chosen)

    # ------------------------------------------------------------------ lazily made viewers
    def web(self) -> V.WebViewer:
        if self._web is None:
            self._web = V.WebViewer()
            self._web.errors_changed.connect(self._web_errors)
            self.stack.addWidget(self._web)
        return self._web

    def pdf(self) -> V.PdfViewer:
        if self._pdf is None:
            self._pdf = V.PdfViewer()
            self.stack.addWidget(self._pdf)
        return self._pdf

    def app_root(self, p: Path) -> Path:
        """The folder a web page may use: its app's folder (the highest folder with an index.html above it,
        inside the conversation's folder), or just its own folder."""
        root = p.parent
        d = p.parent
        top = self.folder.resolve() if self.folder else None
        while top and d.resolve() != top and top in d.resolve().parents:
            d = d.parent
            if (d / "index.html").is_file():
                root = d
        return root

    def open(self, path: str | Path, folder: str | Path | None = None) -> None:
        self.folder = Path(folder) if folder else Path(path).parent
        self.show_file(Path(path))
        self.show()

    def refresh(self) -> None:
        """A task is working: show the file again if the Agent changed it (unless it has your unsaved
        edits, or is playing); tabs of files that were renamed or removed are marked."""
        if not self.isVisible():
            return
        for i in range(self.tabs.count()):
            p = Path(self.tabs.tabData(i))
            self.tabs.setTabText(i, f"{KIND_ICON[kind_of(p)]} {p.name}" + ("" if p.exists() else " (gone)"))
        p = self.path
        if p and self._mtime(p) != self.mtime and not self.text.document().isModified() \
                and not self.sound.player.playing() and not self.video.player.playing():
            self.show_file(p, force=True)

    def _keep_edits(self) -> None:
        if self.text.document().isModified() and self.path and self.save_b.isEnabled():
            self.save()                               # never lose an edit by looking at another file

    def show_file(self, p: Path | str, force: bool = False) -> None:
        p = Path(p)
        if p == self.path and not force and self.isVisible():
            self.tabs.setCurrentIndex(self._add_tab(p))
            return
        self._keep_edits()
        self.stop()
        self.path = p
        self.mtime = self._mtime(p)
        self.tabs.blockSignals(True)
        self.tabs.setCurrentIndex(self._add_tab(p))
        self.tabs.blockSignals(False)
        k = kind_of(p) if p.exists() and p.is_file() else "other"
        self.kind = k
        self.text.setReadOnly(False)
        self.webbar.hide()
        problem = ""
        if k == "picture":
            self.shot.set(str(p))
            self.stack.setCurrentWidget(self.shot)
        elif k == "sound":
            self.sound.load(str(p))
            self.stack.setCurrentWidget(self.sound)
        elif k == "video":
            self.video.load(str(p))
            self.stack.setCurrentWidget(self.video)
        elif k in EDITABLE:
            try:
                raw = p.read_bytes()[:2_000_000]
                self.text.setPlainText(raw.decode("utf-8", "replace"))
            except OSError as e:
                self.text.setPlainText(f"Could not read it: {e}")
                self.text.setReadOnly(True)
            self.text.document().setModified(False)
            self.colours.set_file(p if k in ("code", "web", "diagram") else None)
            self.set_md(k in SOURCE_VIEWS)
        elif k == "model3d":
            self.web().show_model(p)
            self.stack.setCurrentWidget(self._web)
            self.webbar.show()
        elif k == "pdf":
            problem = self.pdf().load(str(p))
            self.stack.setCurrentWidget(self._pdf)
        elif k == "table":
            problem = self.table.load(p)
            self.stack.setCurrentWidget(self.table)
        elif k == "tree":
            problem = self.tree.load(p)
            self.stack.setCurrentWidget(self.tree)
        elif k == "docx":
            try:
                self.md.setHtml(V.docx_html(p))
            except Exception as e:  # noqa: BLE001
                problem = f"Could not read this document: {e}"
            self.stack.setCurrentWidget(self.md)
        elif k == "zip":
            problem = self.zip.load(p)
            self.stack.setCurrentWidget(self.zip)
        else:
            self.other.set(p)
            self.stack.setCurrentWidget(self.other)
        if problem:
            self.other.set(p, problem + " You can still open it with the computer's own app.")
            self.stack.setCurrentWidget(self.other)
        made, check = self.info(p)
        bits = []
        if made:
            bits.append(f"<b>Made from:</b> {made}")
        if check:
            ok = check.startswith("Check: OK")
            bits.append(("✅ " if ok else "⚠️ ") + check.removeprefix("Check: "))
        if k == "web" and not V.web_available():
            bits.append("Previews need Qt WebEngine (see the README); Open ↗ shows it in your browser.")
        self.about.setText("<br>".join(bits))
        self.about.setVisible(bool(bits))
        tool = {"picture": ("image", "Edit in Picture →"), "sound": ("music", "Open in Music →"),
                "video": ("video", "Open in Video →"), "text": ("speak", "Read it aloud →"),
                "markdown": ("speak", "Read it aloud →")}.get(k)
        self.tool_b.setVisible(tool is not None)
        if tool:
            self.tool_b.setText(tool[1])
            self.tool_b.setToolTip({"image": "Go to the Picture page with this picture as the starting picture.",
                                    "music": "Go to the Music page with this song: continue it, redo a part, cut, "
                                             "fade… (Alt+← comes back here).",
                                    "video": "Go to the Video page with this clip.",
                                    "speak": "Go to the Read aloud page with this text."}[tool[0]])
            self.tool_mode = tool[0]
        self.textbar.setVisible(k in EDITABLE)
        self.ocr_b.setVisible(k in ("picture", "pdf") and not p.suffix.lower() in (".svg", ".svgz"))
        self.fill_fx(k, p)
        self.ext_b.setVisible(p.exists())
        self._edited(False)
        self._sel()
        self.navigated.emit(str(p))

    def set_md(self, rendered: bool) -> None:
        """Markdown opens formatted, web pages run, diagrams are drawn; the other button shows the text itself."""
        k = getattr(self, "kind", "")
        views = SOURCE_VIEWS.get(k)
        rendered = bool(rendered and views and not self.text.document().isModified())
        self.webbar.setVisible(rendered and k in ("web", "diagram"))
        if rendered and k == "markdown":
            self.md.setMarkdown(markdown(self.text.toPlainText()))
            self.stack.setCurrentWidget(self.md)
        elif rendered and k == "web":
            self.web().show_page(self.path, self.app_root(self.path))
            self.stack.setCurrentWidget(self._web)
        elif rendered and k == "diagram":
            self.web().show_diagram(self.path)
            self.stack.setCurrentWidget(self._web)
        else:
            if self._web is not None and self.stack.currentWidget() is self._web:
                self._web.stop()
            self.stack.setCurrentWidget(self.text)
        self.view_b.setVisible(bool(views))
        self.edit_b.setVisible(bool(views))
        if views:
            self.view_b.setText(views[0])
            self.edit_b.setText(views[1])
            self.view_b.setToolTip({"markdown": "Show the Markdown formatted.", "web": "Run the page or app.",
                                    "diagram": "Draw the diagram."}[k])
        self.view_b.setChecked(rendered)
        self.edit_b.setChecked(not rendered)
        self._sel()

    # ------------------------------------------------------------------ web problems, OCR, ZIPs, outside apps
    def _web_errors(self, errors: list) -> None:
        if errors:
            more = f" (+{len(errors) - 3} more)" if len(errors) > 3 else ""
            self.web_note.setText(f"⚠ {len(errors)} problem{'s' if len(errors) > 1 else ''}: " +
                                  " · ".join(e[:120] for e in errors[:3]) + more)
        else:
            self.web_note.setText("No problems so far. The preview has no internet and only sees this folder.")
        self.fix_b.setVisible(bool(errors))

    def _ask_fix(self) -> None:
        if self.path and self._web and self._web.errors:
            self.ask_change.emit(Chip("quote", str(self.path), text="Problems the page reported:\n" +
                                      "\n".join(self._web.errors[:20])))

    def open_outside(self) -> None:
        if self.path and self.path.exists():
            desk.open_path(str(self.path))

    QUICK = {"picture": [("🔍 Make it bigger and sharper (4×)", "realesrgan-x4",
                          "Make this picture 4× bigger and sharper with upscale_picture."),
                         ("✂️ Cut out the background", "birefnet-lite",
                          "Cut the background out of this picture with cut_out.")],
             "sound": [("🎚 Split into vocals, drums, bass, other", "demucs-htdemucs",
                        "Split this song into vocals, drums, bass and other with split_song."),
                       ("🎤 Karaoke version (no vocals)", "demucs-htdemucs",
                        "Make a karaoke version of this song (everything but the vocals) with split_song, "
                        "keep = karaoke."),
                       ("📝 Write down the words (with subtitles)", "",
                        "Write down what is said or sung in this with transcribe.")],
             "video": [("📝 Write down what is said (subtitles)", "",
                        "Write down what is said in this video with transcribe: subtitles too.")]}

    def fill_fx(self, k: str, p: Path) -> None:
        from ..agent.tools import _have
        self.fx_menu.clear()
        jobs = [] if p.suffix.lower() in (".svg", ".svgz", ".gif") else self.QUICK.get(k, [])
        for title, need, job in jobs:
            a = self.fx_menu.addAction(title, lambda j=job: self.path and self.quick_job.emit(
                Chip("file", str(self.path)), j))
            if need and not _have(need):
                a.setEnabled(False)
                a.setText(title + " (needs a download)")
        self.fx_b.setVisible(bool(jobs))

    def read_text(self) -> None:
        if not self.path:
            return
        from ..agent.tools import _have
        d = V.OcrDialog(self.window(), self.path, _have("glm-ocr"))
        d.add_to_chat.connect(lambda t: t.strip() and self.add_chip.emit(
            Chip("quote", str(self.path), text=t.strip()[:4000])))
        d.exec()

    def unzip(self) -> None:
        if not self.path:
            return
        try:
            dest = V.safe_extract(self.path)
        except Exception as e:  # noqa: BLE001
            self.about.setText(f"Could not unpack it: {e}")
            self.about.show()
            return
        first = dest / "index.html"
        files = [f for f in sorted(dest.rglob("*")) if f.is_file()]
        if first.is_file() or files:
            self.show_file(first if first.is_file() else files[0])
        self.about.setText(f"Unpacked {len(files)} files into {dest.name}/. Open… (Ctrl+O) shows the others.")
        self.about.show()

    def export_zip(self) -> None:
        """The app's folder (for a web page) or the whole conversation folder, as a ZIP you choose where to put."""
        if not self.path:
            return
        import zipfile
        root = self.app_root(self.path) if kind_of(self.path) == "web" else (self.folder or self.path.parent)
        default = str(Path.home() / f"{root.name or 'files'}.zip")
        out, _ = QFileDialog.getSaveFileName(self, "Export as ZIP", default, "ZIP (*.zip)")
        if not out:
            return
        n = 0
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(root.rglob("*")):
                rel = f.relative_to(root)
                if f.is_file() and not V.is_noise(rel) and str(f) != out:
                    z.write(f, rel)
                    n += 1
        self.about.setText(f"Exported {n} files to {out}.")
        self.about.show()

    @staticmethod
    def _mtime(p: Path) -> float:
        try:
            return p.stat().st_mtime
        except OSError:
            return 0.0

    # ------------------------------------------------------------------ selections
    def selection_chip(self) -> Chip | None:
        """What is selected in the file shown, as a chip (a part of a song/video, or some text)."""
        if not self.path:
            return None
        w = self.stack.currentWidget()
        if w in (self.sound, self.video) and w.selection():
            a, b = w.selection()
            return Chip("range", str(self.path), a, b, extra={"length": w.length})
        if w is self.text and self.text.textCursor().hasSelection():
            c = self.text.textCursor()
            doc = self.text.document()
            first = doc.findBlock(c.selectionStart()).blockNumber() + 1
            last = doc.findBlock(c.selectionEnd()).blockNumber() + 1
            return Chip("quote", str(self.path), text=c.selectedText().replace(" ", "\n")[:4000],
                        lines=(first, last))
        if w is self.md and self.md.textCursor().hasSelection():
            return Chip("quote", str(self.path), text=self.md.textCursor().selectedText().replace(" ", "\n")[:4000])
        return None

    def _sel(self) -> None:
        w = self.stack.currentWidget()
        self.quote_b.setVisible(w in (self.text, self.md))
        self.quote_b.setEnabled(self.selection_chip() is not None)
        self.change_b.setText("Ask to change the selection" if self.selection_chip() else "Ask for a change")

    def show_chip(self, chip: Chip) -> None:
        """Double-click on a chip: show what it points at."""
        p = Path(chip.path)
        if not p.exists():
            return
        self.open(p, self.folder if self.folder and self.folder in p.parents else p.parent)
        if chip.kind == "range":
            v = self.video if kind_of(p) == "video" else self.sound
            v.loaded.connect(lambda v=v: v.select(chip.start, chip.end), Qt.SingleShotConnection)
        elif chip.kind == "quote":
            self.set_md(False)
            i = self.text.toPlainText().find(chip.text)
            if i >= 0:
                c = self.text.textCursor()
                c.setPosition(i)
                c.setPosition(i + len(chip.text), c.MoveMode.KeepAnchor)
                self.text.setTextCursor(c)

    # ------------------------------------------------------------------ actions
    def _edited(self, changed: bool) -> None:
        self.save_b.setEnabled(changed)
        self.revert_b.setVisible(changed)
        self.save_b.setProperty("primary", changed)
        self.save_b.style().unpolish(self.save_b)
        self.save_b.style().polish(self.save_b)

    def save(self) -> None:
        if not self.path or kind_of(self.path) not in EDITABLE or self.text.isReadOnly():
            return
        try:
            self.path.write_text(self.text.toPlainText())
            self.text.document().setModified(False)
            self.mtime = self._mtime(self.path)
            self._edited(False)
        except OSError as e:
            self.about.setText(f"Could not save: {e}")
            self.about.show()

    def close_pane(self) -> None:
        self._keep_edits()
        self.stop()
        self.hide()
        self.closed.emit()

    def clear_tabs(self) -> None:
        """A new conversation: its own files."""
        self._keep_edits()
        self.stop()
        while self.tabs.count():
            self.tabs.removeTab(0)
        self.path = None
        self.hide()

    def stop(self) -> None:
        self.sound.stop()
        self.video.stop()
        if self._web is not None:
            self._web.stop()

    def restyle(self) -> None:
        self.sound.restyle()
        self.video.restyle()
        if self.path and getattr(self, "kind", "") in ("code", "web", "diagram", "model3d"):
            self.show_file(self.path, force=True)      # colours and diagrams follow the theme
