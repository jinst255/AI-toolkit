"""AI Kit: the launcher window.

Layout: a header (downloads, files, help, dark mode), the side bar (the Agent and the tools it may use, the
single tools, the two permission switches), and the page of the chosen tool: its settings card (folds to one
line) above the tool itself. Under the tools in the side bar: live speed, graphics cards, RAM and CPU.

Tools are grouped by what they load: the language model (Agent, Code, Research, Browse for me share one model
and one set of settings), ComfyUI (Picture, Video, Music) and the speech server (Read aloud, Voice cloning).
Switching between tools of a group reloads nothing. Another group is loaded next to the running one when the
memory allows, otherwise the launcher asks before unloading."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import traceback

os.environ.setdefault("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", "")    # videos decode on the CPU
import importlib  # noqa: E402
importlib.import_module(".media", __package__)    # sets the multimedia environment before Qt starts
importlib.import_module(".viewers", __package__).register_scheme()   # the web view's kit:// before Qt starts

from PySide6.QtCore import (QByteArray, QEasingCurve, QEvent, QObject, QParallelAnimationGroup, QPoint,
                            QPropertyAnimation, Qt, QTimer, QUrl, Signal)
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame, QGraphicsOpacityEffect,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QStackedWidget, QTextEdit,
                               QToolButton, QVBoxLayout, QWidget)

from . import DATA, KIT, OUTPUTS, desk, fit, hw, icons, plat, theme, vkmedia
from .downloads import files_for, load_catalog
from .engines import LiveNumbers, LlmChoice, vision_file
from . import workflows
from .mode_ui import now as mode_now
from .panels import PANELS, Worker
from .runtime import Runtime, sweep_tmp
from .sandbox import full
from .tips import Tour, should_show
from .widgets import Badge, Elided, ModeButton, Splitter, Switch

STATE = DATA / "home" / "launcher-state.json"
CLOSING = DATA / "home" / "run" / "closing"      # the process id of a launcher that is still unloading its model
GROUP_TITLE = {"llm": "the language model", "comfy": "the picture / video / music engine",
               "speech": "the speech engine"}
BLOCKING = ("Not downloaded", "Too big", "Too big for these cards", "Strata needs RTX cards",
            "Does not fit on the cards", "Not enough graphics memory free", "Needs an RTX card")


def downloaded(cat: dict, download_id: str | None) -> bool:
    if not download_id:
        return True
    item = next((d for d in cat["downloads"] if d["id"] == download_id), None)
    if not item:
        return False
    deps = [next(d for d in cat["downloads"] if d["id"] == n) for n in item.get("needs", [])]
    return all(f.done() for i in [item] + deps for f in files_for(i))


def group_of(mode: dict) -> str:
    needs = mode["needs"]
    return "llm" if "llm" in needs else "comfy" if "comfy" in needs else "speech"


def short_gpu(name: str) -> str:
    return name.replace("NVIDIA GeForce ", "").replace("NVIDIA ", "")


class Card(QFrame):
    """The settings card: a header line that is always there (what is chosen, whether it fits, the Load
    button) and a body that slides open and shut."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(12, 8, 12, 10)
        self.lay.setSpacing(8)
        self.body = QWidget()
        self.anim = QPropertyAnimation(self.body, b"maximumHeight", self)
        self.anim.setDuration(170)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.finished.connect(self._done)
        self.open_ = True

    def set_open(self, on: bool, animate: bool = True) -> None:
        self.open_ = on
        self.anim.stop()
        full = self.body.sizeHint().height()
        if not animate or not self.isVisible():
            self.body.setVisible(on)
            self.body.setMaximumHeight(16777215 if on else 0)
            return
        self.body.setVisible(True)
        self.anim.setStartValue(self.body.height() if self.body.maximumHeight() > 0 else 0)
        self.anim.setEndValue(full if on else 0)
        self.anim.start()

    def _done(self) -> None:
        if self.open_:
            self.body.setMaximumHeight(16777215)
        else:
            self.body.setVisible(False)


class Slide(QObject):
    """A quick slide when the page changes, so it is clear the window went somewhere else."""

    def __init__(self, area: QWidget) -> None:
        super().__init__(area)
        self.area = area
        self.group = None

    def run(self, change, direction: int) -> None:
        if not self.area.isVisible() or self.area.width() < 50:
            change()
            return
        if self.group is not None:
            self.group.stop()
        shot = QLabel(self.area)
        shot.setPixmap(self.area.grab())
        shot.setGeometry(self.area.rect())
        change()
        shot.show()
        shot.raise_()
        eff = QGraphicsOpacityEffect(shot)
        shot.setGraphicsEffect(eff)
        move = QPropertyAnimation(shot, b"pos", self)
        move.setDuration(200)
        move.setStartValue(QPoint(0, 0))
        move.setEndValue(QPoint(-60 * direction, 0))
        move.setEasingCurve(QEasingCurve.InCubic)
        fade = QPropertyAnimation(eff, b"opacity", self)
        fade.setDuration(200)
        fade.setStartValue(1.0)
        fade.setEndValue(0.0)
        self.group = QParallelAnimationGroup(self)
        self.group.addAnimation(move)
        self.group.addAnimation(fade)
        self.group.finished.connect(shot.deleteLater)
        self.group.start()


class Main(QMainWindow):
    stopped = Signal(str)            # a background stop finished (the group)
    admin_changed = Signal()         # the Agent got administrator rights, or they ended (from any thread)
    all_stopped = Signal()           # closing: the model, tools and shares are stopped

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("AI Kit")
        scr = QApplication.primaryScreen()
        avail = scr.availableGeometry() if scr else None
        self.resize(min(1240, avail.width() - 40) if avail else 1240, min(840, avail.height() - 60) if avail else 840)
        self.cat = load_catalog()
        self.modes = {m["id"]: m for m in self.cat["modes"]}
        self.llms = {m["id"]: m for m in self.cat["llms"]}
        self.runtime = Runtime()
        self.runtime.admin.changed = self.admin_changed.emit
        self.admin_changed.connect(self._sync_switches)
        self.agent_mode_buttons: list = []       # Auto / Manual / Plan (mode_ui.py)
        self.numbers = LiveNumbers(self.runtime.llm)
        self.closing = False
        self.machine = hw.machine()
        self.state = json.loads(STATE.read_text()) if STATE.exists() else {}
        self.busy: Worker | None = None
        self.downloads = None
        self.running: dict[str, tuple] = {}     # group -> the settings it was started with
        self.cancelling = False
        self.live_tps: float | None = None
        self.pending = None              # (group, action): what to do once the group being started is up
        self.starting: str | None = None
        self.start_t, self.step_text, self.start_key = 0.0, "", ""
        self.error = ""
        self.nav: list[tuple] = []        # Back / Forward: pages and result files
        self.nav_i = -1
        self.navigating = False
        self.came_from: str | None = None
        self.stopping: set[str] = set()
        self.benching = False             # the benchmark runs: it loads and stops the tools by itself
        self.waiting: list[tuple] = []    # (page, action) asked for while another tool was loading
        from .update_ui import Watcher
        self.updates = Watcher(self)
        self.choose_media_models()
        self._build()
        for mid, d in self.state.get("drafts", {}).items():
            if mid in self.panels:
                self.panels[mid].restore(d)
        if self.state.get("geometry"):
            self.restoreGeometry(QByteArray.fromBase64(self.state["geometry"].encode()))
        self.select_mode(self.state.get("mode", "chat"))
        self._shortcuts()
        from .keyboard import Keyboard
        self.keyboard = Keyboard(self)        # Ctrl+K, F6, the switches' keys, the keyboard focus outline
        self.set_focus_mode(self.state.get("focus", False))
        self.stopped.connect(self._stopped)
        self.all_stopped.connect(self._quit)
        self.timer = QTimer(self, interval=1000, timeout=self.tick)
        self.timer.start()
        QTimer.singleShot(0, self.tick)          # the live panel filled in at once
        # the window's own events only: a filter on the whole application also sees objects Qt WebEngine is
        # still building, and PySide crashes wrapping them
        self.winId()
        self.windowHandle().installEventFilter(self)
        if should_show():
            QTimer.singleShot(600, self.first_start)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(8)
        # header
        self.header = QFrame()
        self.header.setObjectName("header")
        top = QHBoxLayout(self.header)
        top.setContentsMargins(4, 0, 4, 0)
        top.setSpacing(6)
        self.side_btn = icons.put(QToolButton(), "panel-left", "muted", 18)
        self.side_btn.setAccessibleName("Side bar")
        self.side_btn.setToolTip("Hide or show the side bar (Ctrl+B).")
        self.side_btn.clicked.connect(self.toggle_sidebar)
        logo = QLabel()
        logo.setPixmap(QIcon(str(KIT / "launcher" / "icon.svg")).pixmap(28, 28))
        title = QLabel("AI Kit")
        title.setObjectName("appTitle")
        top.addWidget(self.side_btn)
        top.addWidget(logo)
        top.addWidget(title)
        top.addStretch(1)
        self.dl_btn = icons.put(QPushButton("Downloads"), "download", "muted")
        self.dl_btn.setToolTip("Get more models, see their sizes and the free space.")
        self.dl_btn.clicked.connect(self.open_downloads)
        self.files_btn = icons.put(QPushButton("My files"), "folder-open", "muted")
        self.files_btn.setToolTip("Open the folder with everything you made: pictures, videos, songs, speech, "
                                  "saved chats, research and the Agent's tasks.")
        self.files_btn.clicked.connect(lambda: (OUTPUTS.mkdir(exist_ok=True), desk.open_path(OUTPUTS)))
        self.help_btn = icons.put(QPushButton("Help"), "circle-help", "muted")
        self.help_btn.setToolTip("trust me bro; it gonna work")
        self.help_btn.clicked.connect(self.show_help)
        self.feedback_btn = icons.put(QPushButton("Feedback"), "message-square-plus", "muted")
        self.feedback_btn.setToolTip("Report a problem, suggest an idea or say what was confusing (it becomes an "
                                     "issue on the kit's GitHub page; you see it all before it is sent).")
        self.feedback_btn.clicked.connect(self.show_feedback)
        self.dark_sw = Switch("Dark mode")
        self.dark_sw.setToolTip("Switch between the dark and the light look.")
        self.dark_sw.set_now(theme.C["dark"])
        self.dark_sw.toggled.connect(self.set_dark)
        self.update_btn = icons.put(QPushButton("Updates"), "refresh-cw", "muted")
        self.update_btn.clicked.connect(lambda: self.show_updates())
        self.show_update_button(False)
        for w in (self.dl_btn, self.files_btn, self.help_btn, self.feedback_btn, self.update_btn):
            top.addWidget(w)
        self.room_btn = icons.put(QToolButton(), "maximize-2", "muted")
        self.room_btn.setAccessibleName("More room")
        self.room_btn.setToolTip("More room: hide this bar and the page title (Ctrl+Shift+F).")
        self.room_btn.clicked.connect(lambda: self.set_focus_mode(True))
        top.addWidget(self.room_btn)
        top.addSpacing(6)
        top.addWidget(self.dark_sw)
        outer.addWidget(self.header)

        self.body = Splitter(Qt.Horizontal, self.state, "body", default=[252, None], grow=1)
        self.body.add(self._sidebar(), self._main_area())
        self.body.setCollapsible(0, True)    # the side bar can be dragged (or ☰) out of the way
        outer.addWidget(self.body, 1)

        # live status line
        self.setCentralWidget(root)

    def _sidebar(self) -> QWidget:
        from .agentbar import AgentTools
        self.mode_box = QWidget()
        self.mode_box.setObjectName("sidebarInner")
        ml = QVBoxLayout(self.mode_box)
        ml.setContentsMargins(8, 8, 8, 6)
        ml.setSpacing(2)
        self.mode_group = QButtonGroup(self)
        self.mode_buttons: dict[str, ModeButton] = {}
        for m in self.cat["modes"]:
            if m["id"] == "code":
                ml.addSpacing(4)
                sec = QLabel("SINGLE TOOLS")
                sec.setObjectName("section")
                sec.setToolTip("Each tool on its own page, to use it yourself. Results the Agent made can be "
                               "opened here too.")
                ml.addWidget(sec)
                grid = QGridLayout()                  # two columns: room for the live panel below
                grid.setContentsMargins(0, 0, 0, 0)
                grid.setHorizontalSpacing(2)
                grid.setVerticalSpacing(2)
                ml.addLayout(grid)
            b = ModeButton(m, compact=m["id"] != "chat")
            self.mode_group.addButton(b)
            self.mode_buttons[m["id"]] = b
            b.clicked.connect(lambda _=False, mid=m["id"]: self.select_mode(mid))
            if m["id"] == "chat":
                ml.addWidget(b)
            else:
                k = grid.count()
                grid.addWidget(b, k // 2, k % 2)
            if m["id"] == "chat":                 # the Agent's tools, right under it
                self.agent_tools = AgentTools(self.state, self.runtime.switches)
                ml.addWidget(self.agent_tools)
        ml.addSpacing(4)
        sec = QLabel("PERFORMANCE")
        sec.setObjectName("section")
        sec.setToolTip("How fast the model writes and how busy the graphics cards, RAM and CPU are. Click a VRAM or "
                       "RAM bar for what is using it.")
        self.bench_btn = icons.put(QPushButton("Benchmark"), "gauge", "text", 13)
        self.bench_btn.setObjectName("smallButton")
        self.bench_btn.setToolTip("Benchmark this PC: tries every feature for real, times it, checks the results, and says what this "
                                  "PC is good at and which settings suit it best. Quick: a few minutes.")
        self.bench_btn.clicked.connect(self.show_benchmark)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 2, 0)
        row.addWidget(sec)
        row.addStretch(1)
        row.addWidget(self.bench_btn)
        ml.addLayout(row)
        from .peek import PeekView
        from .stats import LivePanel
        self.peek = PeekView()
        self.live = LivePanel()
        self.live.runtime = self.runtime
        lw = QWidget()
        ll = QVBoxLayout(lw)
        ll.setContentsMargins(10, 2, 6, 0)
        ll.setSpacing(6)
        ll.addWidget(self.peek)
        ll.addWidget(self.live)
        ml.addWidget(lw)
        ml.addStretch(1)
        perm = QWidget()                          # always in sight: it does not scroll with the rest
        pl = QVBoxLayout(perm)
        pl.setContentsMargins(8, 6, 8, 10)
        pl.setSpacing(2)
        sec = QLabel("PERMISSIONS")
        sec.setObjectName("section")
        sec.setToolTip("For every tool and the Agent. They apply at once, also in the middle of a job.")
        pl.addWidget(sec)
        self.sw_net = Switch("Internet", states=("blocked", "allowed"))
        self.sw_net.setToolTip("Off: nothing in the kit can reach the internet (web research, websites, downloads by "
                               "tools). On: tools may go online. Switching off cuts open connections at once. Sharing to a phone on "
                               "your Wi-Fi is not the internet: it shows below, with Stop.")
        self.sw_cmd = Switch("Run commands", states=("blocked", "allowed"))
        self.sw_cmd.setToolTip("Off: no AI tool can run programs or shell commands on this computer. On: the Agent and "
                               "OpenCode may run commands, closed off in their own folder.")
        self.sw_net.set_now(bool(self.runtime.switches.get("internet")))
        self.sw_cmd.set_now(bool(self.runtime.switches.get("commands")))
        self.sw_net.toggled.connect(lambda on: self.runtime.switches.set("internet", on))
        self.sw_cmd.toggled.connect(lambda on: self.runtime.switches.set("commands", on))
        self.runtime.switches.listeners.append(lambda *_: self._sync_switches())
        self.sw_sys = Switch("Work on my computer", states=("off", "ON"))
        self.sw_sys.risky = True
        self.sw_sys.setToolTip("Risky, so it starts off every time. On: the Agent can look at your real files, programs and "
                               "settings and change them, to install things or find and fix a problem. The mode beside the "
                               "message box says how: Auto (works alone), Manual (asks you first) or Plan. Off: it only reaches its own task folder.")
        self.sw_sys.clicked.connect(self._system_clicked)
        self.sw_net.clicked.connect(lambda on: self.explain("internet", on))
        self.sw_cmd.clicked.connect(lambda on: self.explain("commands", on))
        pl.addWidget(self.sw_net)
        pl.addWidget(self.sw_cmd)
        pl.addWidget(self.sw_sys)
        self.sw_sys.setVisible(plat.CAN_WORK_ON_COMPUTER)
        self.sys_note = QLabel()
        self.sys_note.setWordWrap(True)
        self.sys_note.hide()
        pl.addWidget(self.sys_note)
        self.changes_btn = icons.put(QPushButton("Changes it made"), "undo-2", "text", 13)
        self.changes_btn.setObjectName("smallButton")
        self.changes_btn.setToolTip("Everything the Agent changed on this computer in the last 60 days, with Undo.")
        self.changes_btn.clicked.connect(self.show_changes)
        self.changes_btn.hide()                       # (only when there is something to show: tick)
        pl.addWidget(self.changes_btn)
        mode = self.runtime.sandboxes.mode
        if not full(self.runtime.sandboxes):      # the switches promise less here: say so where they are
            weak = QLabel("⚠ Commands are only partly sandboxed on this PC" if mode == "landlock" else
                          "⚠ The sandbox does not work on this PC, so the Agent's commands and file tools are off" if plat.WINDOWS else
                          "⚠ No sandbox on this PC: keep Run commands off")
            weak.setWordWrap(True)
            weak.setObjectName("note")
            weak.setToolTip(
                ("Bubblewrap cannot start here, so the kit uses Landlock. With Run commands on, a command could "
                 "still send data out (through the kit's port numbers or the system's services) even with Internet "
                 "blocked. With Run commands off it cannot. setup.sh adds the AppArmor rule that lets bubblewrap "
                 "work (Ubuntu 23.10 and newer)." if mode == "landlock" else
                 "Windows could not start a program in an AppContainer. Without it nothing would keep a command inside its folder "
                 "or off the internet." if plat.WINDOWS else
                 "Neither bubblewrap nor Landlock works on this system, so tools run with your own rights and the "
                 "Internet switch only covers what goes through the kit. Run setup.sh, or use Linux 6.7 or newer."))
            pl.addWidget(weak)
        # folders the Agent shares on the Wi-Fi run until the kit closes: say so here, with Stop
        self.share_row = QWidget()
        sr = QHBoxLayout(self.share_row)
        sr.setContentsMargins(0, 4, 0, 0)
        self.share_label = QLabel()
        self.share_label.setObjectName("note")
        self.share_label.setWordWrap(True)
        self.share_label.setTextFormat(Qt.RichText)
        self.share_label.linkActivated.connect(self._share_link)
        stop = QPushButton("Stop")
        stop.setObjectName("smallButton")
        stop.setToolTip("Stop sharing on the Wi-Fi. Asking the Agent to share it again gives the same address and "
                        "QR code.")
        stop.clicked.connect(self._stop_shares)
        sr.addWidget(self.share_label, 1)
        sr.addWidget(stop)
        self.share_row.hide()
        pl.addWidget(self.share_row)
        self._share_timer = QTimer(self, interval=2000, timeout=self._show_shares)
        self._share_timer.start()
        self.mode_box.setMinimumWidth(180)
        self.mode_scroll = QScrollArea()          # on a short screen the tools and the live panel scroll
        self.mode_scroll.setWidget(self.mode_box)
        self.mode_scroll.setWidgetResizable(True)
        self.mode_scroll.setFrameShape(QFrame.NoFrame)
        self.mode_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.mode_scroll.setStyleSheet("QScrollArea, #sidebarInner { background: transparent; }")
        self.mode_scroll.viewport().setAutoFillBackground(False)
        side = QWidget()
        side.setObjectName("sidebar")
        side.setAttribute(Qt.WA_StyledBackground, True)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        sl.addWidget(self.mode_scroll, 1)
        line = QFrame()
        line.setObjectName("sideLine")
        line.setFixedHeight(1)
        sl.addWidget(line)
        sl.addWidget(perm)
        side.setMinimumWidth(190)
        side.setMaximumWidth(420)
        return side

    def explain(self, key: str, on: bool) -> None:
        """The first time: what this switch just changed."""
        from . import firsttime
        firsttime.tell(self, {"internet": self.sw_net, "commands": self.sw_cmd, "system": self.sw_sys}[key], key, on, self.state)

    def _system_clicked(self, on: bool) -> None:
        """Off at once; on only after the warning was read."""
        if on:
            from .system_ui import SystemDialog
            d = SystemDialog(self, self.state, self.runtime.switches.get("internet"))
            if not d.exec():
                self.sw_sys.set_now(False)
                return
            self.state["system.admin"] = d.admin.isChecked()
            self.runtime.switches.set("system", True)
            self.explain("system", True)
            if d.admin.isChecked():                   # the password now: the window is the system's own (it waits, the kit does not)
                from .agent.system import user_env
                off = lambda: not self.runtime.switches.get("system")  # noqa: E731
                threading.Thread(target=self.runtime.admin.start, args=(off, user_env()), daemon=True).start()
            return
        self.runtime.switches.set("system", on)
        self.explain("system", False)

    def show_changes(self) -> None:
        from .system_ui import ChangesDialog
        self.changes_dlg = ChangesDialog(self)
        self.changes_dlg.show()

    def set_agent_mode(self, mode: str) -> None:
        """Auto, Manual or Plan (agent/modes.py), for the next jobs and the one that is running."""
        self.state["agent.mode"] = mode
        task = getattr(self.panels.get("chat"), "task", None)
        if task:
            task.data["mode"] = mode                  # (read before every step; the model is told)
        for b in self.agent_mode_buttons:
            b.refresh()
        self._sync_switches()

    def next_agent_mode(self) -> None:
        from .agent import modes
        ids = [i for i, *_ in modes.INFO]
        self.set_agent_mode(ids[(ids.index(mode_now(self.state)) + 1) % len(ids)])

    def _sync_switches(self) -> None:
        from .agent import modes, system
        on = bool(self.runtime.switches.get("system"))
        self.changes_btn.setVisible(system.any_changes())
        small = modes.weak(self.runtime)
        self.sys_note.setStyleSheet(f"color: {theme.C['warn']}; font-size: 12px;")
        self.sys_note.setText("⚠ The Agent can change this computer" + (" as administrator" if self.runtime.admin.up() else "") + ". " + {
            "auto": "Auto, but it asks you first: this model is too small to judge by itself." if small else "Auto: it works alone.", "manual": "Manual: it asks you first.", "plan": "Plan: only after you approve its plan."}[mode_now(self.state)])
        self.sys_note.setVisible(on)
        for sw, key in ((self.sw_net, "internet"), (self.sw_cmd, "commands"), (self.sw_sys, "system")):
            on = bool(self.runtime.switches.get(key))
            if sw.isChecked() != on:
                sw.blockSignals(True)
                sw.set_now(on)
                sw.blockSignals(False)

    def _show_shares(self) -> None:
        from . import share
        now = share.running()
        if not now:
            self.share_row.hide()
            return
        names = ", ".join(f.name for f, _u in now)
        text = (f"📱 Sharing on Wi-Fi: {names}<br><a href='local'>Open here</a> · "
                f"<a href='phone'>Install on a phone</a>")
        if self.share_label.text() != text:
            self.share_label.setText(text)
        self.share_label.setToolTip("Until the AI Kit closes or you press Stop.\n" +
                                    "\n".join(f"{f}\n{u}" for f, u in now))
        self.share_row.show()

    def _share_link(self, which: str) -> None:
        """Open here: the plain local address (127.0.0.1 counts as secure, so web apps install on this computer).
        Install on a phone: a QR code for the page that explains trusting this computer once."""
        from . import share
        shares = list(share._shares.values())
        if not shares:
            return
        if which == "local":
            for sh in shares:
                u = sh.local_url()
                if u:
                    QDesktopServices.openUrl(QUrl(u + ("index.html" if (sh.folder / "index.html").exists() else "")))
            return
        url = share.cert_page()
        qr = share.qr_png(url, share.CERT_DIR / "certificate-qr.png")
        box = QMessageBox(self)
        box.setWindowTitle("Install a shared app on a phone")
        box.setIconPixmap(QPixmap(str(qr)).scaledToWidth(260, Qt.SmoothTransformation))
        box.setText("Shared pages open on a phone without this. To <b>install</b> a shared web app (Add to Home "
                    "screen), the phone must trust this computer once.<br><br>Scan this with the phone (same Wi-Fi), "
                    f"tap through the one warning, and follow the steps there:<br><code>{url}</code><br><br>"
                    "The certificate can only vouch for home-network addresses, never for a real website.")
        box.exec()

    def _stop_shares(self) -> None:
        from . import share
        share.stop_all()
        self._show_shares()

    def set_permission(self, key: str, on: bool) -> None:
        if key == "system":
            self.sw_sys.set_now(on)
            self._system_clicked(on)
            return
        (self.sw_net if key == "internet" else self.sw_cmd).setChecked(on)
        self.explain(key, on)

    def _main_area(self) -> QWidget:
        area = QWidget()
        self.area = area
        right = QVBoxLayout(area)
        right.setContentsMargins(8, 0, 2, 0)
        right.setSpacing(8)
        # page title (with a way back when a result brought you here)
        self.head_box = QWidget()
        hb = QVBoxLayout()
        hb.setContentsMargins(0, 0, 0, 0)
        hb.setSpacing(0)
        trow = QHBoxLayout()
        self.back_btn = QPushButton()
        self.back_btn.setObjectName("backButton")
        self.back_btn.setToolTip("Go back (Alt+← or the mouse's back button).")
        self.back_btn.clicked.connect(self.go_back)
        self.back_btn.hide()
        self.head_title = QLabel()
        self.head_title.setObjectName("modeTitle")
        trow.addWidget(self.back_btn)
        trow.addWidget(self.head_title)
        trow.addStretch(1)
        self.head = QLabel()
        self.head.setObjectName("modeTip")
        self.head.setWordWrap(True)
        hb.addLayout(trow)
        hb.addWidget(self.head)
        self.head_tile = QLabel()                    # the tool's own colour and icon
        self.head_tile.setFixedWidth(42)
        head_row = QHBoxLayout()
        head_row.setContentsMargins(2, 0, 0, 0)
        head_row.setSpacing(12)
        head_row.addWidget(self.head_tile, 0, Qt.AlignTop)
        head_row.addLayout(hb, 1)
        self.head_box.setLayout(head_row)
        right.addWidget(self.head_box)
        right.addWidget(self._card())
        self.stack = QStackedWidget()
        self.panels = {}
        self.boxes: dict[str, QScrollArea] = {}
        for m in self.cat["modes"]:
            p = PANELS[m["id"]](self, m)
            p.mode_id = m["id"]
            p.speed.connect(self.set_speed)
            self.panels[m["id"]] = p
            box = QScrollArea()                     # a short screen scrolls the page instead of squeezing it
            box.setWidget(p)
            box.setWidgetResizable(True)
            box.setFrameShape(QFrame.NoFrame)
            box.setMinimumHeight(160)
            self.stack.addWidget(box)
            self.boxes[m["id"]] = box
        right.addWidget(self.stack, 1)
        self.slide = Slide(area)
        return area

    def _card(self) -> QWidget:
        self.card = Card()
        # header line: ▾ what is chosen · the badge · Advanced · Load
        hl = QHBoxLayout()
        hl.setSpacing(8)
        self.fold_btn = QToolButton()
        self.fold_btn.setObjectName("cardFold")
        self.fold_btn.setToolTip("Show or hide the settings (they are kept). Ctrl+Shift+S.")
        self.fold_btn.clicked.connect(lambda: self.fold_settings(self.card.open_))
        self.summary = Elided()
        self.summary.setObjectName("note")
        self.summary.mousePressEvent = lambda e: self.fold_settings(self.card.open_)
        self.badge = Badge()
        self.badge.setToolTip("Whether your choice fits in the memory of the ticked devices.")
        self.adv_btn = icons.put(QToolButton(text="Advanced"), "sliders-horizontal")
        self.adv_btn.setCheckable(True)
        self.adv_btn.setToolTip("Engine, memory placement and offload. Each choice shows its measured size.")
        self.start_btn = QPushButton("Start")
        self.start_btn.setMinimumWidth(128)
        self.start_btn.setProperty("primary", True)
        self.start_btn.clicked.connect(lambda: self.start_or_stop())
        hl.addWidget(self.fold_btn)
        hl.addWidget(self.summary, 1)
        hl.addWidget(self.badge)
        hl.addWidget(self.adv_btn)
        hl.addWidget(self.start_btn)
        self.top_btn = icons.put(QToolButton(), "minimize-2")          # only there while the top bar is hidden (its own button is in the top bar)
        self.top_btn.setObjectName("cardFold")
        self.top_btn.setAccessibleName("Show the top bar")
        self.top_btn.setToolTip("Show the top bar and the page title again (Ctrl+Shift+F).")
        self.top_btn.clicked.connect(lambda: self.set_focus_mode(False))
        hl.addWidget(self.top_btn)
        self.card.lay.addLayout(hl)
        # loading
        self.load_row = QWidget()
        lr = QHBoxLayout(self.load_row)
        lr.setContentsMargins(0, 0, 0, 0)
        self.load_bar = QProgressBar()
        self.load_bar.setObjectName("loadBar")
        self.load_bar.setTextVisible(True)
        self.load_bar.setFixedWidth(220)
        self.status = Elided()
        self.status.setObjectName("status")
        lr.addWidget(self.load_bar)
        lr.addWidget(self.status, 1)
        self.card.lay.addWidget(self.load_row)
        # body
        g = QGridLayout(self.card.body)
        g.setContentsMargins(0, 2, 0, 0)
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(8)
        g.setColumnStretch(1, 1)
        g.setColumnStretch(3, 1)
        self.grid = g
        self.model_cb, self.size_cb, self.preset_cb = QComboBox(), QComboBox(), QComboBox()
        self.model_cb.setToolTip("Which AI model to use.")
        self.size_cb.setToolTip("Builds of the model: bigger ones answer better but need more memory "
                                "(quality = measured against the full model).")
        self.preset_cb.setToolTip("Ready-made settings.")
        self.ctx_cb = QComboBox()
        self.ctx_cb.setToolTip("How much text the model keeps in mind (your chat, files, the Agent's work). More "
                               "needs more memory, and reading a very long text takes minutes. The list ends "
                               "at what the chosen model was made for.")
        self.think_cb = QCheckBox("Think before answering")
        self.think_cb.setToolTip("The model reasons first: better on hard questions and code, slower. Costs no "
                                 "extra memory. Applies from the next message.")
        self.lbl_model, self.lbl_size = QLabel("Model"), QLabel("Version")
        self.lbl_preset, self.lbl_ctx = QLabel("Preset"), QLabel("Memory")
        g.addWidget(self.lbl_model, 0, 0)
        g.addWidget(self.model_cb, 0, 1, 1, 2)
        self.add_model_btn = icons.put(QPushButton("Add a model…"), "plus")
        self.add_model_btn.setToolTip("Use another open model: paste a Hugging Face link or choose a .gguf file on "
                                      "this computer. It runs with llama.cpp on any card or the processor.")
        self.add_model_btn.clicked.connect(self.add_model)
        g.addWidget(self.add_model_btn, 0, 3)
        g.addWidget(self.lbl_size, 1, 0)
        g.addWidget(self.size_cb, 1, 1, 1, 3)
        g.addWidget(self.lbl_preset, 2, 0)
        g.addWidget(self.preset_cb, 2, 1, 1, 3)
        g.addWidget(self.lbl_ctx, 3, 0)
        g.addWidget(self.ctx_cb, 3, 1)
        self.vision_cb = QCheckBox("See pictures")
        self.vision_cb.setToolTip("The model can look at pictures: ones you attach, ones the Agent makes, frames of "
                                  "videos and screenshots of the apps it builds. The picture reader runs on the CPU "
                                  "(about 1 GB of RAM). Changing it reloads the model.")
        tw = QWidget()
        tl = QHBoxLayout(tw)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.addWidget(self.think_cb)
        tl.addWidget(self.vision_cb)
        self.vision_get = QPushButton("Get it")
        self.vision_get.setObjectName("smallButton")
        self.vision_get.setToolTip("Download this model's picture reader (about 1 GB), so it can look at pictures. Load the model again "
                                   "afterwards.")
        self.vision_get.clicked.connect(self.get_reader)
        self.vision_get.hide()
        self.reader = ""
        tl.addWidget(self.vision_get)
        tl.addStretch(1)
        g.addWidget(tw, 3, 2, 1, 2)
        # devices
        devw = QWidget()
        self.dev_row = QHBoxLayout(devw)
        self.dev_row.setContentsMargins(0, 0, 0, 0)
        self.dev_checks: dict[int, QCheckBox] = {}
        for gp in self.machine.gpus:
            from .runtime import media_card_ok
            tag = {"rtx": "", "gtx": " (GTX)", "amd": " (AMD)" if gp.vendor == "amd" else " (Vulkan)"}[gp.kind]
            cb = QCheckBox(f"{short_gpu(gp.name)} · {gp.total_gb:.0f} GB" + tag)
            cb.setToolTip(f"Graphics card {gp.index}." + (
                "" if gp.is_rtx else
                " An AMD card: the language model runs on it with llama.cpp, and pictures, video and music with "
                "stable-diffusion.cpp and acestep.cpp, all through Vulkan. Voices run on the processor."
                if gp.is_amd and media_card_ok(gp) else
                " An AMD card: the language model runs on it with llama.cpp (through Vulkan). Pictures, video, "
                "music and voices run on the processor on this PC (slow)." if gp.is_amd else
                " An older card without tensor cores: the language model runs on it with llama.cpp (Strata is "
                "experimental). Pictures, video, music and voices work on it, slower than on an RTX card."
                if media_card_ok(gp) else
                " An older card without tensor cores: the language model runs on it with llama.cpp. Pictures, "
                "video and music need an RTX card here (the GTX build of their tools is not installed)."))
            cb.toggled.connect(self._cards_ticked)
            self.dev_checks[gp.index] = cb
            self.dev_row.addWidget(cb)
        self.cpu_cb = QCheckBox(f"CPU + RAM ({self.machine.ram_total_gb:.0f} GB)")
        self.cpu_cb.setChecked(True)
        self.cpu_cb.setToolTip("Let the part that does not fit on the cards live in RAM (slower). Untick to "
                               "require everything on the cards.")
        self.cpu_cb.toggled.connect(self.refresh_fit)
        self.dev_row.addWidget(self.cpu_cb)
        self.dev_row.addStretch(1)
        g.addWidget(QLabel("Run on"), 4, 0)
        g.addWidget(devw, 4, 1, 1, 3)
        self.fit_detail = QLabel()
        self.fit_detail.setWordWrap(True)
        self.fit_detail.setObjectName("fitDetail")
        self.fit_detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        g.addWidget(self.fit_detail, 5, 1, 1, 3)
        self.shared_note = QLabel("One model serves the Agent, Code, Research and Browse for me: these settings are "
                                  "shared, and switching between those tools reloads nothing.")
        self.shared_note.setObjectName("note")
        self.shared_note.setWordWrap(True)
        g.addWidget(self.shared_note, 6, 1, 1, 3)
        # advanced (inside the card)
        self.adv = QFrame()
        self.adv.setObjectName("advBox")
        a = QGridLayout(self.adv)
        a.setContentsMargins(10, 8, 10, 8)
        a.setHorizontalSpacing(12)
        a.setColumnStretch(1, 1)
        a.setColumnStretch(3, 1)
        self.engine_cb, self.offload_cb, self.moe_cb = QComboBox(), QComboBox(), QComboBox()
        self.engine_cb.setToolTip("Strata: fastest on RTX cards. llama.cpp: runs on any card (GTX too) and the "
                                  "CPU.")
        self.offload_cb.setToolTip("What to do when the model does not fit on the card.")
        self.moe_cb.setToolTip("llama.cpp only: how many layers of the model's experts stay in RAM. Automatic "
                               "lets llama.cpp measure the free graphics memory and decide (recommended).")
        self.moe_cb.addItem("Automatic (recommended)", -1)
        self.moe_cb.addItem("None: all on the cards", 0)
        for n in (4, 8, 12, 16, 20, 24, 32, 40, 48):
            self.moe_cb.addItem(f"{n} layers in RAM", n)
        self.llm_only = [QLabel("Engine"), self.engine_cb, QLabel("Expert layers"), self.moe_cb]
        for w, (r, c) in zip(self.llm_only, ((0, 0), (0, 1), (0, 2), (0, 3))):
            a.addWidget(w, r, c)
        self.media_only = [QLabel("If it does not fit"), self.offload_cb]
        a.addWidget(self.media_only[0], 1, 0)
        a.addWidget(self.offload_cb, 1, 1, 1, 3)
        self.adv_info = QLabel()
        self.adv_info.setObjectName("note")
        self.adv_info.setWordWrap(True)
        a.addWidget(self.adv_info, 2, 0, 1, 4)
        g.addWidget(self.adv, 7, 0, 1, 4)
        self.adv.setVisible(False)
        self.adv_btn.toggled.connect(self._show_adv)
        self.adv_btn.setChecked(self.state.get("advanced", False))
        for w in (self.model_cb, self.size_cb, self.preset_cb, self.ctx_cb, self.engine_cb, self.offload_cb,
                  self.moe_cb):
            w.currentIndexChanged.connect(self.refresh_fit)
        self.model_cb.currentIndexChanged.connect(self.model_changed)
        self.size_cb.currentIndexChanged.connect(self.fill_engines)
        self.preset_cb.currentIndexChanged.connect(self.apply_preset)
        self.think_cb.toggled.connect(self.think_changed)
        self.vision_cb.toggled.connect(lambda on: (self.state.__setitem__("llm.vision", on), self.refresh_fit(),
                                                   self.update_start_button()))
        self.ctx_cb.currentIndexChanged.connect(lambda: self.state.__setitem__("llm.context", self.ctx_cb.currentData())
                                                if "llm" in self.mode["needs"] else None)
        self.ctx_cb.activated.connect(self.memory_chosen)
        self.moe_cb.currentIndexChanged.connect(lambda: self.state.__setitem__("llm.moe", self.moe_cb.currentData()))
        self.card.lay.addWidget(self.card.body)
        return self.card

    def _show_adv(self, on: bool) -> None:
        self.state["advanced"] = on
        self.adv.setVisible(on)
        if on and not self.card.open_:
            self.fold_settings(False)

    def toggle_sidebar(self) -> None:
        sizes = self.body.sizes()
        if sizes[0] > 0:
            self.state["sidebar_w"] = sizes[0]
            self.body._apply([0, None])
        else:
            self.body._apply([self.state.get("sidebar_w", 252), None])
        self.body._moved()

    def set_focus_mode(self, on: bool) -> None:
        """More room: no header, no page title (the settings card stays, folded or not)."""
        self.state["focus"] = on
        self.header.setVisible(not on)
        self.head_box.setVisible(not on)
        self.top_btn.setVisible(on)

    # ------------------------------------------------------------------ mode + settings
    def select_mode(self, mid: str, came_from: str | None = None, record: bool = True) -> None:
        if mid not in self.modes:
            mid = "chat"
        old = getattr(self, "mode", None)
        if old and old["id"] == mid:
            return
        ids = [m["id"] for m in self.cat["modes"]]
        direction = 1 if not old or ids.index(mid) >= ids.index(old["id"]) else -1
        self.slide.run(lambda: self._select(mid), direction)
        self.came_from = came_from
        if record:
            self.remember(("mode", mid))
        self._back_button()

    def _select(self, mid: str) -> None:
        old_group = group_of(self.mode) if getattr(self, "mode", None) else None
        self.mode = self.modes[mid]
        g = group_of(self.mode)
        self.mode_buttons[mid].setChecked(True)
        self.stack.setCurrentWidget(self.boxes[mid])
        self.head_title.setText(self.mode["title"])
        self.head_tile.setPixmap(icons.tile(mid, 42, self.devicePixelRatioF()))
        self.head.setText(self.mode["tip"])
        llm = g == "llm"
        comfy = g == "comfy"
        for w in (self.lbl_size, self.size_cb, self.lbl_ctx, self.ctx_cb, self.think_cb, self.vision_cb,
                  self.shared_note):
            w.setVisible(llm)
        has_presets = bool(self.mode.get("presets")) and not llm and not self.mode.get("hide_presets")
        self.lbl_preset.setVisible(has_presets)
        self.preset_cb.setVisible(has_presets)
        self.lbl_preset.setText(self.mode.get("preset_label", "Quality"))
        for w in self.llm_only:
            w.setVisible(llm)
        for w in self.media_only:
            w.setVisible(comfy)
        self.adv_btn.setVisible(llm or comfy)
        self.adv.setVisible((llm or comfy) and self.adv_btn.isChecked())
        self.cpu_cb.setVisible(llm)
        self.model_cb.setEnabled(llm or comfy)
        self.add_model_btn.setVisible(llm or comfy)
        self.add_model_btn.setToolTip("Use another open model: paste a Hugging Face link or choose a .gguf file on this computer. It runs "
                                      "with llama.cpp on any card or the processor." if llm else
                                      "Get another open model for pictures, video or music: newly released ones too.")
        if old_group is None or (old_group == "llm") != llm:
            self.tick_cards()
        if not (old_group == g == "llm"):          # the shared model settings stay as they are
            self.model_cb.blockSignals(True)
            self.model_cb.clear()
            if llm:
                for m in self.cat["llms"]:
                    self.model_cb.addItem(m["title"], m["id"])
                    self.model_cb.setItemData(self.model_cb.count() - 1, m["blurb"], Qt.ToolTipRole)
                want = self.state.get("llm.model") or self.first_model()
                self.model_cb.setCurrentIndex(max(self.model_cb.findData(want), 0))
            else:
                item = next((d for d in self.cat["downloads"] if d["id"] == self.mode.get("model")), None)
                self.model_cb.addItem(item["title"] if item else self.mode["title"], self.mode.get("model"))
                for w in workflows.mine(mid) if comfy else []:
                    self.model_cb.addItem(w["title"], w["id"])
                    self.model_cb.setItemData(self.model_cb.count() - 1, w.get("about") or "A model you added.", Qt.ToolTipRole)
                self.model_cb.setCurrentIndex(max(0, self.model_cb.findData(self.state.get(f"{mid}.model"))))
            self.model_cb.blockSignals(False)
            self.offload_cb.blockSignals(True)
            self.offload_cb.clear()
            for k, t in (("auto", "Move parts to RAM automatically"), ("low", "Low graphics memory mode"),
                         ("none", "Keep almost nothing on the card (slowest)")):
                self.offload_cb.addItem(t, k)
            self.offload_cb.blockSignals(False)
        self.fill_presets()
        if llm:
            self.think_cb.blockSignals(True)
            self.think_cb.setChecked(self.state.get("llm.thinking", False))
            self.think_cb.blockSignals(False)
            self.vision_cb.blockSignals(True)
            self.vision_cb.setChecked(self.state.get("llm.vision", True))
            self.vision_cb.blockSignals(False)
            self.moe_cb.blockSignals(True)
            self.moe_cb.setCurrentIndex(max(0, self.moe_cb.findData(self.state.get("llm.moe", -1))))
            self.moe_cb.blockSignals(False)
        if not (old_group == g == "llm"):
            self.fill_sizes()
        self.apply_preset()
        self.state["mode"] = mid
        # the settings card: open the first time, then as you left it (per group)
        self.card.set_open(not self.state.get(f"{g}.folded", mid in ("chat", "music")), animate=False)
        self._fold_icon()
        self.update_start_button()

    def remember(self, entry: tuple) -> None:
        """A page or a result file was shown: a step for Back / Forward."""
        if self.navigating:
            return
        if self.nav and self.nav_i >= 0 and self.nav[self.nav_i] == entry:
            return
        self.nav = self.nav[:self.nav_i + 1] + [entry]
        self.nav = self.nav[-60:]
        self.nav_i = len(self.nav) - 1
        self._back_button()

    def go_back(self) -> None:
        self._go(-1)

    def go_forward(self) -> None:
        self._go(1)

    def _go(self, d: int) -> None:
        i = self.nav_i + d
        if not 0 <= i < len(self.nav):
            return
        self.nav_i = i
        kind, what = self.nav[i]
        self.navigating = True
        try:
            if kind == "mode":
                self.select_mode(what, record=False)
            else:
                self.select_mode("chat", record=False)
                chat = self.panels["chat"]
                from pathlib import Path
                if Path(what).exists():
                    chat.open_result(what)
        finally:
            self.navigating = False
        self._back_button()

    def _back_button(self) -> None:
        prev = next((self.nav[j] for j in range(self.nav_i - 1, -1, -1) if self.nav[j][0] == "mode"), None) \
            if self.nav_i > 0 else None
        cur = getattr(self, "mode", None)
        show = prev is not None and cur is not None and prev[1] != cur["id"] and self.came_from is not None
        if show:
            self.back_btn.setText(f"← {self.modes[prev[1]]['title']}")
        self.back_btn.setVisible(show)

    def have(self, v: dict) -> bool:
        return downloaded(self.cat, v.get("download"))

    def recommend(self):
        """(best build this PC can run well, best one already downloaded), as (variant, engine, Fit)."""
        m = self.llms.get(self.model_cb.currentData()) if "llm" in self.mode["needs"] else None
        if not m:
            return None, None
        return fit.recommend(m, self.ctx_cb.currentData() or 32768, self.chosen_gpus(), self.machine,
                             self.have, self.cpu_cb.isChecked())

    def first_model(self) -> str:
        """The model shown the first time: one that is here already and runs well (from the stick); else Qwen4 35B-A3B, unless it
        cannot run on this PC (little RAM, no graphics card) and another one can, such as the small Gemma for 8-16 GB PCs."""
        for small in (False, True):
            for mid, m in self.llms.items():
                if bool(m.get("small")) == small and any(self.have(v) for v in m["variants"]):
                    b = fit.recommend(m, 32768, self.chosen_gpus(), self.machine, self.have, True)[1]
                    if b and b[2].usable:
                        return mid
        m = self.llms.get("qwen4-35b")
        if m and fit.recommend(m, 32768, self.chosen_gpus(), self.machine, self.have, True)[0]:
            return "qwen4-35b"
        alt = self.other_model_that_fits("qwen4-35b")
        return alt[0]["id"] if alt else "qwen4-35b"

    def other_model_that_fits(self, skip: str):
        """When the chosen model fits nowhere: the best other model this PC can run, as (model, variant,
        engine, Fit); the big models first, the small ones (for 8-16 GB PCs) last."""
        ctx = self.ctx_cb.currentData() or 32768
        for small in (False, True):
            for mid, m in self.llms.items():
                if mid == skip or bool(m.get("small")) != small:
                    continue
                b, _ = fit.recommend(m, ctx, self.chosen_gpus(), self.machine, self.have, self.cpu_cb.isChecked())
                if b:
                    return (m, *b)
        return None

    def size_label(self, v: dict, best) -> str:
        q = f"{v['quality']:.1f}%" if v.get("quality") else "quality ?"
        star = "  ★ best for this PC" if best and best[0]["id"] == v["id"] else ""
        return f"{v['title']} · {q} · {v['weights_gb']:.1f} GB{star}" + ("" if self.have(v) else "  (not downloaded)")

    def fill_sizes(self) -> None:
        m = self.llms.get(self.model_cb.currentData()) if "llm" in self.mode["needs"] else None
        if m:
            self.state["llm.model"] = m["id"]
        self.fill_contexts(self.state.get("llm.context", 32768))
        self.size_cb.blockSignals(True)
        self.size_cb.clear()
        if m:
            best, best_have = self.recommend()
            for v in m["variants"]:
                self.size_cb.addItem(self.size_label(v, best), v["id"])
                self.size_cb.setItemData(self.size_cb.count() - 1, v.get("note", ""), Qt.ToolTipRole)
            i = self.size_cb.findData(self.state.get(f"{m['id']}.variant"))   # what the user picked last time
            if i < 0:      # the best one already here; else any one already here (the card may be busy now)
                pick = best_have[0] if best_have else next((v for v in m["variants"] if self.have(v)),
                                                            best[0] if best else None)
                i = self.size_cb.findData(pick["id"]) if pick else -1
            self.size_cb.setCurrentIndex(max(i, 0))
        else:
            self.size_cb.addItem("–")
        self.size_cb.blockSignals(False)
        self.fill_engines()

    def memory_chosen(self, *_a) -> None:
        """You picked a Memory size. When this version of the model cannot do it here but another one you have can, take that one (and
        go back to yours when you choose a size that it can do)."""
        m, v, n = self.llms.get(self.model_cb.currentData()), self.variant(), self.ctx_cb.currentData()
        if not m or not v or not n:
            return
        can = lambda x: any(fit.llm_fit(m, x, n, self.chosen_gpus(), self.machine, e, self.cpu_cb.isChecked()).level != "no"  # noqa: E731
                            for e in fit.engines_allowed(x, self.chosen_gpus(), self.machine))
        key = f"{m['id']}.usual"
        usual = next((x for x in m["variants"] if x["id"] == self.state.get(key)), None)
        to = None
        if usual and self.have(usual) and can(usual):
            to = usual
            self.state.pop(key)
        elif not can(v):
            _, mine = self.recommend()
            if mine and mine[0]["id"] != v["id"]:
                to = mine[0]
                self.state.setdefault(key, v["id"])
        if to and to["id"] != v["id"]:
            self.size_cb.setCurrentIndex(self.size_cb.findData(to["id"]))
            self.status.setText(f"Version changed to {to['title']}: " + ("your usual one again." if to is usual else
                                f"{v['title']} cannot hold this much here."))

    def fill_engines(self) -> None:
        v = self.variant()
        if v and self.size_cb.currentData():
            self.state[f"{self.model_cb.currentData()}.variant"] = self.size_cb.currentData()
        self.engine_cb.blockSignals(True)
        self.engine_cb.clear()
        if v:
            for e in v["engines"]:
                self.engine_cb.addItem({"strata": "Strata (fastest on RTX cards)",
                                        "llama.cpp": "llama.cpp (any card, and the CPU)"}[e], e)
            _, best_have = self.recommend()
            if best_have and best_have[0]["id"] == v["id"]:
                self.engine_cb.setCurrentIndex(max(0, self.engine_cb.findData(best_have[1])))
        self.engine_cb.blockSignals(False)
        self.refresh_fit()

    def variant(self) -> dict | None:
        m = self.llms.get(self.model_cb.currentData()) if "llm" in self.mode["needs"] else None
        if not m:
            return None
        return next((v for v in m["variants"] if v["id"] == self.size_cb.currentData()), m["variants"][0])

    def workflow(self) -> dict | None:
        """The picture, video or music model you added that is chosen on this page (None: the kit's own)."""
        return workflows.get(self.model_cb.currentData()) if group_of(self.mode) == "comfy" else None

    def mode_presets(self) -> list[dict]:
        w = self.workflow()
        return [{**p, "model": w["download"], "workflow": w["id"]} for p in w["presets"]] if w else self.mode.get("presets", [])

    def fill_presets(self) -> None:
        self.preset_cb.blockSignals(True)
        self.preset_cb.clear()
        for p in self.mode_presets():
            gone = self.missing_download(p)
            self.preset_cb.addItem(p["title"] + ("  (not downloaded)" if gone else ""), p["id"])
            tip = p.get("tip", "") + (f" Needs “{gone['title']}” from Downloads." if gone else "")
            if tip:
                self.preset_cb.setItemData(self.preset_cb.count() - 1, tip.strip(), Qt.ToolTipRole)
        self.preset_cb.setCurrentIndex(max(0, self.preset_cb.findData(self.state.get(f"{self.mode['id']}.preset"))))
        self.preset_cb.blockSignals(False)

    def model_changed(self) -> None:
        if group_of(self.mode) == "comfy":            # the kit's model or one you added: its own choices, and the Agent uses it
            self.state[f"{self.mode['id']}.model"] = self.model_cb.currentData()
            self.choose_media_models()
            self.fill_presets()
            self.apply_preset()
        else:
            self.state["llm.model"] = self.model_cb.currentData()
            self.tick_cards()                             # (another model may need more cards, or fewer)
            self.fill_sizes()

    def choose_media_models(self) -> None:
        from . import comfy
        comfy.CHOSEN.clear()
        for mode in ("image", "video", "music"):
            if workflows.get(self.state.get(f"{mode}.model")):
                comfy.CHOSEN[mode] = self.state[f"{mode}.model"]

    def preset(self) -> dict:
        ps = self.mode_presets() or [{"id": "std", "title": ""}]
        return next((p for p in ps if p["id"] == self.preset_cb.currentData()), ps[0])

    def apply_preset(self) -> None:
        p = self.preset()
        self.state[f"{self.mode['id']}.preset"] = p["id"]
        if "llm" not in self.mode["needs"]:
            mid = p.get("model") or self.mode.get("model")
            item = next((d for d in self.cat["downloads"] if d["id"] == mid), None)
            if item and self.model_cb.count() and not p.get("workflow"):
                self.model_cb.setItemText(0, item["title"])
        self.refresh_fit()

    def think_changed(self, on: bool) -> None:
        self.state["llm.thinking"] = on
        c = self.runtime.llm.choice
        if c is not None and c.engine == "strata":   # Strata switches it per request: no reload
            c.thinking = on
        self.refresh_fit()

    def fill_contexts(self, want: int) -> None:
        self.ctx_cb.blockSignals(True)
        self.ctx_cb.clear()
        mid = self.model_cb.currentData() or ""
        m = self.llms.get(mid) or {}
        for n, label in fit.contexts(m):
            gb, meas = fit.kv_gb(mid, n)
            fits = n <= 32768 or not m or fit.recommend(m, n, self.chosen_gpus(), self.machine, self.have, self.cpu_cb.isChecked())[0]
            self.ctx_cb.addItem(f"{label} tokens · +{gb:.1f} GB{'' if meas else ' (estimate)'}{'' if fits else ' · too big for this PC'}", n)
        self.ctx_cb.setCurrentIndex(max(self.ctx_cb.findData(fit.context_for(m, want)), 0))
        self.ctx_cb.blockSignals(False)

    def machine_without_us(self, keep: set[str] = frozenset()) -> hw.Machine:
        """Free memory as if the kit's own running tools (except the groups in keep) were stopped."""
        m = hw.machine()
        pids = set()
        if "llm" not in keep:
            pids |= self.runtime.llm.pids()
        for name, p in self.runtime.procs.items():
            grp = {"comfy": "comfy", "speech": "speech"}.get(name)
            if grp in keep or p.poll() is not None:
                continue
            try:
                import psutil
                q = psutil.Process(p.pid)
                pids |= {q.pid} | {c.pid for c in q.children(recursive=True)}
            except Exception:  # noqa: BLE001
                pass
        if pids:
            for idx, gb in hw.gpu_used_by_pids(pids).items():
                for g in m.gpus:
                    if g.index == idx:
                        g.free_gb = min(g.total_gb, g.free_gb + gb)
            import psutil
            rss = 0
            for pid in pids:
                try:
                    rss += psutil.Process(pid).memory_info().rss
                except psutil.Error:
                    pass
            m.ram_free_gb = min(m.ram_total_gb, m.ram_free_gb + rss / 2**30)
        return m

    def _cards_ticked(self) -> None:
        """The chat model and the picture, video, music and voice tools each keep their own ticks (for these cards)."""
        self.state[f"cards.{'llm' if group_of(self.mode) == 'llm' else 'media'}"] = [self._cards_key(), self.chosen_gpus()]
        if group_of(self.mode) == "llm":
            self.fill_contexts(self.state.get("llm.context", 32768))         # (which sizes are too big depends on the cards)
        self.refresh_fit()

    def _cards_key(self) -> str:
        return "|".join(g.name for g in self.machine.gpus)

    def tick_cards(self) -> None:
        """This page's cards: as you left them, else shared out so that a card stays free for the tools when there are several (fit.share)."""
        if not self.dev_checks:
            return
        kind = "llm" if group_of(self.mode) == "llm" else "media"
        key, saved = (self.state.get(f"cards.{kind}") or ["", []])[:2]
        if key != self._cards_key():
            from .runtime import media_card_ok
            mid = self.state.get("llm.model")
            if mid not in self.llms:
                self._tick(list(self.dev_checks))       # (the first start: which model it will be, with all cards to choose from)
                mid = self.first_model()
            m = self.llms.get(mid) or next(iter(self.llms.values()))
            saved = fit.share(m, fit.context_for(m, self.state.get("llm.context", 32768)), self.machine, media_card_ok)[0 if kind == "llm" else 1]
        self._tick(saved)

    def _tick(self, cards: list[int]) -> None:
        for i, cb in self.dev_checks.items():
            cb.blockSignals(True)
            cb.setChecked(i in cards)
            cb.blockSignals(False)

    def chosen_gpus(self) -> list[int]:
        return [i for i, cb in self.dev_checks.items() if cb.isChecked()]

    def tool_gpu(self) -> list[int]:
        """The one card pictures, video, music and voices use. With several cards: one the loaded chat model
        does not use (so both stay loaded), RTX before GTX (a GTX card runs ComfyUI with its PyTorch for CUDA
        12.6; slower: no tensor cores, no fast 16-bit), then the one with the most free memory."""
        from .runtime import media_card_ok
        cards = {g.index: g for g in self.machine.gpus}
        svc = "speech" if group_of(self.mode) == "speech" else "comfy"
        ticked = [i for i in self.chosen_gpus() if i in cards and media_card_ok(cards[i], svc)]
        llm = self.runtime.llm.choice
        busy = set(llm.gpus) if llm is not None and group_of(self.mode) != "llm" else set()
        return sorted(ticked, key=lambda i: (i in busy, not cards[i].is_rtx, -cards[i].free_gb))[:1]

    def current_settings(self) -> dict:
        p = dict(self.preset())
        v = self.variant()
        m = self.llms.get(self.model_cb.currentData()) if v else None
        p.update(mode=self.mode["id"], preset=p["id"], thinking=self.think_cb.isChecked(),
                 vision=self.vision_cb.isChecked() and self.vision_cb.isEnabled(),
                 context=self.ctx_cb.currentData() or 32768, gpus=self.chosen_gpus(), card=self.tool_gpu(),
                 engine=self.engine_cb.currentData(), offload=self.offload_cb.currentData(),
                 cpu_moe=self.moe_cb.currentData() if self.moe_cb.currentData() is not None else -1,
                 variant=v, model=m, model_title=f"{m['title']} {v['title']}" if m else self.mode["title"])
        return p

    def fold_settings(self, fold: bool) -> None:
        self.card.set_open(not fold)
        self.state[f"{group_of(self.mode)}.folded"] = fold
        self._fold_icon()

    def _fold_icon(self) -> None:
        icons.put(self.fold_btn, "chevron-down" if self.card.open_ else "chevron-right")

    def update_summary(self) -> None:
        g = group_of(self.mode)
        bits = [self.model_cb.currentText()]
        if g == "llm":
            bits.append(self.size_cb.currentText().split(" · ")[0])
            bits.append((self.ctx_cb.currentText().split(" ")[0]) + " memory")
            bits.append("thinks first" if self.think_cb.isChecked() else "answers directly")
        elif self.mode.get("presets") and not self.mode.get("hide_presets"):
            bits.append(self.preset_cb.currentText())
        cards = self.chosen_gpus() if g == "llm" else self.tool_gpu()
        names = [short_gpu(gp.name) for gp in self.machine.gpus if gp.index in cards]
        bits.append(" + ".join(names) if names else "CPU")
        self.summary.setText(" · ".join(b for b in bits if b))

    def update_vision_box(self) -> None:
        """"See pictures" only when this model's picture reader is downloaded for the chosen engine."""
        m = next((x for x in self.cat["llms"] if x["id"] == self.model_cb.currentData()), None)
        v = self.size_cb.currentData()
        v = next((x for x in (m or {}).get("variants", []) if x["id"] == v), None) if isinstance(v, str) else v
        have = bool(m and v and vision_file(m, v, self.engine_cb.currentData() or "strata"))
        self.vision_cb.setEnabled(have)
        item = next((d for d in self.cat["downloads"] if d["id"] == (v or {}).get("download")), {})
        self.reader = next((i for i in item.get("with", []) if not downloaded(self.cat, i)), "") if self.have(v or {}) else ""
        self.vision_get.setVisible(bool(self.reader) and not have and group_of(self.mode) == "llm")
        if not have:
            self.vision_cb.setToolTip("This model's picture reader is not downloaded for this engine (Downloads: "
                                      "“picture reader”). Without it the model cannot look at pictures.")
        else:
            cost = ("The picture reader shares the graphics card with the model: measured here, +1.7 GB of RAM "
                    "and about 5% slower writing." if (self.engine_cb.currentData() or "strata") == "llama.cpp" else
                    "The picture reader runs on the CPU: measured here, +0.3 GB of RAM and writing a little slower "
                    "(19.5 instead of 22.5 tokens/s).")
            self.vision_cb.setToolTip("The model can look at pictures: ones you attach, ones the Agent makes, "
                                      "frames of videos and screenshots of the apps it builds. " + cost +
                                      " A picture takes it 5–10 s. Changing this reloads the model.")

    def refresh_fit(self) -> None:
        if not hasattr(self, "fit_detail") or not hasattr(self, "mode"):
            return
        QTimer.singleShot(0, self.update_summary)
        g = group_of(self.mode)
        if g == "llm":
            self.update_vision_box()
        others = set(self.running) - {g}
        self.machine = self.machine_without_us(keep=others)
        gpus = self.chosen_gpus()
        if g == "llm" and self.running.get("llm") in ("?", self.signature()) and self.runtime.llm.choice:
            self.badge.set("gpu", "Loaded")
            self.fit_detail.setText("The model is loaded and ready.")
            self.update_start_button()
            return
        v = self.variant()
        if v:
            m = self.llms[self.model_cb.currentData()]
            engine = self.engine_cb.currentData() or v["engines"][0]
            best, _ = self.recommend()
            for k in range(self.size_cb.count()):
                vk = next((x for x in m["variants"] if x["id"] == self.size_cb.itemData(k)), None)
                if vk:
                    self.size_cb.setItemText(k, self.size_label(vk, best))
            hint = ""
            if not best:
                alt = self.other_model_that_fits(m["id"])
                if alt:
                    om, ov, oe, of = alt
                    hint = (f"<br>★ This model is too big for this PC. {om['title']} {ov['title']} runs here, about "
                            f"{of.est_tps:.0f} tokens/s" + ("" if self.have(ov) else " (get it in Downloads)") + ".")
            if best and best[0]["id"] != v["id"]:
                b, be, bf = best
                q = f" ({b['quality']:.1f}%)" if b.get("quality") else ""
                hint = (f"<br>★ The best this PC can run well: {b['title']}{q} on {be}, about {bf.est_tps:.0f} "
                        f"tokens/s" + ("" if self.have(b) else " (get it in Downloads)") + ".")
            if not self.have(v):
                self.badge.set("no", "Not downloaded")
                self.fit_detail.setText("Get this version in Downloads, or pick another." + hint)
                self.update_start_button()
                return
            r = fit.llm_fit(m, v, self.ctx_cb.currentData() or 32768, gpus, self.machine, engine)
            if not self.cpu_cb.isChecked() and r.level == "split":
                r = fit.Fit("no", "Does not fit on the cards", r.detail + " (CPU + RAM is unticked.)")
            self.badge.set(r.level, r.text)
            speed = (f" · about {r.est_tps:.0f} tokens/s" + (" (measured)" if r.measured else " (estimate)")
                     if r.est_tps else "")
            self.fit_detail.setText(r.detail + speed + hint)
            kv, meas = fit.kv_gb(m["id"], self.ctx_cb.currentData() or 32768)
            tbl = v.get("table_gb", 0)
            self.adv_info.setText(f"Model files {v['weights_gb']:.1f} GB" + (f" (incl. {tbl:.1f} GB word table, "
                                  "mostly read from the drive as needed)" if tbl else "") +
                                  f" + chat memory {kv:.1f} GB{'' if meas else ' (estimate)'}. "
                                  f"On the cards: {r.gpu_gb:.1f} GB · in RAM: {r.ram_gb:.1f} GB.")
        else:
            self.media_fit()
        self.update_start_button()

    def media_fit(self) -> None:
        """Pictures, video, music, voices: measured needs against this PC's card (or its RAM)."""
        wf = self.workflow()
        meas = None if wf else fit.media_gb(self.mode["id"], self.preset()["id"])
        card = self.tool_gpu()
        gpus = self.chosen_gpus()
        cards = [gp for gp in self.machine.gpus if gp.index in card]
        item = next((d for d in self.cat["downloads"]
                     if d["id"] == (self.preset().get("model") or self.mode.get("model"))), None)
        speech = group_of(self.mode) == "speech"
        ram_free = self.machine.ram_free_gb
        if item and not downloaded(self.cat, item["id"]):
            self.badge.set("no", "Not downloaded")
            self.fit_detail.setText("Get it in Downloads.")
        elif gpus and not cards and not all(gp.is_amd for gp in self.machine.gpus if gp.index in gpus):
            self.badge.set("no", "Needs an RTX card")
            self.fit_detail.setText("The GTX build of this tool (envs/comfy-gtx) is not installed, so it needs an RTX "
                                    "card. Tick one, or untick all cards to use the CPU (very slow).")
        elif not cards:
            amd = " The AMD card is not used by this tool yet, so it runs on the processor." if gpus else ""
            if speech:
                self.badge.set("gpu", "Runs on the CPU")
                self.fit_detail.setText("The voices run fine on the CPU; an NVIDIA card makes long texts "
                                        "faster." + amd)
            else:
                need = (meas["vram_gb"] + meas["ram_gb"]) if meas else None
                if need and need > ram_free + 1:
                    self.badge.set("no", "Not enough RAM")
                    self.fit_detail.setText(f"Needs about {need:.0f} GB of RAM without a graphics card; only "
                                            f"{ram_free:.0f} GB is free. Close other programs, or use a PC with "
                                            "more RAM or an NVIDIA card." + amd)
                    return self._media_info(meas)
                video = self.mode["id"] == "video"
                self.badge.set("slow", "CPU only: hours per clip" if video else "CPU only: very slow")
                self.fit_detail.setText(
                    (f"Needs about {need:.0f} GB of RAM without a graphics card; {ram_free:.0f} GB is free now. "
                     if need else "") + ("Without a graphics card a 2-second clip takes hours." if video else
                                         "Expect many minutes for each result.") + amd)
        elif wf:
            self.badge.set(*workflows.fit(wf, max(gp.free_gb for gp in cards), ram_free, cards[0].is_amd)[:2])
            self.fit_detail.setText(workflows.fit(wf, max(gp.free_gb for gp in cards), ram_free, cards[0].is_amd)[2])
        elif cards[0].is_amd and (why := vkmedia.why_not({"mode": self.mode["id"], "preset": self.preset()["id"]})):
            self.badge.set("no", "Not downloaded" if "Downloads" in why else "Not on this card")
            self.fit_detail.setText(why)
        elif (meas and self.mode["id"] == "video" and not cards[0].is_amd and
              meas.get("ram_gb", 0) > ram_free + 1):
            # measured: the 14B video model is killed for lack of memory with 13, 18 and even 22 GB of RAM, whatever
            # the card (ComfyUI stages one 13.6 GB half of it in RAM next to the 6.4 GB text reader)
            self.badge.set("no", "Not enough RAM")
            total = self.machine.ram_total_gb
            self.fit_detail.setText(
                f"Video needs about {meas['ram_gb']:.0f} GB of free RAM next to the card; {ram_free:.0f} GB is free now"
                + (f" (this PC has {total:.0f} GB in all, so it cannot make videos)." if total < meas["ram_gb"] + 2
                   else ". Stop the chat model or close other programs first."))
            return self._media_info(meas)
        elif meas:
            gp = cards[0]
            need = meas["vram_gb"]
            name = short_gpu(gp.name)
            if need <= gp.free_gb:
                self.badge.set("gpu", "Fits on the card")
                where = f"Fits on your {name}: needs about {need:.1f} GB of its {gp.total_gb:.0f} GB."
            elif need <= gp.total_gb - 0.3:
                self.badge.set("split", "Card busy: some goes to RAM")
                where = (f"Needs about {need:.1f} GB on the card, but only {gp.free_gb:.1f} GB of your {name}'s "
                         f"{gp.total_gb:.0f} GB is free now (other programs use the rest): parts move to RAM, "
                         "a bit slower.")
            else:
                spill = need - (gp.total_gb - 0.3) + meas.get("ram_gb", 0)
                if spill > ram_free + 1:
                    self.badge.set("no", "Not enough memory")
                    self.fit_detail.setText(f"Needs about {need:.1f} GB; your {name} has {gp.total_gb:.0f} GB and the "
                                            f"rest (about {spill:.0f} GB) would have to go to RAM, but only "
                                            f"{ram_free:.0f} GB is free. Pick a smaller preset or close other programs.")
                    return self._media_info(meas)
                self.badge.set("split", "Fits with offload")
                where = (f"Needs about {need:.1f} GB; your {name} has {gp.total_gb:.0f} GB, so parts move to RAM "
                         "(slower).")
            secs = meas.get("seconds")
            slower = "" if meas.get("here") else (" On this GTX card (no fast 16-bit maths) expect about 3× longer for pictures and 4× for "
                      "video; songs and making pictures bigger take about as long." if gp.kind == "gtx" else
                      " On this AMD card it runs through Vulkan (stable-diffusion.cpp, acestep.cpp): expect about "
                      "1.6× longer for pictures and 2–3× for video than on an NVIDIA card of the same class; songs are about as "
                      "fast."
                      if gp.is_amd else "")
            self.fit_detail.setText(where + ((f" About {secs:.0f} s each (measured on this PC)." if meas.get("here") else
                                                f" About {secs:.0f} s each on an {meas['gpu']} (measured).") if secs
                                             else "") + slower + (f" Also uses about {meas['ram_gb']:.0f} GB of RAM for the "
                                                         "parts waiting their turn." if meas.get("ram_gb", 0) >= 2
                                                         else ""))
        else:
            self.badge.set("gpu" if speech else "info", "Ready")
            self.fit_detail.setText(f"Runs on your {short_gpu(cards[0].name)}.")
        self._media_info(meas)

    def _media_info(self, meas) -> None:
        self.adv_info.setText(f"Measured with this preset on an {meas['gpu']}: {meas['vram_gb']:.1f} GB on the card, "
                              f"{meas['ram_gb']:.1f} GB RAM." if meas else "")

    # ------------------------------------------------------------------ start / stop
    def group(self) -> str:
        return group_of(self.mode)

    def running_here(self) -> bool:
        return self.group() in self.running

    def model_ready(self) -> bool:
        return "llm" in self.running and self.runtime.llm.choice is not None and self.busy is None

    def load_progress(self):
        """(seconds so far, seconds it usually takes, what it is doing) while loading; else None."""
        if self.busy is None:
            return None
        est = self.state.get("load_s", {}).get(self.start_key)
        step = re.sub(r"[\s·:(]*\d+(\.\d+)?\s*(s|sec|seconds)\)?\s*$", "", " ".join(self.step_text.split()))
        return int(time.time() - self.start_t), est, step

    def last_error(self) -> str:
        return self.error

    def signature(self, mode: dict | None = None) -> tuple:
        """The settings a running group was started with; changing one of these needs a reload."""
        s = self.current_settings()
        g = group_of(mode or self.mode)
        sig: list = [g]
        if g == "llm":
            sig += [s["variant"]["id"] if s["variant"] else None, s["context"], tuple(s["gpus"]), s["engine"],
                    s["cpu_moe"]]
            if s["engine"] == "llama.cpp":      # llama.cpp switches thinking off for the whole server
                sig.append(s["thinking"])
            sig.append(s.get("vision", False))
        else:
            sig += [tuple(s["card"])] + ([s["offload"]] if g == "comfy" else [])
        return tuple(sig)

    def update_start_button(self) -> None:
        if not hasattr(self, "mode"):
            return
        g = self.group()
        busy_here = self.busy is not None and self.starting == g
        self.load_row.setVisible(busy_here or bool(self.status.text()))
        self.load_bar.setVisible(busy_here)
        if busy_here:
            theme.set_prop(self.start_btn, "primary", False)
            self.start_btn.setText("Cancel")
            self.start_btn.setToolTip("Stop loading.")
            self.start_btn.setEnabled(not self.cancelling)
            return
        if g in self.stopping:
            self.start_btn.setText("Unloading…")
            self.start_btn.setEnabled(False)
            return
        here = self.running_here()
        changed = here and self.running.get(g) not in ("?", self.signature())
        load = "Load model" if g == "llm" else "Start"
        self.start_btn.setText("Reload with these settings" if changed else ("Unload" if here else load))
        theme.set_prop(self.start_btn, "primary", not here or changed)
        self.start_btn.setToolTip(
            "The settings changed since it was loaded: press to load it again with them." if changed else
            f"Free the memory {GROUP_TITLE[g]} uses." if here else
            f"Load {GROUP_TITLE[g]} (it also loads by itself when you use the tool).")
        blocked = self.badge.text() in BLOCKING
        self.start_btn.setEnabled(self.busy is None and (here or not blocked))

    def fits_alongside(self) -> bool:
        """True when this group fits in what is free now, next to what is already running."""
        g = self.group()
        live = hw.machine()
        if g == "llm":
            v = self.variant()
            if not v:
                return False
            r = fit.llm_fit(self.llms[self.model_cb.currentData()], v, self.ctx_cb.currentData() or 32768,
                            self.chosen_gpus(), live, self.engine_cb.currentData() or v["engines"][0])
            return r.level in ("gpu", "split") and (r.ram_gb or 0) < live.ram_free_gb - 2
        meas = fit.media_gb(self.mode["id"], self.preset()["id"])
        cards = [gp for gp in live.gpus if gp.index in self.tool_gpu()]
        if not meas or not cards:
            return g == "speech"
        return meas["vram_gb"] <= cards[0].free_gb and meas.get("ram_gb", 0) < live.ram_free_gb - 2

    def missing_download(self, preset: dict | None = None, picture: bool = False) -> dict | None:
        """The download a picture/video/music preset needs that is not here yet (None: all here). `picture`: the
        job starts from a picture, which on some pages needs its own model (video: Wan 14B from a picture)."""
        p = preset if preset is not None else self.preset()
        if p.get("workflow") and not p.get("model"):
            return None
        iid = (picture and not p.get("workflow") and self.mode.get("picture_model")) or p.get("model") or self.mode.get("model")
        item = next((d for d in self.cat["downloads"] if d["id"] == iid), None)
        return item if item and not downloaded(self.cat, iid) else None

    def offer_download(self, picture: bool = False) -> bool:
        """Before a job: True when its models are here. Otherwise say which download it needs (and offer it)."""
        item = self.missing_download(picture=picture)
        if not item:
            return True
        what = ("Starting from a picture" if picture and item["id"] == self.mode.get("picture_model") else
                f"“{self.preset_cb.currentText().replace('  (not downloaded)', '')}”")
        other = ("remove the picture to make it from words" if picture and item["id"] == self.mode.get("picture_model")
                 else f"pick another {(self.mode.get('preset_label') or 'preset').lower()}")
        box = QMessageBox(QMessageBox.Information, "Not downloaded yet",
                          f"{what} needs {item['title']}, which is not downloaded yet. Get it in Downloads, or "
                          f"{other}.", parent=self)
        get = box.addButton("Open Downloads", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is get:
            self.open_downloads()
        return False

    def ensure_running(self, mid: str, action) -> bool:
        """True when the tool of page `mid` is loaded. Otherwise load it (asking only if something must be
        unloaded to make room); `action` runs by itself as soon as it is up."""
        if self.closing:
            return False
        g = group_of(self.modes[mid])
        if self.busy is None and g in self.running and g not in self.stopping:   # (a reload is only by button)
            return True
        if self.busy is not None:
            if self.starting == g:
                self.pending = (g, action)
            else:                         # another tool is loading: carry on once it is up
                self.waiting.append((mid, action))
                self.status.setText(f"Waiting for {GROUP_TITLE[self.starting]} to finish loading, then "
                                    f"{GROUP_TITLE[g]} loads.")
            return False
        if mid != self.mode["id"]:
            return False
        if not self.start_btn.isEnabled():
            QMessageBox.information(self, "Can't load it yet", f"{self.badge.text()}. "
                                    + re.sub("<[^>]+>", " ", self.fit_detail.text()))
            return False
        self.pending = (g, action)
        self.start_or_stop(auto=True)
        return False

    def finished_job(self, title: str, text: str, seconds: float) -> None:
        """Something that took a while is done: if the user is in another window, tell them."""
        if seconds >= 10 and not self.isActiveWindow() and not self.closing:
            QApplication.alert(self)
            desk.notify(title, text)

    def load_key(self) -> str:
        v = self.variant()
        if v:
            return f"llm|{v['id']}|{self.engine_cb.currentData()}"
        return f"{self.group()}|{self.preset().get('model') or self.mode.get('model')}"

    def show_progress(self) -> None:
        """One clock only: the seconds since Start (the engines' own timers are taken out of their lines),
        and, once a load was timed on this PC, a bar against how long it took last time."""
        secs = int(time.time() - self.start_t)
        est = self.state.get("load_s", {}).get(self.start_key)
        step = re.sub(r"\s+", " ", self.step_text).strip()
        step = re.sub(r"[\s·:(]*\d+(\.\d+)?\s*(s|sec|seconds)\)?\s*$", "", step)     # "… 60 s" -> "…"
        if est:
            self.load_bar.setRange(0, 100)
            self.load_bar.setValue(min(97, int(secs / max(est, 1) * 100)))
            self.load_bar.setFormat(f"{secs} s of about {est} s")
        else:
            self.load_bar.setRange(0, 0)          # moving bar: no time known yet
        self.status.setText(step + ("" if est else f" · {secs} s (the first load is timed; later ones show a bar)"))
        self.load_bar.setToolTip(f"Loading for {secs} s" + (f"; last time it took {est} s." if est else "."))

    def task_guard(self, unload: set[str], reload_llm: bool = False) -> bool:
        """A chat task is running and would lose what it uses: ask first. True = go ahead.
        Reloading the model with new settings (e.g. more memory) needs no question: the task pauses for the
        reload and carries on by itself when the model is back."""
        chat = self.panels.get("chat")
        if not chat or not chat.task_running() or not unload:
            return True
        if reload_llm and unload <= {"llm"}:
            tid = chat.task.id
            chat.stop_task()
            chat.wait_for_model(tid)
            return True
        if QMessageBox.question(self, "A task is running",
                                f"The Agent is working on a task (“{chat.task.data['title'][:60]}”) and this needs "
                                "its memory. Pause the task? You can resume it later.") != QMessageBox.Yes:
            return False
        chat.stop_task()
        return True

    def start_or_stop(self, auto: bool = False) -> None:
        if self.busy is not None:
            return self.cancel_start()
        g = self.group()
        sig = self.signature()
        if g in self.running and self.running[g] in ("?", sig):
            return self.stop_group(g)
        if self.badge.level == "no" and self.badge.text() != "Not downloaded":
            # it does not fit: starting anyway can make the whole computer freeze while it swaps
            if QMessageBox.question(self, "This does not fit", f"{self.badge.text()}.\n\n"
                                    f"{self.fit_detail.text().split('<br>')[0]}\n\nStarting it anyway can make the "
                                    "computer very slow or freeze. Start anyway?",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                self.pending = None
                return
        # what has to go: a reload of this group, or other groups when there is no room next to them
        unload = {g} if g in self.running else set()
        others = set(self.running) - {g}
        if others and not self.fits_alongside():
            names = ", ".join(GROUP_TITLE[o] for o in others)
            if QMessageBox.question(self, "Make room?", f"There is not enough free memory to load "
                                    f"{GROUP_TITLE[g]} next to {names}. Unload {names}?") != QMessageBox.Yes:
                self.pending = None
                return
            unload |= others
        if not self.task_guard(unload & {"llm", "comfy", "speech"}, reload_llm=g == "llm"):
            self.pending = None
            return
        s = self.current_settings()
        mode = self.mode
        rt = self.runtime
        keep_llm = g == "llm" or "llm" not in unload
        keep = tuple(n for n in ("comfy", "speech") if n not in unload and (n in self.running or n == g))
        if keep_llm:                         # the model's helpers (search, browser, OpenCode) stay with it
            keep += ("searxng", "browser", "opencode", "pages")
        for o in unload:
            self.running.pop(o, None)
        for b in self.mode_buttons.values():
            b.running = group_of(b.mode) in self.running
            b.update()

        def run(emit, w):
            try:
                rt.stop_tool(keep_llm=keep_llm, keep=keep)
                if g == "llm":
                    c = LlmChoice(s["model"], s["variant"], s["context"], s["gpus"], s["engine"], s["cpu_moe"],
                                  s["thinking"], vision=s.get("vision", False))
                    emit("step", f"Loading {s['model_title']} with {s['engine']}…")
                    rt.start_llm(c, lambda line: emit("step", line))
                    if not rt.llm.ready():
                        raise RuntimeError("the model server stopped while starting (see home/logs)")
                elif g == "comfy":
                    rt.start_comfy(s["card"], s["offload"], lambda line: emit("step", line))
                else:
                    rt.start_speech(s["card"], lambda line: emit("step", line))
            except Exception:
                if g == "llm":
                    rt.llm.stop()
                raise

        self.busy = Worker(run)
        self.busy.event.connect(lambda k, v: self._start_event(k, v, g, sig, mode["id"]))
        self.starting, self.start_t, self.step_text, self.start_key = g, time.time(), "Starting…", self.load_key()
        self.error = ""
        self.status.setText("Starting…")
        self.save_state()
        self.busy.start()
        self.show_progress()
        self.update_start_button()

    def _run_waiting(self, mid: str, action) -> None:
        if self.mode["id"] != mid:
            self.select_mode(mid)
        if self.ensure_running(mid, action):
            action()

    def cancel_start(self) -> None:
        """Stop a start that is still loading (stopping the services makes the start give up)."""
        self.cancelling = True
        self.pending = None
        self.status.setText("Cancelling…")
        self.update_start_button()
        g = self.starting
        threading.Thread(target=lambda: (self.runtime.llm.stop() if g == "llm" else
                                         self.runtime.stop_tool(keep_llm=True)), daemon=True).start()

    def _start_event(self, kind: str, v, g: str, sig: tuple, mid: str) -> None:
        if kind == "step":
            self.step_text = str(v).strip()
            self.show_progress()
        elif kind == "error":
            self._failed = True
            self.error = "cancelled" if self.cancelling else str(v)
            self.status.setText("Cancelled." if self.cancelling else f"Could not load it: {v}")
        elif kind == "finished":
            self.busy, self.starting = None, None
            failed, self._failed = getattr(self, "_failed", False), False
            if self.cancelling and not failed:      # it finished just as Cancel was pressed
                failed = True
                self.error = "cancelled"
                self.status.setText("Cancelled.")
            self.cancelling = False
            took = time.time() - self.start_t
            pending, self.pending = self.pending, None
            if not failed:
                if took > 5:                        # remembered to say how long the next start takes
                    self.state.setdefault("load_s", {})[self.start_key] = int(took)
                self.running[g] = sig
                self.status.setText("")
                if group_of(self.mode) == g and self.card.open_ and not self.adv_btn.isChecked():
                    self.fold_settings(True)      # loaded: give the room to the tool (one click opens it again)
                self.finished_job("Loaded", f"Ready after {took:.0f} s.", took)
                for p in self.panels.values():
                    if group_of(self.modes[p.mode_id]) == g:
                        p.on_started()
                if pending and pending[0] == g:
                    QTimer.singleShot(0, pending[1])
            for b in self.mode_buttons.values():
                b.running = group_of(b.mode) in self.running
                b.update()
            self.save_state()
            self.refresh_fit()
            waiting, self.waiting = self.waiting, []
            for mid_, act in waiting:            # what was asked for meanwhile (on its own page)
                QTimer.singleShot(0, lambda m_=mid_, a_=act: self._run_waiting(m_, a_))

    def stop_group(self, g: str) -> None:
        """Unload a group in the background (stopping a model can take a while: the window stays usable)."""
        if g in self.stopping:
            return
        chat = self.panels.get("chat")
        if g == "llm" and chat and chat.task_running() and not self.task_guard({"llm"}):
            return
        self.stopping.add(g)
        self.running.pop(g, None)
        for p in self.panels.values():
            if group_of(self.modes[p.mode_id]) == g:
                p.on_stopped()
        for b in self.mode_buttons.values():
            b.running = group_of(b.mode) in self.running
            b.update()
        self.update_start_button()
        rt = self.runtime

        def work():
            try:
                if g == "llm":
                    for n in ("browser", "searxng", "opencode", "pages"):
                        rt._kill(n)
                    rt.llm.stop()
                else:
                    rt._kill(g)
            finally:
                self.stopped.emit(g)
        threading.Thread(target=work, daemon=True).start()

    def _stopped(self, g: str) -> None:
        self.stopping.discard(g)
        self.refresh_fit()

    # ------------------------------------------------------------------ live line
    def set_speed(self, v) -> None:
        self.live_tps = v

    def check_alive(self) -> None:
        """Keep the page in step with what really runs: the Agent loads and unloads tools by itself during a
        task, and a tool can crash. Only a crash outside a task is reported as one."""
        if self.busy is not None or self.benching:
            return
        chat = self.panels.get("chat")
        in_task = bool(chat and chat.task_running())
        changed = False
        for g in ("llm", "comfy", "speech"):
            if g in self.stopping:
                continue
            if g == "llm":
                p = self.runtime.llm.proc
                actual = self.runtime.llm.choice is not None and (p is None or p.poll() is None)
            else:
                actual = self.runtime.running(g)
            if g in self.running and not actual:
                self.running.pop(g)
                changed = True
                for pn in self.panels.values():
                    if group_of(self.modes[pn.mode_id]) == g:
                        pn.on_stopped()
                if not in_task:
                    if hw.ran_out_of_ram():
                        self.status.setText(f"{GROUP_TITLE[g].capitalize()} was stopped by the system: the computer "
                                            "ran out of RAM. Close other programs or pick a smaller size, then "
                                            "press Start.")
                    else:
                        self.status.setText(f"{GROUP_TITLE[g].capitalize()} stopped by itself (see home/logs). "
                                            "Press Start to load it again.")
            elif actual and g not in self.running:
                self.running[g] = "?"            # started by the Agent: settings unknown, but it is there
                changed = True
        if changed:
            for btn in self.mode_buttons.values():
                btn.running = group_of(btn.mode) in self.running
                btn.update()
            self.update_start_button()

    def tick(self) -> None:
        if self.busy is not None and not self.cancelling:
            self.show_progress()
        self._ticks = getattr(self, "_ticks", 0) + 1
        if self._ticks % 60 == 20:
            self.updates.tick()
        if self._ticks % 5 == 1:
            self._sync_switches()                 # (the note depends on the loaded model; the list of changes grows)
        if self._ticks % 15 == 0 and self.busy is None and not self.benching:          # scheduled jobs: every 15 s, when nothing loads
            try:
                self.panels["chat"].schedule_tick()
            except Exception:
                traceback.print_exc()
        try:
            self.check_alive()
        except Exception:
            traceback.print_exc()
        try:
            gpus = hw.gpus()
            vm = hw.psutil.virtual_memory()
            model, tps = "", None
            if ("llm" in self.running or self.benching) and self.runtime.llm.choice:
                c = self.runtime.llm.choice
                model = f"{c.model['title']} · {c.variant['title']} · {c.engine}"
                tps = self.live_tps or self.numbers.tps
            reading = self.numbers.reading if model and not tps else None
            self.live.update_stats(model, tps, gpus, (vm.total - vm.available) / 2**30, vm.total / 2**30,
                                   hw.psutil.cpu_percent(), reading)
        except Exception:
            pass

    # ------------------------------------------------------------------ dialogs
    def add_media_model(self) -> None:
        """Another model for the Picture, Video or Music page (workflows.py)."""
        from .add_media_ui import AddMediaDialog
        mid = self.mode["id"]
        d = AddMediaDialog(self, self.runtime, mid)
        d.exec()
        self.cat = load_catalog()
        if d.added:
            self.state[f"{d.page}.model"] = d.added["id"]
        self.choose_media_models()
        page = d.page if d.added else mid
        if page == mid:
            self._select(mid)                   # the same page: its list of models changed
        else:
            self.select_mode(page)
        if d.added and d.added["download"] and not downloaded(self.cat, d.added["download"]):
            self.open_downloads()
            self.downloads.action(d.added["download"])

    def add_model(self) -> None:
        if group_of(self.mode) == "comfy":
            return self.add_media_model()
        from .add_model_ui import AddModelDialog

        def hint(gb: float, active: float) -> str:
            v = {"id": "-", "weights_gb": gb, "active_gb": active, "engines": ["llama.cpp"],
                 "overhead_gb": 0.4 + 0.04 * gb}
            others = set(self.running) - {"llm"}            # as if the chat model loaded now were unloaded
            f = fit.llm_fit({"id": "custom-?"}, v, self.ctx_cb.currentData() or 32768, self.chosen_gpus(),
                            self.machine_without_us(keep=others), "llama.cpp", self.cpu_cb.isChecked())
            speed = f" (about {f.est_tps:.0f} words a second)" if f.est_tps else ""
            return f"On this PC: <b>{f.text}</b>{speed}. "
        d = AddModelDialog(self, hint)
        d.exec()
        if not d.added:
            return
        self.cat = load_catalog()
        self.llms = {m["id"]: m for m in self.cat["llms"]}
        if d.added.get("id"):
            self.state["llm.model"] = d.added["id"]
            self.state[f"{d.added['id']}.variant"] = d.added["variants"][-1]["id"]
        if group_of(self.mode) == "llm":
            self.model_cb.blockSignals(True)
            self.model_cb.clear()
            for m in self.cat["llms"]:
                self.model_cb.addItem(m["title"], m["id"])
                self.model_cb.setItemData(self.model_cb.count() - 1, m["blurb"], Qt.ToolTipRole)
            self.model_cb.setCurrentIndex(max(self.model_cb.findData(self.state.get("llm.model")), 0))
            self.model_cb.blockSignals(False)
            self.fill_sizes()
        v = (d.added.get("variants") or [{}])[-1]
        if v.get("download") and not downloaded(self.cat, v["download"]):
            self.open_downloads()
            self.downloads.action(v["download"])           # start it: that is what "Add and download" said

    def make_downloads(self) -> None:
        from .downloads_ui import DownloadsDialog
        if self.downloads is None:
            self.downloads = DownloadsDialog(self)
            self.downloads.changed.connect(self.downloads_changed)

    def go_on_downloading(self) -> None:
        """What was being downloaded when the kit closed goes on, in the background."""
        from .downloads_ui import pending
        if pending() and not self.closing:
            self.make_downloads()
            if self.downloads.go_on():
                self.status.setText("Going on with the downloads from last time.")

    def open_downloads(self) -> None:
        self.make_downloads()
        self.downloads.refresh()
        self.downloads.show()
        self.downloads.raise_()
        self.downloads.activateWindow()

    def get_reader(self) -> None:
        self.open_downloads()
        if self.reader and self.reader not in self.downloads.jobs:
            self.downloads.action(self.reader)

    def downloads_changed(self) -> None:
        n = len(self.downloads.jobs) if self.downloads else 0
        self.dl_btn.setText(f"Downloads ({n} running)" if n else "Downloads")
        self.cat = load_catalog()
        self.llms = {m["id"]: m for m in self.cat["llms"]}
        for i, p in enumerate(self.mode_presets()):      # "(not downloaded)" goes once it is here
            if i < self.preset_cb.count() and not self.missing_download(p):
                self.preset_cb.setItemText(i, p["title"])
        self.fill_sizes() if group_of(self.mode) == "llm" else self.refresh_fit()

    # ------------------------------------------------------------------ updates
    def show_update_button(self, new: bool) -> None:
        self.update_btn.setText("Update ready" if new else "Updates")
        self.update_btn.setToolTip("A new version of the AI Kit is ready: see what is new and install it." if new else
                                   "Which version this is, what is new, and look for a newer one.")
        theme.set_prop(self.update_btn, "primary", new)
        icons.put(self.update_btn, "refresh-cw", "#ffffff" if new else "muted")

    def show_updates(self, news: dict | None = None) -> None:
        """`news`: an update that was just installed, to say what it brought."""
        from .update_ui import UpdateDialog
        dlg = UpdateDialog(self, news)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.show()

    # ------------------------------------------------------------------ the benchmark
    def busy_with(self) -> str:
        """What is running that a benchmark or an update would disturb ("" = nothing)."""
        chat = self.panels.get("chat")
        if chat and chat.task_running():
            return "The Agent is working on a task."
        if self.busy is not None:
            return "A model is being loaded."
        for p in self.panels.values():
            if getattr(p, "worker", None):
                return f"“{self.modes[p.mode_id]['title']}” is working."
        if self.downloads and self.downloads.jobs:
            return "Downloads are running."
        if getattr(self, "parts", None) is not None and self.parts.running():
            return "Program parts are being installed."
        if self.benching:
            return "The benchmark is running."
        return ""

    def show_parts(self) -> None:
        """The program parts (Windows): see which are here, and get the others."""
        from .parts_ui import PartsDialog
        if getattr(self, "parts", None) is None:
            self.parts = PartsDialog(self)
            self.parts.changed.connect(self.downloads_changed)
        self.parts.show()
        self.parts.raise_()
        self.parts.activateWindow()

    def show_benchmark(self) -> None:
        from .bench_ui import BenchmarkDialog
        dlg = BenchmarkDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.show()

    def bench_done(self) -> None:
        """The benchmark stopped everything it started: put the pages in step, with this PC's real numbers."""
        self.benching = False
        self.check_alive()
        self.status.setText("")
        self.machine = hw.machine()
        self.refresh_fit()

    def use_chat_settings(self, a: dict) -> None:
        """Choose a chat model, size, engine and cards (the benchmark's advice)."""
        if group_of(self.mode) != "llm":
            self.select_mode("chat")
        for i, cb in self.dev_checks.items():
            cb.setChecked(i in a["gpus"])
        self.state[f"{a['model']}.variant"] = a["variant"]
        self.state["llm.context"] = a["context"]
        self.model_cb.setCurrentIndex(max(0, self.model_cb.findData(a["model"])))
        self.fill_sizes()
        self.size_cb.setCurrentIndex(max(0, self.size_cb.findData(a["variant"])))
        self.engine_cb.setCurrentIndex(max(0, self.engine_cb.findData(a["engine"])))
        self.refresh_fit()
        self.save_state()

    def show_feedback(self) -> None:
        from .feedback import FeedbackDialog
        dlg = FeedbackDialog(self)
        dlg.setAttribute(Qt.WA_DeleteOnClose)
        dlg.show()

    def show_help(self, topic: str = "") -> None:
        from .help import HelpDialog
        if getattr(self, "help_dlg", None) is None:
            self.help_dlg = HelpDialog(self)
        self.help_dlg.open_topic(topic)
        self.help_dlg.show()
        self.help_dlg.raise_()
        self.help_dlg.activateWindow()

    def first_start(self) -> None:
        """The very first time: the tour, and behind it the best chat model that came with the kit loads by itself."""
        from .parts_ui import missing_core
        if missing_core():                            # (just installed on Windows: its engines come first, then the tour)
            self.show_parts()
            self.parts.changed.connect(lambda: None if missing_core() or self.state.get("parts.tour") else (self.state.update({"parts.tour": True}), self.show_tips()))
            return
        self.show_tips()
        v = self.current_settings().get("variant") if self.group() == "llm" else None
        if v and self.have(v) and self.badge.level in ("gpu", "split", "slow") and not self.running and self.busy is None:
            self.start_or_stop(auto=True)

    def show_tips(self) -> None:
        if self.mode["id"] != "chat":
            self.select_mode("chat")                  # (some steps point at the Agent's page)
        if not self.body.sizes()[0]:
            self.toggle_sidebar()
        if self.state.get("focus"):
            self.set_focus_mode(False)
        have = any(self.have(v) for m in self.cat["llms"] for v in m["variants"])
        Tour(self, [
            (self.mode_buttons["chat"], "The Agent", "Tell it what you want, big or small: \"make a picture book "
             "about…\", \"research … and write a report\". It plans, uses the tools, checks its work and tells you "
             "when it is done. You can leave it running for hours."),
            (self.dl_btn, "First: a chat model" if not have else "Downloads", "Everything needs a chat model. Get the one marked ★ "
             "(best for this PC), then press Load model." if not have else "More models: chat, pictures, songs, video. Each says its size; "
             "★ marks the best chat model for this PC."),
            (self.card, "Model settings", "Which model, and whether it fits on your cards. Click the line to fold it. "
             "The Agent, Code, Research and Browse for me share one model."),
            (self.sw_net, "Permissions", "Internet and Run commands start blocked. Switch them on when a job needs "
             "them; they apply at once, also mid-task. “Work on my computer” lets the Agent install and fix things on "
             "the real system: read its warning first."),
            (self.panels["chat"].modeb, "How much it asks", "Auto works alone. Manual asks before each change. Plan shows you a plan first. "
             "Shift+Tab switches, also while it works."),
            (self.agent_tools, "What it may use", "Untick a tool and the Agent will not use it, even mid-job. "
             "None ticked = a plain chat. A small red lock means a permission below blocks that tool. My Chrome lets it use your own browser; it is off "
             "until you connect it."),
            (self.mode_buttons["code"], "Single tools", "Each tool also has its own page, for doing it yourself. "
             "Results the Agent made open there too."),
            (self.bench_btn, "Benchmark", "Tries every feature on this PC, checks that it works, and picks the best settings. The quick one takes "
             "a few minutes."),
            (self.help_btn, "Help", "How everything works and all the keyboard shortcuts (F1). The Agent can also "
             "answer questions about the kit."),
            (self.feedback_btn, "Feedback", "Something broke, confused you or could be better? Tell the people who "
             "make the kit here."),
        ])

    def set_dark(self, dark: bool) -> None:
        theme.apply(dark)
        self.head_tile.setPixmap(icons.tile(self.mode["id"], 42, self.devicePixelRatioF()))
        self.state["theme"] = "dark" if dark else "light"
        if self.downloads is not None:
            self.downloads.restyle()
        if getattr(self, "help_dlg", None) is not None:
            self.help_dlg.restyle()
        for p in self.panels.values():
            p.restyle()
        for b in self.mode_buttons.values():
            b.update()
        self.badge.set(self.badge.level, self.badge.text())
        self._sync_switches()

    def _shortcuts(self) -> None:
        for n, m in enumerate(self.cat["modes"][:10]):
            key = f"Ctrl+{(n + 1) % 10}"
            QShortcut(QKeySequence(key), self, lambda mid=m["id"]: self.select_mode(mid))
            b = self.mode_buttons[m["id"]]
            b.setToolTip(b.toolTip() + f"\n\nShortcut: {key}")
        chat = self.panels["chat"]
        keys = [
            (Qt.Key_Escape, lambda: self.panels[self.mode["id"]].cancel()),
            ("Ctrl+Q", self.close),
            ("Ctrl+B", self.toggle_sidebar),
            ("Ctrl+Shift+F", lambda: self.set_focus_mode(not self.state.get("focus", False))),
            ("Ctrl+Shift+S", lambda: self.fold_settings(self.card.open_)),
            ("F1", self.show_help),
            ("Ctrl+/", lambda: self.show_help("shortcuts")),
            ("Alt+Left", self.go_back),
            ("Alt+Right", self.go_forward),
            (QKeySequence.Back, self.go_back),
            (QKeySequence.Forward, self.go_forward),
            ("Ctrl+N", lambda: (self.select_mode("chat"), chat.reset())),
            ("Ctrl+H", lambda: (self.select_mode("chat"), QTimer.singleShot(250, chat.past.showMenu))),
            ("Ctrl+L", lambda: (self.select_mode("chat"), chat.input.setFocus())),
            ("Ctrl+R", lambda: (self.select_mode("chat"), chat.show_results())),
            ("Ctrl+Tab", lambda: self.cycle(1)),
            ("Ctrl+Shift+Tab", lambda: self.cycle(-1)),
            ("Ctrl+Backtab", lambda: self.cycle(-1)),
            (QKeySequence.Undo, self.undo),         # (text boxes keep their own Ctrl+Z)
        ]
        for key, fn in keys:
            QShortcut(QKeySequence(key), self, fn)

    def undo(self) -> None:
        """Ctrl+Z outside a text box: bring back the last removed chip, else undo All / None."""
        chat = self.panels["chat"]
        if self.mode["id"] == "chat" and chat.chips.restore_last():
            return
        self.agent_tools.undo_last()

    def cycle(self, d: int) -> None:
        """Ctrl+Tab: the next result tab (on the Agent's page with results open), else the next page."""
        chat = self.panels["chat"]
        if self.mode["id"] == "chat" and chat.pane.isVisible() and chat.pane.tabs.count() > 1:
            chat.pane.cycle(d)
            return
        ids = [m["id"] for m in self.cat["modes"]]
        self.select_mode(ids[(ids.index(self.mode["id"]) + d) % len(ids)])

    def eventFilter(self, obj, ev) -> bool:
        """The whole window: the mouse's back/forward buttons, and Ctrl+Y as redo in every text box."""
        t = ev.type()
        if t == QEvent.MouseButtonRelease and ev.button() in (Qt.BackButton, Qt.ForwardButton):
            (self.go_back if ev.button() == Qt.BackButton else self.go_forward)()
            return True
        if t == QEvent.KeyPress and ev.key() == Qt.Key_Y and ev.modifiers() == Qt.ControlModifier:
            w = QApplication.focusWidget()
            if isinstance(w, (QPlainTextEdit, QTextEdit, QLineEdit)) and not w.isReadOnly():
                w.redo()
                return True
        return False

    def save_state(self) -> None:
        self.state["drafts"] = {mid: p.draft() for mid, p in self.panels.items() if any(p.draft().values())}
        self.state["geometry"] = bytes(self.saveGeometry().toBase64()).decode()
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(self.state))

    def closeEvent(self, e) -> None:
        """The window goes away at once; the model and the tools are stopped behind it (unloading takes a while),
        then the program ends."""
        if self.closing:
            e.ignore()
            return
        chat = self.panels.get("chat")
        if chat and chat.task_running() and QMessageBox.question(
                self, "A task is running", f"The Agent is working on a task (“{chat.task.data['title'][:60]}”). Quit "
                "anyway? It is paused, and the Agent offers to resume it next time.") != QMessageBox.Yes:
            e.ignore()
            return
        self.save_state()
        if self.downloads and self.downloads.jobs:
            if QMessageBox.question(self, "Downloads running", "Downloads are running. Pause them and quit? "
                                    "They go on by themselves next time.") != QMessageBox.Yes:
                e.ignore()
                return
            self.downloads.pause_all(keep=True)
        e.ignore()                   # (the program ends in _quit, when everything has stopped)
        self.closing = True
        QApplication.setQuitOnLastWindowClosed(False)
        self.timer.stop()
        self.numbers.stopped.set()
        CLOSING.write_text(str(os.getpid()))          # opened again meanwhile: main() waits for us
        for w in QApplication.topLevelWidgets():      # this window, and any dialog or help window
            if w is not self:
                w.hide()
        self.hide()
        for p in self.panels.values():
            p.shutdown()
        workers = [w for w in [self.busy] + [getattr(p, "worker", None) for p in self.panels.values()] if w]
        task = getattr(chat, "worker", None) if chat and chat.task_running() else None

        def work() -> None:
            from . import share
            steps = [share.stop_all]                  # folders shared on the Wi-Fi stop with the kit
            if task:                                  # a task gets a moment to stop between two steps
                steps.append(lambda: task.wait(20000))
            steps.append(self.runtime.stop_all)       # also makes a start that is still loading give up
            steps += [lambda w=w: w.wait(30000) for w in workers]
            steps.append(self.runtime.stop_tool)      # anything a start was still bringing up while we waited
            for f in steps:
                try:
                    f()
                except Exception:  # noqa: BLE001 - one part that will not stop must not keep the rest running
                    traceback.print_exc()
            self.all_stopped.emit()
        threading.Thread(target=work, daemon=True, name="closing").start()

    def _quit(self) -> None:
        for p in self.panels.values():
            p.closed()
        self.save_state()
        CLOSING.unlink(missing_ok=True)
        QApplication.quit()


def _is_closing(pid: int) -> bool:
    try:
        return int(CLOSING.read_text()) == pid
    except (OSError, ValueError):
        return False


def _wait_for_close(lock) -> bool:
    """Opened again right after closing: the last session is still unloading its model. Wait for it, with a
    small window that says so. False when Cancel was pressed (or it hangs)."""
    from PySide6.QtWidgets import QProgressDialog
    d = QProgressDialog("The last session is still unloading its model.\nThe AI Kit opens by itself in a moment.",
                        "Cancel", 0, 0)
    d.setWindowTitle("AI Kit")
    d.setMinimumDuration(0)
    d.show()
    t0 = time.time()
    while time.time() - t0 < 180:
        if lock.tryLock(50):
            d.close()
            return True
        QApplication.processEvents()
        if d.wasCanceled():
            sys.exit(0)
    d.close()
    return False


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("AI Kit")
    app.setDesktopFileName("ai-kit")            # matches ai-kit.desktop, so the dock shows the kit's icon
    app.setWindowIcon(QIcon(str(KIT / "launcher" / "icon.svg")))
    from PySide6.QtCore import QLockFile
    (DATA / "home" / "run").mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(DATA / "home" / "run" / "launcher.lock"))
    lock.setStaleLockTime(0)          # a lock left by a crash is noticed by its dead process id
    pid = lock.getLockInfo()[0]       # (pid, host, app); pid 0 when there is no lock file
    crashed = bool(pid) and not plat.alive(pid)
    if not lock.tryLock(100) and not (pid and _is_closing(pid) and _wait_for_close(lock)):
        QMessageBox.information(None, "AI Kit", "The AI Kit is already open. Look for its window "
                                "(it may be behind another one).")
        sys.exit(0)
    left = []
    if crashed:                       # the last session ended without stopping its model server and tools
        from .runtime import stop_leftovers
        try:
            left = stop_leftovers()
        except Exception as e:  # noqa: BLE001 - never keep the launcher from opening
            print("could not stop what the last session left running:", e)
    threading.Thread(target=sweep_tmp, daemon=True).start()
    try:
        saved = json.loads(STATE.read_text()).get("theme")
    except (OSError, ValueError):
        saved = None
    theme.apply(saved == "dark" if saved else theme.system_prefers_dark())
    w = Main()
    w.show()
    from . import update
    from .agent import system
    QTimer.singleShot(3000, w.go_on_downloading)
    QTimer.singleShot(5000, w.updates.at_start)
    QTimer.singleShot(4000, update.started)        # the window opened and works: an update that was just installed stays
    threading.Thread(target=system.tidy_backups, daemon=True).start()
    if left:
        w.status.setText("The AI Kit closed unexpectedly last time; stopped what it left running "
                         f"({', '.join(left)}), so its memory is free again.")

    def excepthook(t, v, tb):
        traceback.print_exception(t, v, tb)
        QMessageBox.warning(w, "Something went wrong", f"{v}")
    sys.excepthook = excepthook
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
