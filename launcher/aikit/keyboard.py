"""Using the whole launcher from the keyboard: a command palette (Ctrl+K: type what you want, Enter), F6 to
jump between the side bar, the page and the results panel, shortcuts for the switches and dialogs, and a
clear outline on whatever the keyboard reaches with Tab (only then: a mouse click shows no outline)."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QVBoxLayout, QWidget)

class FocusRing(QObject):
    """Marks the widget the keyboard moved to (property kbfocus, drawn by the theme), never one clicked.

    It watches only the app's windows (for key presses and clicks) and Qt's focusChanged signal, never the
    whole application: an application-wide Python event filter is also handed Qt's internal objects while
    they are still being built (the web preview makes them for every file it loads), and wrapping one of those
    for Python crashes the launcher."""

    def __init__(self) -> None:
        super().__init__()
        self.mouse = False
        self.windows: set[int] = set()
        app = QApplication.instance()
        app.focusChanged.connect(self.focus_changed)
        app.focusWindowChanged.connect(self.watch)
        for w in app.topLevelWindows():
            self.watch(w)

    def watch(self, window) -> None:
        if window is not None and id(window) not in self.windows:
            self.windows.add(id(window))
            window.installEventFilter(self)
            window.destroyed.connect(lambda *_, k=id(window): self.windows.discard(k))

    def eventFilter(self, obj, ev) -> bool:
        t = ev.type()
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            self.mouse = True
        elif t == QEvent.KeyPress:
            self.mouse = False
        return False

    def focus_changed(self, old, new) -> None:
        if isinstance(old, QWidget) and old.property("kbfocus"):
            self._set(old, False)
        # old is None when a window was switched to: that is not the keyboard moving inside the launcher
        if isinstance(new, QWidget) and old is not None and not self.mouse and \
                QApplication.mouseButtons() == Qt.NoButton and new.focusPolicy() & Qt.TabFocus:
            self._set(new, True)

    @staticmethod
    def _set(w: QWidget, on: bool) -> None:
        w.setProperty("kbfocus", on)
        w.style().unpolish(w)
        w.style().polish(w)
        w.update()


class Palette(QDialog):
    """Ctrl+K: every page, action and setting by name. Type to narrow, ↑/↓ to pick, Enter to do it."""

    def __init__(self, win, actions: list[tuple[str, str, object]]) -> None:
        super().__init__(win, Qt.Popup | Qt.FramelessWindowHint)
        self.actions = actions
        self.setObjectName("palette")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        self.search = QLineEdit(placeholderText="Type what you want to do or where to go…")
        self.search.setAccessibleName("Command search")
        self.list = QListWidget()
        self.list.setAccessibleName("Commands")
        self.hint = QLabel("↑/↓ choose · Enter do it · Esc close")
        self.hint.setProperty("muted", True)
        lay.addWidget(self.search)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.hint)
        self.search.textChanged.connect(self.fill)
        self.search.installEventFilter(self)
        self.list.itemActivated.connect(self.run)
        self.resize(min(620, win.width() - 40), min(460, win.height() - 80))
        g = win.geometry()
        self.move(g.x() + (g.width() - self.width()) // 2, g.y() + 80)
        self.fill("")

    def fill(self, text: str) -> None:
        words = text.lower().split()
        self.list.clear()
        for label, keys, fn in self.actions:
            hay = label.lower() + " " + keys.lower()
            if all(w in hay for w in words):
                it = QListWidgetItem(f"{label}" + (f"      {keys}" if keys else ""))
                it.setData(Qt.UserRole, fn)
                self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.search and ev.type() == QEvent.KeyPress:
            k = ev.key()
            if k in (Qt.Key_Down, Qt.Key_Up, Qt.Key_PageDown, Qt.Key_PageUp):
                QApplication.sendEvent(self.list, ev)
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self.run(self.list.currentItem())
                return True
        return False

    def run(self, item) -> None:
        if item is None:
            return
        fn = item.data(Qt.UserRole)
        self.close()
        fn()


class Keyboard:
    """Installs the palette, F6 and the extra shortcuts on the main window."""

    def __init__(self, win) -> None:
        self.win = win
        self.ring = FocusRing()
        chat = win.panels["chat"]
        extra = [
            ("Ctrl+K", self.palette),
            ("F6", lambda: self.next_area(1)),
            ("Shift+F6", lambda: self.next_area(-1)),
            ("Ctrl+Shift+L", lambda: win.start_or_stop()),
            ("Ctrl+Shift+I", lambda: self.flip("internet")),
            ("Ctrl+Shift+C", lambda: self.flip("commands")),
            ("Ctrl+Shift+D", win.open_downloads),
            ("Ctrl+Shift+J", lambda: (win.select_mode("chat"), chat.manage_schedules())),
            ("Ctrl+Shift+M", lambda: (win.select_mode("chat"), chat.manage_memory())),
            ("Alt+I", self.improve),
        ]
        for key, fn in extra:
            QShortcut(QKeySequence(key), win, fn)

    # ------------------------------------------------------------------ actions
    def flip(self, key: str) -> None:
        on = not bool(self.win.runtime.switches.get(key))
        self.win.set_permission(key, on)
        if key == "system":                       # (the warning may have been cancelled)
            on = bool(self.win.runtime.switches.get(key))
        word = {"system": ("Work on my computer", "on", "off"), "internet": ("Internet", "allowed", "blocked"), "commands": ("Running commands", "allowed", "blocked")}
        name, yes, no = word[key]
        self.win.status.setText(f"{name}: {yes if on else no}.")

    def improve(self) -> None:
        pane = self.win.panels["chat"].pane
        b = getattr(pane, "fx_b", None)
        if pane.isVisible() and b is not None and b.isVisible() and b.isEnabled():
            b.showMenu()
        else:
            self.win.status.setText("✨ Improve works on a picture, sound or video open in the results panel.")

    def actions(self) -> list[tuple[str, str, object]]:
        w = self.win
        chat = w.panels["chat"]
        out = []
        for n, m in enumerate(w.cat["modes"]):
            key = f"Ctrl+{(n + 1) % 10}" if n < 10 else ""
            out.append((f"Go to: {m['title']}", key, lambda mid=m["id"]: w.select_mode(mid)))
        net, cmd = w.runtime.switches.get("internet"), w.runtime.switches.get("commands")
        load = w.start_btn.text() if w.start_btn.isEnabled() else ""
        out += [
            *([(f"{load} (this page's model or tool)", "Ctrl+Shift+L", lambda: w.start_or_stop())] if load else []),
            (("Block" if net else "Allow") + " the Internet", "Ctrl+Shift+I", lambda: self.flip("internet")),
            (("Block" if cmd else "Allow") + " running commands", "Ctrl+Shift+C", lambda: self.flip("commands")),
            (("Stop the Agent working on my computer" if w.runtime.switches.get("system") else
              "Let the Agent work on my computer…"), "", lambda: self.flip("system")),
            ("Change the mode: Auto, Manual, Plan", "Shift+Tab in the typing box", w.next_agent_mode),
            ("Stop what is running", "Esc", lambda: w.panels[w.mode["id"]].cancel()),
            ("New chat", "Ctrl+N", lambda: (w.select_mode("chat"), chat.reset())),
            ("Past chats (history)", "Ctrl+H", lambda: (w.select_mode("chat"), chat.past.showMenu())),
            ("Type a message", "Ctrl+L", lambda: (w.select_mode("chat"), chat.input.setFocus())),
            ("Show the results panel", "Ctrl+R", lambda: (w.select_mode("chat"), chat.show_results())),
            ("✨ Improve the open result (bigger, cut out, split, subtitles…)", "Alt+I", self.improve),
            ("Open a file in the results panel", "Ctrl+O", lambda: (w.select_mode("chat"), chat.pane.pick_file())),
            ("Scheduled jobs", "Ctrl+Shift+J", lambda: (w.select_mode("chat"), chat.manage_schedules())),
            ("Memory: what the Agent remembers", "Ctrl+Shift+M", lambda: (w.select_mode("chat"), chat.manage_memory())),
            ("Skills", "", lambda: (w.select_mode("chat"), chat.manage_skills())),
            ("Downloads", "Ctrl+Shift+D", w.open_downloads),
            ("Benchmark this PC (speed test, advice)", "", w.show_benchmark),
            ("Updates: what is new, look for a newer version", "", w.show_updates),
            ("Fold or open the settings card", "Ctrl+Shift+S", lambda: w.fold_settings(w.card.open_)),
            ("Hide or show the side bar", "Ctrl+B", w.toggle_sidebar),
            ("Hide or show the top bar", "Ctrl+Shift+F", lambda: w.set_focus_mode(not w.state.get("focus", False))),
            ("Next area (side bar, page, results)", "F6", lambda: self.next_area(1)),
            ("Back", "Alt+←", w.go_back),
            ("Forward", "Alt+→", w.go_forward),
            ("Dark look" if w.state.get("theme") != "dark" else "Light look", "",
             lambda: w.set_dark(w.state.get("theme") != "dark")),
            ("Help", "F1", w.show_help),
            ("All shortcuts", "Ctrl+/", lambda: w.show_help("shortcuts")),
            ("Quit the AI Kit", "Ctrl+Q", w.close),
        ]
        return out

    def palette(self) -> None:
        p = Palette(self.win, self.actions())
        p.show()
        p.search.setFocus(Qt.ShortcutFocusReason)

    # ------------------------------------------------------------------ F6: areas
    def areas(self) -> list[QWidget]:
        w = self.win
        out = [w.mode_buttons[w.mode["id"]] if w.mode["id"] in w.mode_buttons else None,
               w.panels[w.mode["id"]]]
        chat = w.panels["chat"]
        if w.mode["id"] == "chat" and chat.pane.isVisible():
            out.append(chat.pane)
        return [a for a in out if a is not None and a.isVisible()]

    def next_area(self, d: int) -> None:
        areas = self.areas()
        if not areas:
            return
        f = QApplication.focusWidget()
        cur = next((i for i, a in enumerate(areas) if f is not None and (f is a or a.isAncestorOf(f))), -1)
        target = areas[(cur + d) % len(areas)]
        first = self.first_focusable(target)
        (first or target).setFocus(Qt.ShortcutFocusReason)

    def first_focusable(self, area: QWidget) -> QWidget | None:
        chat = self.win.panels["chat"]
        if area is chat:
            return chat.input
        if area.focusPolicy() & Qt.TabFocus and area.isEnabled():
            return area
        for c in area.findChildren(QWidget):
            if c.isVisible() and c.isEnabled() and c.focusPolicy() & Qt.TabFocus:
                return c
        return None
