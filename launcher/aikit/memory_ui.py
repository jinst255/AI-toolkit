"""Manage memory: everything the AI remembers about the user, to read, search, add, edit, pin, switch off, delete
(with Undo), export and clear, and the switches for memory as a whole."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout)

from . import OUTPUTS, desk, icons, memories, theme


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
        exp = QPushButton("Export…")
        exp.setToolTip("Save all memories as a Markdown file in your outputs folder (and show it).")
        exp.clicked.connect(self.export)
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
            who = "you" if m.get("by") == "you" else "the AI"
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

