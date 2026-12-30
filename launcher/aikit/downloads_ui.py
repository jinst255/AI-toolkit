"""The downloads window: what fits this PC, what is here, what can be fetched, several at the same time."""
from __future__ import annotations

import dataclasses
import json
import shutil

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from . import DATA, fit, hw, icons, plat, theme
from .downloads import PARALLEL, Manager, files_for, item_status, load_catalog, make_links, parts_of
from .widgets import Badge

PENDING = DATA / "home" / "downloads.json"      # what was running when the kit closed: it goes on at the next start
# kind -> (group, the tool whose icon and colour it carries)
KIND = {"llm": ("Chat", "chat"), "llm-part": ("Parts", "files"), "image": ("Pictures", "image"), "image-part": ("Pictures", "image"), "video": ("Video", "video"),
        "music": ("Music", "music"), "music-part": ("Music", "music"), "tts": ("Voices and text", "speak"), "voiceclone": ("Voices and text", "clone"),
        "stt": ("Voices and text", "speak"), "ocr": ("Voices and text", "read"), "tool-model": ("Helpers", "image")}
GROUPS = ["Chat", "Pictures", "Video", "Music", "Voices and text", "Helpers", "Parts"]
ABOUT = {"strata-qwen4-balanced": "The best all-rounder on RTX cards from 6 GB.", "strata-qwen4-ultra": "Closest to the full model. For cards with 12 GB or more; slow on 8 GB.",
         "strata-qwen4-compact": "The smallest Qwen4 for RTX cards. Makes more mistakes.",
         "qwen4-35b-ud-q4-k-xl": "For any card, with 32 GB of RAM or more.", "qwen4-35b-ud-iq4-xs": "For any card or none, with 32 GB of RAM.",
         "qwen4-35b-ud-iq3-xxs": "The lightest good Qwen4: any card or none, with 32 GB of RAM.",
         "qwen3.8-27b": "Thorough, and slow unless it fits on the card (24 GB).", "qwen3.8-27b-iq4xs": "The same, a little smaller (cards with 16 GB or more).",
         "gemma4-26b": "Quick and good on any card, with 16 GB of RAM or more.", "gemma4-26b-q4kxl": "Another build of the same size.",
         "gemma4-e4b": "For PCs with 16 GB of RAM, also without a graphics card. Short jobs.", "gemma4-e2b": "For very small PCs (8 GB of RAM). Chat and short texts.",
         "flux2-klein-4b": "Makes and changes pictures in seconds.", "flux2-klein-4b-bf16te": "Optional. Gave the same pictures in our test.",
         "ace-step-15": "Songs with your lyrics, on NVIDIA cards.", "ace-step-15-gguf": "The same songs, on AMD cards.",
         "wan22-14b": "Short clips from words. Needs about 25 GB of free RAM (15 GB on AMD).", "wan22-14b-i2v": "Sets a picture you have in motion.",
         "kokoro": "Reads text aloud, also without a graphics card.", "chatterbox": "Speaks in the voice of a short recording.",
         "glm-ocr": "For tables and forms in scans.", "whisper-base": "Writes down what is said.", "whisper-small": "Better with accents, music and noise.",
         "realesrgan-x4": "Bigger, sharper pictures.", "birefnet-lite": "Cuts out the background.", "demucs-htdemucs": "Splits a song into its parts."}
UNPACKED = {"strata-qwen4-balanced": "balanced", "strata-qwen4-ultra": "ultra", "strata-qwen4-compact": "compact"}     # Strata's own unpacked copies


def gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 5e7 else f"{max(n, 0) / 1e6:.0f} MB"


def time_left(s: float | None) -> str:
    if s is None:
        return ""
    return "less than a minute left" if s < 60 else f"{s / 60:.0f} min left" if s < 5400 else f"{s / 3600:.1f} hours left"


def idle(m: hw.Machine) -> hw.Machine:
    """This PC with nothing else running: a download is for later, so what is in use right now does not count."""
    return dataclasses.replace(m, gpus=[dataclasses.replace(g, used_gb=min(g.used_gb, 0.6), free_gb=g.total_gb - min(g.used_gb, 0.6)) for g in m.gpus], ram_free_gb=max(m.ram_free_gb, m.ram_total_gb - 4))


class Card(QFrame):
    """One download."""

    def __init__(self, dlg, it: dict) -> None:
        super().__init__()
        self.setObjectName("dlCard")
        self.dlg, self.it = dlg, it
        self.group, self.tool = KIND.get(it["kind"], ("Helpers", "files"))
        self.pic = QLabel()
        self.name = QLabel(it["title"])
        self.name.setObjectName("dlName")
        self.about = QLabel(ABOUT.get(it["id"]) or ("Needed by the models above; comes with them." if self.group == "Parts" else "Added by you." if it.get("custom") else ""))
        self.about.setObjectName("note")
        self.about.setWordWrap(True)
        self.about.setVisible(bool(self.about.text()))
        self.badge = Badge()
        self.badge.hide()
        self.info = QLabel()
        self.info.setObjectName("dlInfo")
        self.info.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.bar = QProgressBar()
        self.bar.setObjectName("dlBar")
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.live = QLabel()
        self.live.setObjectName("note")
        self.live.setWordWrap(True)
        self.btn = QPushButton()
        self.btn.setFixedWidth(104)
        self.btn.clicked.connect(lambda: dlg.action(it["id"]))
        top = QHBoxLayout()
        top.setSpacing(12)
        words = QVBoxLayout()
        words.setSpacing(1)
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(self.name)
        line.addWidget(self.badge)
        line.addStretch(1)
        words.addLayout(line)
        words.addWidget(self.about)
        top.addWidget(self.pic, 0, Qt.AlignTop)
        top.addLayout(words, 1)
        top.addWidget(self.info)
        top.addWidget(self.btn)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        lay.addLayout(top)
        lay.addWidget(self.bar)
        lay.addWidget(self.live)
        self.setToolTip("From " + ", ".join(dict.fromkeys(f.get("repo") or f.get("url", "").split("/")[2] for f in it["files"])) if it.get("files") else "")
        self.restyle()

    def restyle(self) -> None:
        self.pic.setPixmap(icons.tile(self.tool, 34, self.devicePixelRatioF()))

    def show_state(self) -> None:
        iid, m = self.it["id"], self.dlg.manager
        have, total = item_status(self.it)
        running, error = iid in m.jobs, self.dlg.errors.get(iid, "")
        parts = sum(b - a for a, b in (item_status(self.dlg.items[n]) for n in parts_of(self.it) if n in self.dlg.items))
        ready = have == total
        self.info.setText(gb(total) if ready or parts < 1e6 else f"{gb(total)}\n+ {gb(parts)} of parts")
        self.bar.setVisible(running or 0 < have < total)
        if running:
            s = m.state(iid)
            self.bar.setValue(int(1000 * s["have"] / max(s["size"], 1)))
            self.live.setText({"checking": "Checking that every byte is right…", "waiting": "Waiting for its turn…"}.get(s["what"]) or
                              " · ".join(x for x in (f"{gb(s['have'])} of {gb(s['size'])}", f"{s['speed'] / 1e6:.1f} MB/s" if s["speed"] else "connecting…", time_left(s["left"])) if x))
        else:
            self.bar.setValue(int(1000 * have / total) if total else 0)
            self.live.setText(f"Stopped: {error}. What is here is kept; try again." if error else f"Paused at {gb(have)} of {gb(total)}" if 0 < have < total else "")
        self.live.setVisible(bool(self.live.text()))
        text, icon = ("Pause", "pause") if running else ("Delete", "trash-2") if ready else ("Try again", "refresh-cw") if error else ("Resume", "play") if have else ("Get", "download")
        if self.btn.text().strip() != text:
            primary = text in ("Get", "Resume", "Try again")
            self.btn.setText(text)
            theme.set_prop(self.btn, "primary", primary)
            icons.put(self.btn, icon, "#ffffff" if primary else "text", 14)
            self.btn.setAccessibleName(f"{text}: {self.it['title']}")


class DownloadsDialog(QDialog):
    """Not modal: downloads keep going while you use the kit (closing the window only hides it)."""
    changed = Signal()          # a download started, finished or was deleted
    ended = Signal(str, str)    # (from the downloads' threads)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setModal(False)
        self.setWindowTitle("Downloads")
        self.resize(940, 680)
        self.cat = load_catalog()
        self.items = {i["id"]: i for i in self.cat["downloads"]}
        self.errors: dict[str, str] = {}
        self.ended.connect(self._ended)
        n = int(getattr(parent, "state", {}).get("downloads.parallel", PARALLEL)) if parent else PARALLEL
        self.manager = Manager(self.items, lambda i, err: self.ended.emit(i, err), n)
        self.jobs = self.manager.jobs                      # (the window asks this how many are running)

        head = QHBoxLayout()
        self.pic = QLabel()
        names = QVBoxLayout()
        names.setSpacing(0)
        title = QLabel("Downloads")
        title.setObjectName("helpTitle")
        self.space = QLabel()
        self.space.setObjectName("note")
        names.addWidget(title)
        names.addWidget(self.space)
        self.many = QComboBox()
        for k in (1, 2, 3, 4, 6):
            self.many.addItem(f"{k} file{'s' * (k > 1)} at a time", k)
        self.many.setCurrentIndex(max(0, self.many.findData(n)))
        self.many.setToolTip("More at a time is usually faster in total. Choose 1 to leave some of the connection for other things.")
        self.many.currentIndexChanged.connect(self._many)
        self.all_b = QPushButton("Pause all")
        self.all_b.clicked.connect(self.pause_or_resume)
        head.setSpacing(12)
        head.addWidget(self.pic)
        head.addLayout(names, 1)
        if plat.WINDOWS:                                  # (setup.sh gets them on Linux)
            self.parts_b = QPushButton("Program parts…")
            self.parts_b.setToolTip("The engines and tools behind the kit's pages: which are here, and get the others.")
            self.parts_b.clicked.connect(lambda: self.parent().show_parts())
            head.addWidget(self.parts_b)
        head.addWidget(self.many)
        head.addWidget(self.all_b)

        self.best = QFrame()                              # what this PC should have, with one button
        self.best.setObjectName("dlBest")
        bl = QHBoxLayout(self.best)
        bl.setContentsMargins(14, 10, 12, 10)
        self.best_text = QLabel()
        self.best_text.setWordWrap(True)
        self.best_b = icons.put(QPushButton("Get them all"), "download", "#ffffff", 14)
        self.best_b.setProperty("primary", True)
        self.best_b.clicked.connect(self.get_best)
        bl.addWidget(self.best_text, 1)
        bl.addWidget(self.best_b)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.chips = QButtonGroup(self)
        self.chips.setExclusive(True)
        for k, t in enumerate(["All", "On this PC", *GROUPS[:-1]]):
            b = QPushButton(t)
            b.setCheckable(True)
            b.setObjectName("segment")
            b.setProperty("filter", t)
            self.chips.addButton(b, k)
            row.addWidget(b)
        self.chips.button(0).setChecked(True)
        self.chips.idClicked.connect(lambda _i: self.filter())
        row.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search…")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(170)
        self.search.textChanged.connect(lambda _t: self.filter())
        row.addWidget(self.search)

        self.page = QWidget()
        self.lay = QVBoxLayout(self.page)
        self.lay.setContentsMargins(0, 0, 6, 0)
        self.lay.setSpacing(6)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.page)
        self.none = QLabel("Nothing here with those words.")
        self.none.setObjectName("note")
        note = QLabel("From the makers' own pages, checked before use. They go on in the background when you close this window, and at the next start when you quit. "
                      "Only a button here starts one, whatever the Internet permission says.")
        note.setObjectName("note")
        note.setWordWrap(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(10)
        for x in (head, self.best, row, self.scroll, note):
            lay.addLayout(x) if isinstance(x, QHBoxLayout) else lay.addWidget(x, 1 if x is self.scroll else 0)
        self.cards: dict[str, Card] = {}
        self.heads: dict[str, QLabel] = {}
        self.build()
        self.restyle()
        self.timer = QTimer(self, interval=500, timeout=self.tick)
        self.timer.start()

    # ------------------------------------------------------------------ what is shown
    def build(self) -> None:
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w is not None and w is not self.none:
                w.deleteLater()
        self.cards, self.heads = {}, {}
        self.now_head = QLabel("DOWNLOADING NOW")
        self.now_head.setObjectName("section")
        self.lay.addWidget(self.now_head)
        for g in GROUPS:
            its = [i for i in self.cat["downloads"] if KIND.get(i["kind"], ("Helpers", ""))[0] == g]
            if its:
                h = QLabel(g.upper() if g != "Parts" else "PARTS (SHARED BY THE MODELS ABOVE)")
                h.setObjectName("section")
                self.heads[g] = h
                self.lay.addWidget(h)
                for it in its:
                    self.cards[it["id"]] = Card(self, it)
                    self.lay.addWidget(self.cards[it["id"]])
        self.lay.addWidget(self.none)
        self.lay.addStretch(1)
        self.badges()
        self.fill()

    def badges(self) -> None:
        """Which chat model suits this PC, and the set it should have."""
        m = idle(getattr(self.parent(), "machine", None) or hw.machine())
        cards = [g.index for g in m.gpus]
        best = None
        for model in self.cat["llms"]:
            for v, _engine, f in fit.ranked(model, 32768, cards, m):
                if (c := self.cards.get(v.get("download", ""))) and c.badge.isHidden():
                    c.badge.set(f.level if f.level != "gpu" else "gpu", {"gpu": "Fits the card", "split": "Fits, partly in RAM", "slow": "Slow here", "no": "Too big for this PC"}[f.level]
                                if m.gpus or f.level == "no" else "Runs without a card" if f.usable else "Slow here")
                    c.badge.setToolTip(f.detail + (f" About {f.est_tps:.0f} tokens a second." if f.est_tps else ""))
                    c.badge.show()
        win = self.parent()
        first = win.first_model() if hasattr(win, "first_model") and win.cat.get("llms") else self.cat["llms"][0]["id"]
        model = next((x for x in self.cat["llms"] if x["id"] == first), self.cat["llms"][0])
        if got := fit.recommend(model, 32768, cards, m, lambda v: False)[0]:
            best = got[0].get("download")
            if c := self.cards.get(best):
                c.badge.set("gpu", "★ Best for this PC")
        self.wanted = [best] if best in self.items else []
        if m.gpus or m.ram_total_gb >= 24:
            nvidia = any(not g.is_amd for g in m.gpus) or not m.gpus
            self.wanted += ["flux2-klein-4b", "ace-step-15" if nvidia else "ace-step-15-gguf"]
        self.wanted = [i for i in self.wanted + ["kokoro", "whisper-base", "realesrgan-x4", "birefnet-lite"] if i in self.items]

    def missing(self) -> list[str]:
        return [i for i in self.wanted if i not in self.jobs and item_status(self.items[i])[0] < item_status(self.items[i])[1]]

    def refresh(self) -> None:
        """The catalog may have a new model of your own."""
        self.cat = load_catalog()
        if {i["id"] for i in self.cat["downloads"]} != set(self.cards):
            self.items.clear()
            self.items.update({i["id"]: i for i in self.cat["downloads"]})
            self.build()
        self.fill()

    def fill(self) -> None:
        for c in self.cards.values():
            c.show_state()
        gone = self.missing()
        self.best.setVisible(bool(gone))
        if gone:
            need = sum(self.manager.need(i) for i in gone)
            self.best_text.setText(f"<b>Good for this PC, and not here yet:</b> {', '.join(self.items[i]['title'].split(' (')[0] for i in gone)} ({gb(need)}).")
            self.best_b.setText("Get them all" if len(gone) > 1 else "Get it")
        stopped = [i for i, it in self.items.items() if i not in self.jobs and 0 < item_status(it)[0] < item_status(it)[1]]
        self.stopped = stopped
        self.all_b.setText("Pause all" if self.jobs else "Resume all")
        icons.put(self.all_b, "pause" if self.jobs else "play", "text", 14)
        self.all_b.setVisible(bool(self.jobs or stopped))
        n = sum(item_status(i)[0] == item_status(i)[1] for i in self.items.values())
        self.chips.button(1).setText(f"On this PC ({n})")
        self.update_space()
        self.filter()

    def filter(self) -> None:
        want, words = self.chips.checkedButton().property("filter"), self.search.text().lower().split()
        groups, any_ = set(), False
        for iid, c in self.cards.items():
            have, total = item_status(c.it)
            here = have > 0 if want == "On this PC" else want in ("All", c.group)
            hit = here and all(w in f"{c.it['title']} {c.about.text()} {c.group}".lower() for w in words)
            c.setVisible(hit or iid in self.jobs)                # (what is running is always in sight)
            any_ |= hit
            if hit and iid not in self.jobs:
                groups.add(c.group)
        for g, h in self.heads.items():
            h.setVisible(g in groups)
        self.none.setVisible(not any_)
        self.arrange()

    def arrange(self) -> None:
        """What is running stands at the top."""
        run = [i for i in self.jobs if i in self.cards]
        self.now_head.setVisible(bool(run))
        if run == getattr(self, "_top", None) and getattr(self, "_built", None) is self.now_head:
            return
        self._top, self._built = run, self.now_head
        order: list[QWidget] = [self.now_head] + [self.cards[i] for i in run]
        for g, h in self.heads.items():
            order += [h] + [c for i, c in self.cards.items() if c.group == g and i not in run]
        for k, w in enumerate(order):
            self.lay.removeWidget(w)
            self.lay.insertWidget(k, w)
        for i in run:
            self.cards[i].show()

    def tick(self) -> None:
        if self.isVisible() and self.jobs:
            for i in list(self.jobs):
                if i in self.cards:
                    self.cards[i].show_state()
            self.update_space()

    def update_space(self) -> None:
        du = shutil.disk_usage(DATA)
        text = f"{du.free / 1e9:.0f} GB free of {du.total / 1e9:.0f} GB"
        if self.jobs:
            s = self.manager.speed()
            left = self.manager.left()
            text = f"{len(self.jobs)} running · {gb(left)} to go" + (f" · {s / 1e6:.1f} MB/s · {time_left(left / s)}" if s > 1000 else "") + f" · {text}"
        self.space.setText(text)
        self.space.setToolTip(f"On the drive with the kit ({DATA}).")

    def restyle(self) -> None:
        self.pic.setPixmap(icons.pixmap("download", theme.C["accent"], 28, self.devicePixelRatioF()))
        for c in self.cards.values():
            c.restyle()

    # ------------------------------------------------------------------ what the buttons do
    def _many(self, _i: int) -> None:
        self.manager.set_parallel(self.many.currentData())
        if hasattr(self.parent(), "state"):
            self.parent().state["downloads.parallel"] = self.many.currentData()

    def start(self, ids: list[str]) -> bool:
        """Start these, if there is room for all of them."""
        ids = [i for i in ids if i in self.items and i not in self.jobs]
        files = {f.dest: f for i in ids for it in self.manager.chain(i) for f in files_for(it)}
        need = sum(f.size - f.have_bytes() for p, f in files.items() if p not in self.manager.files) + self.manager.left()
        free = shutil.disk_usage(DATA).free
        if need > free - 2e9:
            QMessageBox.warning(self, "Not enough space", f"This needs {gb(need)} (with what is running), and {gb(max(0, free - 2e9))} can be used. Delete a model you do not need, or "
                                "make room on the disk.")
            return False
        for i in ids:
            self.errors.pop(i, None)
            self.manager.start(i)
        self.save()
        self.fill()
        self.changed.emit()
        return True

    def action(self, iid: str) -> None:
        if iid in self.jobs:
            self.manager.pause(iid)
            return
        it = self.items[iid]
        have, total = item_status(it)
        self.delete(iid) if have == total else self.start([iid])

    def delete(self, iid: str) -> None:
        it = self.items[iid]
        users = [d["title"] for d in self.cat["downloads"] if iid in parts_of(d) and item_status(d)[0]]
        if users:
            QMessageBox.information(self, "In use", "Needed by: " + ", ".join(users))
            return
        # parts nobody else uses go too (Qwen4's word table alone is 11.5 GB)
        parts = [self.items[n] for n in parts_of(it) if n in self.items and item_status(self.items[n])[0]
                 and KIND.get(self.items[n]["kind"], ("",))[0] == "Parts"
                 and not any(n in parts_of(d) and d["id"] != iid and (item_status(d)[0] or d["id"] in self.jobs) for d in self.cat["downloads"])]
        copy = DATA / "models/strata/models/qwen4-35b-a3b/main" / UNPACKED[iid] if iid in UNPACKED else None
        copy_size = sum(p.stat().st_size for p in copy.rglob("*") if p.is_file()) if copy and copy.is_dir() else 0
        size = item_status(it)[0] + sum(item_status(p)[0] for p in parts) + copy_size
        if QMessageBox.question(self, "Delete", f"Delete {it['title']}" + (" and the parts only it uses" if parts or copy_size else "") + f" ({gb(size)})? "
                                "You can download it again later.") != QMessageBox.Yes:
            return
        for d in [it, *parts]:
            for f in files_for(d):
                for p in (f.dest, f.part, f.dest.with_name(f.dest.name + ".ok"), f.dest.with_name(f.dest.name + ".done")):
                    p.unlink(missing_ok=True)
        if copy_size:
            shutil.rmtree(copy, ignore_errors=True)
        self.fill()
        self.changed.emit()

    def get_best(self) -> None:
        self.start(self.missing())

    def pause_or_resume(self) -> None:
        self.pause_all() if self.jobs else self.start(self.stopped)

    def pause_all(self, keep: bool = False) -> None:
        """keep: the kit is closing; they go on at the next start."""
        ids = list(self.jobs)
        for i in ids:
            self.manager.pause(i)
        self.save(ids if keep else [])

    def save(self, ids: list[str] | None = None) -> None:
        ids = list(self.jobs) if ids is None else ids
        try:
            if ids:
                PENDING.parent.mkdir(parents=True, exist_ok=True)
                PENDING.write_text(json.dumps(ids))
            else:
                PENDING.unlink(missing_ok=True)
        except OSError:
            pass

    def go_on(self) -> int:
        """At the start of the kit: what was running last time. Gives how many."""
        ids = [i for i in pending() if i in self.items and item_status(self.items[i])[0] < item_status(self.items[i])[1]]
        if ids and not self.start(ids):
            return 0
        if not ids:
            self.save([])
        return len(ids)

    def _ended(self, iid: str, err: str) -> None:
        if err and err != "paused":
            self.errors[iid] = err
            if self.isHidden() and self.parent() is not None:
                QMessageBox.warning(self.parent(), "Download problem", f"{self.items[iid]['title']}: {err}. What is here is kept; try again in Downloads.")
        if not getattr(self.parent(), "closing", False):
            self.save()
        self.fill()
        self.changed.emit()

    def sizeHint(self) -> QSize:
        return QSize(940, 680)


def pending() -> list[str]:
    try:
        got = json.loads(PENDING.read_text())
        return [str(i) for i in got] if isinstance(got, list) else []
    except (OSError, ValueError):
        return []


__all__ = ["DownloadsDialog", "make_links", "pending"]
