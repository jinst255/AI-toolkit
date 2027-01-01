"""Things added to a message besides its words: a part of a song or video (from second a to b), a piece of
text quoted from a file, a whole file, or an attached text file. Each shows as a small chip above the typing
box (✕ removes it, double-click shows it again) and is spelled out exactly for the model when sent."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLayout, QToolButton, QWidget

from . import icons
from .audioview import clock1

ICONS = {"range": "🎵", "video": "🎬", "quote": "📝", "file": "📄", "picture": "🖼", "attach": "📎"}


@dataclass
class Chip:
    kind: str                     # range | quote | file | attach
    path: str = ""
    start: float = 0.0
    end: float = 0.0
    text: str = ""                # quote: the words; attach: the file's text
    lines: tuple[int, int] = (0, 0)
    extra: dict = field(default_factory=dict)

    @property
    def name(self) -> str:
        return Path(self.path).name if self.path else ""

    def icon(self) -> str:
        if self.kind == "range":
            return ICONS["video"] if Path(self.path).suffix.lower() in (".mp4", ".webm", ".mkv") else ICONS["range"]
        if self.kind == "file" and Path(self.path).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
            return ICONS["picture"]
        return ICONS.get(self.kind, "📄")

    def label(self) -> str:
        if self.kind == "range":
            return f"{self.name} · {clock1(self.start)}–{clock1(self.end)}"
        if self.kind == "quote":
            words = " ".join(self.text.split())
            return f"{self.name} · “{words[:28]}{'…' if len(words) > 28 else ''}”"
        if self.kind == "attach":
            return f"{self.name} ({len(self.text.split()):,} words)"
        return self.name

    def for_model(self, folder: Path | None = None) -> str:
        """The chip, spelled out for the model (paths relative to the conversation's folder)."""
        rel = self.path
        if folder and self.path:
            try:
                rel = Path(self.path).resolve().relative_to(Path(folder).resolve()).as_posix()
            except ValueError:
                pass
        if self.kind == "range":
            total = self.extra.get("length")
            return (f"- The part of {rel} from {self.start:.1f} s to {self.end:.1f} s "
                    f"({clock1(self.start)}–{clock1(self.end)}, {self.end - self.start:.1f} s long"
                    + (f", of {total:.1f} s in total" if total else "") + ")")
        if self.kind == "quote":
            where = f" (lines {self.lines[0]}–{self.lines[1]})" if self.lines[0] else ""
            return f"- This text from {rel}{where}:\n«{self.text}»"
        if self.kind == "file":
            return f"- The file {rel}"
        return f"- Attached file {self.name}"


class FlowLayout(QLayout):
    """Lays widgets out left to right and wraps to a new line when the row is full."""

    def __init__(self, parent=None, spacing: int = 6) -> None:
        super().__init__(parent)
        self.items = []
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:
        self.items.append(item)

    def count(self) -> int:
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, w: int) -> int:
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, r: QRect) -> None:
        super().setGeometry(r)
        self._do(r, False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        s = QSize()
        for it in self.items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, r: QRect, test: bool) -> int:
        x, y, line = r.x(), r.y(), 0
        for it in self.items:
            if it.isEmpty():          # a hidden button takes no room
                continue
            hint = it.sizeHint()
            if x + hint.width() > r.right() and line > 0:
                x, y, line = r.x(), y + line + self.spacing(), 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self.spacing()
            line = max(line, hint.height())
        return y + line - r.y()


class ChipView(QFrame):
    removed = Signal(object)
    activated = Signal(object)

    def __init__(self, chip: Chip) -> None:
        super().__init__()
        self.chip = chip
        self.setObjectName("chip")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 2, 2)
        lay.setSpacing(4)
        lab = QLabel(f"{chip.icon()}  {chip.label()}")
        lay.addWidget(lab)
        x = icons.put(QToolButton(), "x", "muted", 13)
        x.setObjectName("chipX")
        x.setToolTip("Remove it from the message (Ctrl+Z brings it back).")
        x.clicked.connect(lambda: self.removed.emit(self.chip))
        lay.addWidget(x)
        self.setToolTip(chip.for_model() + "\n\nDouble-click to show it.")

    def mouseDoubleClickEvent(self, e) -> None:
        self.activated.emit(self.chip)


class ChipBar(QWidget):
    """The chips of the message being written. changed() fires when one is added or removed."""
    changed = Signal()
    activated = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.chips: list[Chip] = []
        self.undo: list[tuple[int, Chip]] = []
        self.flow = FlowLayout(self)
        self.hide()

    def add(self, chip: Chip) -> None:
        if any(c == chip for c in self.chips):
            return
        self.chips.append(chip)
        self._show()

    def remove(self, chip: Chip) -> None:
        if chip in self.chips:
            i = self.chips.index(chip)
            self.chips.pop(i)
            self.undo.append((i, chip))
            self._show()

    def restore_last(self) -> bool:
        """Ctrl+Z after ✕: put the chip back. False when there is none to put back."""
        if not self.undo:
            return False
        i, chip = self.undo.pop()
        self.chips.insert(min(i, len(self.chips)), chip)
        self._show()
        return True

    def take(self) -> list[Chip]:
        out, self.chips = self.chips, []
        self.undo.clear()
        self._show()
        return out

    def _show(self) -> None:
        while self.flow.count():
            it = self.flow.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for c in self.chips:
            v = ChipView(c)
            v.removed.connect(self.remove)
            v.activated.connect(self.activated.emit)
            self.flow.addWidget(v)
        self.setVisible(bool(self.chips))
        self.updateGeometry()
        self.changed.emit()


def spell_out(chips: list[Chip], folder: Path | None) -> str:
    """The block added to the message for the model."""
    ctx = [c for c in chips if c.kind != "attach"]
    if not ctx:
        return ""
    return "\n\n[What my message refers to]\n" + "\n".join(c.for_model(folder) for c in ctx)
