#!/usr/bin/env python3
"""One file to download that installs AI Kit on Linux:  AI-Kit-Setup-1.4-Linux.run  (installer/linux-setup.sh with the kit's files behind it).

    python3 tools/make_linux_installer.py --ref v1.4       into dist/, with a .sha256 beside it

It holds exactly the files the maker signed for that version: when one differs, or the signature is not there, nothing is made
(--unsigned: for trying things). The same version always gives the same bytes."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "launcher" / "aikit"))
import update as U  # noqa: E402 - the same checks as for an update

NEED = 35          # GB for the program parts (measured: 23 without an NVIDIA card, about 30 with a GTX card)


def git(*a: str) -> str:
    return subprocess.run(["git", "-C", str(KIT), *a], capture_output=True, text=True, check=True).stdout.strip()


def make(ref: str, out: Path, unsigned: bool = False) -> Path:
    commit, date, stamp = git("log", "-1", "--format=%H %cI %ct", ref).split()
    files = {path: (mode, read()) for path, mode, _, read in U._from_git(commit)}
    if not unsigned:
        listed = U.read_release(files[U.RELEASE][1], files[U.SIGNATURE][1])["files"]
        have = {f: [m, len(d), hashlib.sha256(d).hexdigest()] for f, (m, d) in files.items() if f not in (U.RELEASE, U.SIGNATURE)}
        if odd := sorted(f for f in have.keys() | listed.keys() if have.get(f) != listed.get(f)):
            raise U.UpdateError(f"{ref} is not a signed release: {len(odd)} files differ from the signed list ({odd[0]} …).")
    version = next(ln[3:] for ln in files["CHANGES.md"][1].decode().splitlines() if ln.startswith("## "))
    name = f"AI-Kit-Setup-{version.split()[0]}-Linux.run"
    files[".version.json"] = ("644", json.dumps({"commit": commit, "date": date, "files": sorted(files)}).encode())
    tar = io.BytesIO()
    with tarfile.open(fileobj=tar, mode="w", format=tarfile.GNU_FORMAT) as t:
        for f in sorted(files):
            i = tarfile.TarInfo(f)
            i.mode, i.size, i.mtime = int(files[f][0], 8), len(files[f][1]), int(stamp)
            t.addfile(i, io.BytesIO(files[f][1]))
    packed = gzip.compress(tar.getvalue(), 9, mtime=0)
    head = (KIT / "installer" / "linux-setup.sh").read_text().partition("@END@")[0]
    for k, v in {"VERSION": version, "NAME": name, "SKIP": head.count("\n") + 1, "SUM": hashlib.sha256(packed).hexdigest(), "NEED": NEED}.items():
        head = head.replace(f"@{k}@", str(v))
    out.mkdir(parents=True, exist_ok=True)
    f = out / name
    f.write_bytes(head.encode() + packed)
    f.chmod(0o755)
    (out / f"{name}.sha256").write_text(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {name}\n")
    return f


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ref", default="HEAD", help="the version to pack: a tag or commit (the last commit)")
    p.add_argument("--out", type=Path, default=KIT / "dist")
    p.add_argument("--unsigned", action="store_true", help="also when it is not a signed release")
    a = p.parse_args()
    try:
        f = make(a.ref, a.out.resolve(), a.unsigned)
    except U.UpdateError as e:
        sys.exit(str(e))
    print(f"{f}  ({f.stat().st_size / 1e6:.1f} MB)")
