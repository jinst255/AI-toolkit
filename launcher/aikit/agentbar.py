"""The Agent's part of the side bar: which tools it may use (all this PC can run are ticked to start with), and how it works.

The ticks can change at any time, also while a task runs: the agent reads them before every step.
None ticked = a plain chat."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import hw, icons, theme
from .agent import tools as T
from .chrome_ui import ChromeButton
from .sandbox import HIDDEN

NEEDS = {"research": "internet", "browse": "internet", "commands": "commands"}
BLOCKED = {"internet": "Internet is blocked", "commands": "Run commands is blocked"}


def too_big() -> set[str]:
    """Tools a PC without a graphics card and with little memory cannot use anyway: unticked at first, because the model reads every tool's
    description, and on a processor that takes minutes."""
    m = hw.machine()
    return {"pictures", "video", "music"} if not m.gpus and m.ram_total_gb < 24 else set()


class AgentTools(QWidget):
    changed = Signal()

    def __init__(self, state: dict, switches, own=None) -> None:
        super().__init__()
        self.state, self.switches = state, switches
        saved = state.get("agent.tools")
        boxes = {g for g, *_ in T.GROUP_INFO}            # the groups with a tick box (memory has none)
        self.on: set[str] = set(saved) & boxes if isinstance(saved, list) else boxes - too_big()
        known = state.get("agent.tools_known", ["pictures", "video", "music", "voice", "research", "browse", "files",
                                                "commands"])
        self.on |= boxes - set(known)                  # tools added in an update start ticked
        state["agent.tools_known"] = sorted(boxes)
        self.undo: list[set[str]] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 0, 0)
        lay.setSpacing(2)
        head = QHBoxLayout()
        sec = QLabel("IT MAY USE")
        sec.setObjectName("section")
        sec.setToolTip("Untick a tool and the Agent will not use it (also in the middle of a job).\n"
                       "Untick all for a plain chat.")
        head.addWidget(sec)
        head.addStretch(1)
        for text, on, tip in (("All", True, "Tick every tool."), ("None", False, "Untick every tool: a plain chat.")):
            b = QPushButton(text)
            b.setObjectName("smallButton")
            b.setToolTip(tip + " Ctrl+Z undoes it.")
            b.clicked.connect(lambda _=False, on=on: self.set_all(on))
            head.addWidget(b)
        lay.addLayout(head)
        grid = QGridLayout()
        grid.setContentsMargins(6, 0, 0, 0)
        grid.setVerticalSpacing(2)
        self.boxes: dict[str, QCheckBox] = {}
        self.marks: dict[str, QLabel] = {}
        for row, (g, _icon, title, tip) in enumerate(T.GROUP_INFO):
            cb = QCheckBox(title)
            icons.put_tool(cb, g)
            cb.setToolTip(tip)
            cb.setChecked(g in self.on)
            cb.toggled.connect(lambda on, g=g: self._toggled(g, on))
            mark = QLabel()
            mark.setObjectName("note")
            grid.addWidget(cb, row, 0)
            grid.addWidget(mark, row, 1, Qt.AlignRight)
            self.boxes[g], self.marks[g] = cb, mark
        lay.addLayout(grid)
        self.ask_first = QCheckBox("Ask me questions first")
        self.ask_first.setToolTip("Before a big job, the Agent asks up to three short questions when something "
                                  "important is unclear. Answer, then leave it to work.\nOff: it decides by itself "
                                  "and notes what it assumed.")
        self.ask_first.setChecked(state.get("agent.ask_first", False))
        self.ask_first.toggled.connect(lambda on: state.__setitem__("agent.ask_first", on))
        lay.addSpacing(4)
        lay.addWidget(self.ask_first)
        self.hidden = QCheckBox("Browse hidden (headless)")
        self.hidden.setToolTip("Off: when the Agent uses websites you can watch its browser window.\nOn: it works without a window. Some "
                               "sites refuse a hidden browser: for those the window appears.\nYou can change it in the middle of a job.")
        self.hidden.setChecked(switches.get(HIDDEN))
        self.hidden.clicked.connect(lambda on: switches.set(HIDDEN, on))
        lay.addWidget(self.hidden)
        if own is not None:
            self.chrome = ChromeButton(own)
            self.chrome.setObjectName("smallButton")
            lay.addWidget(self.chrome)
        switches.listeners.append(lambda *_: self.refresh())
        self.refresh()

    def groups(self) -> set[str]:
        """Safe to call from the task's thread (a plain set, not the widgets)."""
        return set(self.on)

    def _toggled(self, g: str, on: bool) -> None:
        (self.on.add if on else self.on.discard)(g)
        self.state["agent.tools"] = sorted(self.on)
        self.refresh()
        self.changed.emit()

    def set_all(self, on: bool) -> None:
        self.undo.append(set(self.on))
        for cb in self.boxes.values():
            cb.setChecked(on)

    def undo_last(self) -> bool:
        """Ctrl+Z after All / None: the ticks as they were."""
        if not self.undo:
            return False
        was = self.undo.pop()
        for g, cb in self.boxes.items():
            cb.setChecked(g in was)
        return True

    def refresh(self) -> None:
        """Mark the ticked tools a permission (bottom of the side bar) keeps from working."""
        self.hidden.setChecked(self.switches.get(HIDDEN))
        for g, mark in self.marks.items():
            need = NEEDS.get(g)
            blocked = need and not self.switches.get(need) and g in self.on
            mark.setPixmap(icons.pixmap("lock", theme.C["danger"], 13)) if blocked else mark.clear()
            mark.setToolTip(f"Ticked, but {BLOCKED[need]} (Permissions, bottom of the side bar), so the Agent "
                            "cannot use it right now."
                            if blocked else "")
