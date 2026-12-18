"""Resumable, checksum-verified downloads (standard library only).

Every file in catalog/catalog.json is pinned to a repo revision, a size and a SHA-256,
so a finished file is always exactly the file that was tested.

    python3 -m aikit.downloads list
    python3 -m aikit.downloads get flux2-klein-4b wan22-14b
    python3 -m aikit.downloads get gemma4-26b --interface wlp7s0   # use a second network link (needs curl)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
CATALOG = KIT / "catalog" / "catalog.json"
CHUNK = 1 << 20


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
        out.append(FileSpec(url, KIT / f["dest"], int(f["size"]), f.get("sha256"), bool(f.get("strata_marker"))))
    return out


def parts_of(item: dict) -> list[str]:
    """What is fetched together with a download: the parts it cannot run without ("needs") and the ones that make it
    complete ("with": a chat model's picture reader)."""
    return item.get("needs", []) + item.get("with", [])


def item_status(item: dict) -> tuple[int, int]:
    """(bytes present, bytes total) for an item."""
    fs = files_for(item)
    return sum(f.have_bytes() for f in fs), sum(f.size for f in fs)


def sha256_of(path: Path, progress=None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(8 * CHUNK):
            h.update(chunk)
    return h.hexdigest()


def _fetch_urllib(f: FileSpec, progress, stop) -> None:
    have = f.part.stat().st_size if f.part.exists() else 0
    req = urllib.request.Request(f.url, headers={"User-Agent": "ai-kit-downloader/1"})
    if have:
        req.add_header("Range", f"bytes={have}-")
    with urllib.request.urlopen(req, timeout=60) as r:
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


def fetch(f: FileSpec, progress=lambda a, b: None, interface: str | None = None, stop=None) -> None:
    if f.done():
        progress(f.size, f.size)
        return
    f.dest.parent.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(f.dest.parent).free
    need = f.size - (f.part.stat().st_size if f.part.exists() else 0)
    if free < need + (1 << 30):
        raise RuntimeError(f"not enough disk space for {f.dest.name}: need {need/1e9:.1f} GB")
    # an existing complete file (e.g. copied from the USB) is only checksummed
    if f.dest.exists() and f.dest.stat().st_size == f.size and not f.part.exists():
        f.dest.rename(f.part)
    for attempt in range(5):
        try:
            if not (f.part.exists() and f.part.stat().st_size >= f.size):
                if interface:
                    _fetch_curl(f, interface, progress, stop)
                else:
                    _fetch_urllib(f, progress, stop)
            break
        except KeyboardInterrupt:
            raise
        except Exception as e:  # network hiccup: resume
            if attempt == 4:
                raise
            print(f"  retrying {f.dest.name}: {e}", file=sys.stderr)
            time.sleep(5 * (attempt + 1))
    size = f.part.stat().st_size
    if size != f.size:
        raise RuntimeError(f"{f.dest.name}: got {size} bytes, expected {f.size}")
    if f.sha256:
        got = sha256_of(f.part)
        if got != f.sha256:
            f.part.unlink()
            raise RuntimeError(f"{f.dest.name}: checksum mismatch (deleted, try again)")
    f.part.rename(f.dest)
    f.dest.with_name(f.dest.name + ".ok").write_text((f.sha256 or "size-only") + "\n")
    if f.strata_marker and f.sha256:
        f.dest.with_name(f.dest.name + ".done").write_text(f"sha256 {f.sha256}")


def get(item_ids: list[str], interface: str | None = None) -> int:
    cat = load_catalog()
    items = {i["id"]: i for i in cat["downloads"]}
    bad = 0
    for iid in item_ids:
        item = items[iid]
        for f in files_for(item):
            t0, last = time.time(), [0.0]

            def prog(a, b, name=f.dest.name):
                if time.time() - last[0] > 30 or a == b:
                    last[0] = time.time()
                    rate = a / max(time.time() - t0, 1) / 1e6
                    print(f"  {iid}: {name} {a/1e9:.2f}/{b/1e9:.2f} GB ({rate:.1f} MB/s)", flush=True)
            try:
                fetch(f, prog, interface)
                print(f"OK {iid}: {f.dest.relative_to(KIT)}", flush=True)
            except Exception as e:
                bad += 1
                print(f"FAIL {iid}: {f.dest.name}: {e}", flush=True)
        make_links(item)
    return bad


def make_links(item: dict) -> None:
    """Name aliases, e.g. each Qwen4 size's 2nd shard points at the one shared word table."""
    for ln in item.get("links", []):
        dest = KIT / ln["dest"]
        if not dest.is_symlink() and not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.symlink_to(ln["target"])


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    g = sub.add_parser("get")
    g.add_argument("ids", nargs="+")
    g.add_argument("--interface")
    a = ap.parse_args()
    if a.cmd == "list":
        for i in load_catalog()["downloads"]:
            have, total = item_status(i)
            mark = "done" if have == total else f"{have/1e9:.1f}/{total/1e9:.1f} GB"
            print(f"{i['id']:24} {mark:>16}  {i['title']}")
    else:
        sys.exit(1 if get(a.ids, a.interface) else 0)


if __name__ == "__main__":
    main()
