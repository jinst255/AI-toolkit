"""The downloads manager: what is here, what can be fetched, how big, how much space is left."""
from __future__ import annotations

import shutil
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import (QDialog, QHeaderView, QLabel, QMessageBox, QProgressBar, QPushButton,
                               QTableWidget, QVBoxLayout)

from . import KIT
from .downloads import fetch, files_for, item_status, load_catalog, make_links, parts_of

KIND = {"llm": "Chat model", "llm-part": "Model part", "image": "Pictures", "image-part": "Pictures part",
        "video": "Video", "music": "Music", "tts": "Read aloud", "voiceclone": "Voice cloning", "stt": "Speech recognition",
        "ocr": "Reading text (OCR)", "tool-model": "Picture and sound helpers"}


class _Job(QObject):
    progress = Signal(str, float, float)   # item id, done bytes, MB/s
    done = Signal(str, str)                # item id, error ("" = ok)

    def __init__(self, item: dict, all_items: dict) -> None:
        super().__init__()
        self.item, self.all = item, all_items
        self.stop = False

    def run(self) -> None:
        try:
            chain = [self.all[n] for n in parts_of(self.item)] + [self.item]
            total0 = time.time()
            for it in chain:
                for f in files_for(it):
                    base = sum(x.have_bytes() for i in chain for x in files_for(i)) - f.have_bytes()
                    fetch(f, lambda a, b: self.progress.emit(self.item["id"], base + a,
                                                             (base + a) / 1e6 / max(time.time() - total0, 1)),
                          stop=lambda: self.stop)
                make_links(it)
            self.done.emit(self.item["id"], "")
        except KeyboardInterrupt:
            self.done.emit(self.item["id"], "paused")
        except Exception as e:
            self.done.emit(self.item["id"], str(e))


class DownloadsDialog(QDialog):
    """Not modal: downloads keep going while you use the kit (closing the window only hides it)."""
    changed = Signal()      # a download started, finished or was deleted

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setModal(False)
        self.setWindowTitle("Downloads")
        self.resize(900, 520)
        self.cat = load_catalog()
        self.items = {i["id"]: i for i in self.cat["downloads"]}
        self.jobs: dict[str, _Job] = {}
        self._last_progress: dict[str, float] = {}
        lay = QVBoxLayout(self)
        self.space = QLabel()
        lay.addWidget(self.space)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["What", "For", "Size", "Status", ""])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        lay.addWidget(self.table, 1)
        note = QLabel("Downloads come from the makers' official pages on Hugging Face and are checked "
                      "(SHA-256) before use. You can close this window and keep using the kit: downloads go on "
                      "in the background. Paused or interrupted ones resume where they stopped. Downloads start "
                      "only when you press Get, whatever the Internet permission says (it guards the AI tools).")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.rows: dict[str, tuple[QProgressBar, QPushButton]] = {}
        self.fill()
        self.timer = QTimer(self, interval=2000, timeout=self.update_space)
        self.timer.start()
        self.update_space()

    def refresh(self) -> None:
        self.cat = load_catalog()
        self.items = {i["id"]: i for i in self.cat["downloads"]}
        self.fill()

    def pause_all(self) -> None:
        for j in self.jobs.values():
            j.stop = True

    def fill(self) -> None:
        shown = [i for i in self.cat["downloads"] if i["kind"] not in ("llm-part", "image-part")] + \
                [i for i in self.cat["downloads"] if i["kind"] in ("llm-part", "image-part")]
        self.table.setRowCount(len(shown))
        for r, it in enumerate(shown):
            have, total = item_status(it)
            extra = sum(item_status(self.items[n])[1] - item_status(self.items[n])[0] for n in parts_of(it))
            from PySide6.QtWidgets import QTableWidgetItem
            name = QTableWidgetItem(it["title"] + ("  · on the USB" if it.get("on_usb") else ""))
            name.setToolTip(", ".join(f.get("repo", "") for f in it["files"]))
            self.table.setItem(r, 0, name)
            self.table.setItem(r, 1, QTableWidgetItem(KIND.get(it["kind"], it["kind"])))
            size = f"{total / 1e9:.1f} GB" + (f" (+{extra / 1e9:.1f} GB of parts)" if extra > 1e6 else "")
            self.table.setItem(r, 2, QTableWidgetItem(size))
            bar, btn = self.rows.get(it["id"], (None, None))
            if bar is None or self.table.cellWidget(r, 3) is not bar:    # made once, then updated in place
                bar, btn = QProgressBar(), QPushButton()
                bar.setRange(0, 1000)
                btn.clicked.connect(lambda _=False, iid=it["id"]: self.action(iid))
                self.table.setCellWidget(r, 3, bar)
                self.table.setCellWidget(r, 4, btn)
                self.rows[it["id"]] = (bar, btn)
            bar.setValue(int(1000 * have / total) if total else 0)
            bar.setFormat("Ready" if have == total else (f"{have / 1e9:.1f} GB of {total / 1e9:.1f}" if have else "Not here"))
            btn.setText("Pause" if it["id"] in self.jobs else "Delete" if have == total else ("Resume" if have else "Get"))
            btn.setProperty("primary", have != total and it["id"] not in self.jobs)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)

    def update_space(self) -> None:
        du = shutil.disk_usage(KIT)
        self.space.setText(f"<b>Free space:</b> {du.free / 1e9:.0f} GB of {du.total / 1e9:.0f} GB "
                           f"on the drive with the kit ({KIT}).")

    def action(self, iid: str) -> None:
        bar, btn = self.rows[iid]
        if iid in self.jobs:
            self.jobs[iid].stop = True
            btn.setText("Pausing…")
            return
        it = self.items[iid]
        have, total = item_status(it)
        if have == total:
            users = [d["title"] for d in self.cat["downloads"] if iid in d.get("needs", []) and item_status(d)[0]]
            if users:
                QMessageBox.information(self, "In use", "Needed by: " + ", ".join(users))
                return
            if QMessageBox.question(self, "Delete", f"Delete {it['title']} ({total / 1e9:.1f} GB)? "
                                    "You can download it again later.") == QMessageBox.Yes:
                for f in files_for(it):
                    for p in (f.dest, f.part, f.dest.with_name(f.dest.name + ".ok")):
                        p.unlink(missing_ok=True)
                self.fill()
                self.changed.emit()
            return
        need = total - have + sum(item_status(self.items[n])[1] - item_status(self.items[n])[0]
                                  for n in parts_of(it))
        if need > shutil.disk_usage(KIT).free - 2e9:
            QMessageBox.warning(self, "Not enough space", f"Needs {need / 1e9:.1f} GB free.")
            return
        job = _Job(it, self.items)
        job.progress.connect(self._progress)
        job.done.connect(self._done)
        self.jobs[iid] = job
        btn.setText("Pause")
        threading.Thread(target=job.run, daemon=True).start()
        self.changed.emit()

    def _progress(self, iid: str, done: float, mbs: float) -> None:
        now = time.time()
        if now - self._last_progress.get(iid, 0) < 0.5 and done < self._total(iid):   # a few updates a second is plenty
            return
        self._last_progress[iid] = now
        bar, _ = self.rows[iid]
        total = self._total(iid)
        bar.setValue(int(1000 * done / total))
        left = (total - done) / 1e6 / max(mbs, 0.1)
        bar.setFormat(f"{done / 1e9:.1f} of {total / 1e9:.1f} GB · {mbs:.1f} MB/s · {left / 60:.0f} min left")

    def _total(self, iid: str) -> int:
        it = self.items[iid]
        return item_status(it)[1] + sum(item_status(self.items[n])[1] for n in parts_of(it))

    def _done(self, iid: str, err: str) -> None:
        self.jobs.pop(iid, None)
        if err and err != "paused":
            QMessageBox.warning(self.parent() if self.isHidden() else self, "Download problem",
                                f"{self.items[iid]['title']}: {err}")
        self.fill()
        self.changed.emit()
