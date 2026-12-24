"""Manage skills: the kit's and the user's own, to read, switch on or off, use, make, edit and delete."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QVBoxLayout,
                               QWidget)

from . import desk, icons, skills


class SkillsDialog(QDialog):
    use = Signal(str)               # "Use in the chat": puts /name in the typing box

    def __init__(self, parent, state: dict) -> None:
        super().__init__(parent)
        self.state = state
        self.setWindowTitle("Skills")
        self.resize(820, 560)
        lay = QVBoxLayout(self)
        intro = QLabel("Skills are ready-made know-how for jobs that come up often. The Agent picks one when a job "
                       "fits it; type <b>/name</b> in the chat to use one on purpose. Ask it to “make this a skill” "
                       "after a job went well, or press New.")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        lay.addWidget(intro)
        split = QSplitter()
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self.show_one)
        self.list.itemChanged.connect(self.ticked)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(6, 0, 0, 0)
        self.head = QLabel()
        self.head.setWordWrap(True)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        rl.addWidget(self.head)
        rl.addWidget(self.text, 1)
        row = QHBoxLayout()
        self.useb = QPushButton("Use in the chat")
        self.editb = QPushButton("Edit")
        self.saveb = QPushButton("Save")
        self.saveb.setProperty("primary", True)
        self.delb = QPushButton("Delete")
        self.useb.setToolTip("Put /name in the typing box: write what you want and send.")
        self.editb.setToolTip("Change the instructions. A kit skill is copied to your own skills first.")
        for b in (self.useb, self.editb, self.saveb, self.delb):
            row.addWidget(b)
        row.addStretch(1)
        rl.addLayout(row)
        split.addWidget(self.list)
        split.addWidget(right)
        split.setSizes([260, 560])
        lay.addWidget(split, 1)
        bottom = QHBoxLayout()
        newb = icons.put(QPushButton("New skill"), "plus")
        folder = QPushButton("Open my skills folder")
        folder.setToolTip(f"{skills.MINE}: a folder with a SKILL.md per skill (the same format other AI tools use, "
                          "so skills from elsewhere can be copied in).")
        newb.clicked.connect(self.new)
        folder.clicked.connect(lambda: (skills.MINE.mkdir(parents=True, exist_ok=True), desk.open_path(str(skills.MINE))))
        bottom.addWidget(newb)
        bottom.addWidget(folder)
        bottom.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        bottom.addWidget(bb)
        lay.addLayout(bottom)
        self.useb.clicked.connect(self.use_it)
        self.editb.clicked.connect(self.edit)
        self.saveb.clicked.connect(self.save)
        self.delb.clicked.connect(self.delete)
        self.fill()

    def fill(self, select: str = "") -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for s in skills.all_skills(self.state):
            it = QListWidgetItem(f"{s['name']}" + ("" if s["builtin"] else "  (yours)"))
            it.setData(Qt.UserRole, s["name"])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if s["on"] else Qt.Unchecked)
            it.setToolTip(s["description"] + "\n\nUntick to switch it off (the Agent will not see it).")
            self.list.addItem(it)
            if s["name"] == select:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self.show_one()

    def current(self) -> dict | None:
        it = self.list.currentItem()
        return skills.get(it.data(Qt.UserRole), self.state) if it else None

    def show_one(self, *_a) -> None:
        s = self.current()
        self.text.setReadOnly(True)
        self.saveb.hide()
        for b in (self.useb, self.editb, self.delb):
            b.setEnabled(s is not None)
        if s is None:
            self.head.setText("No skills.")
            self.text.clear()
            return
        self.head.setText(f"<b>/{s['name']}</b> · {'kit skill' if s['builtin'] else 'your skill'}"
                          f"{'' if s['on'] else ' · switched off'}<br>{s['description']}")
        self.text.setPlainText(s["path"].read_text())
        self.delb.setVisible(not s["builtin"])

    def ticked(self, it: QListWidgetItem) -> None:
        off = set(self.state.get("skills.off", []))
        name = it.data(Qt.UserRole)
        (off.discard if it.checkState() == Qt.Checked else off.add)(name)
        self.state["skills.off"] = sorted(off)
        self.show_one()

    def use_it(self) -> None:
        s = self.current()
        if s:
            self.use.emit(s["name"])
            self.accept()

    def edit(self) -> None:
        if self.current():
            self.text.setReadOnly(False)
            self.text.setFocus()
            self.saveb.show()

    def save(self) -> None:
        s = self.current()
        md = self.text.toPlainText()
        head, body = skills._parse(md)
        name = head.get("name") or (s["name"] if s else "")
        try:
            skills.save(name, head.get("description", ""), body)
        except ValueError as e:
            QMessageBox.warning(self, "Skill", str(e))
            return
        self.fill(select=name)

    def new(self) -> None:
        name, ok = QInputDialog.getText(self, "New skill", "A short name with dashes (e.g. birthday-card):")
        if not ok or not name.strip():
            return
        try:
            f = skills.save(name, "One line: what this skill is for, and when to use it.",
                            skills.TEMPLATE.split("---", 2)[2].format(title=name.strip()))
        except ValueError as e:
            QMessageBox.warning(self, "Skill", str(e))
            return
        self.fill(select=f.parent.name)
        self.edit()

    def delete(self) -> None:
        s = self.current()
        if s and not s["builtin"] and QMessageBox.question(self, "Delete", f"Delete your skill {s['name']}?") \
                == QMessageBox.Yes:
            skills.delete(s["name"])
            self.fill()
