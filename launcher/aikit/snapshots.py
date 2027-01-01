"""Pictures of web pages and Mermaid diagrams the Agent made, so an interactive chart or a diagram can be seen in
the conversation without opening it. The page is loaded once in a hidden copy of the results panel's web view (no
internet, no sound), photographed, and thrown away; the picture is kept in home/cache/snapshots."""
from __future__ import annotations

import hashlib
from pathlib import Path

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal

from . import DATA, theme
from . import viewers as V

FOLDER = DATA / "home" / "cache" / "snapshots"
KEEP = 200                         # pictures kept (the oldest go first)
WIDTH = 900
SETTLE = 1500                      # ms a page gets to draw itself after it has loaded
MEASURE = """(() => { const s = document.querySelector('.mermaid svg');
 if (s) { const r = s.getBoundingClientRect(); return [Math.ceil(r.right) + 16, Math.ceil(r.bottom) + 16]; }
 return [0, Math.max(document.body ? document.body.scrollHeight : 0, 200)]; })()"""


class Snapshots(QObject):
    ready = Signal()               # a picture was made: draw the conversation again

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.queue: list[tuple[Path, Path, Path]] = []      # (page, its app folder, picture)
        self.failed: set[Path] = set()
        self.viewer = None
        self.job: tuple[Path, Path, Path] | None = None
        self.limit = QTimer(self, singleShot=True, interval=15000, timeout=lambda: self._done(False))

    def get(self, page: Path, root: Path) -> Path | None:
        """The picture of this page, or None: not made yet (then `ready` follows), or it cannot be made."""
        if not V.web_available():
            return None
        try:
            st = page.stat()
        except OSError:
            return None
        if st.st_size > 8_000_000:
            return None
        name = hashlib.sha1(f"{page}|{st.st_mtime_ns}|{theme.C['dark']}".encode()).hexdigest()[:20]
        out = FOLDER / f"{name}.png"
        if out.exists():
            return out
        if out not in self.failed and not any(j[2] == out for j in self.queue) and not (self.job and self.job[2] == out):
            self.queue.append((page, root, out))
            QTimer.singleShot(0, self._next)
        return None

    def diagram(self, source: str) -> tuple[Path, Path | None]:
        """A Mermaid diagram written in an answer: (its file, its picture or None)."""
        f = FOLDER / f"{hashlib.sha1(source.encode()).hexdigest()[:20]}.mmd"
        if not f.exists():
            FOLDER.mkdir(parents=True, exist_ok=True)
            f.write_text(source)
        return f, self.get(f, FOLDER)

    def _next(self) -> None:
        if self.job or not self.queue:
            return
        self.job = self.queue.pop(0)
        page, root, _out = self.job
        if self.viewer is None:
            self.viewer = V.WebViewer()
            self.viewer.setAttribute(Qt.WA_DontShowOnScreen)
            self.viewer.page.setAudioMuted(True)
            self.viewer.page.loadFinished.connect(self._loaded)
        self.viewer.resize(WIDTH, 560)
        self.viewer.show()
        self.limit.start()
        try:
            if page.suffix.lower() in V.DIAGRAM:
                self.viewer.show_diagram(page)
            else:
                self.viewer.show_page(page, root)
        except (OSError, ValueError):
            self._done(False)

    def _loaded(self, _ok: bool) -> None:
        job = self.job
        if job and self.viewer.page.url().scheme() == "kit":
            QTimer.singleShot(SETTLE, lambda: self._measure(job))

    def _measure(self, job) -> None:
        if job is not self.job:
            return

        def sized(v) -> None:
            if job is not self.job:
                return
            w, h = (int(x or 0) for x in v) if isinstance(v, list) and len(v) == 2 else (0, 560)
            self.viewer.resize(QSize(max(120, min(w or WIDTH, 1600)), max(80, min(h, 760))))
            QTimer.singleShot(400, lambda: self._grab(job))
        self.viewer.page.runJavaScript(MEASURE, 0, sized)

    def _grab(self, job) -> None:
        if job is not self.job:
            return
        img = self._trim(self.viewer.view.grab().toImage())
        if img.isNull() or self._blank(img) or (job[0].suffix.lower() in V.DIAGRAM and self.viewer.errors):
            return self._done(False)
        FOLDER.mkdir(parents=True, exist_ok=True)
        ok = img.save(str(job[2]))
        old = sorted(FOLDER.glob("*.png"), key=lambda f: f.stat().st_mtime)[:-KEEP]
        for f in old:
            f.unlink(missing_ok=True)
        self._done(ok)

    @staticmethod
    def _trim(img):
        """Without the empty page to the right of and below what was drawn."""
        if img.isNull():
            return img
        k = 4
        small = img.scaled(max(1, img.width() // k), max(1, img.height() // k))
        w, h = small.width(), small.height()
        plain = small.pixel(w - 1, h - 1)
        right = max((x for x in range(w) if any(small.pixel(x, y) != plain for y in range(h))), default=-1)
        low = max((y for y in range(h) if any(small.pixel(x, y) != plain for x in range(w))), default=-1)
        if right < 0:
            return img
        return img.copy(0, 0, min(img.width(), (right + 6) * k), min(img.height(), (low + 6) * k))

    @staticmethod
    def _blank(img) -> bool:
        """One plain colour: the page needs the internet, or draws nothing by itself."""
        small = img.scaled(60, 40)
        return len({small.pixel(x, y) for x in range(60) for y in range(40)}) < 4

    def _done(self, ok: bool) -> None:
        job, self.job = self.job, None
        self.limit.stop()
        if job is None:
            return
        if ok:
            self.ready.emit()
        else:
            self.failed.add(job[2])
        if self.queue:
            QTimer.singleShot(0, self._next)
        elif self.viewer is not None:                 # the web engine's memory is given back
            v, self.viewer = self.viewer, None
            v.stop()
            v.hide()
            v.deleteLater()
