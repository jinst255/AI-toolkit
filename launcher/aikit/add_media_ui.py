"""The "Add a model" window of the Picture, Video and Music pages: a list of open models that ComfyUI's makers keep ready, or a
workflow file from anywhere (workflows.py does the work)."""
from __future__ import annotations

import html
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QSplitter, QVBoxLayout, QWidget)

from . import REAL_HOME, theme, workflows as wf

ICON = {"picture": "🖼️", "video": "🎬", "music": "🎵"}


class _Bridge(QObject):
    done = Signal(object, object, object)          # (what to do with it, result, problem text)
    step = Signal(str)


class AddMediaDialog(QDialog):
    def __init__(self, parent, rt, page: str) -> None:
        super().__init__(parent)
        self.win, self.rt, self.page = parent, rt, page
        self.added: dict | None = None
        self.setWindowTitle("Add a picture, video or music model")
        self.resize(860, 620)
        lay = QVBoxLayout(self)
        intro = QLabel("Open models the kit can run, newest first. Pick one: the kit downloads its files and it appears under <b>Model</b> on the page. "
                       "The Agent then uses it too.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        row = QHBoxLayout()
        self.find = QLineEdit()
        self.find.setPlaceholderText("Search: a name (Wan, FLUX, Qwen…) or what it does (edit, anime, song…)")
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self.fill)
        self.kind = QComboBox()
        for k, t in (("picture", "Pictures"), ("video", "Video"), ("music", "Music")):
            self.kind.addItem(f"{ICON[k]} {t}", k)
        self.kind.setCurrentIndex(max(0, [wf.MODE[k] for k in ("picture", "video", "music")].index(page) if page in wf.MODE.values() else 0))
        self.kind.currentIndexChanged.connect(self.fill)
        self.order = QComboBox()
        for k, t in (("date", "Newest first"), ("used", "Most used first"), ("bytes", "Smallest first")):
            self.order.addItem(t, k)
        self.order.currentIndexChanged.connect(self.fill)
        self.newer = QPushButton("Look for newer ones")
        self.newer.setToolTip("Get the latest list from ComfyUI's makers (needs the Internet switch).")
        self.newer.clicked.connect(self.refresh)
        for w in (self.find, self.kind, self.order, self.newer):
            row.addWidget(w, 1 if w is self.find else 0)
        lay.addLayout(row)
        split = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.list.setAccessibleName("Models")
        self.list.currentItemChanged.connect(self.show_one)
        split.addWidget(self.list)
        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 0, 0, 0)
        self.about = QLabel()
        self.about.setWordWrap(True)
        self.about.setTextFormat(Qt.RichText)
        self.about.setAlignment(Qt.AlignTop)
        self.about.setOpenExternalLinks(True)
        sl.addWidget(self.about, 1)
        self.add = QPushButton("Add and download")
        self.add.setProperty("primary", True)
        self.add.clicked.connect(self.add_one)
        sl.addWidget(self.add)
        split.addWidget(side)
        split.setSizes([480, 340])
        lay.addWidget(split, 1)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setTextFormat(Qt.RichText)
        lay.addWidget(self.note)
        row = QHBoxLayout()
        own = QPushButton("Use a workflow file…")
        own.setToolTip("A model that is not in the list: get its ComfyUI workflow from its page (a .json file, or a picture made with it), "
                       "and choose that file here.")
        own.clicked.connect(self.choose_file)
        row.addWidget(own)
        row.addStretch(1)
        row.addWidget(QLabel("Yours:"))
        self.mine = QComboBox()
        self.mine.setMinimumWidth(180)
        row.addWidget(self.mine)
        self.rm = QPushButton("Remove")
        self.rm.setToolTip("Take this model off the page and delete the files only it uses.")
        self.rm.clicked.connect(self.remove)
        row.addWidget(self.rm)
        lay.addLayout(row)
        self.bridge = _Bridge()
        self.bridge.done.connect(self._finished)
        self.bridge.step.connect(lambda s: self.note.setText(f"⏳ {html.escape(s)}"))
        self.busy = False
        m = parent.machine_without_us(keep=set())        # (as if nothing were loaded)
        self.cards, self.ram = [g for g in m.gpus if not g.is_amd], m.ram_free_gb
        self.all = wf.gallery()
        self.fill_mine()
        self.fill()

    # ---------------------------------------------------------------- the list
    def fill(self) -> None:
        words = self.find.text().lower().split()
        key = self.order.currentData()
        have = {w["source"] for w in wf.mine()}
        self.list.clear()
        for t in sorted(self.all, key=lambda t: t[key], reverse=key != "bytes"):
            if t["kind"] != self.kind.currentData() or not all(w in " ".join([t["title"], t["about"], *t["models"], *t["tags"]]).lower() for w in words):
                continue
            big = self.guess(t["bytes"] / 1e9)[0] == "no"
            it = QListWidgetItem(f"{'✓ ' if t['name'] in have else ''}{t['title']}   ·  {t['bytes'] / 1e9:.0f} GB{'  ·  too big' if big and self.cards else ''}")
            it.setData(Qt.UserRole, t)
            if t["too_new"] or big:
                it.setForeground(Qt.gray)
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.about.setText("Nothing found. Try another word, or “Look for newer ones”.")
            self.add.setEnabled(False)

    def show_one(self, it=None, _old=None) -> None:
        t = it.data(Qt.UserRole) if it else None
        if not t:
            return
        gb = t["bytes"] / 1e9
        level, text, more = self.guess(gb)
        col = {"gpu": theme.C["on"], "split": theme.C["warn"]}.get(level, theme.C["warn"])
        self.about.setText(
            f"<h3 style='margin:0'>{ICON[t['kind']]} {html.escape(t['title'])}</h3><p>{html.escape(t['about'])}</p>"
            f"<p><b>{gb:.1f} GB</b> to download at most (files you have are not fetched again)<br>From {html.escape(t['date'])} · "
            f"{'starts from a picture' if t['picture'] else 'works from words'}</p><p style='color:{col}'><b>{text}</b><br>{more}</p>"
            + (f"<p><a href='{html.escape(t['link'])}'>About this model</a></p>" if t["link"].startswith("https://") else "") +
            ("<p>⚠ It needs a newer version of the kit: look under Updates.</p>" if t["too_new"] else ""))
        self.add.setEnabled(not t["too_new"] and not self.busy)

    def guess(self, gb: float) -> tuple[str, str, str]:
        """Before its files are known: the biggest part is about two thirds of the whole."""
        if not self.cards:
            return "no", "Needs an NVIDIA card", "Added models run on NVIDIA cards (on the processor they would take hours)."
        lv, text, _ = wf.fit({"largest_gb": gb * 0.65, "gb": gb}, max(g.free_gb for g in self.cards), self.ram)
        return lv, text, "A guess from its size."

    def fill_mine(self) -> None:
        self.mine.clear()
        for w in wf.mine():
            self.mine.addItem(f"{ICON[w['kind']]} {w['title']}", w["id"])
        for x in (self.mine, self.rm):
            x.setEnabled(self.mine.count() > 0)

    # ---------------------------------------------------------------- the actions (they use the network and take seconds)
    def run(self, fn, then) -> None:
        self.busy = True
        self.add.setEnabled(False)

        def work():
            try:
                self.bridge.done.emit(then, fn(), None)
            except wf.Problem as e:
                self.bridge.done.emit(then, None, str(e))
            except Exception as e:  # noqa: BLE001 - shown to the person
                self.bridge.done.emit(then, None, f"Something went wrong: {e}")
        threading.Thread(target=work, daemon=True).start()

    def _finished(self, then, result, problem) -> None:
        self.busy = False
        self.show_one(self.list.currentItem())
        if problem:
            self.note.setText(f"<span style='color:{theme.C['warn']}'>⚠ {html.escape(problem)}</span>")
        else:
            then(result)

    def refresh(self) -> None:
        def then(n: int) -> None:
            self.all = wf.gallery()
            self.fill()
            self.note.setText(f"{n} new in the list." if n else "The list is up to date.")
        self.note.setText("⏳ Getting the list…")
        self.run(wf.refresh, then)

    def add_one(self) -> None:
        t = self.list.currentItem().data(Qt.UserRole)
        self.run(lambda: wf.add(wf.template(t["name"]), t["title"], self.rt, t["kind"], t["name"], t["about"], self.bridge.step.emit), self._added)

    def choose_file(self) -> None:
        from pathlib import Path
        f, _ = QFileDialog.getOpenFileName(self, "Choose a ComfyUI workflow", str(REAL_HOME), "ComfyUI workflows (*.json *.png)")
        if f:
            self.run(lambda: wf.add(wf.read_file(f), Path(f).stem.replace("_", " "), self.rt, None, Path(f).name, "", self.bridge.step.emit), self._added)

    def _added(self, w: dict) -> None:
        self.added, self.page = w, wf.MODE[w["kind"]]
        self.accept()

    def remove(self) -> None:
        if QMessageBox.question(self, "Remove this model?", f"Remove “{self.mine.currentText()}” and its files? Files that another model uses stay. "
                                "You can add it again later, which downloads it again.") != QMessageBox.Yes:
            return
        wf.remove(self.mine.currentData(), delete_files=True)
        self.note.setText("Removed.")
        self.fill_mine()
        self.fill()

    def reject(self) -> None:
        if self.busy:
            self.note.setText("⏳ One moment: this step cannot be stopped halfway.")
            return
        super().reject()
