"""The window "My own Chrome" (own_chrome.py): connect and disconnect, and everything the kit may do there, on one page. Changes count at once."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QPushButton, QRadioButton, QVBoxLayout)

from . import icons, own_chrome
from .panels.base import Worker


def said(own) -> str:
    """The state in a few words."""
    if not own.connected:
        return "off"
    r = own.rules
    where = "every site" if r.any_site else f"{len(r.sites)} site{'' if len(r.sites) == 1 else 's'}"
    return f"on · {where}" + ("" if r.typing else " · read only")


class ChromeButton(QPushButton):
    """My Chrome: off / on. Opens the window. The same button is on the Browse page and in the Agent's list."""
    changed = Signal()

    def __init__(self, own, parent=None) -> None:
        super().__init__(parent)
        self.own, self.dialog = own, None
        self.clicked.connect(self.open)
        self.changed.connect(self.refresh)
        own.listeners.append(self.changed.emit)              # (may come from another thread)
        self.refresh()

    def refresh(self) -> None:
        on = self.own.connected
        self.setText(f"My Chrome: {said(self.own)}")
        icons.put(self, "globe", "on" if on else "muted", 14 if self.objectName() == "smallButton" else 16)
        self.setToolTip("Connected: browser jobs can use the Chrome you have open, within the limits you set.\nClick to change them or to disconnect."
                        if on else "Not connected: the kit uses its own empty browser.\nClick to let it use the Chrome you have open, for sites that "
                        "refuse other browsers or where you are signed in.")

    def open(self) -> None:
        self.dialog = ChromeDialog(self.own, self.window())
        self.dialog.show()


class Part(QFrame):
    """A titled card. (A QGroupBox in this style does not count its title in its height, and cut things off.)"""

    def __init__(self, title: str) -> None:
        super().__init__()
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 10, 14, 12)
        self.lay.setSpacing(6)
        t = QLabel(title)
        t.setStyleSheet("font-weight: 600")
        self.lay.addWidget(t)


class ChromeDialog(QDialog):
    changed = Signal()

    def __init__(self, own, parent=None) -> None:
        super().__init__(parent)
        self.own, self.worker, self.filling, self.trouble = own, None, False, ""
        self.setWindowTitle("My own Chrome")
        self.setFixedWidth(580)
        self.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(self)
        self.state = QLabel()
        self.state.setWordWrap(True)
        self.state.setTextFormat(Qt.PlainText)
        self.go = QPushButton()
        self.go.setProperty("primary", True)
        self.go.clicked.connect(self.press_go)
        self.which = QComboBox()
        for name, _ in own_chrome.browsers():
            self.which.addItem(name)
        now = own.folder()
        self.which.setCurrentText(now[0] if now else "")
        self.which.setToolTip("Which of your browsers")
        self.which.currentTextChanged.connect(lambda t: setattr(own, "browser", t))
        top = QHBoxLayout()
        top.addWidget(self.state, 1)
        top.addWidget(self.which)
        top.addWidget(self.go)
        lay.addLayout(top)

        self.how = Part("The first time: switch it on in Chrome")
        h = self.how.lay
        steps = QLabel("1.  Copy this address, and open it in Chrome:")
        row = QHBoxLayout()
        page = QLabel(f"<code>{own_chrome.SWITCH_PAGE}</code>")
        page.setTextInteractionFlags(Qt.TextSelectableByMouse)
        copy = QPushButton("Copy")
        copy.setToolTip("Chrome opens its own pages only when you enter the address yourself.")
        copy.clicked.connect(lambda: (QGuiApplication.clipboard().setText(own_chrome.SWITCH_PAGE), copy.setText("Copied")))
        row.addWidget(page, 1)
        row.addWidget(copy)
        h.addWidget(steps)
        h.addLayout(row)
        rest = QLabel("2.  Tick “Allow remote debugging for this browser instance”.\n3.  Press Connect here, then Allow in Chrome. Chrome asks this "
                      "every time, and says that a program wants full control. The kit does not hand that on: only what you allow below.")
        rest.setWordWrap(True)
        h.addWidget(rest)
        lay.addWidget(self.how)

        box = Part("It may open")
        v = box.lay
        self.some = QRadioButton("Only these sites (one per line):")
        self.sites = QPlainTextEdit()
        self.sites.setPlaceholderText("zillow.com\napartments.com")
        self.sites.setFixedHeight(76)
        self.every = QRadioButton("Every site, except these:")
        self.every.setToolTip("Every site also means every site where you are signed in: mail, bank, shops.")
        self.never = QPlainTextEdit()
        self.never.setFixedHeight(76)
        self.never.setToolTip("Never opened, whatever is chosen above. A good place for your bank and your mail.")
        self.kept = QLabel()
        self.kept.setObjectName("note")
        self.kept.setWordWrap(True)
        self.add = QPushButton()
        self.add.setObjectName("smallButton")
        self.add.clicked.connect(self.add_blocked)
        for w in (self.some, self.sites, self.every, self.never, self.kept):
            v.addWidget(w)
        v.addWidget(self.add, 0, Qt.AlignLeft)
        lay.addWidget(box)

        box = Part("On those sites it may")
        v = box.lay
        read = QCheckBox("Read pages, click links and filters")
        read.setChecked(True)
        read.setEnabled(False)
        self.typing = QCheckBox("Type and fill in forms")
        self.attach = QCheckBox("Attach the files you give it (asks you each time)")
        self.press = QCheckBox("Press buttons like Submit, Send, Buy or Delete (asks you each time)")
        self.press.setToolTip("Off: it leaves these buttons to you.")
        self.agent = QCheckBox("Be used by the Agent without asking you for each task")
        self.agent.setToolTip("Off: the Agent asks before a task uses your Chrome.")
        for w in (read, self.typing, self.attach, self.press, self.agent):
            v.addWidget(w)
        note = QLabel("Where you are signed in, it sees what you see. It is not given your saved passwords, cookies, history or downloads, and "
                      "types nothing into password boxes. It works in a window of its own.")
        note.setObjectName("note")
        note.setWordWrap(True)
        v.addWidget(note)
        lay.addWidget(box)

        self.tabs_box = Part("Your open tabs it may use as well (none to start with)")
        v = self.tabs_box.lay
        self.tabs = QListWidget()
        self.tabs.setFixedHeight(96)
        self.tabs.itemChanged.connect(self.tick)
        again = QPushButton("Refresh")
        again.setObjectName("smallButton")
        again.clicked.connect(self.fill_tabs)
        v.addWidget(self.tabs)
        v.addWidget(again, 0, Qt.AlignLeft)
        lay.addWidget(self.tabs_box)

        row = QHBoxLayout()
        off = QPushButton("Everything off")
        off.setToolTip("Disconnects, empties the list of sites and unticks everything.")
        off.clicked.connect(self.all_off)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        row.addWidget(off)
        row.addStretch(1)
        row.addWidget(close)
        lay.addLayout(row)

        self.fill()
        self.sites.textChanged.connect(lambda: self.set(sites=self.sites.toPlainText().split()))
        self.never.textChanged.connect(lambda: self.set(never=self.never.toPlainText().split()))
        self.every.toggled.connect(lambda on: self.set(any_site=on))
        for key in ("typing", "attach", "press", "agent"):
            getattr(self, key).toggled.connect(lambda on, key=key: self.set(**{key: on}))
        self.changed.connect(self.refresh)
        self.listener = self.changed.emit
        own.listeners.append(self.listener)
        self.finished.connect(self.leave)
        self.destroyed.connect(lambda *_, o=own, f=self.listener: f in o.listeners and o.listeners.remove(f))
        self.refresh()

    def leave(self, *_) -> None:
        if self.listener in self.own.listeners:
            self.own.listeners.remove(self.listener)
        if self.worker:
            self.worker.cancelled = True

    def closeEvent(self, e) -> None:
        self.leave()
        super().closeEvent(e)

    # ------------------------------------------------------------ showing
    def fill(self) -> None:
        self.filling = True
        r = self.own.rules
        self.sites.setPlainText("\n".join(r.sites))
        self.never.setPlainText("\n".join(r.never))
        (self.every if r.any_site else self.some).setChecked(True)
        for key in ("typing", "attach", "press", "agent"):
            getattr(self, key).setChecked(getattr(r, key))
        self.filling = False

    def refresh(self) -> None:
        own, on = self.own, self.own.connected
        name = self.which.currentText() or "Chrome"
        r = own.rules
        self.state.setText("Waiting for you: press Allow in Chrome…" if self.worker else
                           ("Connected. Browser jobs use this Chrome until you disconnect, or it is not used for half an hour." +
                            ("" if r.any_site or r.sites else "\nIt cannot open anything yet: add a site below.")) if on else
                           self.trouble or (f"Not connected. The kit uses its own empty browser, and cannot see {name}." if own.possible else
                                            "This needs the full sandbox (bubblewrap), which is not available here: see Help."))
        self.go.setText("Cancel" if self.worker else "Disconnect" if on else "Connect")
        self.go.setEnabled(own.possible and (on or self.which.count() > 0))
        self.which.setEnabled(not on and not self.worker)
        self.how.setVisible(not on)
        self.tabs_box.setVisible(on)
        self.sites.setVisible(not r.any_site)
        self.never.setVisible(r.any_site)            # (one list at a time)
        self.attach.setEnabled(r.typing)
        if not r.typing and self.attach.isChecked():
            self.attach.setChecked(False)
        kept = [h for h in own.gate.blocked if not r.may_open(f"https://{h}/")] if on else []
        self.kept.setVisible(bool(kept))
        self.add.setVisible(bool(kept) and not r.any_site and not own_chrome.Rules(any_site=True, never=r.never).may_open(f"https://{kept[0]}/") is False)
        if kept:
            self.kept.setText("It was kept from: " + ", ".join(kept[:5]))
            self.add.setText(f"Allow {kept[0]}")
        if on and not self.tabs.count():
            self.fill_tabs()
        lay = self.layout()
        lay.activate()
        self.setFixedHeight(max(lay.heightForWidth(self.width()), lay.minimumSize().height()))

    def fill_tabs(self) -> None:
        self.filling = True
        self.tabs.clear()
        try:
            for t in self.own.gate.open_tabs():
                it = QListWidgetItem(t["title"][:90])
                it.setToolTip(t["url"][:300])
                it.setData(Qt.UserRole, t["id"])
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if t["shared"] else Qt.Unchecked)
                self.tabs.addItem(it)
        except Exception:  # noqa: BLE001 - disconnected just now
            pass
        self.filling = False

    # ------------------------------------------------------------ doing
    def set(self, **what) -> None:
        if not self.filling:
            self.own.allow(**what)

    def tick(self, it: QListWidgetItem) -> None:
        if self.filling:
            return
        try:
            self.own.gate.share(it.data(Qt.UserRole), it.checkState() == Qt.Checked)
        except Exception:  # noqa: BLE001 - the tab was closed
            self.fill_tabs()

    def add_blocked(self) -> None:
        kept = [h for h in self.own.gate.blocked if not self.own.rules.may_open(f"https://{h}/")]
        if kept:
            self.sites.setPlainText("\n".join([*self.own.rules.sites, kept[0].removeprefix("www.")]))

    def press_go(self) -> None:
        self.trouble = ""
        if self.worker:
            self.worker.cancelled = True
            return
        if self.own.connected:
            self.own.disconnect()
            return
        self.worker = Worker(lambda emit, w: self.own.connect(lambda: w.cancelled))
        self.worker.event.connect(self.heard)
        self.worker.start()
        self.refresh()

    def heard(self, kind: str, v) -> None:
        if kind == "error":
            self.trouble = str(v)
        elif kind == "finished":
            self.worker = None
        self.refresh()

    def all_off(self) -> None:
        self.trouble = ""
        self.own.reset()
        self.tabs.clear()
        self.fill()
        self.refresh()
