"""The launcher's real window for tests: scratch settings and chats, no windows on the screen, no questions."""
from env import SCRATCH  # first: scratch state and other ports
import sys
import time

from PySide6.QtCore import Qt  # noqa: F401
from PySide6.QtWidgets import QApplication, QMessageBox

from aikit import app as A
from aikit import bench, custom_models, downloads_ui, fit, runtime, theme, update, workflows
from aikit.panels import chat as C

A.STATE, A.CLOSING = SCRATCH / "launcher-state.json", SCRATCH / "closing"
C.PAST, C.CHAT_FILE = SCRATCH / "chats", SCRATCH / "chat-history.json"
C.PAST.mkdir()
bench.RUNS, bench.REPORTS, fit.LOCAL = SCRATCH / "runs", SCRATCH / "reports", SCRATCH / "measured.json"
update.DIR = SCRATCH / "update"
downloads_ui.PENDING = SCRATCH / "downloads.json"
custom_models.FILE, workflows.HOME = SCRATCH / "custom-models.json", SCRATCH / "workflows"
A.should_show = lambda: False                  # no tour
dialogs: list[str] = []
answer = {"yes": True}


def _ask(_p, title, *_a, **_k):
    dialogs.append(title)
    return QMessageBox.Yes if answer["yes"] else QMessageBox.No


QMessageBox.question = staticmethod(_ask)
QMessageBox.information = staticmethod(_ask)
QMessageBox.warning = staticmethod(_ask)
qa = QApplication.instance() or QApplication(sys.argv[:1])
theme.apply(False)


def pump(s: float = 0.1, until=None) -> bool:
    t = time.time()
    while time.time() - t < s:
        qa.processEvents()
        if until and until():
            return True
        time.sleep(0.005)
    return bool(until and until())


def window():
    w = A.Main()
    w.resize(1240, 900)
    w.show()
    pump(0.3)
    return w


__all__ = ["A", "C", "Qt", "QApplication", "QMessageBox", "answer", "bench", "dialogs", "fit", "pump", "qa", "runtime", "theme", "update",
           "window"]
