"""The "Add a model" window: a GGUF file on this computer or a Hugging Face link becomes a model in the list."""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)

from . import REAL_HOME, custom_models as cm


class _Bridge(QObject):
    done = Signal(object, object)          # (result, problem text)


class AddModelDialog(QDialog):
    """fit_hint(weights_gb, active_gb) -> a short line on how it would run on this PC."""

    def __init__(self, parent, fit_hint=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add a model")
        self.resize(640, 460)
        self.fit_hint = fit_hint or (lambda gb, act: "")
        self.added: dict | None = None          # the model added (read by the caller)
        self._found = None                      # (repo, sha, builds, files) of the last lookup
        lay = QVBoxLayout(self)
        intro = QLabel("Use any open model in the GGUF format (what llama.cpp runs, on any graphics card or the "
                       "processor). Paste a <b>Hugging Face link</b>: a model page, one file or a folder in it. "
                       "Or choose a <b>.gguf file</b> on this computer.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        row = QHBoxLayout()
        self.link = QLineEdit()
        self.link.setPlaceholderText("https://huggingface.co/…   or   /path/to/model.gguf")
        self.link.returnPressed.connect(self.look_up)
        row.addWidget(self.link, 1)
        pick = QPushButton("Choose file…")
        pick.clicked.connect(self.choose_file)
        row.addWidget(pick)
        self.look = QPushButton("Look it up")
        self.look.clicked.connect(self.look_up)
        row.addWidget(self.look)
        lay.addLayout(row)
        self.builds = QComboBox()
        self.builds.setVisible(False)
        self.builds.currentIndexChanged.connect(self._show_hint)
        lay.addWidget(self.builds)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setTextFormat(Qt.RichText)
        lay.addWidget(self.hint)
        self.add = QPushButton("Add and download")
        self.add.setProperty("primary", True)
        self.add.setVisible(False)
        self.add.clicked.connect(self.add_build)
        lay.addWidget(self.add, 0, Qt.AlignRight)
        lay.addSpacing(8)
        lay.addWidget(QLabel("<b>Models you added</b>"))
        self.mine = QListWidget()
        lay.addWidget(self.mine, 1)
        rm = QPushButton("Remove the selected model")
        rm.clicked.connect(self.remove)
        lay.addWidget(rm, 0, Qt.AlignRight)
        self.bridge = _Bridge()
        self.bridge.done.connect(self._finished)
        self._then = None
        self.fill_mine()

    # ------------------------------------------------------------------ helpers
    def fill_mine(self) -> None:
        self.mine.clear()
        for m in cm.load()["llms"]:
            it = QListWidgetItem(f"{m['title']} · " + ", ".join(v["title"] for v in m["variants"]))
            it.setData(Qt.UserRole, m["id"])
            it.setToolTip(m.get("blurb", ""))
            self.mine.addItem(it)

    def busy(self, text: str) -> None:
        self.hint.setText(f"⏳ {text}")
        self.look.setEnabled(False)
        self.add.setEnabled(False)

    def run(self, fn, then) -> None:
        """fn() in a thread (it may use the network); then(result) here, or the problem is shown."""
        self._then = then

        def work():
            try:
                self.bridge.done.emit(fn(), None)
            except cm.Problem as e:
                self.bridge.done.emit(None, str(e))
            except Exception as e:  # noqa: BLE001 - shown to the person
                self.bridge.done.emit(None, f"Something went wrong: {e}")
        threading.Thread(target=work, daemon=True).start()

    def _finished(self, result, problem) -> None:
        self.look.setEnabled(True)
        self.add.setEnabled(True)
        if problem:
            self.hint.setText(f"<span style='color:#d33'>⚠ {problem}</span>")
            return
        self._then(result)

    # ------------------------------------------------------------------ actions
    def choose_file(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "Choose a GGUF model file", str(REAL_HOME), "GGUF models (*.gguf)")
        if f:
            self.link.setText(f)
            self.look_up()

    def look_up(self) -> None:
        text = self.link.text().strip()
        if not text:
            return
        self.builds.setVisible(False)
        self.add.setVisible(False)
        if text.startswith(("/", "~")) or Path(text).is_absolute() or text.lower().endswith(".gguf") and "huggingface" not in text:
            self.busy("Reading the file…")
            self.run(lambda: cm.add_file(text), self._added)
            return
        self.busy("Asking Hugging Face what this model has…")
        self.run(lambda: cm.options(text), self._show_builds)

    def _show_builds(self, found) -> None:
        self._found = found
        repo, _sha, bs, _files = found
        self.builds.blockSignals(True)
        self.builds.clear()
        for b in bs:
            self.builds.addItem(f"{b['label']} · {b['size'] / 2**30:.1f} GB", b)
        self.builds.blockSignals(False)
        self.builds.setVisible(True)
        self.add.setVisible(True)
        self._show_hint()

    def _show_hint(self) -> None:
        b = self.builds.currentData()
        if not b:
            return
        gb = b["size"] / 2**30
        first = "The first one is suggested (a 4-bit build: close to the full model at a quarter of the size). " \
            if self.builds.currentIndex() == 0 else ""
        self.hint.setText(first + (self.fit_hint(gb, gb) or "") + " The download is checked against Hugging "
                          "Face's checksums and goes in the kit's models folder.")

    def add_build(self) -> None:
        if not self._found or not self.builds.currentData():
            return
        repo, sha, _bs, files = self._found
        b = self.builds.currentData()
        self.busy("Reading the model's header (a few MB)…")
        self.run(lambda: cm.add_build(repo, sha, b, files), self._added)

    def _added(self, model) -> None:
        self.added = model
        self.fill_mine()
        self.accept()

    def remove(self) -> None:
        it = self.mine.currentItem()
        if not it:
            return
        mid = it.data(Qt.UserRole)
        r = QMessageBox.question(self, "Remove", f"Remove {it.text()} from the list?\n\nYes also deletes the files "
                                 "the kit downloaded for it (a file of your own is never deleted).",
                                 QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return
        cm.remove(mid, delete_files=r == QMessageBox.Yes)
        self.fill_mine()
        self.added = {"id": None}            # (the caller reloads the list)
