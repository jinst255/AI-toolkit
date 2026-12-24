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
        self.setMenu(menu)
        win.agent_mode_buttons.append(self)
        self.refresh()

    def refresh(self) -> None:
        mode = now(self.win.state)
        _i, icon, title, tip = next(x for x in modes.INFO if x[0] == mode)
        self.setText(title)
        icons.put(self, icon, "accent")
        self.acts[mode].setChecked(True)
        self.setToolTip((CODE_TIPS[mode] + "\nUsed the next time you open OpenCode." if self.code else
                         f"{title}: {tip}\nShift+Tab in the typing box changes it, also while it works.\n"
                         "Auto = works alone · Manual = asks you first · Plan = shows a plan first"))
