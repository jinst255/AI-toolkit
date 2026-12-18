"""Report a problem or suggest an idea: a short form that becomes a GitHub issue.

Nothing is sent by the kit. "Open on GitHub" opens the project's new-issue page in the normal web browser with the
text filled in; the user reads it there and presses Submit (a GitHub account is needed). Without one, or without
internet, the text can be copied or saved to a file instead. The computer's details are shown in full before
anything leaves, and paths are shortened so the user's own name is not in them.
"""
from __future__ import annotations

import platform
import subprocess
import time
from urllib.parse import quote

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                               QPushButton, QVBoxLayout)

from . import KIT, OUTPUTS, REAL_HOME, update

REPO = "https://github.com/" + update.project()["repo"]      # where the kit is published (catalog/project.json)
KINDS = [("Something broke (a bug)", "Bug", "What did you do, what happened, and what did you expect?"),
         ("An idea or a feature request", "Idea", "What would you like it to do, and what for?"),
         ("Something was confusing", "Confusing", "Which part, and what did you think it would do?")]
MAX_URL = 7500                     # browsers and GitHub cut longer addresses


def _run(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _private(text: str) -> str:
    """Paths without the user's name: /home/<name>/... becomes ~/..."""
    for home in {str(REAL_HOME), str(KIT / "home")}:
        text = text.replace(home, "~")
    return text.replace(str(KIT), "<kit>")


def details(main=None) -> str:
    """The computer, as a short list (what helps to reproduce a problem; nothing personal)."""
    from . import hw
    lines = []
    commit = _run("git", "-C", str(KIT), "log", "-1", "--format=%h %cs")
    lines.append(f"Kit: {update.version()}, {commit or update.installed().get('commit', '')[:8] or 'unknown build'}")
    distro = ""
    try:
        for ln in open("/etc/os-release"):
            if ln.startswith("PRETTY_NAME="):
                distro = ln.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    lines.append(f"System: {distro or platform.system()}, Linux {platform.release()}, "
                 f"{QGuiApplication.platformName() or '?'} desktop")
    try:
        m = hw.machine()
        lines.append(f"CPU: {m.cpu_name} ({m.cpu_threads} threads); RAM: {m.ram_total_gb:.0f} GB")
        for g in m.gpus:
            lines.append(f"GPU {g.index}: {g.name}, {g.total_gb:.0f} GB ({g.kind})")
        if not m.gpus:
            lines.append("GPU: none used")
        drv = hw.nvidia_driver()
        if drv:
            lines.append(f"NVIDIA driver: {drv}")
    except Exception as e:  # noqa: BLE001 - details are a help, never a reason to fail
        lines.append(f"Hardware: could not be read ({str(e)[:80]})")
    if main is not None:
        try:
            rt = main.runtime
            lines.append(f"Tool open: {main.mode['title']}; sandbox: {rt.sandboxes.mode}")
            c = rt.llm.choice
            if c:
                lines.append(f"Language model: {c.model['title']} {c.variant['title']} on {c.engine}, "
                             f"{c.context // 1024}K context, GPUs {c.gpus or 'none (CPU)'}")
        except Exception:  # noqa: BLE001
            pass
    return _private("\n".join(lines))


def recent_log(lines: int = 40) -> str:
    """The end of the newest kit log (paths shortened)."""
    logs = sorted((KIT / "home" / "logs").glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not logs:
        return "(no logs)"
    tail = logs[0].read_text(errors="replace").splitlines()[-lines:]
    return _private(f"{logs[0].name}:\n" + "\n".join(t[:300] for t in tail))


class FeedbackDialog(QDialog):
    def __init__(self, main=None) -> None:
        super().__init__(main)
        self.main = main
        self.setWindowTitle("Report a problem or suggest an idea")
        self.resize(640, 640)
        v = QVBoxLayout(self)
        intro = QLabel("This becomes an issue on the AI Kit's GitHub page, where the people who make it read it. "
                       "Nothing is sent from here: <b>Open on GitHub</b> shows it in your web browser first, and "
                       "you press Submit there.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        self.kind = QComboBox()
        for label, _tag, _hint in KINDS:
            self.kind.addItem(label)
        self.kind.currentIndexChanged.connect(self._hint)
        v.addWidget(self.kind)
        self.title = QLineEdit()
        self.title.setPlaceholderText("In a few words, e.g. \"The video tool stops at 50%\"")
        v.addWidget(self.title)
        self.text = QPlainTextEdit()
        self.text.setMinimumHeight(140)
        v.addWidget(self.text, 2)
        self.add_pc = QCheckBox("Add this computer's details (shown below)")
        self.add_pc.setChecked(True)
        self.add_log = QCheckBox("Add the end of the newest log (helps with crashes; read it first)")
        self.add_pc.toggled.connect(self._preview)
        self.add_log.toggled.connect(self._preview)
        v.addWidget(self.add_pc)
        v.addWidget(self.add_log)
        self.extra = QPlainTextEdit()
        self.extra.setReadOnly(True)
        self.extra.setObjectName("note")
        v.addWidget(self.extra, 1)
        row = QHBoxLayout()
        self.status = QLabel()
        self.status.setObjectName("note")
        self.status.setWordWrap(True)
        row.addWidget(self.status, 1)
        for label, fn, tip in (("Save to a file", self.save, "Keep it in My files → feedback (works offline)."),
                               ("Copy", self.copy, "Copy the text, to paste wherever you like."),
                               ("Open on GitHub", self.open_github, "Opens the new-issue page in your browser with "
                                                                    "this filled in. Needs a GitHub account.")):
            b = QPushButton(label)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
        b.setDefault(True)
        v.addLayout(row)
        self._pc = details(main)
        self._log = None
        self._hint()
        self._preview()

    def _hint(self) -> None:
        self.text.setPlaceholderText(KINDS[self.kind.currentIndex()][2])

    def _preview(self) -> None:
        parts = []
        if self.add_pc.isChecked():
            parts.append(self._pc)
        if self.add_log.isChecked():
            if self._log is None:
                self._log = recent_log()
            parts.append(self._log)
        self.extra.setPlainText("\n\n".join(parts) or "(nothing else is added)")

    def _title(self) -> str:
        t = self.title.text().strip() or self.text.toPlainText().strip().split("\n")[0][:70] or "(no title)"
        return f"[{KINDS[self.kind.currentIndex()][1]}] {t}"

    def body(self) -> str:
        out = [self.text.toPlainText().strip() or "(no description)"]
        if self.add_pc.isChecked():
            out.append("### This computer\n```\n" + self._pc + "\n```")
        if self.add_log.isChecked():
            out.append("### End of the log\n```\n" + (self._log or recent_log()) + "\n```")
        return "\n\n".join(out)

    def _ready(self) -> bool:
        if self.title.text().strip() or self.text.toPlainText().strip():
            return True
        self.status.setText("Write a few words about it first.")
        self.text.setFocus()
        return False

    def copy(self) -> None:
        if self._ready():
            QGuiApplication.clipboard().setText(f"{self._title()}\n\n{self.body()}")
            self.status.setText("Copied.")

    def save(self) -> None:
        if not self._ready():
            return
        d = OUTPUTS / "feedback"
        d.mkdir(parents=True, exist_ok=True)
        f = d / time.strftime("%Y%m%d-%H%M%S.md")
        f.write_text(f"# {self._title()}\n\n{self.body()}\n\nSend it at: {REPO}/issues/new\n")
        self.status.setText(f"Saved to My files → feedback → {f.name}.")

    def open_github(self) -> None:
        if not self._ready():
            return
        body = self.body()
        url = f"{REPO}/issues/new?title={quote(self._title())}&body="
        if len(url) + len(quote(body)) > MAX_URL:     # too long for an address: the text goes on the clipboard
            QGuiApplication.clipboard().setText(body)
            body = "(The full text is on the clipboard: paste it here.)"
            self.status.setText("It is long, so the text was copied: paste it into the page that opened.")
        else:
            self.status.setText("Opened in your browser: read it there, then press Submit.")
        QDesktopServices.openUrl(QUrl(url + quote(body)))
