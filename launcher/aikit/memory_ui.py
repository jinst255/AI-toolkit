"""Manage memory: everything the AI remembers about the user, to read, search, add, edit, pin, switch off, delete
(with Undo), import, export and clear, and the switches for memory as a whole."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QToolButton, QVBoxLayout)

from . import OUTPUTS, REAL_HOME, desk, icons, memories, theme


class MemoryDialog(QDialog):
    def __init__(self, parent, state: dict) -> None:
        super().__init__(parent)
        self.state = state
        self.undo: list[dict] | None = None
        self.setWindowTitle("Memory")
        self.resize(640, 560)
        lay = QVBoxLayout(self)
        intro = QLabel("Short facts the AI keeps between chats, so you don't have to say them again. They stay on "
                       "this computer (<code>home/memory</code>). The AI is given the pinned ones and the ones that "
                       "fit what you ask.")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        lay.addWidget(intro)
        self.on = QCheckBox("Use memory")
        self.on.setChecked(state.get("memory.on", True))
        self.on.setToolTip("Off: no chat reads or saves memories. What is saved stays here.")
        self.auto = QCheckBox("Let the AI save memories by itself (each one shows in the chat, with Undo)")
        self.auto.setChecked(state.get("memory.auto", True))
        self.auto.setToolTip("Off: it saves something only when you ask (\"remember that…\", or type /remember …).")
        self.on.toggled.connect(self.switches)
        self.auto.toggled.connect(self.switches)
        lay.addWidget(self.on)
        lay.addWidget(self.auto)
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search memories…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.fill)
        self.kind = QComboBox()
        self.kind.addItem("All kinds", "")
        for k, t in memories.KINDS.items():
            self.kind.addItem(t, k)
        self.kind.currentIndexChanged.connect(self.fill)
        row.addWidget(self.search, 1)
        row.addWidget(self.kind)
        lay.addLayout(row)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        self.list.itemDoubleClicked.connect(lambda _i: self.edit())
        self.list.itemSelectionChanged.connect(self.selection)
        lay.addWidget(self.list, 1)
        self.empty = QLabel()
        self.empty.setObjectName("muted")
        self.empty.setWordWrap(True)
        lay.addWidget(self.empty)
        btns = QHBoxLayout()
        self.addb = icons.put(QPushButton("Add"), "plus")
        self.editb = QPushButton("Edit")
        self.pinb = icons.put(QPushButton("Pin"), "pin")
        self.offb = QPushButton("Switch off")
        self.delb = QPushButton("Delete")
        self.undob = QPushButton("Undo")
        tips = {self.addb: "Write a memory yourself.", self.editb: "Change the selected memory (double-click works too).",
                self.pinb: "Pinned memories are always given to the AI.",
                self.offb: "Keep it, but don't give it to the AI for now.",
                self.delb: "Delete the selected memories (Undo brings them back).",
                self.undob: "Bring back what was just deleted or changed."}
        for b, tip in tips.items():
            b.setToolTip(tip)
            btns.addWidget(b)
        btns.addStretch(1)
        self.addb.clicked.connect(self.add)
        self.editb.clicked.connect(self.edit)
        self.pinb.clicked.connect(lambda: self.toggle("pinned"))
        self.offb.clicked.connect(lambda: self.toggle("off"))
        self.delb.clicked.connect(self.delete)
        self.undob.clicked.connect(self.do_undo)
        lay.addLayout(btns)
        bottom = QHBoxLayout()
        imp = icons.put(QPushButton("Import…"), "download")
        imp.setToolTip("Bring over what Claude, ChatGPT, Gemini or another AI remembers about you.")
        imp.clicked.connect(self.bring_in)
        self.exp = exp = icons.put(QToolButton(), "share-2")
        exp.setText("Export")
        exp.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        exp.setObjectName("menuButton")
        exp.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(exp)
        menu.setToolTipsVisible(True)
        menu.addAction("Copy for another AI", self.copy_out).setToolTip("Then paste it where that AI imports memory (in Claude and Gemini: Settings, "
                                                                        "Import memory), or into a chat. Without the switched-off ones.")
        menu.addAction("Save as a file (Markdown)", self.export).setToolTip("All memories, in your outputs folder. Import reads it again.")
        exp.setMenu(menu)
        bottom.addWidget(imp)
        clear = QPushButton("Delete all…")
        clear.clicked.connect(self.clear_all)
        bottom.addWidget(exp)
        bottom.addWidget(clear)
        bottom.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        bottom.addWidget(bb)
        lay.addLayout(bottom)
        self.fill()
        self.switches()

    # ------------------------------------------------------------------ list
    def fill(self) -> None:
        keep = {i.data(Qt.UserRole) for i in self.list.selectedItems()}
        self.list.clear()
        all_ = memories.load()
        kind = self.kind.currentData()
        shown = [m for m in memories.find(self.search.text()) if not kind or m.get("kind") == kind]
        shown.sort(key=lambda m: (not m.get("pinned"), m.get("off", False), -m["t"]))
        c = theme.C
        for m in shown:
            when = time.strftime("%d %b %Y", time.localtime(m["t"]))
            who = {"you": "you", "import": "import"}.get(m.get("by"), "the AI")
            src = f" · from “{m['source'][:40]}”" if m.get("source") and m["source"] != "typed" else ""
            used = f" · used {m['used']}×" if m.get("used") else " · not used yet"
            flags = ("📌 " if m.get("pinned") else "") + ("⏸ " if m.get("off") else "")
            it = QListWidgetItem(f"{flags}{m['text']}\n    {memories.KINDS.get(m.get('kind'), 'Other')} · saved by "
                                 f"{who} on {when}{src}{used}")
            it.setData(Qt.UserRole, m["id"])
            if m.get("off"):
                it.setForeground(Qt.gray)
            self.list.addItem(it)
            if m["id"] in keep:
                it.setSelected(True)
        n_on = sum(1 for m in all_ if not m.get("off"))
        self.empty.setText("Nothing remembered yet. The AI saves things it learns about you as you chat, or press "
                           "Add, or type <b>/remember …</b> in a chat." if not all_ else
                           f"{len(all_)} memories ({n_on} in use){f', {len(shown)} shown' if len(shown) != len(all_) else ''}."
                           f" <span style='color:{c['muted']}'>In a chat: /remember …, /forget …, /nomemory.</span>")
        self.selection()

    def selected(self) -> list[str]:
        return [i.data(Qt.UserRole) for i in self.list.selectedItems()]

    def selection(self) -> None:
        sel = self.selected()
        items = {m["id"]: m for m in memories.load()}
        for b in (self.editb, self.pinb, self.offb, self.delb):
            b.setEnabled(bool(sel))
        self.editb.setEnabled(len(sel) == 1)
        if sel:
            first = items.get(sel[0], {})
            self.pinb.setText("Unpin" if first.get("pinned") else "Pin")
            self.offb.setText("Switch on" if first.get("off") else "Switch off")
        self.undob.setEnabled(bool(self.undo))

    def switches(self) -> None:
        self.state["memory.on"] = self.on.isChecked()
        self.state["memory.auto"] = self.auto.isChecked()
        self.auto.setEnabled(self.on.isChecked())

    # ------------------------------------------------------------------ actions
    def ask_text(self, title: str, text: str = "") -> str | None:
        t, ok = QInputDialog.getMultiLineText(self, title, "One short fact, in plain words "
                                              "(e.g. “I like lo-fi music”):", text)
        t = " ".join(t.split())
        return t if ok and t else None

    def add(self) -> None:
        t = self.ask_text("Add a memory")
        if t:
            kind = self.kind.currentData() or "other"
            m, old = memories.add(t, kind, source="typed", by="you")
            self.undo = [old] if old else [{"_new": m["id"]}]
            self.fill()

    def edit(self) -> None:
        sel = self.selected()
        if len(sel) != 1:
            return
        m = next((x for x in memories.load() if x["id"] == sel[0]), None)
        t = self.ask_text("Edit the memory", m["text"]) if m else None
        if t and t != m["text"]:
            self.undo = [dict(m)]
            memories.update(m["id"], text=t, by="you")
            self.fill()

    def toggle(self, key: str) -> None:
        items = {m["id"]: m for m in memories.load()}
        sel = [items[i] for i in self.selected() if i in items]
        if not sel:
            return
        value = not sel[0].get(key, False)
        self.undo = [dict(m) for m in sel]
        for m in sel:
            memories.update(m["id"], **{key: value})
        self.fill()

    def delete(self) -> None:
        items = {m["id"]: m for m in memories.load()}
        sel = [items[i] for i in self.selected() if i in items]
        for m in sel:
            memories.delete(m["id"])
        self.undo = sel
        self.fill()

    def do_undo(self) -> None:
        for m in self.undo or []:
            if "_new" in m:
                memories.delete(m["_new"])
            else:
                memories.restore(m)
        self.undo = None
        self.fill()

    def bring_in(self) -> None:
        d = ImportDialog(self)
        if d.exec() and d.ids:
            self.undo = [{"_new": i} for i in d.ids]
            self.fill()
            self.empty.setText(f"Added {len(d.ids)} memories. Undo takes them out again.")

    def copy_out(self) -> None:
        text = memories.as_text(everything=False)
        if text:
            QGuiApplication.clipboard().setText(text)
        self.empty.setText("Copied. Paste it where the other AI imports memory, or into a chat with it." if text else "There is nothing to copy yet.")

    def export(self) -> None:
        OUTPUTS.mkdir(parents=True, exist_ok=True)
        f = OUTPUTS / f"memories-{time.strftime('%Y-%m-%d')}.md"
        memories.export(f)
        desk.show_in_folder(str(f))

    def clear_all(self) -> None:
        items = memories.load()
        if items and QMessageBox.question(self, "Delete all", f"Delete all {len(items)} memories? (Undo works "
                                          "until you close this window.)") == QMessageBox.Yes:
            memories.save([])
            self.undo = items
            self.fill()



class ImportDialog(QDialog):
    """Memories from another AI: ask it (the question is ready to copy), paste its answer or choose its export file, tick what to keep.
    Nothing is saved before Add: imported text is given to the AI later, so the user sees every line of it first."""

    def __init__(self, parent) -> None:
        super().__init__(parent)
        self.ids: list[str] = []
        self.found: list[dict] = []
        self.setWindowTitle("Import memories")
        self.resize(620, 600)
        lay = QVBoxLayout(self)

        def words(text: str) -> QLabel:
            w = QLabel(text)
            w.setWordWrap(True)
            return w
        row = QHBoxLayout()
        row.addWidget(words("<b>1. Ask the other AI</b> (Claude, ChatGPT, Gemini…): paste this question into a chat with it."), 1)
        self.askb = icons.put(QPushButton("Copy the question"), "copy")
        self.askb.setToolTip(memories.QUESTION)
        self.askb.clicked.connect(self.copy_question)
        row.addWidget(self.askb)
        lay.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(words("<b>2. Paste its answer here</b>, or choose a file: Claude's memory export (.zip), .md, .txt or .json."), 1)
        self.fileb = icons.put(QPushButton("Choose a file…"), "folder-open")
        self.fileb.clicked.connect(self.choose)
        row.addWidget(self.fileb)
        lay.addLayout(row)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("## Preferences\n[2026-01-31] - Likes short answers")
        self.text.setMaximumHeight(130)
        self.text.textChanged.connect(self.typed)
        lay.addWidget(self.text)
        self.say = words("<b>3. Tick what to keep.</b>")
        lay.addWidget(self.say)
        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.itemChanged.connect(self.count)
        lay.addWidget(self.list, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.addb = bb.addButton("Add", QDialogButtonBox.AcceptRole)
        self.addb.setProperty("primary", True)
        bb.accepted.connect(self.add)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.count()

    def copy_question(self) -> None:
        QGuiApplication.clipboard().setText(memories.QUESTION)
        self.askb.setText("Copied")

    def typed(self) -> None:
        self.show_found(memories.read_text(self.text.toPlainText()[:memories.MAX_FILE]), "another AI")

    def choose(self) -> None:
        from .panels.base import pick
        f = pick(self, "Memories from another AI", REAL_HOME / "Downloads", filt="Memories (*.zip *.md *.txt *.json)")
        if f:
            self.read(f)

    def read(self, f: str) -> None:
        try:
            self.show_found(memories.read_file(Path(f)), Path(f).name)
        except (ValueError, OSError) as e:
            self.show_found([], "")
            self.say.setText(str(e))

    def show_found(self, found: list[dict], source: str) -> None:
        self.found, self.source = found, source
        have = memories.load()
        self.list.blockSignals(True)
        self.list.clear()
        for m in found:
            old = memories.known(m["text"], have)
            it = QListWidgetItem(f"{m['text']}\n    {memories.KINDS[m['kind']]}" + (" · you have this already" if old else ""))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked if old else Qt.Checked)
            self.list.addItem(it)
        self.list.blockSignals(False)
        self.count()

    def ticked(self) -> list[dict]:
        return [m for i, m in enumerate(self.found) if self.list.item(i).checkState() == Qt.Checked]

    def count(self, *_) -> None:
        n = len(self.ticked())
        self.addb.setText(f"Add {n}" if n else "Add")
        self.addb.setEnabled(n > 0)
        self.say.setText("<b>3. Tick what to keep.</b> " + (f"{len(self.found)} found. The AI will read these as facts about you, so leave out what you don't recognise."
                                                             if self.found else ""))

    def add(self) -> None:
        self.ids = memories.take_in(self.ticked(), self.source)
        self.accept()
