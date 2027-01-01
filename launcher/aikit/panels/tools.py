"""Code (OpenCode in a terminal window) and Browse for me (a chat here, the agent's browser beside it)."""
from __future__ import annotations


from pathlib import Path

import html
import json
import shutil
import time
import urllib.request

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QToolButton)

from .. import DATA, KIT, OUTPUTS, PORTS, REAL_HOME, accounts, desk, icons, peek
from ..mode_ui import AgentModeButton, now as mode_now
from ..chrome_ui import ChromeButton
from ..sandbox import HIDDEN, NO_CHECKS
from ..widgets import RoundedView
from .base import Panel, Worker, pick


# ============================================================================ code
class CodePanel(Panel):
    def __init__(self, win, mode: dict) -> None:
        super().__init__(win, mode)
        self.folder = QLineEdit(str(OUTPUTS / "code"))
        self.folder.setToolTip("OpenCode can read and change files only inside this folder.")
        self.folder.returnPressed.connect(self.launch)
        pick = QPushButton("Choose folder…")
        pick.setToolTip("The project to work on. OpenCode can read and change this folder only.")
        pick.clicked.connect(self.choose)
        self.recent = QToolButton(text="Recent")
        self.recent.setToolTip("Project folders you opened before.")
        self.recent.setPopupMode(QToolButton.InstantPopup)
        self.recent.setMenu(QMenu(self.recent))
        self.recent.menu().aboutToShow.connect(self.fill_recent)
        row = QHBoxLayout()
        row.addWidget(QLabel("Project folder:"))
        row.addWidget(self.folder, 1)
        row.addWidget(self.recent)
        row.addWidget(pick)
        self.open = QPushButton("Open OpenCode in a terminal")
        self.open.setProperty("primary", True)
        self.open.setToolTip("Opens a terminal window running OpenCode in the project folder, inside the sandbox "
                             "(Ctrl+Enter).")
        self.open.clicked.connect(self.launch)
        self.show_files = QPushButton("Show the folder")
        self.show_files.setToolTip("Open the project folder in the file manager, to see what OpenCode made.")
        self.show_files.clicked.connect(lambda: desk.open_path(Path(self.folder.text()).expanduser())
                                        if Path(self.folder.text()).expanduser().is_dir() else None)
        r2 = QHBoxLayout()
        r2.addWidget(self.open)
        r2.addWidget(AgentModeButton(win, code=True))
        r2.addWidget(self.show_files)
        r2.addStretch(1)
        info = QLabel("OpenCode opens in its own terminal window, in the project folder, and cannot reach "
                      "anything else. The button above sets how it works: <b>Auto</b>, <b>Manual</b> (asks first) or <b>Plan</b>. "
                      "While the <b>Run commands</b> permission is off, every command is refused (it can still read and edit the files). Type <code>/help</code> in OpenCode for its "
                      "commands. For bigger projects choose 64K Memory or more in the model settings.")
        info.setWordWrap(True)
        self.lay.addLayout(row)
        self.lay.addLayout(r2)
        self.lay.addWidget(info)
        self.lay.addStretch(1)

    def fill_recent(self) -> None:
        m = self.recent.menu()
        m.clear()
        folders = [f for f in self.win.state.get("code.recent", []) if Path(f).is_dir()]
        for f in folders:
            m.addAction(f, lambda f=f: self.folder.setText(f))
        if not folders:
            m.addAction("(none yet)").setEnabled(False)

    def choose(self) -> None:
        d = pick(self, "Project folder", Path(self.folder.text()).expanduser(), folder=True)
        if d:
            self.folder.setText(d)

    def primary(self) -> None:
        self.launch()

    def launch(self) -> None:
        f = Path(self.folder.text()).expanduser()
        if not self.folder.text().strip() or f.resolve() in (REAL_HOME.resolve(), Path.home().resolve(), Path("/"),
                                                             KIT.resolve(), DATA.resolve(), REAL_HOME.parent.resolve()):
            QMessageBox.warning(self, "Pick a project folder", "Choose a project folder, not your whole home folder.")
            return
        if f.resolve() in KIT.resolve().parents or f.resolve() in DATA.resolve().parents:
            QMessageBox.warning(self, "Pick a project folder", "That folder holds the AI kit itself. Make or pick a "
                                "folder just for this project.")
            return
        if (KIT.resolve() in f.resolve().parents or DATA.resolve() in f.resolve().parents) and OUTPUTS.resolve() not in [f.resolve(), *f.resolve().parents]:
            QMessageBox.warning(self, "Pick a project folder", "Pick a folder outside the kit, or one in its outputs folder.")
            return
        if not self.ready(self.launch):
            return
        f.mkdir(parents=True, exist_ok=True)
        s = self.win.current_settings()
        try:
            self.win.runtime.open_opencode(str(f), s["model_title"], s["context"], mode_now(self.win.state))
        except Exception as e:
            QMessageBox.warning(self, "OpenCode", str(e))
            return
        recent = [str(f)] + [x for x in self.win.state.get("code.recent", []) if x != str(f)]
        self.win.state["code.recent"] = recent[:8]

    def draft(self) -> dict:
        return {"folder": self.folder.text()}

    def restore(self, d: dict) -> None:
        if d.get("folder"):
            self.folder.setText(d["folder"])


# ============================================================================ browser
class WindowButton(QToolButton):
    """Is the browser's window on the screen? The same switches as in Agent (agentbar.py): changing one changes both, also while
    a job runs."""

    changed = Signal()

    def __init__(self, switches) -> None:
        super().__init__()
        self.switches = switches
        self.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(self)
        m.setToolTipsVisible(True)
        self.setMenu(m)
        self.show_a = m.addAction("Show the browser window", lambda: switches.set(HIDDEN, False))
        self.hide_a = m.addAction("Work hidden (headless)", lambda: switches.set(HIDDEN, True))
        for a in (self.show_a, self.hide_a):
            a.setCheckable(True)
        self.hide_a.setToolTip("No window. Some sites refuse a hidden browser: for those the window appears until the job is done.")
        m.addSeparator()
        self.checks_a = m.addAction("Let me pass robot checks", lambda: switches.set(NO_CHECKS, not self.checks_a.isChecked()))
        self.checks_a.setCheckable(True)
        self.checks_a.setToolTip("On: when a site wants to know that you are a person, its tab stays open for you and the job goes on with other "
                                 "sites. Pass the check whenever you like: it then comes back to that site by itself.\n"
                                 "Off: such sites are skipped without asking.")
        self.changed.connect(self.refresh)
        switches.listeners.append(lambda *_: self.changed.emit())      # (may come from another thread)
        self.refresh()

    def refresh(self) -> None:
        hidden = self.switches.get(HIDDEN)
        self.setText("Hidden" if hidden else "Window")
        icons.put(self, "eye-off" if hidden else "eye")
        self.setToolTip(("The browser works without a window." if hidden else "The browser works in a window you can watch.") +
                        "\nClick to change it, also in the middle of a job.")
        self.show_a.setChecked(not hidden)
        self.hide_a.setChecked(hidden)
        self.checks_a.setChecked(not self.switches.get(NO_CHECKS))


class BrowserPanel(Panel):
    """A chat with the kit's browser agent (tools/browser/kit_browser.py). Its own browser window opens beside the kit, so you can
    watch every click. The conversation goes on until New chat: follow-ups build on what it did."""

    def __init__(self, win, mode: dict) -> None:
        super().__init__(win, mode)
        self.view = RoundedView()
        self.view.setOpenExternalLinks(True)
        self.view.setObjectName("chatView")
        self.input = QPlainTextEdit()
        self.input.setObjectName("chatInput")
        self.input.setFixedHeight(64)
        self.input.setPlaceholderText("What should it do on the web? e.g. \"Find the 3 cheapest working 16 GB "
                                      "graphics cards on ebay.com and give me their prices and links\" · Enter sends")
        self.input.installEventFilter(self)
        self.send = icons.put(QPushButton("Send"), "arrow-up", "#ffffff")
        self.send.setToolTip("Give it the job (Enter). Shift+Enter makes a new line.")
        self.send.setProperty("primary", True)
        self.stopb = icons.put(QPushButton("Stop"), "square", "danger", 14)
        self.stopb.setToolTip("Stop what it is doing (Esc). The conversation and its browser stay.")
        self.newb = icons.put(QPushButton("New chat"), "plus")
        self.newb.setToolTip("Forget this conversation (its browser window stays open).")
        self.signed_in = self.mouse_only = False
        self.files: list[Path] = []
        self.accounts_b = icons.put(QToolButton(text="Sign-ins"), "key-round")
        self.accounts_b.setPopupMode(QToolButton.InstantPopup)
        self.accounts_b.setMenu(QMenu(self.accounts_b))
        self.accounts_b.menu().setToolTipsVisible(True)
        self.accounts_b.menu().aboutToShow.connect(self.fill_accounts)
        self.files_b = icons.put(QToolButton(text="Files"), "paperclip")
        self.files_b.setPopupMode(QToolButton.InstantPopup)
        self.files_b.setMenu(QMenu(self.files_b))
        self.files_b.setToolTip("Files it may attach to a page, such as a resume for an application form. It asks before "
                                "each one, and can use no other file of yours, only what it downloaded in this chat.")
        self.files_b.menu().aboutToShow.connect(self.fill_files)
        self.note = QLabel()
        self.note.setObjectName("note")
        self.note.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.newb)
        row.addWidget(self.accounts_b)
        row.addWidget(self.files_b)
        self.window_b = WindowButton(win.runtime.switches)
        row.addWidget(self.window_b)
        self.chrome_b = ChromeButton(win.runtime.own)
        row.addWidget(self.chrome_b)
        row.addWidget(self.note, 1)
        row.addWidget(self.stopb)
        row.addWidget(self.send)
        self.lay.setSpacing(6)
        self.lay.addWidget(self.view, 1)
        self.lay.addWidget(self.input)
        self.lay.addLayout(row)
        self.send.clicked.connect(self.ask)
        self.stopb.clicked.connect(self.cancel)
        self.newb.clicked.connect(self.new_chat)
        self.events: list[dict] = []
        self.worker = None
        self.t0 = 0.0
        self.timer = QTimer(self, interval=1000, timeout=self._tick)
        self.set_busy(False)
        self.show_kind()
        self.render()

    # ------------------------------------------------------------ files and sign-ins
    def show_kind(self) -> None:
        """What the next job uses, always in sight: the browser with the sign-ins, and the files."""
        names = accounts.sites()
        self.accounts_b.setText("Signed in: on" if self.signed_in else "Sign-ins")
        self.accounts_b.setToolTip(
            "On: it works in the browser with your sign-ins, and opens only " + ", ".join(names) + "." if self.signed_in else
            "Off: it works in an empty browser. Turn this on for jobs behind your own login (course pages, a job site).")
        self.files_b.setText(f"Files ({len(self.files)})" if self.files else "Files")

    def fill_accounts(self) -> None:
        m = self.accounts_b.menu()
        m.clear()
        can, names, busy = accounts.available(self.win.runtime.sandboxes), accounts.sites(), self.worker is not None
        a = m.addAction("Use my sign-ins in this chat", self.toggle_signed_in)
        a.setCheckable(True)
        a.setChecked(self.signed_in)
        a.setEnabled(can and bool(names) and not busy)
        a.setToolTip("Sign in to a site first (below)." if not names else "It then opens only: " + ", ".join(names))
        b = m.addAction("Sign in to a site…", self.sign_in)
        c = m.addAction("Sites it may open…", self.edit_sites)
        d = m.addAction("Forget all my sign-ins…", self.forget)
        for x in (b, c, d):
            x.setEnabled(can and not busy)
        d.setEnabled(can and not busy and accounts.ROOT.exists())
        if not can:
            m.addAction("(needs the full sandbox: see Help)").setEnabled(False)
        m.addSeparator()
        h = m.addAction("Mouse and keyboard only (slower)", self.toggle_hands)
        h.setCheckable(True)
        h.setChecked(self.mouse_only)
        h.setEnabled(not busy)
        h.setToolTip("It reads the page like a screen reader and uses a real mouse and keyboard, with no code of its own in the page. "
                     "For pages where its clicks do not work, or where you want nothing but clicks and typing.")

    def toggle_signed_in(self) -> None:
        self.signed_in = not self.signed_in
        self.show_kind()

    def toggle_hands(self) -> None:
        self.mouse_only = not self.mouse_only

    def fill_files(self) -> None:
        m = self.files_b.menu()
        m.clear()
        m.addAction("Add a file…", self.add_file)
        for f in self.files:
            m.addAction(f"✕ {f.name}", lambda f=f: (self.files.remove(f), self.show_kind()))

    def add_file(self) -> None:
        f = pick(self, "A file it may attach to a page", REAL_HOME / "Documents")
        if f and Path(f) not in self.files:
            self.files = [x for x in self.files if x.name != Path(f).name] + [Path(f)]
            self.show_kind()

    def allowed_online(self) -> bool:
        if self.win.runtime.switches.get("internet"):
            return True
        if QMessageBox.question(self, "Internet is blocked", "Browsing needs the web. Allow the Internet "
                                "permission now?") != QMessageBox.Yes:
            return False
        self.win.set_permission("internet", True)
        return True

    def sign_in(self) -> None:
        text, ok = QInputDialog.getText(self, "Sign in to a site", "The address of the site (for example your school's course "
                                        "page or a job site).\nIts browser window opens there and you sign in yourself. The kit "
                                        "never sees your password.\nIt stays signed in for the next time, on this computer only:")
        if ok and text.strip():
            self.open_site(text)

    def open_site(self, text: str) -> None:
        name = accounts.site(text)
        if not name:
            QMessageBox.warning(self, "Sign in to a site", f"“{text.strip()[:80]}” is not a web address.")
            return
        if self.worker or not self.allowed_online():
            return
        accounts.set_sites(accounts.sites() + [name])
        url = text.strip() if "://" in text else "https://" + text.strip()
        rt, title = self.win.runtime, self.win.current_settings()["model_title"]

        def work(emit, w):
            if not rt.browser_is(True):
                emit("info", "Opening the browser that keeps your sign-ins…")
                rt.start_browser_ui(title, lambda line: None, window=False,
                                    vision=bool(getattr(rt.llm.choice, "vision", False)), signed_in=True)
            urllib.request.urlopen(urllib.request.Request(
                f"http://127.0.0.1:{PORTS['browser']}/api/open", data=json.dumps({"url": url}).encode(),
                headers={"Content-Type": "application/json"}), timeout=30).close()
            emit("info", f"Sign in to {name} in the browser window. Then come back here and say what to do there. It can open "
                         "only the sites on your list (Sign-ins → Sites it may open).")

        self.signed_in = True
        self.show_kind()
        self.pending_text = ""
        self.start_work(work)

    def edit_sites(self) -> None:
        text, ok = QInputDialog.getMultiLineText(
            self, "Sites it may open", "While it works in the browser with your sign-ins it can open only these sites, one per line. "
            "Leave out your bank and your e-mail unless a job needs them:", "\n".join(accounts.sites()))
        if ok:
            if not accounts.set_sites(text.split()):
                self.signed_in = False
            self.show_kind()

    def forget(self) -> None:
        if QMessageBox.question(self, "Forget all sign-ins", "Close that browser and delete its sign-ins, cookies and list of sites? "
                                "You would have to sign in again.") != QMessageBox.Yes:
            return
        if self.win.runtime.keys.get("browser") is not None:
            self.win.runtime._kill("browser")
        accounts.forget()
        self.signed_in = False
        self.events.append({"kind": "info", "text": "All sign-ins are deleted from this computer."})
        self.show_kind()
        self.render()

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.input and ev.type() == ev.Type.KeyPress and ev.key() in (Qt.Key_Return, Qt.Key_Enter) \
                and not ev.modifiers() & Qt.ShiftModifier:
            self.ask()
            return True
        return False

    def primary(self) -> None:
        self.ask()

    def set_busy(self, busy: bool) -> None:
        self.send.setEnabled(not busy)
        self.stopb.setVisible(busy)
        self.newb.setEnabled(not busy)

    def render(self) -> None:
        from .. import theme
        c = theme.C
        e = html.escape
        parts = []
        for ev in self.events:
            k, t = ev["kind"], ev["text"]
            if k == "user":
                parts.append(f"<table width='100%' cellspacing='0' cellpadding='0' style='margin:4px 0 10px 0'><tr>"
                             f"<td width='18%'></td><td><table width='100%' cellspacing='0' cellpadding='11' bgcolor='{RoundedView.bubble(c['user'])}'>"
                             f"<tr><td>{e(t)}</td></tr></table></td></tr></table>")
            elif k == "step":
                parts.append(f"<p style='color:{c['muted']};font-family:monospace;font-size:small;margin:1px 0'>"
                             f"› {e(t)}</p>")
            elif k == "answer":
                from .chat import ChatPanel
                parts.append(f"<div style='margin:8px 0 14px 0'>{ChatPanel.to_html(t)}</div>")
            elif k == "error":
                parts.append(f"<p style='color:{c['danger']}'>⚠ {e(t)}</p>")
            else:
                parts.append(f"<p align='center' style='color:{c['muted']};font-size:small'>{e(t)}</p>")
        if self.worker:
            parts.append(f"<p style='color:{c['accent']}'>⏳ Working… {int(time.time() - self.t0)} s · watch its "
                         "browser window</p>")
        if not parts:
            parts.append(f"<div align='center' style='color:{c['muted']};margin-top:50px'>"
                         "<p style='font-size:x-large'><b>Browse for me</b></p>"
                         "<p>Tell it what to do on the web. A separate browser window opens where you can watch "
                         "it click, type and read. That window has its own chat beside the page (the AI Kit "
                         "icon in its toolbar, or Alt+K): ask it about the page you are on, pause it and take over, "
                         "or let it show its plan first.<br>That browser starts empty every time. For a job behind your own login "
                         "(course pages, a job site), use Sign-ins below: you sign in once, and choose the sites it may open. "
                         "For sites that refuse it, connect My Chrome below. "
                         "It fills in forms and leaves Submit to you.</p><p>It needs the Internet permission. Each "
                         "step takes a few seconds to a minute; a job can take several minutes.</p></div>")
        self.view.setHtml(f"<body style='color:{c['text']}'>" + "".join(parts) + "</body>")
        self.view.moveCursor(QTextCursor.End)

    def restyle(self) -> None:
        self.render()

    def _tick(self) -> None:
        if self.worker:
            self.render()

    def ask(self) -> None:
        text = self.input.toPlainText().strip()
        if not text or self.worker:
            return
        if not self.allowed_online():
            return
        self.input.clear()
        self.events.append({"kind": "user", "text": text})
        self.pending_text = text
        if not self.ready(lambda: self._go(text)):
            self.events.append({"kind": "info", "text": "Loading the model first; it starts as soon as it is ready."})
            self.render()
            return
        self._go(text)

    def _go(self, text: str) -> None:
        rt = self.win.runtime
        title = self.win.current_settings()["model_title"]
        base = f"http://127.0.0.1:{PORTS['browser']}"
        signed_in, give, job = self.signed_in, [f for f in self.files if f.is_file()], {"text": text, "hands": self.mouse_only, **rt.browser_window()}

        chrome = rt.own.connected                  # (connected: that is what the user wants to work with)
        signed_in = signed_in and not chrome

        def work(emit, w):
            if not rt.browser_is(signed_in, chrome):
                emit("info", "Using your own Chrome…" if chrome else "Opening the browser with your sign-ins…" if signed_in else "Opening its browser…")
                rt.start_browser_ui(title, lambda line: None, window=False,
                                    vision=bool(getattr(rt.llm.choice, "vision", False)), signed_in=signed_in, chrome=chrome)
                job.update(rt.browser_window())
            lend = OUTPUTS / "downloads" / ".attached" / "chat"       # (its sandbox sees only the kit's outputs)
            shutil.rmtree(lend, ignore_errors=True)
            for f in give:
                lend.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, lend / f.name)
            job["files"] = [str(lend / f.name) for f in give]
            with urllib.request.urlopen(base + "/api/events?since=0", timeout=10) as r:
                j0 = json.load(r)
            since, resets = len(j0["events"]), j0.get("reset")
            req = urllib.request.Request(base + "/api/send", data=json.dumps(job).encode(),
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=30).close()
            t0 = time.time()
            while True:
                if w.cancelled:
                    stop = urllib.request.Request(base + "/api/stop", data=b"{}",
                                                  headers={"Content-Type": "application/json"})
                    urllib.request.urlopen(stop, timeout=30).close()
                    w.cancelled = False
                time.sleep(1)
                with urllib.request.urlopen(f"{base}/api/events?since={since}", timeout=10) as r:
                    j = json.load(r)
                if j.get("reset") != resets:       # New was pressed in the browser's panel: its list starts again
                    resets, since = j.get("reset"), 0
                    with urllib.request.urlopen(f"{base}/api/events?since=0", timeout=10) as r:
                        j = json.load(r)
                for ev in j["events"]:
                    since += 1
                    if ev["kind"] == "question":
                        emit("question", ev)
                    elif ev["kind"] != "user":
                        emit(ev["kind"], ev["text"])
                    if ev["kind"] == "step":
                        peek.text("browser", f" {ev['text'][:120]} ·")
                if not j["busy"] and time.time() - t0 > 3:
                    return

        self.start_work(work)

    def start_work(self, work) -> None:
        self.t0 = time.time()
        self.worker = Worker(work)
        self.worker.event.connect(self._event)
        self.set_busy(True)
        self.timer.start()
        self.worker.start()
        self.render()

    def _event(self, kind, v) -> None:
        if kind == "finished":
            self.worker = None
            self.timer.stop()
            self.set_busy(False)
            if self.pending_text:
                self.win.finished_job("Browsing done", self.pending_text[:100], time.time() - self.t0)
        elif kind == "question":
            self.events.append({"kind": "info", "text": "❓ " + v["text"]})
            self.ask_box(v)
        elif kind in ("step", "answer", "info", "error"):
            if getattr(self, "qbox", None) is not None:   # answered (here or in the browser's own panel)
                self.qbox.close()
                self.qbox = None
            self.events.append({"kind": kind, "text": str(v)})
        self.render()

    def ask_box(self, q: dict) -> None:
        """The browser agent's question, with its answers as buttons (it waits for one)."""
        box = QMessageBox(QMessageBox.Question, "The browser asks", q["text"], parent=self)
        for c in q.get("choices") or ["OK"]:
            box.addButton(c, QMessageBox.AcceptRole)

        def answer(b) -> None:
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{PORTS['browser']}/api/answer",
                                             data=json.dumps({"text": b.text()}).encode(),
                                             headers={"Content-Type": "application/json"})
                urllib.request.urlopen(req, timeout=10).close()
            except OSError:
                pass
        box.buttonClicked.connect(answer)
        box.setModal(False)
        self.qbox = box
        box.show()

    def cancel(self) -> None:
        if self.worker:
            self.worker.cancelled = True
            self.note.setText("Stopping…")
            QTimer.singleShot(3000, self.note.clear)

    def new_chat(self) -> None:
        if self.worker:
            return
        self.events.clear()
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{PORTS['browser']}/api/new", data=b"{}",
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=40).close()
        except OSError:
            pass
        self.render()

    def on_stopped(self) -> None:
        if self.worker:
            self.worker.cancelled = True

    def draft(self) -> dict:
        return {"input": self.input.toPlainText()}

    def restore(self, d: dict) -> None:
        self.input.setPlainText(d.get("input", ""))
