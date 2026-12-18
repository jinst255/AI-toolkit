"""The "Benchmark this PC" window: choose Quick or Full, watch each test, then plain advice with buttons (bench.py)."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton,
                               QRadioButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from . import bench, desk, theme
from .panels.base import Worker
from .widgets import Elided

PILL = {4: ("on", "Great"), 3: ("on", "Good"), 2: ("warn", "Usable"), 1: ("warn", "Weak"), 0: ("danger", "Problem")}


def label(text: str, name: str = "", wrap: bool = True) -> QLabel:
    w = QLabel(text)
    w.setWordWrap(wrap)
    if name:
        w.setObjectName(name)
    return w


class Pill(QLabel):
    """Great / Good / Usable / Slow / Problem, in words and colour."""

    def __init__(self, rating: int | None) -> None:
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setFixedWidth(74)
        key, text = PILL.get(rating, ("muted", "Skipped"))
        c = theme.C[key]
        self.setText(text)
        self.setStyleSheet(f"color: {c}; border: 1px solid {c}; border-radius: 9px; padding: 1px 4px; font-size: 11px; font-weight: 600;")


class Rows(QWidget):
    """The tests, under their headings; each line fills in when its test is done."""

    def __init__(self, tests: list[tuple[str, str, str]]) -> None:
        """tests: (id, group, title)"""
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(4, 0, 4, 8)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(7)
        self.grid.setColumnStretch(3, 1)
        self.at: dict[str, int] = {}
        self.marks: dict[str, QLabel] = {}
        r = 0
        for gid, title in bench.GROUPS:
            rows = [t for t in tests if t[1] == gid]
            if not rows:
                continue
            h = label(title.upper(), "section", False)
            self.grid.addWidget(h, r, 0, 1, 4)
            r += 1
            for tid, _g, name in rows:
                n = label(name)
                n.setFixedWidth(210)
                mark = label("", "note", False)
                mark.setAlignment(Qt.AlignCenter)
                mark.setFixedWidth(74)
                self.grid.addWidget(mark, r, 0, Qt.AlignTop)
                self.grid.addWidget(n, r, 1, Qt.AlignTop)
                self.at[tid], self.marks[tid] = r, mark
                r += 1

    def start(self, tid: str) -> QWidget | None:
        m = self.marks.get(tid)
        if m:
            m.setText("testing…")
            m.setStyleSheet(f"color: {theme.C['accent']}; font-weight: 600;")
        return m

    def fill(self, res: dict) -> QWidget | None:
        r = self.at.get(res["id"])
        if r is None:
            return None
        self.marks.pop(res["id"]).deleteLater()
        pill = Pill(res["rating"])
        self.grid.addWidget(pill, r, 0, Qt.AlignTop)
        if res["value"]:
            v = label(res["value"])
            v.setStyleSheet("font-weight: 700;")
            v.setFixedWidth(150)
            self.grid.addWidget(v, r, 2, Qt.AlignTop)
        m = label(res["means"], "note")
        m.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.grid.addWidget(m, r, 3, Qt.AlignTop)
        tip = memory_tip(res)
        if tip:
            for w in (pill, m):
                w.setToolTip(tip)
        return m


def memory_tip(res: dict) -> str:
    if res["group"] in ("pc", "web", "documents") or res["id"] in ("listen.hear", "chat.load"):
        return ""
    n = res.get("numbers", {})
    bits = []
    if n.get("vram_gb", 0) >= 0.3:
        bits.append(f"{n['vram_gb']:.1f} GB on the graphics cards")
    if n.get("ram_gb", 0) >= 0.5:
        bits.append(f"{n['ram_gb']:.1f} GB of RAM")
    if n.get("temp"):
        bits.append(f"hottest card {n['temp']} °C")
    return ("Most used during this test: " + ", ".join(bits) + ".") if bits else ""


class BenchmarkDialog(QDialog):
    def __init__(self, win) -> None:
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Benchmark this PC")
        self.setWindowModality(Qt.WindowModal)          # nothing else may load a model meanwhile
        self.resize(min(900, win.width() - 40), min(760, max(520, win.height() - 40)))
        self.worker: Worker | None = None
        self.b: bench.Bench | None = None
        self.rep: dict | None = None
        self.t0 = 0.0
        self.done_ids: list[str] = []
        self.timer = QTimer(self, interval=1000, timeout=self.progress)
        v = QVBoxLayout(self)
        self.pages = QStackedWidget()
        v.addWidget(self.pages, 1)
        self.pages.addWidget(self._intro())
        self.run_page = QWidget()
        rl = QVBoxLayout(self.run_page)
        rl.setContentsMargins(0, 0, 0, 0)
        self.head = label("", "modeTitle")
        self.head.setStyleSheet("font-size: 17px; font-weight: 700;")
        rl.addWidget(self.head)
        self.bar = QProgressBar()
        self.bar.setObjectName("thinBar")
        self.bar.setRange(0, 1000)
        rl.addWidget(self.bar)
        line = QHBoxLayout()
        self.now = Elided()
        self.now.setObjectName("note")
        self.left = label("", "note", False)
        line.addWidget(self.now, 1)
        line.addWidget(self.left)
        self.line = QWidget()
        self.line.setLayout(line)
        line.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.line)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        rl.addWidget(self.scroll, 1)
        self.pages.addWidget(self.run_page)
        row = QHBoxLayout()
        self.files_b = QPushButton("Report and samples")
        self.files_b.setToolTip("Open the folder with the written report and the picture, song and speech the benchmark made.")
        self.files_b.clicked.connect(lambda: desk.open_path(Path(self.rep["folder"])))
        self.copy_b = QPushButton("Copy")
        self.copy_b.setToolTip("Copy the report as text, for example for a feedback message. It holds only your hardware and the results.")
        self.copy_b.clicked.connect(self.copy)
        self.again_b = QPushButton("Run again…")
        self.again_b.clicked.connect(self.again)
        self.stop_b = QPushButton("Cancel")
        self.stop_b.clicked.connect(self.reject)
        self.go_b = QPushButton("Start")
        self.go_b.setProperty("primary", True)
        self.go_b.setDefault(True)
        self.go_b.clicked.connect(self.start)
        for w in (self.files_b, self.copy_b, self.again_b):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(self.stop_b)
        row.addWidget(self.go_b)
        v.addLayout(row)
        self.buttons("intro")

    def buttons(self, where: str) -> None:
        for w in (self.files_b, self.copy_b, self.again_b):
            w.setVisible(where == "report")
        self.go_b.setVisible(where == "intro")
        self.stop_b.setText({"intro": "Close", "running": "Stop", "report": "Close"}[where])
        self.stop_b.setEnabled(True)

    # ------------------------------------------------------------------ choosing
    def _intro(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setSpacing(10)
        t = label("Benchmark this PC")
        t.setStyleSheet("font-size: 20px; font-weight: 700;")
        v.addWidget(t)
        v.addWidget(label("Tries each feature for real on this computer: it checks that the results are right, times them, and tells you "
                          "in plain words what this PC is good at, what holds it back and which settings suit it best. "
                          "The kit's time and memory estimates become real ones for this PC."))
        online = bool(self.win.runtime.switches.get("internet"))
        self.kinds = []
        for full, title, text in (
                (False, "Quick", "The things you use every day: the chat model, seeing pictures, making pictures and a song, voices, scans, "
                                 "app testing."),
                (True, "Full", "Quick, and also: every other downloaded chat model, each graphics card by itself, video, copying a voice, "
                               "splitting a song, a small real Agent job, a web question and the browser agent.")):
            b = bench.Bench(self.win.runtime, self.win.cat, full, settings=self.settings())
            runs = [t for t in b.tests if not t.skip]
            radio = QRadioButton(f"{title} · about {bench.seconds(max(60, round(b.total_guess() / 60) * 60))}")
            radio.setStyleSheet("font-weight: 700;")
            radio.setChecked(not full)
            v.addWidget(radio)
            skip = [t.title.lower() for t in b.tests if t.skip]
            note = label(f"{len(runs)} tests. {text}" + (f" Left out here: {', '.join(skip[:6])}." if skip else ""), "note")
            note.setContentsMargins(24, 0, 0, 6)
            v.addWidget(note)
            self.kinds.append((radio, b))
        v.addWidget(label("The loaded model and tools are stopped first. Leave the computer alone while it runs, so other programs do not "
                          "change the numbers." + ("" if online else " Internet is blocked, so the web tests are left out: switch it on "
                                                   "first if you want them."), "note"))
        last = self.kinds[0][1].last
        if last:
            box = QFrame()
            box.setObjectName("card")
            bl = QHBoxLayout(box)
            when = time.strftime("%d %b %Y", time.localtime(last["when"]))
            bl.addWidget(label(f"<b>Last benchmark, {when}</b><br>{last['headline']}"), 1)
            show = QPushButton("Show it")
            show.clicked.connect(lambda: self.show_report(last))
            bl.addWidget(show, 0, Qt.AlignVCenter)
            v.addWidget(box)
        v.addStretch(1)
        return w

    def settings(self) -> dict:
        """What the user has chosen for the chat model now."""
        st, c = self.win.state, self.win.runtime.llm.choice
        if c:
            return {"variant": c.variant["id"], "engine": c.engine, "gpus": c.gpus, "context": c.context}
        if "llm" in self.win.mode["needs"] and self.win.variant():
            s = self.win.current_settings()
            return {"variant": s["variant"]["id"], "engine": s["engine"], "gpus": s["gpus"], "context": s["context"]}
        return {"variant": st.get(f"{st.get('llm.model')}.variant"), "context": st.get("llm.context", 65536)}

    def again(self) -> None:
        old = self.pages.widget(0)
        self.pages.insertWidget(0, self._intro())
        self.pages.removeWidget(old)
        old.deleteLater()
        self.pages.setCurrentIndex(0)
        self.buttons("intro")

    # ------------------------------------------------------------------ running
    def start(self) -> None:
        why = self.win.busy_with()
        if why:
            QMessageBox.information(self, "Not now", f"{why} Wait for it or stop it, then start the benchmark.")
            return
        self.b = next(b for r, b in self.kinds if r.isChecked())
        self.b.machine = bench.hw.machine()
        self.win.benching = True
        self.t0, self.done_ids, self.rep = time.time(), [], None
        self.rows = Rows([(t.id, t.group, t.title) for t in self.b.tests])
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(self.rows)
        hl.addStretch(1)
        self.scroll.setWidget(holder)
        self.head.setText("Testing this PC…")
        self.line.show()
        self.bar.show()
        self.bar.setValue(0)
        self.pages.setCurrentIndex(1)
        self.buttons("running")
        b = self.b

        def run(emit, _w):
            from .agent.loop import keep_awake
            awake = keep_awake()
            try:
                b.run(emit)
            finally:
                if awake:
                    awake.terminate()
        self.worker = Worker(run)
        self.worker.event.connect(self.event_)
        self.worker.start()
        self.timer.start()

    def event_(self, kind: str, v) -> None:
        if kind == "start":
            self.current, self.cur_t0 = v, time.time()
            w = self.rows.start(v)
            if w:
                self.scroll.ensureWidgetVisible(w, 0, 120)
        elif kind == "step":
            self.now.setText(v)
        elif kind == "result":
            self.done_ids.append(v["id"])
            self.rows.fill(v)
        elif kind == "report":
            self.rep = v
        elif kind == "error":
            self.now.setText(str(v))
        elif kind == "finished":
            self.timer.stop()
            self.worker = None
            self.win.bench_done()
            if self.rep and self.rep["results"] and not (self.rep["cancelled"] and len(self.rep["results"]) < 3):
                self.show_report(self.rep)
            else:
                self.again()

    def progress(self) -> None:
        """The bar follows the expected time of each test; the time left is corrected by how it has gone so far."""
        todo = [t for t in self.b.tests if not t.skip]
        total = sum(t.guess for t in todo) or 1
        done = sum(t.guess for t in todo if t.id in self.done_ids)
        cur = next((t for t in todo if t.id == getattr(self, "current", "") and t.id not in self.done_ids), None)
        part = min(cur.guess * 0.95, time.time() - self.cur_t0) if cur else 0
        self.bar.setValue(int(1000 * (done + part) / total))
        spent = time.time() - self.t0
        pace = min(4.0, max(0.4, spent / max(done + part, 1))) if done > 60 else 1.0
        left = max(0, total - done - part) * pace
        self.left.setText(f"about {max(1, round(left / 60))} min left" if left > 45 else "almost done")

    def reject(self) -> None:
        if self.worker is None:
            super().reject()
            return
        if QMessageBox.question(self, "Stop the benchmark?", "Stop now? The tests that are done are kept.") == QMessageBox.Yes and self.worker:
            self.b.cancel = True
            self.stop_b.setEnabled(False)
            self.now.setText("Stopping…")

    def closeEvent(self, e) -> None:
        if self.worker is not None:
            e.ignore()
            self.reject()
        else:
            super().closeEvent(e)

    # ------------------------------------------------------------------ the report
    def show_report(self, rep: dict) -> None:
        self.rep = rep
        self.pages.setCurrentIndex(1)
        self.buttons("report")
        self.files_b.setVisible(Path(rep["folder"]).is_dir())
        self.line.hide()
        self.bar.hide()
        self.head.setText(rep["headline"])
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(8)
        m = rep["machine"]
        v.addWidget(label(" · ".join([m["cpu"], f"{m['ram_gb']} GB RAM"] + [f"{bench.short_name(g['name'])} {g['gb']:.0f} GB" for g in m["gpus"]]) +
                          f" · {'Full' if rep['full'] else 'Quick'}, {bench.seconds(rep['seconds'])}, "
                          f"{time.strftime('%d %b %Y %H:%M', time.localtime(rep['when']))}", "note"))
        if rep["advice"]:
            box = QFrame()
            box.setObjectName("card")
            g = QGridLayout(box)
            g.setColumnStretch(1, 1)
            g.setVerticalSpacing(8)
            g.addWidget(label("<b>What to do with this</b>"), 0, 0, 1, 3)
            for i, a in enumerate(rep["advice"], 1):
                icon = label({"warn": "⚠", "tip": "→", "good": "✓"}[a["level"]], wrap=False)
                icon.setStyleSheet(f"color: {theme.C[{'warn': 'warn', 'tip': 'accent', 'good': 'on'}[a['level']]]}; font-weight: 700;")
                g.addWidget(icon, i, 0, Qt.AlignTop)
                g.addWidget(label(a["text"]), i, 1, Qt.AlignTop)
                if a.get("action"):
                    b = QPushButton(a["action"]["label"])
                    b.clicked.connect(lambda _=False, act=a["action"], btn=b: self.act(act, btn))
                    g.addWidget(b, i, 2, Qt.AlignTop)
            v.addWidget(box)
        if rep["changes"]:
            v.addWidget(label("<b>Since last time:</b> " + "; ".join(rep["changes"]) + "."))
        rows = Rows([(r["id"], r["group"], r["title"]) for r in rep["results"]])
        for r in rep["results"]:
            rows.fill(r)
        v.addWidget(rows)
        v.addStretch(1)
        self.scroll.setWidget(w)
        self.scroll.verticalScrollBar().setValue(0)

    def act(self, a: dict, btn: QPushButton) -> None:
        if a["kind"] == "chat":
            self.win.use_chat_settings(a)
            btn.setText("Set ✓")
            btn.setEnabled(False)
        elif a["kind"] == "downloads":
            self.accept()
            self.win.open_downloads()
        elif a["kind"] == "feedback":
            self.copy()
            self.accept()
            self.win.show_feedback()

    def copy(self) -> None:
        QGuiApplication.clipboard().setText(bench.as_text(self.rep))
        self.copy_b.setText("Copied ✓")
        QTimer.singleShot(2000, lambda: self.copy_b.setText("Copy"))
