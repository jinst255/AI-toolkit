"""Program parts (Windows): what setup.sh fetches on Linux, the installed kit gets from here, with a click.
The work is done by tools/build_windows.py: pinned versions, each checked. The window itself needs none of them."""
from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QVBoxLayout

from . import DATA, KIT, plat
from .panels.base import Worker
from .sandbox import kit_python

NEEDED = "chat"                                  # without this one nothing works


def builder():
    """tools/build_windows.py as a module: its list of parts, and which are here."""
    spec = importlib.util.spec_from_file_location("aikit_build_windows", KIT / "tools" / "build_windows.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def missing_core() -> bool:
    """A kit that was just installed: not even the chat engine is here."""
    return plat.WINDOWS and not (DATA / "engines" / "llama.cpp").is_dir()


class PartsDialog(QDialog):
    changed = Signal()

    def __init__(self, win) -> None:
        super().__init__(win)
        self.win, self.worker, self.proc = win, None, None
        self.B = builder()
        self.setWindowTitle("Program parts")
        self.setModal(False)
        self.resize(620, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)
        self.head = QLabel()
        self.head.setObjectName("helpTitle")
        self.head.setWordWrap(True)
        self.about = QLabel()
        self.about.setWordWrap(True)
        lay.addWidget(self.head)
        lay.addWidget(self.about)
        box = QFrame()
        self.grid = QGridLayout(box)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setColumnStretch(0, 1)
        self.grid.setHorizontalSpacing(18)
        lay.addWidget(box)
        self.rows: dict[str, tuple] = {}
        for i, (p, (what, gb, _m)) in enumerate(self.B.PARTS.items()):
            c, size, st = QCheckBox(what), QLabel(f"{gb:.1f} GB"), QLabel()
            size.setObjectName("note")
            size.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            st.setObjectName("note")
            c.toggled.connect(lambda _on: self.sums())
            for k, x in enumerate((c, size, st)):
                self.grid.addWidget(x, i, k)
            self.rows[p] = (c, st)
        lay.addStretch(1)
        self.line = QLabel()
        self.line.setObjectName("note")
        self.line.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setObjectName("thinBar")
        self.bar.setRange(0, 0)
        self.bar.hide()
        lay.addWidget(self.bar)
        lay.addWidget(self.line)
        row = QHBoxLayout()
        self.sum = QLabel()
        self.sum.setObjectName("note")
        self.close_b = QPushButton("Close")
        self.close_b.clicked.connect(self.close)
        self.stop_b = QPushButton("Stop")
        self.stop_b.clicked.connect(self.stop)
        self.go_b = QPushButton("Get them")
        self.go_b.setProperty("primary", True)
        self.go_b.setDefault(True)
        self.go_b.clicked.connect(self.go)
        row.addWidget(self.sum, 1)
        for b in (self.close_b, self.stop_b, self.go_b):
            row.addWidget(b)
        lay.addLayout(row)
        self.stop_b.hide()
        self.look(first=True)

    # ------------------------------------------------------------------ what is shown
    def look(self, first: bool = False) -> None:
        """Which parts are here. At first everything this PC can use is ticked."""
        b = self.B.Build(DATA)
        useful = b.useful()
        here = {p: b.installed(p) for p in self.rows}
        for p, (c, st) in self.rows.items():
            st.setText({"ok": "✓ here", "old": "newer one ready"}.get(here[p], "" if p in useful else "not for this PC's cards"))
            c.setEnabled(here[p] != "ok" and self.worker is None)
            if first or here[p] == "ok":
                c.setChecked(here[p] == "ok" or p in useful)
        if not here[NEEDED]:
            self.head.setText("Welcome! First, the program parts")
            self.about.setText("The AI Kit runs everything on this computer, so it needs its engines here. They come from their makers' own pages, "
                               "in versions that were tested together, and each file is checked. No administrator rights, nothing is changed in Windows. "
                               "Untick what you do not want: you can get it later under Downloads → Program parts.")
        else:
            self.head.setText("Program parts")
            self.about.setText(f"The engines and tools behind the kit's pages. They are in {DATA}, apart from the program.")
        self.sums()

    def wanted(self) -> list[str]:
        return [p for p, (c, _st) in self.rows.items() if c.isChecked() and (c.isEnabled() or self.worker is not None) and self.B.Build.installed(self._b(), p) != "ok"]

    def _b(self):
        if not hasattr(self, "_build"):
            self._build = self.B.Build(DATA)
        return self._build

    def sums(self) -> None:
        if self.worker is not None:
            return
        need = self.wanted()
        gb = sum(self.B.PARTS[p][1] for p in need)
        DATA.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(DATA).free / 2**30
        self.sum.setText(f"{gb:.1f} GB to get · {free:.0f} GB free on {DATA.drive or DATA}" if need else "Everything ticked is here.")
        self.go_b.setEnabled(bool(need))

    # ------------------------------------------------------------------ getting them
    def go(self) -> None:
        need = self.wanted()
        if why := self.win.busy_with():
            QMessageBox.information(self, "Not now", f"{why} Wait for it or stop it, then get the parts.")
            return
        cmd = [str(kit_python()), "-X", "utf8", "-u", str(KIT / "tools" / "build_windows.py"), "--data", str(DATA), *need]
        self.failed = ""

        def work(emit, w) -> None:
            p = self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                                             errors="replace", start_new_session=True)
            tail, last = [], 0.0
            for ln in p.stdout:
                ln = re.sub(r"\x1b\[[0-9;]*m", "", ln).rstrip()
                if not ln.strip():
                    continue
                tail = (tail + [ln.strip()])[-6:]
                if ln.startswith("== "):
                    emit("part", ln[3:])
                elif time.time() - last > 0.1:
                    last = time.time()
                    emit("line", ln.strip()[:150])
            if p.wait() and not w.cancelled:
                raise RuntimeError("\n".join(tail))
        self.worker = Worker(work)
        self.worker.event.connect(self.event_)
        self.head.setText("Getting the program parts…")
        self.about.setText("This takes a while: about 20 minutes on a fast connection for everything. You can use the rest of the window meanwhile. "
                           "If it is stopped, what is complete stays, and it goes on from there.")
        self.bar.show()
        self.stop_b.show()
        self.go_b.hide()
        self.close_b.setText("Hide")
        for c, _st in self.rows.values():
            c.setEnabled(False)
        self.worker.start()

    def event_(self, kind: str, v) -> None:
        if kind == "part":
            self.sum.setText(str(v))
            self.look_here()
        elif kind == "line":
            self.line.setText(str(v))
        elif kind == "error":
            self.failed = str(v)
        elif kind == "finished":
            stopped = self.worker is not None and self.worker.cancelled
            self.worker = self.proc = None
            self.bar.hide()
            self.stop_b.hide()
            self.go_b.show()
            self.close_b.setText("Close")
            self.look()
            if self.failed:
                self.head.setText("That did not work")
                self.about.setText("What was complete is kept. Try again: it goes on from there.")
                self.line.setText(self.failed)
                self.show()
            elif stopped:
                self.head.setText("Stopped")
                self.line.setText("")
            else:
                self.head.setText("All parts are here ✓")
                self.about.setText("Next: a chat model. Downloads marks the one that suits this PC with ★.")
                self.line.setText("")
            self.changed.emit()

    def look_here(self) -> None:
        for p, (_c, st) in self.rows.items():
            if self._b().installed(p) == "ok":
                st.setText("✓ here")

    def stop(self) -> None:
        if self.worker is not None and self.proc is not None:
            self.worker.cancelled = True
            try:
                plat.stop_group(self.proc)
            except ProcessLookupError:
                pass

    def running(self) -> bool:
        return self.worker is not None
