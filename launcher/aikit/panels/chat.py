"""The Agent page: one conversation with the local model, which uses the tools ticked in the side bar
(pictures, video, music, speech, research, browsing, files, commands) by itself until a job is done
(aikit.agent). The job is shown live (plan, steps, results) and can be stopped and resumed; messages
typed while it works reach it at its next step. Nothing ticked = a plain chat.

Everything one conversation makes lives in one folder, so "make the second picture brighter" works on
what is there. Results open in the panel on the right (results.py) to look at, play, edit and save.
Parts of them (seconds of a song, lines of a text) can be added to a message as chips (chips.py), which
are spelled out exactly for the model. A message sent while the model is still loading is shown at once
and goes out as soon as the model is ready.

One conversation is on screen (self.shown) and at most one is being worked on (self.worker.conv); they need
not be the same: History and New chat leave the work running, and a bar above the conversation leads back."""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import threading
import time
import types
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QImage, QKeySequence, QTextCursor, QTextDocument
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QMenu, QMessageBox,
                               QPlainTextEdit, QPushButton, QSizePolicy, QToolButton, QVBoxLayout,
                               QWidget)

from .. import DATA, OUTPUTS, PORTS, REAL_HOME, desk, icons, memories, peek, plat, scheduler, skills, theme
from ..agent import Agent, Task, store
from ..agent.cache import summary as cache_summary
from ..chips import Chip, ChipBar, spell_out
from ..pace import Pace
from ..mode_ui import AgentModeButton, now as mode_now
from ..snapshots import Snapshots
from ..widgets import Elided, RoundedView, Splitter
from .start import StartPage
from . import task_view as TV
from .results import ResultPane
from .base import Panel, Worker, _post, markdown, pick, saved_link, show_link, stamp

CHAT_FILE = DATA / "home" / "chat-history.json"       # the conversation on screen
PAST = DATA / "home" / "chats"                         # earlier conversations, one file each
PICTURE_FILES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
TEXT_FILES = (".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".py", ".js", ".ts", ".html", ".htm", ".css",
              ".xml", ".yaml", ".yml", ".ini", ".cfg", ".toml", ".log", ".sh", ".c", ".cpp", ".h", ".java", ".rs",
              ".go", ".rb", ".php", ".sql", ".srt", ".tex", ".rst")
MAX_FILE = 200_000                                    # characters taken from one attached file
EXAMPLES = [
    ("research", "Research", "Find the cheapest fully working graphics card with 16 GB of memory on eBay right now. "
     "List the top 3 with price, condition and link."),
    ("music", "Song + cover", "Make a 30-second lo-fi hip hop beat for studying, and a matching square cover picture."),
    ("code", "Code", "Write a Python script that renames the photos in a folder by the date they were taken. "
     "Test it on a few sample files and tell me how to run it."),
    ("video", "Video", "Make a short video of a neon city street at night in the rain, slow camera move."),
    ("image", "Picture book", "Make a 4-page picture book about a robot who learns to paint: a picture and two "
     "sentences per page, then read it aloud."),
    ("files", "Summarise", "Summarise the file I attach in 10 bullet points and list anything I need to act on."),
]


def plain(md: str) -> str:
    """Markdown answer -> plain text (for lyrics or reading aloud)."""
    t = re.sub(r"```.*?\n|```", "", md)
    t = re.sub(r"^#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"(\*\*|__|\*|_)(.+?)\1", r"\2", t)
    t = re.sub(r"^\s*[-*+]\s+", "", t, flags=re.M)
    return t.strip()


@lru_cache(maxsize=400)
def _markdown(md: str, dark: bool = False) -> str:
    """Markdown -> HTML (kept: the whole conversation is drawn again every time something changes)."""
    d = QTextDocument()
    d.setMarkdown(markdown(md))
    body = re.search(r"<body[^>]*>(.*)</body>", d.toHtml(), re.S)
    return dressed(body.group(1)) if body else html.escape(md)


MONO = "<span style=\" font-family:'monospace';\">"


def dressed(page: str) -> str:
    """Code blocks and tables in rounded boxes, code in a line on a tint (widgets.RoundedView paints them)."""
    c = theme.C
    code, grid = RoundedView.bubble(c["code"]), RoundedView.bubble(c["surface"], RoundedView.GRID)
    parts = re.split(r"((?:<pre[ >].*?</pre>\s*)+)", page, flags=re.S)
    for i, x in enumerate(parts):
        if i % 2:
            parts[i] = (f"<table width='100%' cellspacing='0' cellpadding='11' bgcolor='{code}' style='margin-top:6px;margin-bottom:8px'><tr><td>{x}</td></tr></table>")
        else:
            x = x.replace(MONO, MONO.replace("'monospace';", f"'monospace'; background-color:{RoundedView.bubble(c['code'], RoundedView.PILL)};"))
            parts[i] = re.sub(r'<table border="1" style="[^"]*"( cellspacing="\d+")? cellpadding="\d+">',
                              f"<table border='0' cellspacing='0' cellpadding='8' bgcolor='{grid}' style='margin-top:6px;margin-bottom:8px'>", x)
    return "".join(parts)


def title_of(history: list[dict]) -> str:
    first = next((m.get("show", m["content"]) for m in history if m["role"] == "user"), "")
    first = " ".join(first.split())
    return (first[:60] + "…") if len(first) > 60 else (first or "(empty)")



def projects_block(task) -> str:
    """The newest projects, for a new chat ("give me the QR code for the app" said nothing about which app)."""
    from ..agent import tools as T
    try:
        ps = T._projects(types.SimpleNamespace(task=task), "", 6)
    except Exception:  # noqa: BLE001 - a help, never a reason to fail
        return ""
    return ("Earlier projects of the user (other conversations; open_project to work on one, find_projects for more). Ignore them "
            "unless the message refers to one:\n" + "\n".join(T.project_line(p) for p in ps)) if ps else ""


def folder_overview(ws: Path, most: int = 40) -> str:
    """The top of a task folder in one line: files, and folders with how many files they hold (hidden folders
    and installed packages left out)."""
    out = []
    try:
        entries = sorted(ws.iterdir())
    except OSError:
        return "(cannot be read)"
    for e in entries:
        if e.name.startswith(".") or "cache" in e.name.lower() or e.name in ("node_modules", "__pycache__"):
            continue
        if e.is_dir():
            n = sum(len([f for f in fs if not f.startswith(".")]) for _r, _d, fs in os.walk(e))
            out.append(f"{e.name}/ ({n} files)")
        else:
            out.append(e.name)
        if len(out) >= most:
            out.append("…")
            break
    return ", ".join(out) or "nothing yet"

class Instructions(QDialog):
    def __init__(self, parent, text: str) -> None:
        super().__init__(parent)
        self.setWindowTitle("How the AI should answer")
        lay = QVBoxLayout(self)
        note = QLabel("Standing instructions, used in every chat until you change them. For example: "
                      "<i>Answer briefly. I know Python well. Use metric units.</i>")
        note.setWordWrap(True)
        self.text = QPlainTextEdit(text)
        self.text.setMinimumSize(520, 160)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(note)
        lay.addWidget(self.text)
        lay.addWidget(bb)


class ChatView(RoundedView):
    """The conversation. Pictures are drawn at exactly the size they are shown (charts stay sharp) and kept: the
    page is redrawn often while a task runs."""
    widened = Signal()                       # the column got another width: pictures are fitted again

    def __init__(self) -> None:
        super().__init__()
        self._pics: dict[str, QImage] = {}
        self._bytes = 0
        self._w = 0
        self.setObjectName("chatView")

    def column(self) -> int:
        """The width there is for a picture in an answer."""
        return max(200, int(self.viewport().width() * 0.96) - 34)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if abs(self.column() - self._w) > 24:
            self._w = self.column()
            self.widened.emit()

    def loadResource(self, kind: int, url: QUrl):
        pic = TV.picture_of(url)
        if pic:
            key = f"{url.toString()}|{theme.C['dark']}"
            img = self._pics.get(key)
            if img is None:
                path, w = pic
                dpr = self.devicePixelRatioF()
                img = TV.load_picture(path, round(w * dpr))
                if not img.isNull() and img.width() >= round(w * dpr):
                    img.setDevicePixelRatio(dpr)
                if self._bytes > 80_000_000:
                    self._pics.clear()
                    self._bytes = 0
                self._bytes += img.sizeInBytes()
                self._pics[key] = img
            return img
        return super().loadResource(kind, url)


class Conv:
    """One conversation: its messages, and what is going on in it."""

    def __init__(self, history: list[dict] | None = None, file: Path | None = None) -> None:
        self.history: list[dict] = history if history is not None else []
        self.file = file                         # where it is kept under History (None: not there yet)
        self.saved: str | None = None            # what that file holds
        self.answer, self.thinking = "", ""      # the answer being written
        self.open_thoughts: set[int] = set()
        self.notes: list[str] = []               # typed while a task runs: the task reads them at its next step
        self.compact_asked = False
        self.rewound: str | None = None          # a task just rewound: the next message goes to it
        self.editing: int | None = None          # index of the message of yours being changed in the box
        self.mem_block: str | None = None
        self.mem_ids: list = []
        self.used_tokens = 0
        self.usage_parts: list = []


def _of_conv(name: str) -> property:
    return property(lambda p: getattr(p.conv, name), lambda p, v: setattr(p.conv, name, v))


class ChatInput(QPlainTextEdit):
    """The typing box: grows with its text (up to about 10 lines); files dropped on it are attached."""

    def __init__(self, panel) -> None:
        super().__init__()
        self.panel = panel
        self.setAcceptDrops(True)
        self.setObjectName("chatInput")
        self.document().contentsChanged.connect(self._grow)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._grow()

    def _grow(self) -> None:
        lines = max(2, min(10, int(self.document().size().height())))
        h = int(lines * self.fontMetrics().lineSpacing() + 22)
        if h != self.height():
            self.setFixedHeight(h)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        QTimer.singleShot(0, self._grow)

    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls() and any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e) -> None:
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if files:
            for f in files:
                self.panel.attach(f)
            e.acceptProposedAction()
        else:
            super().dropEvent(e)


class ChatPanel(Panel):
    # the conversation being handled: the one on screen, except inside `with self.on(conv)`
    history = _of_conv("history")
    answer, thinking = _of_conv("answer"), _of_conv("thinking")
    open_thoughts, notes, rewound = _of_conv("open_thoughts"), _of_conv("notes"), _of_conv("rewound")
    editing, mem_block, mem_ids = _of_conv("editing"), _of_conv("mem_block"), _of_conv("mem_ids")
    used_tokens, usage_parts = _of_conv("used_tokens"), _of_conv("usage_parts")

    def __init__(self, win, mode: dict) -> None:
        super().__init__(win, mode)
        self.conv = self.shown = Conv()
        self.view = ChatView()
        self.view.setOpenLinks(False)              # links are handled here: web links open, "think:" shows thinking
        self.view.anchorClicked.connect(self.link)
        self.view.setMinimumHeight(120)
        self.view.widened.connect(lambda: self.soon(120))
        self.snaps = Snapshots(self)               # pictures of web pages and diagrams, drawn in the conversation
        self.snaps.ready.connect(lambda: self.soon(50))
        self.away = QLabel()                       # another conversation is being worked on (or just finished)
        self.away.setObjectName("away")
        self.away.setWordWrap(True)
        self.away.linkActivated.connect(self.away_link)
        self.away.hide()
        self.input = ChatInput(self)
        self.input.installEventFilter(self)
        self.chips = ChipBar()
        self.chips.changed.connect(lambda: self.set_busy(self.worker is not None))
        # top: the conversation's name, and what to do with conversations
        self.title = Elided()
        self.title.setObjectName("chatTitle")
        self.new = icons.put(QPushButton("New chat"), "plus")
        self.new.setToolTip("Start a fresh conversation (Ctrl+N). This one is kept under History; work in it goes on.")
        self.past = icons.put(QToolButton(text="History"), "history")
        self.past.setObjectName("menuButton")
        self.past.setPopupMode(QToolButton.InstantPopup)
        self.past.setMenu(QMenu(self.past))
        self.past.menu().aboutToShow.connect(self.fill_past)
        self.past.setToolTip("Open an earlier conversation (Ctrl+H). Work in this one goes on.")
        self.more = icons.put(QToolButton(), "ellipsis")
        self.more.setAccessibleName("More")
        self.more.setObjectName("menuButton")
        self.more.setPopupMode(QToolButton.InstantPopup)
        self.more.setToolTip("Copy, try again, send the answer to a tool, save the chat, standing instructions.")
        m = QMenu(self.more)
        self.copy_act = m.addAction("Copy the last answer", self.copy_answer)
        self.retry_act = m.addAction("Try again (a new answer)", self.retry)
        m.addSeparator()
        self.to_music = m.addAction("Send the answer to Music (as lyrics)", lambda: self.send_to("music"))
        self.to_speak = m.addAction("Send the answer to Read aloud", lambda: self.send_to("speak"))
        self.to_image = m.addAction("Send the answer to Picture (as the description)", lambda: self.send_to("image"))
        m.addSeparator()
        self.save_act = m.addAction("Save this chat as a Markdown file", self.save)
        m.addAction("Standing instructions…", self.edit_instructions)
        m.addAction("Memory: what the AI remembers about you…", self.manage_memory)
        m.addAction("Skills: ready-made know-how for common jobs…", self.manage_skills)
        m.addAction("Scheduled jobs…", self.manage_schedules)
        m.addSeparator()
        self.keep_act = m.addAction("Keep the chat model loaded while tools run (needs lots of RAM)")
        self.keep_act.setCheckable(True)
        self.keep_act.setChecked(win.state.get("chat.keep_llm", False))
        self.keep_act.toggled.connect(lambda on: win.state.__setitem__("chat.keep_llm", on))
        m.addAction("Open the tasks folder", lambda: desk.open_path(str(store.WORK)) if store.WORK.mkdir(
            parents=True, exist_ok=True) is None else None)
        self.more.setMenu(m)
        head = QHBoxLayout()
        head.setContentsMargins(2, 0, 0, 0)
        head.addWidget(self.title, 1)
        for b in (self.new, self.past, self.more):
            head.addWidget(b)
        # bottom: attach, results, the meter, stop / send
        self.send = QPushButton("Send")
        self.send.setProperty("primary", True)
        icons.put(self.send, "arrow-up", "#ffffff")
        self.stopb = icons.put(QPushButton("Stop"), "square", "danger", 14)
        self.attachb = icons.put(QPushButton("Attach"), "paperclip")
        self.attachb.setToolTip("Attach a text file (notes, code, a CSV…) for the AI to read. You can also drop "
                                "files on the typing box.")
        self.attachb.clicked.connect(self.choose_file)
        self.files_b = icons.put(QPushButton("Results"), "panel-right")
        self.files_b.setCheckable(True)
        self.files_b.setToolTip("Show or hide the results panel: everything this conversation made, to look at, "
                                "play, edit or change.")
        self.files_b.clicked.connect(self.show_results)
        self.no_memory = bool(win.state.get("chat.no_memory", False))   # "don't use memory in this chat"
        self.schedb = icons.put(QPushButton(), "alarm-clock", pad=True)
        self.schedb.clicked.connect(lambda: self.manage_schedules())
        self.memb = icons.put(QPushButton("Memory"), "brain")
        self.memb.setCheckable(True)
        self.memb.toggled.connect(lambda on: self.set_no_memory(not on) if self.win.state.get("memory.on", True)
                                  else self.manage_memory())
        self.memb.setContextMenuPolicy(Qt.CustomContextMenu)
        self.memb.customContextMenuRequested.connect(lambda _p: self.manage_memory())
        self.bar = win.agent_tools                 # the tools it may use (side bar)
        self.bar.changed.connect(self.tools_changed)
        self.send.setToolTip("Send (Enter). Shift+Enter makes a new line.")
        self.stopb.setToolTip("Stop the answer or pause the task (Esc). A paused task can be resumed.")
        self.note = QLabel()
        self.note.setObjectName("note")
        self.note.setWordWrap(True)
        self.note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # never widens the window
        self.note.linkActivated.connect(lambda link: self.note_link(link))
        from ..stats import ContextRing
        self.meter = ContextRing()
        self.meter.on_compact = self.compact_now
        self.modeb = AgentModeButton(win)
        from .tools import WindowButton
        from ..chrome_ui import ChromeButton
        self.windowb = WindowButton(win.runtime.switches)      # its browser: these two are there while "Use websites" is ticked
        self.chromeb = ChromeButton(win.runtime.own)
        for changed in (self.windowb.changed, self.chromeb.changed, self.bar.changed):
            changed.connect(self.fit_row)
        row = QHBoxLayout()
        row.addWidget(self.modeb)
        row.addWidget(self.attachb)
        row.addWidget(self.windowb)
        row.addWidget(self.chromeb)
        row.addWidget(self.files_b)
        row.addWidget(self.memb)
        row.addWidget(self.schedb)
        row.addWidget(self.note, 1)
        row.addWidget(self.meter)
        row.addWidget(self.stopb)
        row.addWidget(self.send)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(6)
        ll.addLayout(head)
        ll.addWidget(self.away)
        self.start = StartPage(EXAMPLES)             # in place of an empty conversation
        self.start.chosen.connect(lambda i: self.link(QUrl(f"ex:{i}")))
        self.view.hide()
        ll.addWidget(self.view, 1)
        ll.addWidget(self.start, 1)
        ll.addWidget(self.chips)
        ll.addWidget(self.input)
        self.note_line = QHBoxLayout()           # the note goes here, on its own line, when the column is narrow
        ll.addLayout(self.note_line)
        ll.addLayout(row)
        self.note_row = row
        left.installEventFilter(self)
        self._left = left
        left.setMinimumWidth(440)                    # (not the width of all buttons with their words: fit_row makes them shorter)
        # the conversation | the results panel (hidden until something is opened)
        self.pane = ResultPane(self.media_info)
        self.pane.ask_change.connect(self.ask_change)
        self.pane.quick_job.connect(self.quick_job)
        self.pane.add_chip.connect(self.add_chip)
        self.pane.open_in.connect(self.open_in_tool)
        self.pane.navigated.connect(lambda p: self.win.remember(("file", p)))
        self.pane.closed.connect(lambda: self.files_b.setChecked(False))
        self.chips.activated.connect(self.pane.show_chip)
        self.pane.hide()
        self.side = Splitter(Qt.Horizontal, win.state, "agent.pane", default=[None, 440], grow=0).add(left, self.pane)
        self.lay.addWidget(self.side, 1)
        try:                                    # the last conversation comes back after a restart
            self.history = json.loads(CHAT_FILE.read_text())
        except (OSError, ValueError):
            pass
        for m_ in self.history:                 # a message that was waiting for the model when the kit closed
            m_.pop("queued", None)
        self._find_file()
        self.worker: Worker | None = None
        self.queued: dict | None = None          # sent while the model was loading: goes out when it is ready
        self.behind = False                      # ... and it waits for the work in another conversation
        self.finished_away: Conv | None = None   # finished while another conversation was on screen
        self.send.clicked.connect(self.ask)
        self.stopb.clicked.connect(self.cancel)
        self.new.clicked.connect(self.reset)
        self.task: Task | None = None           # the task being worked on
        self.task_conv: tuple[str, Conv] | None = None      # (the last task that ran, its conversation)
        self.live = {"say": "", "text": "", "think": "", "t0": 0.0}
        self.open_steps: set[str] = set()       # tasks whose steps are shown
        self.open_details: set[str] = set()     # steps whose details are shown ("task:time")
        self._drawn = ""                        # what is on screen (nothing is redrawn when it is the same)
        self._to_end = True
        self._tasks: dict[str, Task] = {}
        self._render_soon = QTimer(self, singleShot=True, interval=250)
        self._render_soon.timeout.connect(self.render)
        self._loading = QTimer(self, interval=1000, timeout=self._loading_tick)
        self.carry_on: str | None = None         # a task to carry on with as soon as the model is (re)loaded
        self.carry_conv: Conv | None = None      # ... in this conversation
        self.set_busy(False)
        self.tools_changed()
        self.update_memory_button()
        self.update_schedule_note()
        self.render()
        left_ = store.unfinished()               # the launcher closed while a task was running
        if left_:
            if left_.status == "running":
                left_.status = "interrupted"
                left_.save()
            self.note.setText(f"Unfinished task: “{html.escape(left_.data['title'][:50])}” · "
                              f"<a href='resume:{left_.id}'>Resume it</a>")

    # ------------------------------------------------------------------ the conversation on screen, and the one at work
    @contextmanager
    def on(self, conv: Conv):
        """Handle something for `conv`, which may not be the one on screen (then nothing is drawn)."""
        was, self.conv = self.conv, conv
        try:
            yield
        finally:
            self.conv = was

    def visible_now(self) -> bool:
        return self.conv is self.shown

    def here(self) -> bool:
        """An answer or a task is being worked on in this conversation."""
        return self.worker is not None and self.worker.conv is self.conv

    def task_here(self) -> bool:
        return self.task_running() and self.here()

    def carry_here(self) -> bool:
        return bool(self.carry_on) and self.carry_conv is self.conv

    def elsewhere(self) -> Conv | None:
        """The other conversation that is being worked on (or waits for the model to carry on)."""
        if self.worker is not None and self.worker.conv is not self.conv:
            return self.worker.conv
        return self.carry_conv if self.carry_on and self.carry_conv is not self.conv else None

    def say_note(self, text: str) -> None:
        """A note under the conversation, when it is the one on screen."""
        if self.visible_now():
            self.note.setText(text)

    def soon(self, ms: int = 250) -> None:
        if not self.visible_now():
            self.update_away()
        elif not self._render_soon.isActive():
            self._render_soon.start(ms)

    def update_away(self) -> None:
        """The bar that says another conversation is being worked on, asks something, or is done."""
        with self.on(self.shown):
            other = self.elsewhere()
        text = ""
        if other:
            name = html.escape(title_of(other.history))
            asks = any(m.get("ask") and not m["ask"].get("answered") for m in other.history[-6:])
            if asks:
                text = f"❓ <b>“{name}”</b> asks you something · <a href='open'>Answer it</a>"
            elif self.worker is None:
                text = f"⏳ <b>“{name}”</b> carries on when the model is loaded · <a href='open'>Open it</a>"
            else:
                doing = html.escape(self.live["say"][:80]) if self.task_running() else "writing an answer"
                text = f"⏳ <b>“{name}”</b> is still being worked on ({doing}) · <a href='open'>Open it</a>"
        elif self.finished_away:
            m = next((m for m in reversed(self.finished_away.history) if m["role"] == "assistant"), {})
            t = self.task_of(m["task"]) if m.get("task") else None
            ok = not m.get("failed") and (t is None or t.status == "done")
            text = (f"{'✅' if ok else '⏸'} <b>“{html.escape(title_of(self.finished_away.history))}”</b> "
                    f"{'is done' if ok else 'stopped'} · <a href='open'>Open it</a> · <a href='hide'>Hide</a>")
        if text != self.away.text():
            self.away.setText(text)
        self.away.setVisible(bool(text))

    def away_link(self, link: str) -> None:
        with self.on(self.shown):
            conv = self.elsewhere() or self.finished_away
        if link == "open" and conv:
            return self.show_conv(conv)
        self.finished_away = None
        self.update_away()

    def show_conv(self, conv: Conv) -> None:
        """Put a conversation on screen. Work in the one that was there goes on."""
        if conv is self.shown:
            return
        self.unqueue()
        if self.editing is not None:
            self.cancel_edit()
        self.archive()
        self.conv = self.shown = conv
        if self.finished_away is conv:
            self.finished_away = None
        self.pane.clear_tabs()
        self.note.clear()
        self.keep()
        self.show_meter()
        self._to_end = True
        self.set_busy(self.worker is not None)
        self.render()
        self.input.setFocus()

    def live_convs(self) -> list[Conv]:
        """Conversations held in memory because something goes on in them: newer than their files."""
        out = [self.shown, self.worker.conv if self.worker else None, self.carry_conv if self.carry_on else None,
               self.finished_away]
        return [c for c in out if c is not None]

    def answered(self, tid: str) -> None:
        for m in self.history:
            if m.get("ask") and m.get("during") == tid:
                m["ask"]["answered"] = True
        if self.note.text().startswith("❓"):
            self.note.clear()
        self.tools_changed()

    def answer_choice(self, u: str) -> None:
        _, i, mid = u.split(":", 2)
        m = next((x for x in self.history if x.get("ask") and str(id(x)) == mid), None)
        if not m or m["ask"].get("answered") or not self.task_here():
            return
        text = m["ask"]["choices"][int(i)]
        self.notes.append(text)
        self.history.append({"role": "user", "content": text, "show": text, "note": True, "during": m["during"],
                             "t": time.time(), "chips": []})
        self.answered(m["during"])
        self.keep()
        self.render()

    def note_link(self, link: str) -> None:
        if link.startswith("resume:"):
            self.resume(link[7:])
        elif link.startswith("mem:"):
            self.memory_link(link[4:])
        elif link.startswith("skills:"):
            self.manage_skills()
        elif link.startswith("sched:"):
            self.manage_schedules()
        else:
            show_link(link)

    def tools_on(self) -> bool:
        return bool(self.bar.on)

    def tools_changed(self) -> None:
        if not self.visible_now():
            with self.on(self.shown):
                return self.tools_changed()
        if self.task_here() and any(m.get("ask") and not m["ask"].get("answered") for m in self.history[-6:]):
            self.input.setPlaceholderText("Type your answer to its question (or click one above), then Enter.")
            return
        if self.task_here():
            self.input.setPlaceholderText("Working on it. Type here to tell it something; it reads it at its next "
                                          "step (e.g. \"make the songs shorter\"). Esc pauses the task.")
            return
        if self.elsewhere():
            self.input.setPlaceholderText("Another chat is being worked on. A message you send here goes out by itself "
                                          "when that is done.")
            return
        self.input.setPlaceholderText(
            ("Give it a job or ask a question" if self.tools_on() else "Plain chat (no tools ticked)") +
            " · Enter sends · Shift+Enter new line · ↑ last message")
        if not self.history:
            self.render()

    def task_running(self) -> bool:
        return self.worker is not None and getattr(self.worker, "task", None) is not None

    def stop_task(self, wait: bool = True) -> None:
        """Stop the running task (it can be resumed later) and wait a little for it to let go."""
        if not self.task_running():
            return
        w = self.worker
        w.cancelled = True
        if wait:
            t0 = time.time()
            while w.isRunning() and time.time() - t0 < 20:
                QApplication.processEvents()
                w.wait(100)

    # ------------------------------------------------------------------ keys
    def eventFilter(self, obj, ev) -> bool:
        if obj is getattr(self, "_left", None) and ev.type() == QEvent.Resize:
            self.fit_row()
            self.place_note(ev.size().width())
        if obj is self.input and ev.type() == ev.Type.KeyPress:
            if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and not ev.modifiers() & Qt.ShiftModifier:
                self.ask()
                return True
            if ev.key() == Qt.Key_Backtab:             # Shift+Tab: Auto, Manual, Plan
                self.win.next_agent_mode()
                return True
            if ev.key() == Qt.Key_Escape and self.editing is not None:
                self.cancel_edit()
                return True
            if ev.key() == Qt.Key_Up and not self.input.toPlainText():
                last = next((m.get("show", m["content"]) for m in reversed(self.history) if m["role"] == "user"), "")
                if last:
                    self.input.setPlainText(last)
                    self.input.moveCursor(QTextCursor.End)
                    return True
            if ev.matches(QKeySequence.Undo) and not self.input.document().isUndoAvailable() \
                    and self.chips.restore_last():
                return True
        return False

    def set_busy(self, busy: bool) -> None:
        if not self.visible_now():                 # the buttons belong to the conversation on screen
            with self.on(self.shown):
                return self.set_busy(self.worker is not None)
        if self.worker is not None:
            busy = self.here()
        task = self.task_here()
        carry = self.carry_here()
        self.send.setEnabled(not busy or task)     # during a task, Send passes a message on
        self.send.setText("Tell it" if busy and task else "Send")
        self.send.setAccessibleName(self.send.text())
        self.send.setToolTip("Send this to the running task: it reads it at its next step." if busy and task
                             else "Send (Enter). Shift+Enter makes a new line.")
        self.tools_changed()
        self.stopb.setVisible(busy or self.queued is not None or carry)
        self.stopb.setText("Pause task" if task or carry else "Stop")
        self.stopb.setAccessibleName(self.stopb.text())
        self.stopb.setProperty("task", bool(task or carry))
        self.fit_row()
        has_answer = any(m["role"] == "assistant" and not m.get("failed") for m in self.history)
        for a in (self.copy_act, self.to_music, self.to_speak, self.to_image):
            a.setEnabled(not busy and has_answer)
        self.retry_act.setEnabled(not busy and bool(self.history))
        self.save_act.setEnabled(not busy and bool(self.history))
        self.title.setText(title_of(self.history) if self.history else "New conversation")
        self.update_away()

    # ------------------------------------------------------------------ files
    def keep(self) -> None:
        """Save the conversation: the one on screen comes back after a restart, another one is under History."""
        if not self.visible_now():
            return self.archive()
        try:
            CHAT_FILE.write_text(json.dumps(self.saveable()))
        except OSError:
            pass
        self.win.state["chat.file"] = self.conv.file.name if self.conv.file else ""

    def _find_file(self) -> None:
        """After a restart: the History file this conversation came from (or it would be kept there twice)."""
        if not self.history or not PAST.is_dir():
            return
        now = [m.get("content") for m in self.history if m["role"] == "user"]
        files = sorted(PAST.glob("chat-*.json"), reverse=True)[:25]
        name = self.win.state.get("chat.file")
        for f in sorted(files, key=lambda f: f.name != name):         # the one noted last time first
            try:
                old = json.loads(f.read_text())["history"]
            except (OSError, ValueError, KeyError):
                continue
            was = [m.get("content") for m in old if m["role"] == "user"]
            if was and was == now[:len(was)]:                         # the same conversation, or its start
                self.conv.file = f
                return

    def saveable(self) -> list[dict]:
        """The history without what only lives on screen (the chips of a message still waiting)."""
        return [{k: v for k, v in m.items() if not k.startswith("_")} for m in self.history]

    def archive(self) -> None:
        """Keep the conversation under History (opening it and carrying on updates the same file)."""
        if not any(m["role"] == "user" for m in self.history):
            return
        text = json.dumps(self.saveable())
        if self.conv.file and self.conv.saved == text and self.conv.file.exists():
            return                                  # only looked at: its place and time stay
        PAST.mkdir(parents=True, exist_ok=True)
        if self.conv.file is None:
            f, n = PAST / f"chat-{stamp()}.json", 1
            while f.exists():
                n += 1
                f = PAST / f"chat-{stamp()}-{n}.json"
            self.conv.file = f
        try:
            self.conv.file.write_text(json.dumps({"title": title_of(self.history), "time": time.time(),
                                                  "history": json.loads(text)}))
            self.conv.saved = text
        except OSError:
            pass

    def fill_past(self) -> None:
        m = self.past.menu()
        m.clear()
        at_work = self.worker.conv if self.worker else self.carry_conv if self.carry_on else None
        files = sorted(PAST.glob("chat-*.json"), reverse=True)[:25] if PAST.is_dir() else []
        if at_work and at_work is not self.shown and at_work.file not in files:
            m.addAction(f"⏳ {title_of(at_work.history)}", lambda: self.show_conv(at_work))
        for f in files:
            try:
                j = json.loads(f.read_text())
            except (OSError, ValueError):
                continue
            when = time.strftime("%d %b %H:%M", time.localtime(j.get("time", f.stat().st_mtime)))
            busy = "⏳ " if at_work and at_work.file == f else ""
            a = m.addAction(f"{busy}{when}  ·  {j.get('title', '')}", lambda f=f: self.open_past(f))
            if self.shown.file == f:
                a.setText(a.text() + "  (open)")
                a.setEnabled(False)
        if not files:
            m.addAction("(none yet: New chat keeps the current one here)").setEnabled(False)
        else:
            m.addSeparator()
            m.addAction("Delete all past chats…", self.clear_past)

    def open_past(self, f: Path) -> None:
        live = next((c for c in self.live_convs() if c.file == f), None)
        if live:
            return self.show_conv(live)
        try:
            history = json.loads(f.read_text()).get("history", [])
        except (OSError, ValueError):
            self.note.setText("That conversation could not be read.")
            return
        conv = Conv(history, f)
        conv.saved = json.dumps(history)
        self.show_conv(conv)

    def clear_past(self) -> None:
        if QMessageBox.question(self, "History", "Delete all past chats? This cannot be undone.") == QMessageBox.Yes:
            for f in PAST.glob("chat-*.json"):
                f.unlink(missing_ok=True)

    def choose_file(self) -> None:
        f = pick(self, "Attach a text file", REAL_HOME / "Documents",
                 filt="Text files and pictures (" + " ".join("*" + s for s in TEXT_FILES + PICTURE_FILES) +
                 ");;All files (*)")
        if f:
            self.attach(f)

    def attach(self, path: str) -> None:
        p = Path(path)
        if not p.is_file():
            return
        try:
            raw = p.read_bytes()[:MAX_FILE * 4]
        except OSError as e:
            QMessageBox.information(self, "Attach", f"Could not read {p.name}: {e}")
            return
        if b"\0" in raw[:4096]:
            picture = p.suffix.lower() in PICTURE_FILES
            if self.tools_on() or (picture and self.can_see()):   # the Agent works on files by their path; a
                self.add_chip(Chip("file", str(p)))               # model that sees reads pictures itself
                return
            QMessageBox.information(self, "Attach", f"{p.name} is not a text file. " + (
                "The model can look at pictures when “See pictures” is ticked in the model settings."
                if picture else "In a plain chat the model reads text only; tick tools for the Agent to work on "
                "other files."))
            return
        text = raw.decode("utf-8", "replace")
        if len(text) > MAX_FILE:
            self.note.setText(f"{p.name} is long: only the first {MAX_FILE // 1000}k characters are attached.")
        self.add_chip(Chip("attach", str(p), text=text[:MAX_FILE]))

    def can_see(self) -> bool:
        from ..agent.tools import can_see
        return self.win.model_ready() and can_see(self.win.runtime)

    def add_chip(self, chip: Chip) -> None:
        self.chips.add(chip)
        self.input.setFocus()

    # ------------------------------------------------------------------ showing the chat
    def reset(self) -> None:
        """New chat. What is being worked on in this one goes on (a bar above the new one leads back)."""
        if not self.history and self.visible_now() and not self.here():
            self.input.setFocus()
            return
        waiting = self.queued is not None         # (its words and files go back in the box: kept)
        self.show_conv(Conv())
        self.set_no_memory(False)                # memory is a per-chat choice: a new chat uses it again
        if not waiting:
            self.chips.take()

    def restyle(self) -> None:
        self._drawn = ""
        self.start.restyle()
        self.pane.restyle()
        self.render()

    @staticmethod
    def to_html(md: str) -> str:
        return _markdown(md, theme.C["dark"])

    def answer_html(self, md: str, ws: Path | None = None) -> tuple[str, set[Path]]:
        """An answer with its pictures and diagrams drawn in the text: ![…](chart.svg) from the task's folder, and
        ```mermaid blocks. Also returns the files shown, so they are not shown twice."""
        avail = self.view.column()
        shown: set[Path] = set()
        drawn: list[str] = []

        def diagram(m) -> str:
            f, shot = self.snaps.diagram(m.group(1).strip())
            if not shot:
                return m.group(0)                      # (its source, until it is drawn or when it has a mistake)
            drawn.append(TV.picture_html(shot, TV.shown_width(shot, avail), f))
            return f"\n\nAIKITDIAGRAM{len(drawn) - 1}X\n\n"

        def picture(m) -> str:
            src = html.unescape(m.group(1))
            if "://" in src and not src.startswith("file://"):
                return f"<a href='{html.escape(src, quote=True)}'>{html.escape(src[:80])}</a>"
            p = Path(QUrl(src).toLocalFile() if src.startswith("file://") else QUrl.fromPercentEncoding(src.encode()))
            p = p if p.is_absolute() or ws is None else ws / p
            w = TV.shown_width(p, avail) if p.is_file() and p.suffix.lower() in TV.PICTURES else 0
            if not w:
                return f"<i>(picture {html.escape(p.name)} is not there)</i>"
            shown.add(p.resolve())
            return TV.picture_html(p, w)

        body = self.to_html(re.sub(r"(?ms)^```mermaid[^\n]*\n(.*?)^```[ \t]*$", diagram, md))
        body = re.sub(r"<img src=\"([^\"]+)\"[^>]*>", picture, body)
        for i, pic in enumerate(drawn):
            body = body.replace(f"AIKITDIAGRAM{i}X", pic)
        return body, shown

    def snapshot_in(self, ws: Path):
        """For files_html: the picture of a web page or diagram the task made."""
        return lambda p: self.snaps.get(p, ws if ws in p.parents else p.parent)

    @staticmethod
    def who(name: str, extra: str = "") -> str:
        return (f"<p style='color:{theme.C['muted']};font-size:small;margin:0 0 {7 if extra else 3}px 2px'><b>{name}</b>{extra}</p>")

    @classmethod
    def user_html(cls, m: dict, index: int | None = None, editing: bool = False) -> str:
        """Your message: a tinted box on the right, with its chips and an Edit button."""
        c = theme.C
        text = m.get("show", m["content"])
        chips = "".join(f"<span style='background-color:{RoundedView.bubble(c['surface'], RoundedView.PILL)};color:{c['text']}'>&nbsp;{html.escape(x)}"
                        f"&nbsp;</span> " for x in m.get("chips", []))
        state = ""
        if m.get("queued"):
            state = " · waiting to be sent"
        elif m.get("note"):
            state = " · while it worked"
        inner = cls.to_html(text or " ") + (f"<p style='margin:6px 0 0 0'>{chips}</p>" if chips else "")
        if editing:
            state += (f" &nbsp;<b style='color:{c['accent']}'>✎ editing in the box below</b> &nbsp;"
                      + TV.button("editcancel:", "✕ Cancel", c["text"]))
        elif index is not None:
            state += " &nbsp;" + TV.button(
                f"edit:{index}", "✎ Edit", c["accent"],
                "Change this message. Nothing changes until you send the new text; then the work done after it is "
                "undone and done again with your new words (files it made are moved to the “rewound” folder).")
        return (f"<table width='100%' cellspacing='0' cellpadding='0' style='margin:4px 0 14px 0'><tr>"
                f"<td width='18%'></td><td>{cls.who('You', state)}"
                f"<table width='100%' cellspacing='0' cellpadding='11' bgcolor='{RoundedView.bubble(c['user'])}' style='margin-top:5px'><tr><td>{inner}"
                f"</td></tr></table></td></tr></table>")

    def my_html(self, m: dict) -> str:
        """user_html for a message in this conversation (with its Edit button)."""
        i = next((k for k, x in enumerate(self.history) if x is m), None)
        return self.user_html(m, None if m.get("queued") else i, editing=i is not None and i == self.editing)

    @classmethod
    def ai_html(cls, inner: str, extra: str = "", tint: str | None = None) -> str:
        """The AI's answer: full width, no box (a tinted box only for errors and live work)."""
        box = f" bgcolor='{RoundedView.bubble(tint)}'" if tint else ""
        pad = "12" if tint else "2"
        return (f"<table width='100%' cellspacing='0' cellpadding='0' style='margin:0 0 16px 0'><tr><td>"
                f"{cls.who('AI Kit', extra)}<table width='100%' cellspacing='0' cellpadding='{pad}'{box}><tr><td>"
                f"{inner}</td></tr></table></td><td width='4%'></td></tr></table>")

    def task_of(self, tid: str) -> Task | None:
        if self.task and self.task.id == tid:
            return self.task
        if tid not in self._tasks:
            try:
                self._tasks[tid] = Task.load(store.TASKS / f"{tid}.json")
            except (OSError, ValueError):
                return None
        return self._tasks[tid]

    def summary_line(self, m: dict) -> str:
        c = theme.C
        return (f"<table width='100%' cellspacing='0' cellpadding='9' bgcolor='{RoundedView.bubble(c['side'])}'><tr><td "
                f"style='color:{c['muted']}'><b>⋯ Condensed.</b> From here on the model sees this summary instead of "
                f"the messages above: <i>{html.escape(m['summary'][:600])}"
                f"{'…' if len(m['summary']) > 600 else ''}</i></td></tr></table><p></p>")

    def note_html(self, m: dict) -> str:
        """A message in the middle of a task: yours, or the task's question to you."""
        if m["role"] != "assistant":
            return self.my_html(m)
        c = theme.C
        q = m.get("ask") or {}
        body = f"<p style='margin:0'><b>❓ {html.escape(m['content'])}</b></p>"
        card = q.get("card")
        plan = card.get("plan") if card else None
        if plan:                                       # Plan mode: its plan, to approve
            body = "<p style='margin:0 0 4px 0'><b>📋 Its plan</b></p>" + self.to_html(plan)
        elif card:                                     # a change on your computer: the reason, then the exact command
            icon = {"board": "🔌", "box": "⌨", "web": "🌐", "files": "📝"}.get(card.get("kind"), "🖥")
            body = (f"<p style='margin:0 0 6px 0'><b>{icon} {html.escape(card['why'])}</b></p>"
                    f"<table width='100%' cellspacing='0' cellpadding='9' bgcolor='{RoundedView.bubble(c['surface'], RoundedView.LINE)}'><tr><td>"
                    f"<pre style='margin:0;white-space:pre-wrap'>{html.escape(card['what'][:2500])}</pre></td></tr></table>")
            if card.get("note"):
                body += f"<p style='margin:6px 0 0 0;color:{c['warn']}'>{html.escape(card['note'])}</p>"
            if card.get("admin") and not self.win.runtime.admin.up():
                body += (f"<p style='margin:6px 0 0 0;color:{c['warn']}'>Needs administrator rights: after Allow, your system "
                         "asks for your password (the AI Kit never sees it).</p>")
        if card and not q.get("answered"):
            col = {"Allow": c["accent"], "Don't": c["text"], "Do it": c["accent"], "Keep planning": c["text"]}
            body += ("<p style='margin:8px 0 0 0'>" + " &nbsp; ".join(
                TV.button(f"answer:{i}:{id(m)}", html.escape(ch), col.get(ch, c["muted"])) for i, ch in enumerate(q["choices"])) +
                f" &nbsp; <span style='color:{c['muted']}'>· or type what you want {'changed' if plan else 'instead'}</span></p>")
        elif not q.get("answered"):
            if q.get("choices"):
                body += "<p style='margin:6px 0 0 0'>" + " &nbsp; ".join(
                    f"<a href='answer:{i}:{id(m)}'><b>{html.escape(ch)}</b></a>" for i, ch in enumerate(q["choices"]))
                body += f" &nbsp; <span style='color:{c['muted']}'>· or type your answer</span></p>"
            else:
                body += f"<p style='margin:4px 0 0 0;color:{c['muted']}'>Type your answer below.</p>"
            if q.get("default") and q.get("minutes"):
                body += (f"<p style='margin:2px 0 0 0;color:{c['muted']};font-size:small'>No answer in "
                         f"{q['minutes']:g} min: it goes on with “{html.escape(q['default'])}”.</p>")
        return self.ai_html(body, tint=c["ai"])

    def notes_of(self, t: Task) -> list[dict]:
        """Your messages sent while this task worked, oldest first, each with the time it was sent."""
        out = []
        for m in self.history:
            if m.get("note") and m.get("during") == t.id:
                if "t" not in m:                       # older chats: when the task read it
                    m["t"] = next((x["t"] for x in t.data["log"] if x["kind"] == "user" and x["text"] == m["content"]),
                                  t.data.get("updated", 0))
                out.append(m)
        return sorted(out, key=lambda m: m["t"])

    @staticmethod
    def split_log(log: list[dict], notes: list[dict]) -> list[list[dict]]:
        """The task's log cut where each of your messages came in: len(notes) + 1 pieces."""
        said = {n["content"] for n in notes}
        log = [x for x in log if not (x["kind"] == "user" and x["text"] in said)]    # shown as your bubble
        pieces, i = [], 0
        for n in notes:
            j = i
            while j < len(log) and log[j]["t"] < n["t"]:
                j += 1
            pieces.append(log[i:j])
            i = j
        pieces.append(log[i:])
        return pieces

    def piece_html(self, t: Task, piece: list[dict], shown: bool, last: int | None = None) -> str:
        """The work done before one of your messages came in."""
        c = theme.C
        n = TV.count(piece)
        if not n and not any(x["kind"] in ("assistant", "error") for x in piece):
            return ""
        secs = (piece[-1]["t"] - piece[0]["t"]) if len(piece) > 1 else 0
        head = (f"<p style='margin:0'><a href='steps:{t.id}' style='color:{c['muted']};text-decoration:none'>"
                f"{'▾' if shown else '▸'} Worked on it · {self.steps_n(n)}{' · ' + TV.took(secs) if secs >= 5 else ''}"
                f"{' · last: ' + TV.last_step(piece) if n and not shown else ''}</a></p>")
        return self.ai_html(head + (self.steps(t, piece, last) if shown else ""))

    @staticmethod
    def steps_n(n: int) -> str:
        return f"{n} step{'s' * (n != 1)}"

    def steps(self, t: Task, piece: list[dict], last: int | None = None) -> str:
        return TV.steps_html(piece, t.workspace, last=last, tid=t.id, opened=self.open_details,
                             avail=self.view.column())

    def task_bubble(self, m: dict) -> str:
        """A finished (or stopped) task: summary, results, and the steps on request. Messages you sent while it
        worked sit where you sent them, with the work before each one above it."""
        c = theme.C
        t = self.task_of(m["task"])
        if not t:
            return self.ai_html(self.to_html(m["content"]))
        ws = t.workspace
        results = t.data.get("results") or [f for f in t.data["files"] if Path(f).suffix.lower() in
                                             TV.PICTURES + TV.SOUNDS + TV.VIDEOS]
        n = TV.count(t.data["log"])
        shown = t.id in self.open_steps
        notes = self.notes_of(t)
        pieces = self.split_log(t.data["log"], notes)
        before = "".join(self.piece_html(t, pc, shown) + self.note_html(nt) for pc, nt in zip(pieces, notes))
        links = [TV.button(f"steps:{t.id}", f"{'▾ Hide' if shown else '▸ Show'} the {self.steps_n(n)}"),
                 TV.button("results:", "Results panel", c["text"], "Everything it made, to look at, play and edit."),
                 TV.button(f"folder:{ws}", "Task folder", c["text"], "Open the folder with the files.")]
        if not n:                    # a plain answer: no steps to show
            links.pop(0)
            if not t.data["files"]:
                links = []
        if t.status in ("stopped", "failed", "interrupted") and not self.worker:
            links.insert(0, TV.button(f"resume:{t.id}", "▶ Resume"))
        secs = t.data["stats"].get("seconds", 0)
        state = {"done": "✅ Done", "stopped": "⏸ Paused", "interrupted": "⏸ Interrupted",
                 "failed": "⚠️ Stopped by a problem"}.get(t.status, t.status)
        head = (f"<p style='color:{c['muted']};font-size:small;margin:0 0 6px 0'>"
                f"{state} · {TV.took(secs)}" + (f" · {self.steps_n(n)}" if n else "") +
                (f" · {t.data['stats']['swaps']} model swaps" if t.data["stats"].get("swaps") else "") +
                (f" · {cache_summary(t.data['stats'])}" if t.data["stats"].get("cache_prompt") else "") + "</p>")
        answer, seen = self.answer_html(m["content"], ws)
        body = head + answer + TV.files_html(ws, results, self.view.column(), t.data.get("media"), seen,
                                             self.snapshot_in(ws) if t.status == "done" else None)
        if links:
            body += "<p style='margin-top:12px'>" + " &nbsp; ".join(links) + "</p>"
        if shown:
            body += TV.plan_html(t.plan) + self.steps(t, pieces[-1])
        return before + self.ai_html(body, tint=c["error"] if t.status == "failed" else None)

    def live_bubble(self) -> str:
        """The task being worked on right now (work from before your messages above them)."""
        c = theme.C
        t = self.task
        secs = time.time() - self.live["t0"] + t.data["stats"].get("seconds", 0)
        n = TV.count(t.data["log"])
        notes = self.notes_of(t)
        pieces = self.split_log(t.data["log"], notes)
        before = "".join(self.piece_html(t, pc, t.id in self.open_steps, last=6) + self.note_html(nt)
                         for pc, nt in zip(pieces, notes))
        body = (f"<p style='margin:0 0 4px 0'><b>Working on it</b> · {TV.took(secs)} · {self.steps_n(n)} · "
                f"<span style='color:{c['muted']}'>you can leave it running; Pause stops it, Resume carries on"
                f"</span></p>")
        body += TV.plan_html(t.plan) + self.steps(t, pieces[-1], None if t.id in self.open_steps else 8)
        if self.live["text"]:
            body += f"<p style='margin:4px 0'>💬 {html.escape(self.live['text'][-600:])} ▌</p>"
        elif self.live["think"]:
            body += f"<p style='color:{c['muted']};margin:4px 0'><i>Thinking… {len(self.live['think'].split())} words</i></p>"
        body += f"<p style='color:{c['accent']};margin:4px 0'>⏳ {html.escape(self.live['say'][:200])}</p>"
        return before + self.ai_html(body, tint=c["ai"])

    def loading_bubble(self) -> str:
        c = theme.C
        other = self.elsewhere() if self.behind else None
        if other:
            return self.ai_html(f"<p>⏳ Your message goes out by itself as soon as “{html.escape(title_of(other.history))}” "
                                "is done (one model, one job at a time).</p>"
                                f"<p style='color:{c['muted']};font-size:small'>Stop takes the message back.</p>",
                                tint=c["ai"])
        p = self.win.load_progress()
        if p is None:
            return self.ai_html(f"<p style='color:{c['muted']}'>⏳ Waiting for the model…</p>", tint=c["ai"])
        secs, est, step = p
        tail = f" · usually about {est} s" if est else ""
        return self.ai_html(f"<p>⏳ <b>Loading the model</b> · {secs} s{tail}</p>"
                            f"<p style='color:{c['muted']};font-size:small'>{html.escape(step[:160])}</p>"
                            f"<p style='color:{c['muted']};font-size:small'>Your message goes out as soon as it is "
                            f"ready.</p>", tint=c["ai"])

    def render(self) -> None:
        if not self.visible_now():
            return self.update_away()
        c = theme.C
        self.view.document().setDefaultStyleSheet(
            f"a {{ color:{c['accent']}; text-decoration:none; }} "
            f"h1 {{ font-size:large; }} h2 {{ font-size:medium; }} h3 {{ font-size:medium; }}")
        parts = []
        live_id = (self.task.id if self.task_here() else
                   self.carry_on if self.carry_here() and not self.worker else None)
        drawn = {m.get("task") for m in self.history if m["role"] == "assistant" and m.get("task")} | {live_id}
        for i, m in enumerate(self.history):
            if m.get("note") and m.get("during") in drawn:
                continue                       # drawn inside its task, where it was said
            if m.get("ask"):                   # its task is not in sight: the question still shows in full
                parts.append(self.note_html(m))
                continue
            if m["role"] == "assistant" and m.get("task"):
                if m["task"] == live_id:       # resumed: the live bubble takes its place at the end
                    continue
                parts.append(self.task_bubble(m))
                continue
            if m["role"] == "user":
                parts.append(self.my_html(m))
                if m.get("summary"):
                    parts.append(self.summary_line(m))
            else:
                extra = ""
                if m.get("thinking"):
                    words = len(m["thinking"].split())
                    open_ = i in self.open_thoughts
                    extra = (f" &nbsp;<a href='think:{i}' style='color:{c['muted']}'>"
                             f"{'▾ hide' if open_ else '▸ show'} its thinking ({words} words)</a>")
                body = self.answer_html(m["content"])[0]
                if extra and i in self.open_thoughts:
                    body = (f"<p style='color:{c['muted']};font-size:small'><i>"
                            f"{html.escape(m['thinking']).replace(chr(10), '<br>')}</i></p>") + body
                parts.append(self.ai_html(body, extra, tint=c["error"] if m.get("failed") else None))
                if m.get("summary"):
                    parts.append(self.summary_line(m))
        if self.queued is not None:
            parts.append(self.loading_bubble())
        elif self.carry_here() and not self.worker:
            parts.append(self.carry_on_bubble())
        elif self.task_here():
            parts.append(self.live_bubble())
        elif self.here():
            if self.thinking and not self.answer:
                parts.append(self.ai_html(f"<p style='color:{c['muted']}'><i>Thinking… "
                                          f"{len(self.thinking.split())} words so far</i></p>"))
            else:
                parts.append(self.ai_html(self.to_html((self.answer or "…") + " ▌")))
        self.start.setVisible(not parts)
        self.view.setVisible(bool(parts))
        if not parts:
            self.start.show_for(self.tools_on(), bool(self.win.state.get("chat.instructions", "").strip()))
        bar = self.view.verticalScrollBar()
        at_end = bar.value() >= bar.maximum() - 30 or self._to_end
        self._to_end = False
        keep = bar.value()
        page = f"<body style='color:{c['text']}'>" + "".join(parts) + "</body>"
        if page == self._drawn:                # nothing new: a selection in the text stays
            return
        self._drawn = page
        self.view.setHtml(page)
        if at_end or (self.here() and not self.task_here()) or self.queued:
            self.view.moveCursor(QTextCursor.End)
        else:
            bar.setValue(keep)                 # reading further up: stay there

    def redraw_here(self) -> None:
        """Something was opened or closed in the text: stay at the line that was clicked."""
        bar = self.view.verticalScrollBar()
        at = bar.value()
        self.render()
        bar.setValue(at)

    def link(self, url: QUrl) -> None:
        u = url.toString()
        if u.startswith("play:"):
            self.open_result(plat.clicked_path(u[5:]), play=True)
        elif u.startswith("open:"):
            self.open_result(plat.clicked_path(u[5:]))
        elif u.startswith("folder:"):
            desk.open_path(plat.clicked_path(u[7:]))
        elif u.startswith("results:"):
            self.show_results(force=True)
        elif u.startswith("steps:"):
            self.open_steps ^= {u[6:]}
            self.redraw_here()
        elif u.startswith("step:"):
            self.open_details ^= {u[5:]}
            self.redraw_here()
        elif u.startswith("resume:"):
            self.resume(u[7:])
        elif u.startswith("answer:"):
            self.answer_choice(u)
        elif u.startswith("rewind:"):
            tid, n = u[7:].rsplit(":", 1)
            self.rewind(tid, int(n))
        elif u.startswith("edit:"):
            self.edit_message(int(u[5:]))
        elif u.startswith("editcancel:"):
            self.cancel_edit()
        elif u.startswith("think:"):
            self.open_thoughts ^= {int(u[6:])}
            self.redraw_here()
        elif u.startswith("ex:"):
            self.input.setPlainText(EXAMPLES[int(u[3:])][2])
            self.input.setFocus()
            self.input.moveCursor(QTextCursor.End)
        elif url.scheme() in ("http", "https"):
            desk.open_path(u)

    # ------------------------------------------------------------------ asking
    def primary(self) -> None:
        self.ask()

    def summary_point(self) -> int:
        """Index of the last message a "Condense now" summary replaced (-1: none)."""
        return max((i for i, m in enumerate(self.history) if m.get("summary")), default=-1)

    def messages(self, text_only: bool = False) -> list[dict]:
        cut = self.summary_point()
        msgs = [{"role": m["role"], "content": m["content"] if text_only else self.with_images(m)}
                for m in self.history[cut + 1:]
                if not m.get("failed") and not m.get("queued")]
        sysp = self.win.state.get("chat.instructions", "").strip()
        if self.memory_mode() != "off":
            if self.mem_block is None:          # once per conversation: the same start every message (prompt cache)
                first = next((m["content"] for m in self.history if m["role"] == "user"), "")
                self.mem_block, self.mem_ids = memories.block(first, mark=False)
            if self.mem_block:
                sysp = (sysp + "\n\n" if sysp else "") + self.mem_block
        if cut >= 0:
            sysp = (sysp + "\n\n" if sysp else "") + "Summary of the earlier conversation:\n" + self.history[cut]["summary"]
        return ([{"role": "system", "content": sysp}] if sysp else []) + msgs

    def with_images(self, m: dict):
        """A message's content, with its pictures (as small JPEGs) when the model can see."""
        if not m.get("images") or not self.can_see():
            return m["content"]
        import base64
        from ..agent.tools import picture_jpeg
        parts = [{"type": "text", "text": m["content"] or "What is in this picture?"}]
        for f in m["images"]:
            try:
                data = picture_jpeg(Path(f))
            except Exception:  # noqa: BLE001 - a picture that went away: the words still go
                continue
            parts.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," +
                                                             base64.b64encode(data).decode()}})
        return parts

    # ------------------------------------------------------------------ memory
    def memory_mode(self) -> str:
        """off (memory off, or off for this chat) | ask (saved only when the user asks) | auto."""
        st = self.win.state
        if not st.get("memory.on", True) or self.no_memory:
            return "off"
        return "auto" if st.get("memory.auto", True) else "ask"

    def set_no_memory(self, off: bool) -> None:
        self.no_memory = off
        self.mem_block = None
        self.win.state["chat.no_memory"] = off
        self.update_memory_button()

    def fit_row(self) -> None:
        """The buttons under the typing box, as wide as there is room for: with words, with fewer, or only their icons, close together at last."""
        row = getattr(self, "note_row", None)
        if row is None or not hasattr(self, "_left"):
            return
        browse = "browse" in self.bar.groups()
        self.windowb.setVisible(browse)
        self.chromeb.setVisible(browse)
        self.windowb.refresh()                                 # (their words again)
        self.chromeb.refresh()
        words = [(self.attachb, "Attach"), (self.windowb, self.windowb.text()), (self.chromeb, self.chromeb.text()), (self.files_b, "Results"),
                 (self.memb, self.memb.property("words") or "Memory")]
        buttons = (self.modeb, self.attachb, self.windowb, self.chromeb, self.files_b, self.memb, self.schedb, self.stopb, self.send)
        # 0 all words, 1 the mode, the memory ring and Pause shorter, 2 icons for the others, 3 Pause and Send too, 4 less room around the icons, 5 the ring alone
        for level in range(6):
            for b in buttons:
                if bool(b.property("tight")) != (level > 3):
                    b.setProperty("tight", level > 3)
                    b.style().unpolish(b)
                    b.style().polish(b)
            if self.modeb.short != (level > 0):
                self.modeb.short = level > 0
                self.modeb.refresh()
            self.modeb.setMinimumWidth(self.modeb.sizeHint().width())
            self.meter.short, self.meter.bare = level > 0, level > 4
            self.meter.setFixedSize(self.meter.sizeHint())
            if self.stopb.property("task"):
                self.stopb.setText(("Pause task", "Pause", "Pause", "")[min(level, 3)])
                icons.put(self.stopb, "square", "danger", 14)
            if level > 2 or not self.send.text():
                self.send.setText("" if level > 2 else self.send.accessibleName() or "Send")
                icons.put(self.send, "arrow-up", "#ffffff")
            for b, w in words:
                b.setAccessibleName(w)
                if b.text() != ("" if level > 1 else w):
                    b.setText("" if level > 1 else w)
                    icons.put(b, b.property("icon_name"), b.property("icon_role"))
            shown = [b for b in (*buttons, self.meter) if not b.isHidden()]
            if sum(b.sizeHint().width() for b in shown) + (len(shown) + 1) * max(row.spacing(), 6) <= self._left.width():
                break

    def update_memory_button(self) -> None:
        b = self.memb
        on = self.win.state.get("memory.on", True)
        b.blockSignals(True)
        b.setChecked(on and not self.no_memory)
        b.blockSignals(False)
        b.setProperty("words", "Memory" if on and not self.no_memory else "No memory")
        b.setText(b.property("words"))
        n = len([m for m in memories.load() if not m.get("off")])
        b.setToolTip("Memory is switched off (Manage memory to switch it on)." if not on else
                     "This chat does not read or save memories. Click to use memory again." if self.no_memory else
                     f"This chat can use the {n} things the AI remembers about you"
                     + (" and save new ones (each shows here, with Undo)." if self.win.state.get("memory.auto", True)
                        else " (it saves new ones only when you ask).")
                     + " Click to not use memory in this chat. Right-click: manage memory.")
        self.fit_row()

    def memory_event(self, v: dict) -> None:
        """The AI saved or forgot a memory: say so under the chat, with Undo."""
        m = v["m"]
        self._mem_undo = v
        verb = {"saved": "Updated a memory" if v.get("old") else "Remembered", "forgot": "Forgot"}[v["action"]]
        self.say_note(f"🧠 {verb}: “{html.escape(m['text'][:90])}” · <a href='mem:undo'>Undo</a> · "
                          "<a href='mem:manage'>Manage memory</a>")
        self.update_memory_button()

    def memory_link(self, what: str) -> None:
        v = getattr(self, "_mem_undo", None)
        if what == "undo" and v:
            if v["action"] == "saved":
                memories.restore(v["old"]) if v.get("old") else memories.delete(v["m"]["id"])
            else:
                memories.restore(v["m"])
            self._mem_undo = None
            self.note.setText("🧠 Undone.")
        elif what == "manage":
            self.manage_memory()
        self.update_memory_button()

    # ------------------------------------------------------------------ scheduled jobs
    def schedule_tick(self) -> None:
        """Start a scheduled job that is due (one at a time, never while something else runs)."""
        if self.worker or self.queued or self.carry_on or self.task_running():
            return
        if not hasattr(self, "free_watch"):
            self.free_watch = scheduler.FreeWatch()
        try:
            due = scheduler.due(self.free_watch, self.win.runtime.pids())
        except Exception:  # noqa: BLE001
            return
        if due:
            self.run_scheduled(due[0])

    def run_scheduled(self, j: dict) -> None:
        n = j["runs"] + 1
        ctx = [f"[Scheduled job “{j['title']}”, run {n}" + (f" of {j['times']}" if j["times"] else "") + "."]
        if j["last_result"]:
            ctx.append(f"The last run's result: {j['last_result'][:1500]}")
            if j["report"] == "changes":
                ctx.append("If nothing is different from that, start your summary with “No change.” and keep it "
                           "to one line.")
        msg = {"role": "user", "content": j["request"] + "\n\n" + " ".join(ctx) + "]",
               "show": f"⏰ {j['title']}", "scheduled": j["id"], "chips": []}
        scheduler.update(j["id"], next=time.time() + 3600)      # (not started twice; ran() sets the real next)
        if self.win.model_ready():
            return self.dispatch(msg)
        msg["queued"] = True
        self.history.append(msg)
        self.queued = msg
        self._loading.start()
        self.render()
        self.win.ensure_running("chat", self.flush_queued)

    def schedule_done(self, task: Task) -> None:
        sid = task.data.get("schedule")
        if not sid:
            return
        j = next((x for x in scheduler.load() if x["id"] == sid), None)
        if j is None:
            return
        result = task.data.get("summary") or task.status
        if task.status != "done":
            scheduler.update(sid, next=time.time() + max(5.0, j["every"] or 10) * 60)   # try again later
            return
        scheduler.ran(sid, result)
        if j["report"] == "always" or not result.lower().startswith("no change"):
            desk.notify(f"⏰ {j['title']}", result[:200])
        self.update_schedule_note()

    def update_schedule_note(self) -> None:
        n = len([j for j in scheduler.active() if not j.get("paused")])
        self.schedb.setVisible(n > 0)
        self.schedb.setText(str(n))
        self.schedb.setToolTip(f"{n} scheduled job{'s' if n != 1 else ''} (they run while the AI Kit is open). "
                               "Click to see, pause or cancel them.")

    def manage_schedules(self) -> None:
        from ..schedule_ui import ScheduleDialog
        ScheduleDialog(self, self.run_now).exec()
        self.update_schedule_note()

    def run_now(self, sid: str) -> None:
        j = next((x for x in scheduler.load() if x["id"] == sid), None)
        if j and not (self.worker or self.queued or self.task_running()):
            self.run_scheduled(j)

    def manage_skills(self) -> None:
        from ..skills_ui import SkillsDialog
        d = SkillsDialog(self, self.win.state)
        d.use.connect(lambda name: (self.input.setPlainText(f"/{name} "), self.input.setFocus(),
                                    self.input.moveCursor(QTextCursor.End)))
        d.exec()

    def manage_memory(self) -> None:
        from ..memory_ui import MemoryDialog
        MemoryDialog(self, self.win.state).exec()
        self.mem_block = None
        self.update_memory_button()

    def memory_command(self, text: str) -> bool:
        """/remember …, /forget …, /memory, /nomemory: handled here, not sent to the model."""
        cmd, _, rest = text.partition(" ")
        cmd, rest = cmd.lower(), rest.strip()
        if cmd == "/remember" and rest:
            m, old = memories.add(rest, source="typed", by="you")
            self.memory_event({"action": "saved", "m": m, "old": old})
        elif cmd == "/forget" and rest:
            hits = memories.find(rest)
            if len(hits) == 1:
                memories.delete(hits[0]["id"])
                self.memory_event({"action": "forgot", "m": hits[0]})
            else:
                self.note.setText(f"🧠 {'No memory matches' if not hits else f'{len(hits)} memories match'} "
                                  f"“{html.escape(rest)}”. <a href='mem:manage'>Manage memory</a>")
        elif cmd in ("/memory", "/memories"):
            self.manage_memory()
        elif cmd in ("/nomemory", "/incognito"):
            self.set_no_memory(True)
            self.note.setText("🧠 This chat does not use memory (it reads none and saves none).")
        else:
            return False
        self.input.clear()
        return True

    # ------------------------------------------------------------------ condensing (/compact)
    @staticmethod
    def take_compact(conv: Conv) -> bool:
        asked, conv.compact_asked = conv.compact_asked, False
        return asked

    def compact_now(self) -> None:
        """Make room in the model's memory: a running task condenses its older steps at its next step; a paused
        task's steps are condensed now; a plain conversation becomes a short summary (the messages stay on screen)."""
        if self.task_here():
            self.conv.compact_asked = True
            self.live["say"] = "Condensing earlier steps at the next step…"
            self.note.setText("It condenses its earlier steps at its next step.")
            return
        if self.worker or self.queued:
            self.note.setText("The model is busy: condense when the current work is done.")
            return
        if not self.win.model_ready():
            self.note.setText("Load the model first (condensing is written by the model).")
            return
        paused = next((self.task_of(m["task"]) for m in reversed(self.history) if m["role"] == "assistant"
                       and m.get("task")), None)
        if paused and paused.status not in ("stopped", "interrupted", "failed"):
            paused = None
        cut = self.summary_point()
        convo = [m for m in self.history[cut + 1:] if not m.get("failed") and not m.get("queued")]
        if not paused and len(convo) < 2:
            self.note.setText("Nothing to condense yet.")
            return
        rt = self.win.runtime
        before = self.used_tokens
        prev = self.history[cut]["summary"] if cut >= 0 else ""

        def run(emit, w):
            if paused:
                a = Agent(paused, rt, rt.llm.choice, True, lambda *_: None, lambda: w.cancelled)
                ok = a.compact(force=True)
                paused.save()
                emit("done", ("task", ok))
                return
            text = "\n\n".join(f"{m['role'].upper()}: {m['content'][:4000]}" for m in convo)
            body = {"model": "local", "max_tokens": 1200, "chat_template_kwargs": {"enable_thinking": False},
                    "messages": [{"role": "user", "content":
                                  "Summarise this conversation for yourself so it can go on without the full text: "
                                  "what was asked, what was answered or decided, facts, names, numbers, files and "
                                  "anything still open. At most 300 words." +
                                  (f"\n\nAn earlier summary:\n{prev}" if prev else "") + "\n\n" + text}]}
            with _post(f"http://127.0.0.1:{PORTS['llm']}/v1/chat/completions", body, 600) as r:
                out = json.load(r)["choices"][0]["message"].get("content") or ""
            emit("done", ("chat", re.sub(r"(?s)<think>.*?</think>", "", out).strip()))

        def event(kind, v):
            if kind == "done":
                what, val = v
                if what == "task":
                    self.say_note("Condensed the paused task's earlier steps: Resume carries on with less to "
                                      "read." if val else "That task is too short to condense.")
                elif val:
                    convo[-1]["summary"] = val
                    self.used_tokens = max(0, int((len(val) + 2000) / 3.5)) if before else 0
                    self.show_meter()
                    self.say_note("Condensed: the model now sees a short summary of the messages above the line.")
                    self.keep()
            elif kind == "error":
                self.say_note(f"Could not condense: {str(v)[:200]}")
            elif kind == "finished":
                self.worker = None
                self.set_busy(False)
                self.render()

        self.note.setText("Condensing…")
        self.start_worker(run, event)
        self.set_busy(True)
        self.worker.start()

    def start_worker(self, run, event) -> Worker:
        """Do `run` in the background for this conversation; its events are handled for it, on screen or not."""
        conv = self.conv
        self.finished_away = None if self.finished_away is conv else self.finished_away

        def handle(kind, v) -> None:
            with self.on(conv):
                event(kind, v)
            if kind == "finished":
                if conv is not self.shown and self.worker is None:
                    self.finished_away = conv
                self.update_away()
        self.worker = Worker(run)
        self.worker.conv = conv
        self.worker.event.connect(handle)
        return self.worker

    def ask(self) -> None:
        text = self.input.toPlainText().strip()
        if self.editing is not None and (text or self.chips.chips):
            if self.apply_edit(text):
                return
        if text in ("/compact", "/condense"):
            self.input.clear()
            return self.compact_now()
        if text.startswith("/") and self.memory_command(text):
            return
        if text.startswith("/skills"):
            self.input.clear()
            return self.manage_skills()
        sk = skills.get(text.split()[0], self.win.state) if text.startswith("/") and len(text) > 1 else None
        skill_note = (f"[Use the skill {sk['name']}: call use_skill first and follow it.]\n"
                      if sk and sk["on"] else "")         # /name: use that skill for this message
        if skill_note and not self.tools_on():          # a plain chat has no tools: the skill goes in the message
            skill_note = f"[Skill {sk['name']}]\n{skills.body(sk)}\n\n[My request]\n"
        working = self.task.id if self.task_here() else self.carry_on if self.carry_here() and not self.worker else None
        if self.rewound and not working and self.elsewhere() and (text or self.chips.chips):
            self.note.setText("Another chat is being worked on: this task can carry on when that is done (or paused).")
            return
        rewound, self.rewound = (self.rewound, None) if not working else (None, None)
        if rewound and not self.worker and (text or self.chips.chips):
            working = rewound                          # just rewound: this says what to do differently
        if working and (text or self.chips.chips):     # a message for the task at work (or about to carry on)
            chips = self.chips.take()
            full = skill_note + text + spell_out(chips, self.conv_folder())
            self.notes.append(full)
            self.input.clear()
            self.answered(working)
            self.history.append({"role": "user", "content": full, "show": text, "note": True,
                                 "during": working, "t": time.time(),
                                 "chips": [f"{c.icon()} {c.label()}" for c in chips]})
            self.keep()
            self.render()
            if rewound:
                self.resume(rewound)                   # carries on from the rewound point with this message
            return
        if (not text and not self.chips.chips) or self.here() or self.queued:
            return
        chips = self.chips.chips
        attached = [c for c in chips if c.kind == "attach"]
        # about 3.5 characters per token: say so before sending more than the model can hold
        size = (sum(len(m["content"]) if isinstance(m["content"], str) else 6000 for m in self.messages(text_only=True))
                + len(text) +
                sum(len(c.text) for c in attached)) / 3.5 + 1000
        ctx = self.context()
        if size > ctx:
            QMessageBox.information(self, "Too long for the model's memory",
                                    f"This chat with your message is about {size / 1000:.0f}k tokens, but the model "
                                    f"holds {ctx // 1000}k. Choose a bigger Memory in the model settings, start a "
                                    "New chat, or attach less.")
            return
        chips = self.chips.take()
        self.input.clear()
        self.note.clear()
        msg = {"role": "user", "content": skill_note + text + spell_out(chips, self.conv_folder()), "show": text,
               "chips": [f"{c.icon()} {c.label()}" for c in chips], "_chips": chips}
        self.behind = self.elsewhere() is not None       # one model: the work in the other chat comes first
        if self.win.model_ready() and not self.behind:
            return self.dispatch(msg)
        # not loaded yet: show the message now, send it when the model is up
        msg["queued"] = True
        self.history.append(msg)
        self.queued = msg
        if self.behind:
            self._loading.start()
            self.set_busy(False)
            return self.render()
        self._loading.start()
        self.set_busy(False)
        self.render()
        self.win.ensure_running("chat", self.flush_queued)

    def _loading_tick(self) -> None:
        if self.carry_on and (self.queued is None or self.behind):
            if self.win.load_progress() is None and not self.win.model_ready():     # the load failed or was cancelled
                self.carry_on = None
                if self.queued is None:
                    self._loading.stop()
                self.note.setText(f"The model did not load ({self.win.last_error() or 'cancelled'}): the task is "
                                  "paused. Press Resume when the model is loaded.")
            self.render()
            return
        if self.queued is None:
            self._loading.stop()
            return
        if self.behind:                          # waits for the work in another conversation
            if self.worker or (not self.win.model_ready() and (self.win.load_progress() is not None or
                                                               self.win.mode["id"] != "chat")):
                return self.render()
            self.behind = False
            if self.win.ensure_running("chat", self.flush_queued):
                self.flush_queued()
            return
        if self.win.load_progress() is None and not self.win.model_ready():   # the start failed or was cancelled
            return self.start_failed(self.win.last_error() or "the model did not start")
        self.render()

    def flush_queued(self) -> None:
        msg, self.queued = self.queued, None
        self._loading.stop()
        if msg is None:
            return
        if msg in self.history:
            self.history.remove(msg)
        msg.pop("queued", None)
        self.dispatch(msg)

    def start_failed(self, err: str) -> None:
        """The model could not be loaded: keep the message, and say why."""
        msg, self.queued = self.queued, None
        self._loading.stop()
        if msg is None:
            return
        msg.pop("queued", None)
        msg["failed"] = True
        msg.pop("_chips", None)
        self.history.append({"role": "assistant", "failed": True,
                             "content": f"*Could not load the model: {err}*\n\nChange the model settings above, or "
                                        "press ⋯ → Try again."})
        self.keep()
        self.render()
        self.set_busy(False)

    def dispatch(self, msg: dict) -> None:
        chips: list[Chip] = msg.pop("_chips", [])
        attached = [c for c in chips if c.kind == "attach"]
        refs = [c.path for c in chips if c.kind != "attach" and c.path]
        if refs:                    # files the message points at (kept for a task, also across "ask me first")
            self._refs = refs
        if self.tools_on():
            asked = next((m for m in reversed(self.history[-2:]) if m.get("questions")), None)
            if asked and self.history[-1] is asked:          # these are the answers to its questions
                msg["content"] = (f"{asked['questions']}\n\nThe questions I asked first:\n{asked['content']}\n\n"
                                  f"The user's answers:\n{msg['content']}")
                return self.start_task(msg, attached, request=asked["questions"])
            if self.win.state.get("agent.ask_first", False) and not attached:
                return self.ask_questions(msg)
            return self.start_task(msg, attached)
        if attached:
            msg["content"] = (msg["content"] or "Here is a file.") + "".join(
                f"\n\n--- {c.name} ---\n```\n{c.text}\n```" for c in attached)
        pics = [c.path for c in chips if c.kind == "file" and Path(c.path).suffix.lower() in PICTURE_FILES]
        if pics:                                 # a plain chat with a model that sees: the pictures go along
            msg["images"] = pics[:6]
        self.history.append(msg)
        self.answer, self.thinking = "", ""
        settings = self.win.current_settings()
        msgs = self.messages()
        if self.mem_block and getattr(self, "mem_ids", None):       # counted once per conversation
            memories.used(self.mem_ids)
            self.mem_ids = []
        self.t0 = time.time()

        def run(emit, w: Worker):
            body = {"model": "local", "messages": msgs, "stream": True, "max_tokens": 8192,
                    "stream_options": {"include_usage": True},
                    "chat_template_kwargs": {"enable_thinking": settings["thinking"]}}
            if not settings["thinking"]:
                body["reasoning_effort"] = "none"
            pace, n = Pace(), 0
            with _post(f"http://127.0.0.1:{PORTS['llm']}/v1/chat/completions", body, 1800) as r:
                for raw in r:
                    if w.cancelled:
                        return
                    line = raw.decode().strip()
                    if not line.startswith("data:") or line.endswith("[DONE]"):
                        continue
                    j = json.loads(line[5:])
                    if j.get("usage"):
                        from ..agent.context import breakdown, measure
                        u = j["usage"]
                        done = u.get("completion_tokens") or 0
                        pace.counted(done)
                        total = (u.get("prompt_tokens") or 0) + done
                        emit("usage", {"total": total, "parts": breakdown(measure(msgs), total, done)})
                    for ch in j.get("choices", []):
                        d = ch.get("delta", {})
                        think = d.get("reasoning_content") or d.get("reasoning") or ""
                        piece = d.get("content") or ""
                        if think or piece:
                            n += 1
                            pace.add(think + piece)
                            if n % 8 == 0:
                                emit("speed", pace.now())
                        if think:
                            emit("think", think)
                            peek.text("chat", think, True)
                        if piece:
                            emit("text", piece)
                            peek.text("chat", piece)

        self.start_worker(run, self._event)
        self.set_busy(True)
        self.worker.start()
        self.render()

    def _event(self, kind: str, v) -> None:
        if kind == "text":
            self.answer += v
            self.soon(60)
        elif kind == "think":
            self.thinking += v
            if len(self.thinking) % 200 < len(v):
                self.render()
        elif kind == "speed":
            self.speed.emit(v)
        elif kind == "usage":
            self.set_usage(v)
        elif kind == "error":
            self.failed = str(v)
        elif kind == "finished":
            if getattr(self, "failed", None):   # shown, but not sent to the model again
                if "Connection refused" in self.failed or "Remote end closed" in self.failed:
                    self.failed = "the model is not running (press Load model)"
                self.history[-1]["failed"] = True
                self.history.append({"role": "assistant", "failed": True,
                                     "content": (self.answer + "\n\n" if self.answer else "") + f"*Error: {self.failed}*"})
                self.failed = None
            else:
                a = {"role": "assistant", "content": self.answer or "*(no answer)*"}
                if self.thinking:
                    a["thinking"] = self.thinking
                self.history.append(a)
                self.win.finished_job("Answer ready", self.answer[:120], time.time() - self.t0)
            self.worker = None
            self.speed.emit(None)
            self.keep()
            self.render()
            self.set_busy(False)

    # ------------------------------------------------------------------ tasks
    def earlier(self) -> str:
        """The conversation so far, short, for a new task in the same chat (results by their full paths)."""
        lines = []
        cut = self.summary_point()
        if cut >= 0:
            lines.append("(Summary of the conversation before: " + self.history[cut]["summary"] + ")")
        recent = self.history[cut + 1:][-8:]      # (the new message is not in the history yet)
        first = next((m for m in self.history if m["role"] == "user" and not m.get("failed")), None)
        if first is not None and first not in recent and cut < 0:   # the job it is all about (it fell out of
            lines.append("User (the first request): " + first["content"][:2500])   # the last 8 messages once)
            lines.append("…")
        for m in recent:
            if m.get("failed") or m.get("queued"):
                continue
            if m["role"] == "user":
                lines.append("User: " + m["content"][:1500])
            else:
                lines.append("Assistant: " + m["content"][:1500])
                t = self.task_of(m["task"]) if m.get("task") else None
                if t and t.data["files"]:
                    lines.append(f"(files it made, in {t.workspace}: " + ", ".join(t.data["files"][:40]) + ")")
        ws = self.conv_folder()
        if lines and ws and ws.is_dir():          # what is in the folder now (a QR code alone said nothing)
            lines.append(f"(The conversation's folder, {ws}, holds: {folder_overview(ws)})")
        return ("Earlier in this conversation:\n" + "\n".join(lines) + "\n\nNew message:\n") if lines else ""

    def conv_folder(self) -> Path | None:
        """The folder of this conversation: where its first task put its results (follow-ups work there too)."""
        for m in reversed(self.history):
            t = self.task_of(m["task"]) if m.get("task") else None
            if t:
                return t.workspace
        return None

    def start_task(self, msg: dict, attached: list[Chip] | None = None, request: str | None = None) -> None:
        attached = attached or []
        text = msg["show"]
        request = request or text or (attached[0].name if attached else "") or msg["content"][:200]
        task = Task.new(request or "files", title=request, workspace=self.conv_folder())
        if msg.get("scheduled"):
            task.data["schedule"] = msg["scheduled"]
        task.data["skills_off"] = list(self.win.state.get("skills.off", []))
        task.data["skills_block"] = skills.listing(self.win.state)
        task.data["memory"] = self.memory_mode()
        if task.data["memory"] != "off":
            task.data["memory_block"], task.data["memory_used"] = memories.block(request)
        task.data["mode"] = mode_now(self.win.state)
        talk = [m for m in self.history if m["role"] in ("user", "assistant") and not m.get("failed") and not m.get("queued")]
        task.data["said_before"] = [m["content"][:1500] for m in talk if m["role"] == "user"][-6:]   # (for the safety check)
        task.data["answered_before"] = talk[-1]["content"][-900:] if talk and talk[-1]["role"] == "assistant" else ""
        if self.conv_folder() is None and task.data["memory"] != "off":      # a new chat: what was made before, briefly
            task.data["projects_block"] = projects_block(task)
        content = self.bring_in(task, msg["content"])
        if attached:                            # attached files go in the task folder, and into the message
            inputs = task.workspace / "inputs"
            inputs.mkdir(exist_ok=True)
            budget = 40_000
            for c in attached:
                (inputs / c.name).write_text(c.text)
                if len(c.text) <= budget:
                    content += f"\n\n--- inputs/{c.name} ---\n```\n{c.text}\n```"
                    budget -= len(c.text)
                else:
                    content += f"\n\n(Attached: inputs/{c.name}, {len(c.text):,} characters: read it with read_file.)"
        before = self.earlier()
        if before:
            task.data["earlier"] = before[:6000]      # (the fresh-eyes review reads it with the request)
        task.messages.append({"role": "user", "content": before + content})
        task.save()
        msg["task"] = task.id
        self.history.append(msg)
        self.keep()
        self.run_task(task)

    def follow_up(self, conv: Conv, text: str) -> None:
        """A message sent just as the task ended: a new task in the same conversation."""
        if self.worker or self.win.closing:
            conv.history.append({"role": "user", "content": text, "show": text, "failed": True})
            return
        with self.on(conv):
            self.start_task({"role": "user", "content": text, "show": text})

    def bring_in(self, task, content: str) -> str:
        """Files the message points at that the Agent's tools cannot reach (outside the kit's outputs) are
        linked into the task's inputs/ folder, and the message names them there."""
        from ..agent.tools import _out
        refs, self._refs = getattr(self, "_refs", []), []
        roots = [task.workspace.resolve(), _out().resolve()]
        for ref in dict.fromkeys(refs):
            p = Path(ref)
            try:
                rp = p.resolve()
            except OSError:
                continue
            if not rp.is_file() or any(r == rp or r in rp.parents for r in roots):
                continue
            inputs = task.workspace / "inputs"
            inputs.mkdir(parents=True, exist_ok=True)
            dst, n = inputs / p.name, 1
            while dst.exists():
                n += 1
                dst = inputs / f"{p.stem}-{n}{p.suffix}"
            try:
                os.link(rp, dst)                 # no second copy on the disk when it can be helped
            except OSError:
                shutil.copy2(rp, dst)
            content = content.replace(str(ref), f"inputs/{dst.name}")
        return content

    def resume(self, tid: str) -> None:
        if self.elsewhere() and self.worker:
            self.note.setText("Another chat is being worked on. Resume this task when that is done (or paused).")
            return
        if self.worker or (self.queued and not self.behind):
            return
        t = self.task_of(tid)
        if not t:
            return
        if not self.win.model_ready():
            self.wait_for_model(tid)
            if not self.win.model_ready() and self.win.load_progress() is None:   # could not even start loading
                self.win.ensure_running("chat", lambda: None)
            return
        self.carry_on = None
        if self.queued is None:
            self._loading.stop()
        self.say_note("")
        self._tasks.pop(tid, None)
        if not any(m.get("task") == tid for m in self.history):     # resumed from another chat
            self.history.append({"role": "user", "content": t.data["request"], "show": t.data["request"], "task": tid})
        self.run_task(t)

    # ------------------------------------------------------------------ rewinding
    def rewind(self, tid: str, n: int) -> None:
        """Back to just before a step: the task's conversation and its folder's files as they were then (files
        made later are moved to rewound/, nothing is deleted). Then say what to do differently, or Resume."""
        from ..agent import checkpoints
        t = self.task_of(tid)
        if not t or n not in checkpoints.available(t):
            self.note.setText("That point can no longer be rewound to (older tasks have no checkpoints).")
            return
        if QMessageBox.question(self, "Rewind", "Go back to just before this step?\n\nThe task forgets what it did "
                                "after it, and files it made or changed after it are moved to its “rewound” folder. "
                                "Then tell it what to do differently, or press Resume.") != QMessageBox.Yes:
            return
        if self.task_running() and self.task.id == tid:
            self.stop_task()
        if self.carry_on == tid:
            self.carry_on = None
            self._loading.stop()
        r = checkpoints.restore(t, n)
        self._tasks[tid] = t
        steps = sum(1 for x in t.data["log"] if x["kind"] == "tool")
        for m in self.history:                 # its old verdict no longer holds
            if m["role"] == "assistant" and m.get("task") == tid:
                m["content"] = (f"*Rewound to after step {steps}. Tell it what to do differently, or press "
                                "Resume.*")
        later = [m for m in self.history if m.get("note") and m.get("during") == tid and
                 m.get("t", 0) > (t.data["log"][-1]["t"] if t.data["log"] else 0)]
        self.history = [m for m in self.history if m not in later]
        self.keep()
        self.set_busy(False)
        self.render()
        self.note.setText(f"Rewound: {len(r['moved'])} later file(s) moved aside, {len(r['restored'])} put back. "
                          "Type what to do differently (it goes to this task), or press Resume." if r["aside"] else
                          "Rewound. Type what to do differently (it goes to this task), or press Resume.")
        self.rewound = tid
        self.input.setFocus()

    def edit_message(self, i: int) -> None:
        """Start changing one of your messages: its text goes in the box. Nothing is undone yet: Send replaces it
        (apply_edit), Esc or "cancel" keeps it as it was."""
        if not (0 <= i < len(self.history)) or self.history[i]["role"] != "user" or self.history[i].get("queued"):
            return
        if self.editing is None:
            self._draft = self.input.toPlainText()        # what was in the box: back on cancel
        self.editing = i
        m = self.history[i]
        self.input.setPlainText(m.get("show", m["content"]))
        self.input.setFocus()
        self.input.moveCursor(QTextCursor.End)
        self.note.setText("✎ Editing your message: change it and press Send. Work done after it is undone and done "
                          "again with the new words. Esc cancels.")
        self.render()

    def cancel_edit(self) -> None:
        if self.editing is None:
            return
        self.editing = None
        self.input.setPlainText(getattr(self, "_draft", ""))
        self.note.clear()
        self.render()

    def apply_edit(self, text: str) -> bool:
        """Send pressed while editing message `self.editing`. Returns True when it was handled here (False: the
        caller sends `text` as a new message, after the conversation was cut back to before the old one)."""
        from ..agent import checkpoints
        i, self.editing = self.editing, None
        self.note.clear()
        if i is None or i >= len(self.history):
            return False
        if self.elsewhere():                             # one model: the work here cannot start again now
            self.editing = i
            self.note.setText("Another chat is being worked on. Change this message when that is done (or paused).")
            return True
        m = self.history[i]
        if m.get("show", m["content"]) == text and not self.chips.chips:
            self.input.clear()                           # unchanged: nothing to do
            self.render()
            return True
        if m.get("note") and m["content"] in self.notes:   # not read by the task yet: just change it
            k = self.notes.index(m["content"])
            self.notes[k] = text
            m["content"] = m["show"] = text
            self.input.clear()
            self.keep()
            self.render()
            return True
        tid = m.get("during") if m.get("note") else None
        t = self.task_of(tid) if tid else None
        mark = next((e for e in (t.data["log"] if t else []) if e["kind"] == "user" and e.get("text") == m["content"]),
                    None)
        point = mark.get("ckpt") if mark else None
        if t and (point is None or point not in checkpoints.available(t)):
            tid = None                                   # (no checkpoint to go back to: treated as a new message)
        later = [x for x in self.history[i:] if x is not m]
        later_tasks = list(dict.fromkeys(x["task"] for x in later if x.get("task") and x.get("task") != tid))
        if m.get("task") and not m.get("note"):
            later_tasks.insert(0, m["task"])
        steps = sum(1 for x in (t.data["log"] if t else []) if x["kind"] == "tool" and mark and x["t"] > mark["t"])
        for lt in later_tasks:
            tk = self.task_of(lt)
            steps += sum(1 for x in (tk.data["log"] if tk else []) if x["kind"] == "tool")
        if steps and QMessageBox.question(
                self, "Replace your message", f"Replace your message and undo the {steps} step{'s' * (steps != 1)} "
                "done after it?\n\nFiles made or changed after it are moved to the task's “rewound” folder "
                "(nothing is deleted). Then the work is done again with your new words.") != QMessageBox.Yes:
            self.editing = i                             # still editing
            self.render()
            return True
        if self.worker:                                  # a task or an answer in progress stops first
            if self.task_running():
                self.stop_task()
            else:
                self.worker.cancelled = True
                self.worker.wait(5000)
            QApplication.processEvents()
        if self.carry_on:
            self.carry_on = None
            self._loading.stop()
        for lt in reversed(later_tasks):                 # the newest first, back to the first one's start
            tk = self.task_of(lt)
            if tk and checkpoints.available(tk):
                checkpoints.restore(tk, checkpoints.available(tk)[0])
                tk.status = "rewound"
                tk.save()
        if tid:                                          # a message sent while a task worked: back to just before it
            checkpoints.restore(t, point)
            self._tasks[tid] = t
            bubble = next((x for x in self.history if x["role"] == "assistant" and x.get("task") == tid), None)
            self.history = [x for x in self.history[:i]] + ([bubble] if bubble else [])
            if bubble:
                bubble["content"] = "*Carrying on with your changed message…*"
            self.notes = []
            self.rewound = tid                           # ask() sends the new text to this task and resumes it
            self.keep()
            return False
        self.history = self.history[:i]
        self.notes = []
        self.keep()
        self.render()
        self.set_busy(False)
        return False

    def wait_for_model(self, tid: str) -> None:
        """Carry on with task `tid` by itself once the model is loaded (after a reload with new settings, or
        Resume while it is not loaded); meanwhile the chat shows the loading."""
        if self.task_conv and self.task_conv[0] == tid and self.task_conv[1] is not self.conv:
            with self.on(self.task_conv[1]):       # the task of another conversation than the one on screen
                return self.wait_for_model(tid)
        self.task_conv = (tid, self.conv)
        self.carry_on, self.carry_conv = tid, self.conv
        self.history = [m for m in self.history if not m.get("queued")]
        if not self.win.model_ready() and self.win.load_progress() is None:
            self.win.ensure_running("chat", lambda: None)
        self._loading.start()
        self.set_busy(True)
        self.render()

    def on_started(self) -> None:
        """The model is up (again): the context ring takes its new size; a waiting task carries on."""
        super().on_started()
        self.show_meter()
        tid, conv = self.carry_on, self.carry_conv
        if not self.worker and not tid:
            self.warm_up()
        if tid and conv and not self.worker:
            def go() -> None:
                with self.on(conv):
                    self.resume(tid)
            QTimer.singleShot(0, go)

    def warm_up(self) -> None:
        """The model reads its instructions now, while the user types, or gets them back from a file (agent/warm.py)."""
        from ..agent import loop, warm
        from ..agent import tools as T
        rt, st = self.win.runtime, self.win.state
        groups = loop.live_groups(rt, self.bar.groups(), self.memory_mode())
        text = loop.fixed_text(rt, groups, st.get("chat.instructions", "").strip(), skills.listing(st))
        thinking = bool(rt.llm.choice and rt.llm.choice.thinking)
        threading.Thread(target=lambda: warm.use(rt, text, T.specs(groups), thinking=thinking), daemon=True).start()

    def carry_on_bubble(self) -> str:
        c = theme.C
        t = self.task_of(self.carry_on)
        p = self.win.load_progress()
        title = html.escape(t.data["title"][:70]) if t else "the task"
        if p is None:
            line = "⏳ Starting the model…" if not self.win.model_ready() else "▶ Carrying on…"
            sub = ""
        else:
            secs, est, step = p
            line = f"⏳ <b>Loading the model</b> · {secs} s" + (f" of about {est} s" if est else "")
            sub = (f"<p style='color:{c['muted']};font-size:small;margin:2px 0'>{html.escape(step[:160])}</p>")
            if est:
                done = min(1.0, secs / max(est, 1))
                sub += (f"<table width='60%' cellspacing='0' cellpadding='0'><tr>"
                        f"<td width='{max(1, int(done * 100))}%' bgcolor='{c['accent']}' height='4'></td>"
                        f"<td bgcolor='{c['surface']}'></td></tr></table>")
        ctx = self.win.current_settings().get("context")
        mem = f" (memory {ctx // 1024}k)" if ctx else ""
        before = ""
        if t:
            notes = self.notes_of(t)
            pieces = self.split_log(t.data["log"], notes)
            shown = t.id in self.open_steps
            before = "".join(self.piece_html(t, pc, shown, last=6) + self.note_html(nt) for pc, nt in zip(pieces, notes))
            before += self.piece_html(t, pieces[-1], shown, last=10)
        return before + self.ai_html(f"<p style='margin:0 0 4px 0'>{line}</p>{sub}<p style='color:{c['muted']};margin:4px 0'>"
                            f"“{title}” carries on by itself as soon as the model is ready{mem}. Nothing to press."
                            f"</p>", tint=c["ai"])

    def run_task(self, task: Task) -> None:
        rt = self.win.runtime
        choice = rt.llm.choice
        if choice is None:
            self.note.setText("The model is not loaded: press Load model.")
            return
        task.status = "running"
        task.save()
        self.task = task
        conv = self.conv
        self.task_conv = (task.id, conv)
        self.live = {"say": "Starting…", "text": "", "think": "", "t0": time.time()}
        keep = self.win.state.get("chat.keep_llm", False)
        instructions = self.win.state.get("chat.instructions", "").strip()

        def run(emit, w):
            Agent(task, rt, choice, keep, emit, lambda: w.cancelled, choice.thinking, instructions,
                  groups=self.bar.groups, inbox=lambda: self.take_notes(conv),
                  wants_compact=lambda: self.take_compact(conv)).run()

        self.start_worker(run, lambda k, v: self._task_event(k, v, task)).task = task
        self.set_busy(True)
        self.worker.start()
        self.render()

    def _task_event(self, kind: str, v, task: Task) -> None:
        if kind == "say":
            self.live["say"] = str(v)
        elif kind == "log":
            self.live["text"], self.live["think"] = "", ""
            if v.get("files"):
                self.pane.refresh()
        elif kind == "text":
            self.live["text"] += v
        elif kind == "think":
            self.live["think"] += v
        elif kind == "speed":
            self.speed.emit(v)
            return
        elif kind == "usage":
            self.set_usage(v)
            return
        elif kind == "memory":
            self.memory_event(v)
            return
        elif kind == "mode":                          # you approved its plan: it works on in this mode
            self.win.set_agent_mode(v)
            return
        elif kind == "workspace":                    # it opened an earlier project: its files show in the results panel
            self._tasks[task.id] = task
            self.pane.refresh()
        elif kind == "question":
            for m in self.history:                   # an earlier question that timed out is not waiting any more
                if m.get("ask") and m.get("during") == task.id:
                    m["ask"]["answered"] = True
            if v:
                self.history.append({"role": "assistant", "content": v["question"], "note": True, "during": task.id,
                                     "t": time.time(), "ask": {"card": v.get("card"), "choices": v["choices"], "default": v["default"],
                                                               "minutes": v["minutes"], "answered": False}})
                self.say_note("❓ The task asks you something (above): click an answer or type it.")
                self.tools_changed()
                desk.notify("The plan is ready" if (v.get("card") or {}).get("plan") else "The AI Kit asks you something", v["question"][:200])
                if self.visible_now():
                    self.input.setFocus()
            self.keep()
            self.render()
            return
        elif kind == "schedule":
            self.update_schedule_note()
            if v:
                self.say_note(f"⏰ Scheduled “{html.escape(v['title'])}”: {html.escape(scheduler.describe(v))} · "
                                  "<a href='sched:'>Scheduled jobs</a>")
            return
        elif kind == "skill":
            self.say_note(f"📘 Saved the skill <b>{html.escape(v['name'])}</b>: type /{html.escape(v['name'])} to "
                              "use it · <a href='skills:'>Manage skills</a>")
            return
        elif kind == "cache":
            if self.visible_now():
                self.meter.cache = v
            return
        elif kind == "error":
            self.failed = str(v)
        elif kind == "finished":
            self.worker = None
            self.task = None
            self.speed.emit(None)
            keep_note = self.note.text() if self.note.text()[:1] in ("🧠", "⏰", "📘") else ""
            self.say_note(keep_note)   # (a memory, schedule or skill saved during the task stays, with its links)
            err = getattr(self, "failed", None)
            self.failed = None
            if task.status == "running":            # ended without a verdict (should not happen)
                task.status = "failed" if err else "stopped"
                task.save()
            text = task.data.get("summary") or ""
            if task.status == "stopped":
                text = "*Paused. Press Resume to carry on where it left off.*"
            elif task.status == "failed":
                text = f"*The task stopped because of a problem: {err or 'unknown'}.* Press Resume to try again."
            a = {"role": "assistant", "content": text or "*(no answer)*", "task": task.id}
            old = next((i for i, m in enumerate(self.history) if m["role"] == "assistant" and m.get("task") == task.id), None)
            if old is not None:                     # a resumed task: its earlier verdict is replaced
                self.history[old] = a
            else:
                self.history.append(a)
            if task.data.get("stop_reason"):
                a["content"] = f"*{task.data.pop('stop_reason')}*"
                task.save()
            self.keep()
            self._tasks[task.id] = task
            store.tidy(task)
            self.schedule_done(task)
            secs = time.time() - self.live["t0"]
            self.win.finished_job("Task done" if task.status == "done" else f"Task {task.status}",
                                  task.data["title"], secs)
            self.set_busy(False)
            self.render()
            self.pane.refresh()
            left, self.notes = (([], self.notes) if self.carry_on == task.id else (self.notes, []))
            if left and (self.visible_now() or task.status == "done"):      # sent just as it ended
                self.history = [m for m in self.history if not (m.get("note") and m["content"] in left)]
                text = "\n\n".join(left)
                if task.status == "done":          # a follow-up
                    conv = self.conv
                    QTimer.singleShot(0, lambda: self.follow_up(conv, text))
                else:                              # stopped: give it back rather than lose it
                    self.input.setPlainText(text)
                    self.keep()
                    self.render()
            return
        self.soon()

    @staticmethod
    def take_notes(conv: Conv) -> list[str]:
        """For the task's thread: the messages typed since it last looked."""
        out = []
        while conv.notes:
            out.append(conv.notes.pop(0))
        return out

    # ------------------------------------------------------------------ questions first
    def ask_questions(self, msg: dict) -> None:
        """'Ask me questions first': one quick look at the request; questions only if they matter."""
        text = msg["content"]
        self.history.append(msg)
        self.keep()
        prompt = ("Someone is about to leave you alone with this job for a long time:\n\n" + text + "\n\nIf it is "
                  "a simple question, or clear enough to do well, reply with exactly: NONE\nOtherwise ask at most "
                  "3 short numbered questions whose answers would change the result a lot (who it is for, length, "
                  "style…), each with the choice you would make in brackets. Nothing else.")

        before = self.earlier()

        def run(emit, w):
            body = {"model": "local", "messages": [{"role": "user", "content": before + prompt}],
                    "max_tokens": 600, "chat_template_kwargs": {"enable_thinking": False},
                    "reasoning_effort": "none"}
            with _post(f"http://127.0.0.1:{PORTS['llm']}/v1/chat/completions", body, 600) as r:
                emit("questions", json.load(r)["choices"][0]["message"].get("content") or "")

        def event(kind, v):
            if kind == "questions":
                self.qs = re.sub(r"<think>.*?</think>", "", v, flags=re.S).strip()
            elif kind == "error":
                self.qs = ""
            elif kind == "finished":
                self.worker = None
                self.set_busy(False)
                qs, self.qs = getattr(self, "qs", ""), ""
                self.history.pop()                 # the request goes back in with the task (or the questions)
                if not qs or qs.upper().startswith("NONE"):
                    return self.start_task(msg)
                self.history.append(msg)
                self.history.append({"role": "assistant", "content": qs + "\n\n*Answer these (or say \"go ahead\"), "
                                     "then I will start and work on my own.*", "questions": text})
                self.keep()
                self.render()

        self.start_worker(run, event)
        self.answer, self.thinking = "", ""
        self.set_busy(True)
        self.worker.start()
        self.render()

    # ------------------------------------------------------------------ results
    def made_by(self, p: Path):
        """(task, path in its folder) for each task of this conversation whose folder holds p, newest first."""
        for m in reversed(self.history):
            t = self.task_of(m["task"]) if m.get("task") else None
            if not t:
                continue
            try:
                yield t, Path(p).resolve().relative_to(t.workspace.resolve()).as_posix()
            except ValueError:
                continue

    def media_info(self, p: Path) -> tuple[str, str]:
        """(what it was made from, its automatic check) for a file a task in this conversation made."""
        for t, rel in self.made_by(p):
            info = t.data.get("media", {}).get(rel)
            check = ""
            for e in reversed(t.data["log"]):
                if rel in (e.get("files") or []):
                    lines = [x for x in str(e.get("result", "")).splitlines() if "Check:" in x]
                    line = next((x for x in lines if rel in x), lines[0] if lines else "")
                    check = line[line.index("Check:"):] if line else ""
                    break
            if info or check:
                made = html.escape(str((info or {}).get("prompt", ""))[:400])
                return made, check
        return "", ""

    def open_result(self, path: str, play: bool = False) -> None:
        p = Path(path)
        folder = self.conv_folder()
        if not folder or folder.resolve() not in p.resolve().parents:
            folder = p.parent
        self.pane.open(p, folder)
        self.files_b.setChecked(True)
        if play and self.pane.stack.currentWidget() is self.pane.sound:
            self.pane.sound.loaded.connect(self.pane.sound.play, Qt.SingleShotConnection)

    def show_results(self, force: bool = False) -> None:
        if self.pane.isVisible() and not force:
            return self.pane.close_pane()
        if self.pane.tabs.count():
            self.pane.show()
            self.files_b.setChecked(True)
            return
        folder = self.conv_folder()
        files = [f for f in folder.rglob("*") if f.is_file() and not f.name.startswith(".")] if folder and \
            folder.is_dir() else []
        if not files:
            self.files_b.setChecked(False)
            self.note.setText("Nothing made in this conversation yet. Results show up here as they are made.")
            return
        best = max(files, key=lambda f: (f.name != "README.md", f.stat().st_mtime))
        self.pane.open(best, folder)
        self.files_b.setChecked(True)

    def place_note(self, width: int) -> None:
        """Beside the buttons when there is room; on its own line above them when the column is narrow
        (squeezed beside them, a long note became a column one word wide)."""
        narrow = width < 720
        if narrow == (self.note_line.indexOf(self.note) >= 0):
            return
        (self.note_row if narrow else self.note_line).removeWidget(self.note)
        if narrow:
            self.note_line.addWidget(self.note)
        else:
            self.note_row.insertWidget(5, self.note, 1)

    def ask_change(self, chip: Chip) -> None:
        self.add_chip(chip)
        self.input.moveCursor(QTextCursor.End)
        self.note.setText("Say what to change and press Enter: the Agent works on it in the same folder.")

    def quick_job(self, chip: Chip, job: str) -> None:
        """A one-click job from the file viewer (✨ Improve): sent straight to the Agent, with the file."""
        if self.worker or self.task_running():
            self.note.setText("Wait until the current job is done (or stop it), then try again.")
            return
        self.input.setPlainText(job)
        self.add_chip(chip)
        self.ask()

    def open_in_tool(self, mode: str, path: str) -> None:
        p = self.win.panels.get(mode)
        if not p:
            return
        made, _ = self.media_info(Path(path))
        if mode == "image":
            p.set_start(path)
            if made:
                p.prompt.setPlainText(html.unescape(made))
            p.show_result(path)
        elif mode == "music":
            orig = next((t.data.get("media", {}).get(rel, {}).get("original") for t, rel in self.made_by(Path(path))
                         if t.data.get("media", {}).get(rel)), None)
            target = orig if orig and Path(orig).exists() else path
            p.fill_recent(select=target)
            if p.last != target:
                p.show_result(target)
        elif mode == "video":
            p.show_result(path)
        elif mode == "speak":
            try:
                p.text.setPlainText(plain(Path(path).read_text(errors="replace"))[:100_000])
            except OSError:
                return
        self.pane.stop()
        self.win.select_mode(mode, came_from="chat")

    def context(self) -> int:
        """The memory (tokens) the running model was started with."""
        choice = getattr(self.win.runtime.llm, "choice", None)
        return choice.context if choice else self.win.current_settings().get("context", 32768)

    def set_usage(self, v) -> None:
        """The server's token count (a number, or {"total", "parts"} with the breakdown)."""
        if isinstance(v, dict):
            self.used_tokens, self.usage_parts = v["total"], v.get("parts") or []
        else:
            self.used_tokens, self.usage_parts = int(v), []
        self.show_meter()

    def show_meter(self) -> None:
        if not self.visible_now():
            return
        ctx, before = self.context(), self.meter.room()
        if self.used_tokens and ctx:
            self.meter.set(self.used_tokens, ctx, self.usage_parts or None)
        else:
            self.meter.clear()
        if self.meter.room() != before:            # it came, went or got longer: the buttons beside it may need fewer words
            self.fit_row()

    def unqueue(self) -> None:
        """Take back a message that has not gone out yet: its words and files go back in the box."""
        msg, self.queued = self.queued, None
        self.behind = False
        if msg is None:
            return
        if not self.carry_on:
            self._loading.stop()
        if msg in self.history:
            self.history.remove(msg)
        self.input.setPlainText(msg.get("show", ""))
        for c in msg.get("_chips", []):
            self.chips.add(c)

    def cancel(self) -> None:
        """Stop or Pause: what goes on in the conversation on screen."""
        if self.carry_here() and not self.worker:     # do not carry on after the load: stay paused
            self.carry_on = None
            self._loading.stop()
            self.set_busy(False)
            self.render()
            return
        if self.queued is not None:
            self.unqueue()
            self.render()
            self.set_busy(False)
            return
        if self.here():
            self.worker.cancelled = True
            if self.task_here():
                self.live["say"] = "Pausing after the current step…"
                self.note.setText("Pausing…")

    def shutdown(self) -> None:
        self.pane.stop()
        self._loading.stop()
        self._was_running = self.task if self.task_running() else None
        super().shutdown()

    def closed(self) -> None:
        t = getattr(self, "_was_running", None)
        if t and t.status != "done":              # closing the launcher pauses the task: offered again next time
            t.status = "interrupted"
            t.save()

    def hideEvent(self, e) -> None:
        if not e.spontaneous():
            self.pane.stop()
        super().hideEvent(e)

    # ------------------------------------------------------------------ the answer, elsewhere
    def last_answer(self) -> str:
        m = next((m for m in reversed(self.history) if m["role"] == "assistant" and not m.get("failed")), None)
        return m["content"] if m else ""

    def copy_answer(self) -> None:
        if self.last_answer():
            QApplication.clipboard().setText(self.last_answer())
            self.note.setText("Copied.")

    def send_to(self, mid: str) -> None:
        text = plain(self.last_answer())
        if not text or mid not in self.win.panels:
            return
        p = self.win.panels[mid]
        if mid == "music":
            p.lyrics.setPlainText(text)
            p.instrumental.setChecked(False)
        elif mid == "speak":
            p.text.setPlainText(text)
        elif mid == "image":
            p.prompt.setPlainText(" ".join(text.split())[:1500])
        self.win.select_mode(mid, came_from="chat")

    def retry(self) -> None:
        """Ask the last question again: drop the answer (or the error) and send the question once more."""
        if self.elsewhere():
            self.note.setText("Another chat is being worked on. Try again when that is done.")
            return
        if self.worker or self.queued or not self.history:
            return
        t = self.task_of(self.history[-1]["task"]) if self.history[-1].get("task") else None
        if t and t.status != "done":                  # an unfinished task: carry on rather than start over
            return self.resume(t.id)
        if self.history[-1]["role"] == "assistant":
            self.history.pop()
        if self.history and self.history[-1]["role"] == "user":
            m = self.history.pop()
            m.pop("failed", None)
            m.pop("task", None)
            self.render()
            if self.win.model_ready():
                self.dispatch(m)
            else:
                m["queued"] = True
                self.history.append(m)
                self.queued = m
                self._loading.start()
                self.render()
                self.win.ensure_running("chat", self.flush_queued)

    def save(self) -> None:
        out = OUTPUTS / "chats"
        out.mkdir(parents=True, exist_ok=True)
        f = out / f"chat-{stamp()}.md"
        f.write_text("\n\n".join(f"## {'You' if m['role'] == 'user' else 'AI'}\n\n{m['content']}"
                                  for m in self.history) + "\n")
        self.note.setText(saved_link(f))

    def edit_instructions(self) -> None:
        d = Instructions(self, self.win.state.get("chat.instructions", ""))
        if d.exec():
            self.win.state["chat.instructions"] = d.text.toPlainText().strip()
            self.note.setText("Instructions saved: they apply from your next message." if
                              self.win.state["chat.instructions"] else "Instructions cleared.")
            self.render()

    def draft(self) -> dict:
        return {"input": self.input.toPlainText()}

    def restore(self, d: dict) -> None:
        self.input.setPlainText(d.get("input", ""))
