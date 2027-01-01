"""Resumable, checksum-verified downloads (standard library only).

Every file in catalog/catalog.json is pinned to a repo revision, a size and a SHA-256,
so a finished file is always exactly the file that was tested.

    python3 -m aikit.downloads list
    python3 -m aikit.downloads get flux2-klein-4b wan22-14b
    python3 -m aikit.downloads get gemma4-26b --interface wlp7s0   # use a second network link (needs curl)
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import DATA, KIT, plat

CATALOG = KIT / "catalog" / "catalog.json"
CHUNK = 1 << 20
PARALLEL = 3                  # files at a time (Hugging Face limits each connection, so several together are faster)


@dataclass
class FileSpec:
    url: str
    dest: Path
    size: int
    sha256: str | None
    strata_marker: bool = False   # also write Strata's "<file>.done" so Strata sees it as installed

    @property
    def part(self) -> Path:
        return self.dest.with_name(self.dest.name + ".part")

    def done(self) -> bool:
        if not (self.dest.exists() and self.dest.stat().st_size == self.size):
            return False
        if self.dest.with_name(self.dest.name + ".ok").exists():
            return True
        # Strata's own downloader leaves "<file>.done" holding the sha256 it checked: accept that too
        strata = self.dest.with_name(self.dest.name + ".done")
        try:
            return bool(self.sha256) and strata.read_text().split()[-1] == self.sha256
        except (OSError, IndexError):
            return False

    def have_bytes(self) -> int:
        if self.done():
            return self.size
        return self.part.stat().st_size if self.part.exists() else 0


def load_catalog() -> dict:
    """The kit's catalog, with the models you added yourself (custom_models) after its own."""
    cat = json.loads(CATALOG.read_text())
    try:
        from .custom_models import merge
        return merge(cat)
    except Exception:  # noqa: BLE001 - a broken file of your own models must not stop the kit
        return cat


def files_for(item: dict) -> list[FileSpec]:
    out = []
    for f in item.get("files", []):
        if "url" in f:
            url = f["url"]
        else:
            url = f"https://huggingface.co/{f['repo']}/resolve/{f['rev']}/{f['path']}"
        out.append(FileSpec(url, DATA / f["dest"], int(f["size"]), f.get("sha256"), bool(f.get("strata_marker"))))
    return out


def parts_of(item: dict) -> list[str]:
    """What is fetched together with a download: the parts it cannot run without ("needs") and the ones that make it
    complete ("with": a chat model's picture reader)."""
    return item.get("needs", []) + item.get("with", [])


def item_status(item: dict) -> tuple[int, int]:
    """(bytes present, bytes total) for an item."""
    fs = files_for(item)
    return sum(f.have_bytes() for f in fs), sum(f.size for f in fs)


def sha256_of(path: Path, stop=None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(8 * CHUNK):
            if stop and stop():
                raise KeyboardInterrupt
            h.update(chunk)
    return h.hexdigest()


class Refused(RuntimeError):
    """The server says no (gone, private): trying again does not help."""


def why(e: Exception) -> str:
    """An error in words for the user."""
    text = str(getattr(e, "reason", "") or e)
    if isinstance(e, Refused) or isinstance(e, RuntimeError):
        return str(e)
    if isinstance(e, OSError) and getattr(e, "errno", None) == 28:
        return "the disk is full"
    if isinstance(e, (urllib.error.URLError, OSError, TimeoutError)):
        return f"no connection to the server ({text[:120]})"
    return text[:200] or type(e).__name__


def _fetch_urllib(f: FileSpec, progress, stop) -> None:
    have = f.part.stat().st_size if f.part.exists() else 0
    req = urllib.request.Request(f.url, headers={"User-Agent": "ai-kit-downloader/1"})
    if have:
        req.add_header("Range", f"bytes={have}-")
    try:
        r = urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403, 404, 410):
            raise Refused(f"the server does not have {f.dest.name} any more, or does not give it out (code {e.code})")
        if e.code == 416:                     # it cannot go on from there: start over
            f.part.unlink(missing_ok=True)
        raise
    with r:
        if have and r.status != 206:  # server ignored the range: start over
            have = 0
            f.part.unlink(missing_ok=True)
        with open(f.part, "ab") as out:
            while chunk := r.read(CHUNK):
                if stop and stop():
                    raise KeyboardInterrupt
                out.write(chunk)
                have += len(chunk)
                progress(have, f.size)


def _fetch_curl(f: FileSpec, interface: str, progress, stop) -> None:
    cmd = ["curl", "-sSL", "--fail", "--retry", "5", "-C", "-", "--interface", interface,
           "-o", str(f.part), f.url]
    p = subprocess.Popen(cmd)
    while p.poll() is None:
        if stop and stop():
            p.terminate()
            raise KeyboardInterrupt
        progress(f.part.stat().st_size if f.part.exists() else 0, f.size)
        time.sleep(1)
    if p.returncode not in (0, 33):  # 33: range already complete
        raise RuntimeError(f"curl failed ({p.returncode}) for {f.url}")


def _rest(seconds: float, stop) -> None:
    end = time.time() + seconds
    while time.time() < end:
        if stop and stop():
            raise KeyboardInterrupt
        time.sleep(0.2)


def fetch(f: FileSpec, progress=lambda a, b: None, interface: str | None = None, stop=None, checking=lambda: None) -> None:
    """Get one file: goes on where it stopped, waits out a lost connection, and is only "there" when its checksum is right."""
    if f.done():
        progress(f.size, f.size)
        return
    f.dest.parent.mkdir(parents=True, exist_ok=True)
    lock = open(f.dest.with_name(f.dest.name + ".lock"), "w")
    try:
        plat.lock_file(lock)
    except OSError:
        lock.close()
        raise RuntimeError(f"{f.dest.name} is being downloaded by another program right now")
    try:
        _fetch_locked(f, progress, interface, stop, checking)
    finally:
        if plat.WINDOWS:                      # (a file that is open cannot be deleted there)
            lock.close()
        f.dest.with_name(f.dest.name + ".lock").unlink(missing_ok=True)
        lock.close()


def _fetch_locked(f: FileSpec, progress, interface, stop, checking) -> None:
    if f.done():
        return
    free = shutil.disk_usage(f.dest.parent).free
    need = f.size - (f.part.stat().st_size if f.part.exists() else 0)
    if free < need + (1 << 30):
        raise RuntimeError(f"not enough disk space for {f.dest.name}: need {need/1e9:.1f} GB")
    # an existing complete file (e.g. copied from the USB) is only checksummed
    if f.dest.exists() and f.dest.stat().st_size == f.size and not f.part.exists():
        f.dest.rename(f.part)
    if f.part.exists() and f.part.stat().st_size > f.size:          # (of another version: useless)
        f.part.unlink()
    fails, had = 0, -1
    while (now := f.part.stat().st_size if f.part.exists() else 0) < f.size:
        if now > had:                       # it got further since the last time: the connection is only shaky
            fails, had = 0, now
        try:
            _fetch_curl(f, interface, progress, stop) if interface else _fetch_urllib(f, progress, stop)
            if (f.part.stat().st_size if f.part.exists() else 0) >= f.size:
                break
            e: Exception = RuntimeError(f"{f.dest.name}: the connection ended early")
        except (KeyboardInterrupt, Refused):
            raise
        except Exception as x:  # noqa: BLE001 - network hiccup: resume
            if isinstance(x, OSError) and x.errno == 28:
                raise
            e = x
        fails += 1
        if fails >= 6:
            raise e
        print(f"  retrying {f.dest.name}: {e}", file=sys.stderr)
        _rest(min(60, 4 * 2 ** (fails - 1)), stop)
    size = f.part.stat().st_size
    if size != f.size:
        f.part.unlink()
        raise RuntimeError(f"{f.dest.name}: got {size} bytes, expected {f.size}")
    if f.sha256:
        checking()
        got = sha256_of(f.part, stop)
        if got != f.sha256:
            f.part.unlink()
            raise RuntimeError(f"{f.dest.name}: checksum mismatch (deleted, try again)")
    f.part.rename(f.dest)
    f.dest.with_name(f.dest.name + ".ok").write_text((f.sha256 or "size-only") + "\n")
    if f.strata_marker and f.sha256:
        f.dest.with_name(f.dest.name + ".done").write_text(f"sha256 {f.sha256}")


@dataclass
class _File:
    """One file being fetched, for one or more downloads (Qwen4's word table belongs to three)."""
    spec: FileSpec
    users: set = field(default_factory=set)
    have: int = 0
    state: str = "waiting"                    # waiting, loading, checking, done, failed
    error: str = ""
    halt: bool = False


class Manager:
    """Several downloads at the same time: PARALLEL files, in the order they were asked for. A file two downloads share is fetched once.
    No Qt in here; ask state() for what to show. on_end(id, error) is called from a thread ("" = ready, "paused" = stopped by the user)."""

    def __init__(self, items: dict, on_end=lambda i, err: None, parallel: int = PARALLEL) -> None:
        self.items, self.on_end, self.parallel = items, on_end, parallel
        self.lock = threading.RLock()
        self.files: dict[Path, _File] = {}
        self.jobs: dict[str, list[Path]] = {}               # running downloads: their files
        self.marks: dict[Path, collections.deque] = {}      # (time, bytes) of the last seconds, for the speed

    def chain(self, iid: str) -> list[dict]:
        return [self.items[n] for n in parts_of(self.items[iid]) if n in self.items] + [self.items[iid]]

    def start(self, iid: str) -> None:
        with self.lock:
            if iid in self.jobs:
                return
            paths = []
            for it in self.chain(iid):
                for f in files_for(it):
                    if f.dest in paths:
                        continue
                    paths.append(f.dest)
                    w = self.files.get(f.dest)
                    if w is None or w.state in ("failed", "done"):
                        w = self.files[f.dest] = _File(f, have=f.have_bytes(), state="done" if f.done() else "waiting")
                    w.users.add(iid)
                    w.halt = False
            self.jobs[iid] = paths
        self._next()
        self._check_ends()

    def pause(self, iid: str) -> None:
        with self.lock:
            for p in self.jobs.pop(iid, []):
                w = self.files.get(p)
                if w:
                    w.users.discard(iid)
                    if not w.users:                          # (nobody else is waiting for it)
                        w.halt = True
                        if w.state == "waiting":
                            self.files.pop(p)
        self.on_end(iid, "paused")
        self._next()

    def set_parallel(self, n: int) -> None:
        self.parallel = max(1, int(n))
        self._next()

    def left(self) -> int:
        """Bytes all running downloads still have to write."""
        with self.lock:
            return sum(max(0, w.spec.size - w.have) for w in self.files.values() if w.users and w.state not in ("done", "failed"))

    def need(self, iid: str) -> int:
        """Bytes this download still needs, without what others are fetching for it already."""
        with self.lock:
            return sum(f.size - f.have_bytes() for f in {f.dest: f for it in self.chain(iid) for f in files_for(it)}.values() if f.dest not in self.files)

    def _next(self) -> None:
        with self.lock:
            running = sum(w.state in ("loading", "checking") for w in self.files.values())
            for paths in list(self.jobs.values()):
                for p in paths:
                    w = self.files.get(p)
                    if running >= self.parallel:
                        return
                    if w and w.state == "waiting" and w.users:
                        w.state, running = "loading", running + 1
                        self.marks[p] = collections.deque(maxlen=400)
                        threading.Thread(target=self._run, args=(w,), daemon=True, name=f"download {p.name}").start()

    def _run(self, w: _File) -> None:
        def seen(have: int, _size: int) -> None:
            w.have = have
            m = self.marks[w.spec.dest]
            t = time.time()
            if not m or t - m[-1][0] > 0.2:
                m.append((t, have))
        try:
            fetch(w.spec, seen, stop=lambda: w.halt, checking=lambda: setattr(w, "state", "checking"))
            w.have, w.state = w.spec.size, "done"
        except KeyboardInterrupt:
            with self.lock:
                if w.users:                                   # (paused and asked for again meanwhile)
                    w.state, w.halt = "waiting", False
                else:
                    self.files.pop(w.spec.dest, None)
        except Exception as e:  # noqa: BLE001 - shown to the user
            w.state, w.error, w.have = "failed", why(e), w.spec.have_bytes()
        self._next()
        self._check_ends()

    def _check_ends(self) -> None:
        ended = []
        with self.lock:
            for iid, paths in list(self.jobs.items()):
                ws = [self.files[p] for p in paths if p in self.files]
                bad = next((w.error for w in ws if w.state == "failed"), "")
                if bad or all(w.state == "done" for w in ws):
                    self.jobs.pop(iid)
                    for w in ws:
                        w.users.discard(iid)
                        if not w.users and w.state in ("loading", "checking", "waiting"):
                            w.halt = True
                            if w.state == "waiting":
                                self.files.pop(w.spec.dest, None)
                    ended.append((iid, bad))
        for iid, bad in ended:
            if not bad:
                for it in self.chain(iid):
                    make_links(it)
            self.on_end(iid, bad)

    def speed(self, paths=None) -> float:
        """Bytes a second over the last ten seconds, really received."""
        now, total = time.time(), 0.0
        for p in list(paths if paths is not None else self.marks):
            w, m = self.files.get(p), self.marks.get(p)
            if w and w.state == "loading" and m:
                recent = [x for x in list(m) if now - x[0] <= 10]
                if len(recent) > 1:
                    total += (recent[-1][1] - recent[0][1]) / max(now - recent[0][0], 0.5)
        return total

    def state(self, iid: str) -> dict:
        """have, size, speed, left (seconds, None = not known) and what it is doing: loading, checking, waiting."""
        with self.lock:
            paths = self.jobs.get(iid, [])
            ws = [self.files[p] for p in paths if p in self.files]
        have, size, speed = sum(w.have for w in ws), sum(w.spec.size for w in ws), self.speed(paths)
        kinds = {w.state for w in ws}
        what = "loading" if "loading" in kinds else "checking" if "checking" in kinds else "waiting"
        return {"have": have, "size": size, "speed": speed, "left": (size - have) / speed if speed > 1000 else None, "what": what}


def get(item_ids: list[str], interface: str | None = None, parallel: int = PARALLEL) -> int:
    cat = load_catalog()
    items = {i["id"]: i for i in cat["downloads"]}
    if gone := [i for i in item_ids if i not in items]:
        print("No such download: " + ", ".join(gone) + ". See: list")
        return len(gone)
    bad = 0
    if interface:                                           # (over a second network link: one after the other, with curl)
        for iid in item_ids:
            for f in files_for(items[iid]):
                try:
                    fetch(f, interface=interface)
                    print(f"OK {iid}: {f.dest.relative_to(DATA)}", flush=True)
                except Exception as e:  # noqa: BLE001
                    bad += 1
                    print(f"FAIL {iid}: {f.dest.name}: {why(e)}", flush=True)
            make_links(items[iid])
        return bad
    ends: dict[str, str] = {}
    m = Manager(items, lambda i, err: ends.__setitem__(i, err), parallel)
    for iid in item_ids:
        m.start(iid)
    last = 0.0
    while m.jobs:
        time.sleep(0.5)
        if time.time() - last > 15:
            last = time.time()
            for iid in list(m.jobs):
                s = m.state(iid)
                print(f"  {iid}: {s['have']/1e9:.2f}/{s['size']/1e9:.2f} GB ({s['what']}, {s['speed']/1e6:.1f} MB/s)", flush=True)
    for iid in item_ids:
        print(f"FAIL {iid}: {ends[iid]}" if ends.get(iid) else f"OK {iid}", flush=True)
    return sum(bool(e) for e in ends.values())


def make_links(item: dict) -> None:
    """Name aliases, e.g. each Qwen4 size's 2nd shard points at the one shared word table."""
    for ln in item.get("links", []):
        dest = DATA / ln["dest"]
        if not dest.is_symlink() and not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            plat.alias(ln["target"], dest)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    g = sub.add_parser("get")
    g.add_argument("ids", nargs="+")
    g.add_argument("--interface")
    g.add_argument("--parallel", type=int, default=PARALLEL, help="files at a time")
    a = ap.parse_args()
    if a.cmd == "list":
        for i in load_catalog()["downloads"]:
            have, total = item_status(i)
            mark = "done" if have == total else f"{have/1e9:.1f}/{total/1e9:.1f} GB"
            print(f"{i['id']:24} {mark:>16}  {i['title']}")
    else:
        sys.exit(1 if get(a.ids, a.interface, a.parallel) else 0)


if __name__ == "__main__":
    main()
