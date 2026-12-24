"""Research: ask a question; it searches the web in rounds, reads pages one at a time with a model that has
no tools (so a page cannot take control of anything), searches again for what is still missing, and writes an
answer with numbered sources. The pages it reads are listed live on the right."""
from __future__ import annotations

import re
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtWidgets import (QApplication, QButtonGroup, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from .. import OUTPUTS, desk, icons
from ..widgets import RoundedView, Splitter
from .base import Panel, Worker, markdown, saved_link, show_link, stamp

STATE_ICON = {"reading": "⏳", "used": "✅", "snippet": "✅", "nothing": "▫️", "blocked": "🚫", "ignored": "⚠️",
              "spare": "·"}
STATE_TIP = {"reading": "Being read now.", "used": "Read: it had useful facts.",
             "snippet": "The site shows readers like this a robot check; its search summary had useful facts.",
             "nothing": "Read: nothing useful for this question.", "blocked": "Could not be read (blocked).",
             "ignored": "Ignored: it tried to give the AI instructions.",
             "spare": "Not needed so far (enough other pages were read)."}
DEPTHS = [("quick", "Quick", "One round of searching, about 4 pages. A minute or two."),
          ("standard", "Standard", "Up to 3 rounds: it searches again for what is still missing. About 14 pages."),
          ("deep", "Deep", "Up to 6 rounds and 32 pages, for hard or detailed questions. Can take 10+ minutes.")]


FIRST = ("What do you want to find out? Be specific, e.g. \"the cheapest fully working 16 GB graphics card on eBay right now: "
         "top 3 with price and link\"")


class Question(QPlainTextEdit):
    """Enter asks, Shift+Enter makes a new line."""

    def __init__(self, panel) -> None:
        super().__init__()
        self.panel = panel

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not e.modifiers() & Qt.ShiftModifier:
            self.panel.run()
            return
        super().keyPressEvent(e)


class ResearchPanel(Panel):
    def __init__(self, win, mode: dict) -> None:
        super().__init__(win, mode)
        self.q = Question(self)
        self.q.setFixedHeight(72)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.newb = icons.put(QPushButton("New"), "plus")
        self.newb.setToolTip("Start on another subject: forget this question, its pages and the follow-ups.")
        row.addWidget(self.newb)
        self.depth = QButtonGroup(self)
        self.depth.setExclusive(True)
        row.addWidget(QLabel("Depth"))
        for i, (key, title, tip) in enumerate(DEPTHS):
            b = QPushButton(title)
            b.setCheckable(True)
            b.setObjectName("segment")
            b.setToolTip(tip)
            self.depth.addButton(b, i)
            row.addWidget(b)
        want = win.state.get("research.depth", "standard")
        self.depth.button(next((i for i, d in enumerate(DEPTHS) if d[0] == want), 1)).setChecked(True)
        self.depth.idClicked.connect(lambda i: win.state.__setitem__("research.depth", DEPTHS[i][0]))
        row.addSpacing(10)
        self.go = QPushButton("Research")
        self.go.setProperty("primary", True)
        self.go.setMinimumWidth(120)
        self.go.setToolTip("Start (Enter).")
        self.stopb = QPushButton("Stop and answer")
        self.stopb.setToolTip("Stop searching and write the answer from what was read so far (Esc).")
        row.addWidget(self.go)
        row.addWidget(self.stopb)
        self.log = QLabel()
        self.log.setObjectName("note")
        self.log.setWordWrap(True)
        row.addWidget(self.log, 1)
        # the answer | the pages read
        self.view = RoundedView()
        self.view.setOpenExternalLinks(True)
        self.view.setPlaceholderText("The answer appears here, with its sources.")
        self.pages = QListWidget()
        self.pages.setToolTip("Every page it looked at. Double-click to open one in your browser.")
        self.pages.itemDoubleClicked.connect(lambda it: desk.open_path(it.data(Qt.UserRole)))
        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        self.pages_title = QLabel("Pages")
        self.pages_title.setObjectName("section")
        sl.addWidget(self.pages_title)
        sl.addWidget(self.pages, 1)
        self.split = Splitter(Qt.Horizontal, win.state, "research", default=[None, 300], grow=0).add(self.view, side)
        out = QHBoxLayout()
        self.copyb = QPushButton("Copy answer")
        self.saveb = QPushButton("Save as file")
        self.copyb.setToolTip("Copy the answer with its sources.")
        self.saveb.setToolTip("Save the questions, answers and sources as a Markdown file in My files → research.")
        self.agentb = QPushButton("Continue with the Agent →")
        self.agentb.setToolTip("Give the question and this answer to the Agent, to go further (write a report, "
                               "make a comparison table, …).")
        self.note = QLabel()
        self.note.setObjectName("note")
        self.note.linkActivated.connect(show_link)
        for b in (self.copyb, self.saveb, self.agentb):
            out.addWidget(b)
        out.addWidget(self.note, 1)
        self.lay.setSpacing(8)
        self.lay.addWidget(self.q)
        self.lay.addLayout(row)
        self.lay.addWidget(self.split, 1)
        self.lay.addLayout(out)
        self.go.clicked.connect(self.run)
        self.stopb.clicked.connect(self.cancel)
        self.newb.clicked.connect(self.new)
        self.copyb.clicked.connect(lambda: (QApplication.clipboard().setText(self.answer), self.note.setText("Copied.")))
        self.saveb.clicked.connect(self.save)
        self.agentb.clicked.connect(self.to_agent)
        self.worker, self.answer, self.question = None, "", ""
        self.thread: list[tuple[str, str]] = []       # questions and answers since New
        self.memory: dict = {}                        # what the research knows so far, for follow-ups
        self.items: dict[str, QListWidgetItem] = {}
        self.set_busy(False)

    def set_busy(self, busy: bool) -> None:
        self.go.setVisible(not busy)
        self.stopb.setVisible(busy)
        for b in (self.copyb, self.saveb, self.agentb):
            b.setEnabled(not busy and bool(self.answer))
        for b in self.depth.buttons():
            b.setEnabled(not busy)
        self.newb.setEnabled(not busy and bool(self.thread))
        self.go.setText("Ask" if self.thread else "Research")
        self.q.setPlaceholderText("Ask a follow-up (\"and which of those is the quietest?\"), or press New for another subject."
                                  if self.thread else FIRST)

    def new(self) -> None:
        if self.worker:
            return
        self.thread, self.memory, self.answer, self.question = [], {}, "", ""
        self.view.clear()
        self.pages.clear()
        self.items.clear()
        self.pages_title.setText("Pages")
        self.note.clear()
        self.log.clear()
        self.set_busy(False)
        self.q.setFocus()

    def text(self) -> str:
        """The questions and answers as Markdown, the last one at the end."""
        if len(self.thread) == 1:
            return self.thread[0][1]
        return "\n\n---\n\n".join(f"### {q}\n\n{a}" for q, a in self.thread)

    def cancel(self) -> None:
        if self.worker:
            self.worker.cancelled = True
            self.log.setText("Stopping: writing the answer from what was read…")

    def primary(self) -> None:
        self.run()

    def run(self) -> None:
        from .. import research
        q = self.q.toPlainText().strip()
        if not q or self.worker:
            return
        if not self.win.runtime.switches.get("internet"):
            if QMessageBox.question(self, "Internet is blocked", "Research needs the web. Allow the Internet "
                                    "permission now?") != QMessageBox.Yes:
                return
            self.win.set_permission("internet", True)
        if not self.ready(self.run):
            self.log.setText("Loading the model first; the research starts by itself when it is ready.")
            return
        s = self.win.current_settings()
        depth = DEPTHS[self.depth.checkedId()][0]
        self.note.clear()
        self.answer, self.question = "", q
        if not self.thread:
            self.view.clear()
            self.pages.clear()
            self.items.clear()
        self.q.clear()
        self.view.setMarkdown(markdown((self.text() + "\n\n---\n\n" if self.thread else "") + f"### {q}\n\n*Researching…*"))
        self.view.moveCursor(QTextCursor.End)
        memory = self.memory
        self.t0 = time.time()
        rt = self.win.runtime

        def work(emit, w):
            rt.start_searxng(lambda line: emit("step", line))
            research.run(q, depth, s["thinking"], emit, w, rt.page_reader(), memory)

        self.worker = Worker(work)
        self.worker.event.connect(self._event)
        self.set_busy(True)
        self.log.setText("Starting…")
        self.worker.start()

    def _event(self, kind, v) -> None:
        secs = int(time.time() - self.t0)
        if kind == "step":
            v = re.sub(r"[\s·:(]*\d+(\.\d+)?\s*s\)?\s*$", "", str(v))      # one clock: ours
            self.log.setText(f"{v} · {secs} s")
        elif kind == "source":
            it = self.items.get(v["url"])
            if it is None:
                it = QListWidgetItem()
                it.setData(Qt.UserRole, v["url"])
                self.pages.addItem(it)
                self.items[v["url"]] = it
            it.setText(f"{STATE_ICON.get(v['state'], '·')}  {v['title']}")
            it.setToolTip(f"{v['title']}\n{v['url']}\n\n{STATE_TIP.get(v['state'], '')}")
            used = sum(1 for x in self.items.values() if x.text().startswith("✅"))
            self.pages_title.setText(f"Pages · {len(self.items)} looked at · {used} used")
            self.pages.scrollToBottom()
        elif kind == "answer":
            self.answer = v
            before = self.text() if self.thread else ""
            self.thread.append((self.question, v))
            self.view.setMarkdown(markdown(self.text()))
            self.view.moveCursor(QTextCursor.Start)
            if before:                                 # a follow-up: its question at the top of the view
                self.view.moveCursor(QTextCursor.End)
                self.view.find(self.question[:60], QTextDocument.FindBackward)
                c = self.view.textCursor()
                c.setPosition(c.selectionStart())
                self.view.setTextCursor(c)
                self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().value() + self.view.cursorRect().top() - 8)
        elif kind == "error":
            self.log.setText(f"<span style='color:#c0392b'>Error: {v}</span>")
            self._err = True
            if not self.q.toPlainText().strip():
                self.q.setPlainText(self.question)     # (to ask it again)
            self.view.setMarkdown(markdown(self.text())) if self.thread else self.view.clear()
        elif kind == "finished":
            self.worker = None
            self.set_busy(False)
            if not getattr(self, "_err", False):
                m, s = divmod(secs, 60)
                self.log.setText(f"✅ Done in {m} min {s} s" if m else f"✅ Done in {s} s")
            self._err = False
            if self.answer:
                self.win.finished_job("Research done", self.question, secs)

    def save(self) -> None:
        out = OUTPUTS / "research"
        out.mkdir(parents=True, exist_ok=True)
        f = out / f"research-{stamp()}.md"
        f.write_text(f"# {self.thread[0][0]}\n\n{self.text()}\n")
        self.note.setText(saved_link(f))

    def to_agent(self) -> None:
        chat = self.win.panels["chat"]
        chat.input.setPlainText(f"I researched: {self.question}\n\nThe answer I got:\n\n{self.answer}\n\n"
                                "Now: ")
        self.win.select_mode("chat", came_from="research")
        chat.input.setFocus()
        chat.input.moveCursor(QTextCursor.End)

    def draft(self) -> dict:
        return {"q": self.q.toPlainText()}

    def restore(self, d: dict) -> None:
        self.q.setPlainText(d.get("q", ""))
