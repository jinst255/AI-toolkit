"""Checkpoints, to rewind a task: before every step the task's conversation (plan, messages, log) and the files
in its folder are saved, so it can go back to just before any step.

Files are kept once per version (a small file is copied; a big one, which tools never change in place, is
hard-linked: no second copy on the disk). Caches and libraries in the folder (node_modules, site-packages,
__pycache__, …) are left out and never touched. Rewinding never deletes: files made after the checkpoint are
moved to the task's "rewound" folder. Checkpoints of tasks untouched for two weeks are dropped."""
from __future__ import annotations

import json
import os
import shutil
import time
import zlib
from pathlib import Path

from . import store

SMALL = 20 * 2**20                  # files up to this are copied; bigger ones hard-linked
SKIP_DIRS = {"__pycache__", "node_modules", "site-packages", ".git", ".venv", "venv", ".checks", ".cache",
             "rewound"}
MAX_FILES = 5000


def _root(task) -> Path:
    return store.TASKS / f"{task.id}.ckpt"


def _skip(rel: Path) -> bool:
    return any(part in SKIP_DIRS or part.endswith(".dist-info") for part in rel.parts[:-1])


def _files(ws: Path):
    n = 0
    for dirpath, dirs, files in os.walk(ws):
        rel_dir = Path(dirpath).relative_to(ws)
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.endswith(".dist-info")]
        for f in files:
            rel = rel_dir / f
            if _skip(rel):
                continue
            n += 1
            if n > MAX_FILES:
                return
            yield rel


def save(task, n: int) -> None:
    """Checkpoint `n`: what the task is now, before step n."""
    root = _root(task)
    if n == 0:
        prune()                                       # a new task: old tasks' checkpoints can go
    blobs = root / "blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    ws = task.workspace
    manifest = {}
    if ws.exists():
        for rel in _files(ws):
            p = ws / rel
            try:
                st = p.stat()
            except OSError:
                continue
            key = f"{st.st_ino}-{st.st_size}-{st.st_mtime_ns}"
            b = blobs / key
            if not b.exists():
                try:
                    if st.st_size > SMALL:
                        os.link(p, b)          # another disk: no link, and no big copy either (kept as it is)
                    else:
                        shutil.copy2(p, b)
                except OSError:
                    pass
            manifest[str(rel)] = key
    d = task.data
    state = {"t": time.time(), "messages": d["messages"], "plan": d["plan"], "log_len": len(d["log"]),
             "files": d["files"], "results": d.get("results", []), "media": d.get("media", {}), "summary": d.get("summary", ""), "manifest": manifest}
    (root / f"{n:05d}.json.z").write_bytes(zlib.compress(json.dumps(state).encode(), 6))


def available(task) -> list[int]:
    root = _root(task)
    return sorted(int(p.name.split(".")[0]) for p in root.glob("*.json.z")) if root.exists() else []


def restore(task, n: int) -> dict:
    """Back to checkpoint n: conversation and files. Returns {"moved": [...], "restored": [...]}."""
    root = _root(task)
    state = json.loads(zlib.decompress((root / f"{n:05d}.json.z").read_bytes()))
    ws = task.workspace
    aside = ws / "rewound" / time.strftime("%Y%m%d-%H%M%S")
    moved, restored = [], []
    want = state["manifest"]
    for rel in list(_files(ws)) if ws.exists() else []:
        if str(rel) not in want:                       # made after the checkpoint: put aside
            dst = aside / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(ws / rel), dst)
            moved.append(str(rel))
    for rel, key in want.items():
        p, b = ws / rel, root / "blobs" / key
        try:
            st = p.stat()
            if f"{st.st_ino}-{st.st_size}-{st.st_mtime_ns}" == key:
                continue                               # unchanged
        except OSError:
            pass
        if not b.exists():
            continue
        if p.exists():                                 # changed since: keep that version aside too
            dst = aside / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), dst)
        p.parent.mkdir(parents=True, exist_ok=True)
        if b.stat().st_size > SMALL:
            try:
                os.link(b, p)
            except OSError:
                shutil.copy2(b, p)
        else:
            shutil.copy2(b, p)
        restored.append(rel)
    d = task.data
    d["messages"], d["plan"], d["files"] = state["messages"], state["plan"], state["files"]
    d["media"], d["summary"], d["results"] = state["media"], state["summary"], state.get("results", [])
    d["log"] = d["log"][:state["log_len"]]
    d["status"] = "stopped"
    for later in [k for k in available(task) if k > n]:     # the steps after it are gone
        (root / f"{later:05d}.json.z").unlink(missing_ok=True)
    task.save()
    return {"moved": moved, "restored": restored, "aside": str(aside) if moved or restored else ""}


def tidy(task) -> None:
    """Drop the checkpoints of a task (and versions no checkpoint needs)."""
    shutil.rmtree(_root(task), ignore_errors=True)


KEEP_DAYS = 14


def prune(days: float = KEEP_DAYS) -> None:
    """Checkpoints of tasks not touched for `days` go (the tasks and their files stay)."""
    cut = time.time() - days * 86400
    for d in store.TASKS.glob("*.ckpt"):
        try:
            if max((p.stat().st_mtime for p in d.glob("*.json.z")), default=0) < cut:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass
