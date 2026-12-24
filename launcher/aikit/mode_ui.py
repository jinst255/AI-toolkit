"""The Auto / Manual / Plan button (agent/modes.py), beside the message box and on the Code page. One choice for the window:
every button follows it, and so does a job that is running."""
from __future__ import annotations

from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QMenu, QToolButton

from . import icons
from .agent import modes

CODE_TIPS = {modes.AUTO: "OpenCode edits files and runs commands in the project folder without asking.",
             modes.MANUAL: "OpenCode asks before each edit and each command.",
             modes.PLAN: "OpenCode starts in its Plan agent: it reads and plans. Press Tab in OpenCode to let it build."}


def now(state: dict) -> str:
    m = state.get("agent.mode")
    return m if m in modes.TEXT else modes.AUTO


class AgentModeButton(QToolButton):
    def __init__(self, win, code: bool = False) -> None:
        super().__init__()
        self.win, self.code = win, code
        self.setObjectName("menuButton")
        self.setPopupMode(QToolButton.InstantPopup)
        self.setAccessibleName("Mode")
        menu = QMenu(self)
        menu.setToolTipsVisible(True)
        group = QActionGroup(menu)
        self.acts = {}
        for i, icon, title, tip in modes.INFO:
            tip = CODE_TIPS[i] if code else tip
            a = icons.put(menu.addAction(f"{title}:  {tip}"), icon)
            a.setCheckable(True)
            group.addAction(a)
            a.triggered.connect(lambda _=False, i=i: self.win.set_agent_mode(i))
            self.acts[i] = a
        self.first, self.short = None, False              # short: only the mode's name
        if not code:                                  # (OpenCode has no such thing)
            menu.addSeparator()
            self.first = icons.put(menu.addAction("Ask me questions first:  up to three short ones before a big job, when something important is unclear"),
                                   "message-circle-question-mark")
            self.first.setCheckable(True)
            self.first.toggled.connect(self._ask_first)
        self.setMenu(menu)
        win.agent_mode_buttons.append(self)
        self.refresh()

    def _ask_first(self, on: bool) -> None:
        self.win.state["agent.ask_first"] = on
        self.refresh()

    def refresh(self) -> None:
        mode = now(self.win.state)
        asks = self.first is not None and bool(self.win.state.get("agent.ask_first", False))
        if self.first is not None:
            self.first.blockSignals(True)
            self.first.setChecked(asks)
            self.first.blockSignals(False)
        _i, icon, title, tip = next(x for x in modes.INFO if x[0] == mode)
        self.setText(title + (" · asks first" if asks and not self.short else ""))
        icons.put(self, icon, "accent")
        self.acts[mode].setChecked(True)
        self.setToolTip((CODE_TIPS[mode] + "\nUsed the next time you open OpenCode." if self.code else
                         f"{title}: {tip}\nShift+Tab in the typing box changes it, also while it works.\n"
                         "Auto = works alone · Manual = asks before each change · Plan = shows a plan first"
                         + ("\nBefore a big job it asks up to three short questions." if asks else "")))
