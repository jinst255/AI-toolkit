"""Tasks on disk: one JSON file per task, written after every step, so a task survives a crash or a
closed launcher and can be resumed where it stopped."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .. import DATA, OUTPUTS

TASKS = DATA / "home" / "tasks"          # the task files (plan, conversation with the model, log)
WORK = OUTPUTS / "tasks"                # what a task makes: one folder per task, for the user


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:40].rstrip("-") or "task"


def short(text: str, n: int = 70) -> str:
    """One line, cut at a word boundary."""
    text = " ".join(text.split())
    if len(text) <= n:
        return text
    return text[:n].rsplit(" ", 1)[0].rstrip(",.;:-") + "…"


class Task:
    """A job given to the assistant. `data` is what is saved."""

    def __init__(self, data: dict, path: Path) -> None:
        self.data = data
        self.path = path

    @classmethod
    def new(cls, request: str, title: str = "", workspace: str | Path | None = None) -> "Task":
        """workspace: carry on in an earlier task's folder (a follow-up in the same conversation)."""
        TASKS.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        name = f"{stamp}-{slug(title or request)}"
        work = Path(workspace) if workspace else WORK / name
        work.mkdir(parents=True, exist_ok=True)
        data = {"id": name, "title": short(title or request), "request": request,
                "created": time.time(), "updated": time.time(), "status": "running", "workspace": str(work),
                "plan": [], "messages": [], "log": [], "files": [], "summary": "",
                "stats": {"llm_calls": 0, "tool_calls": 0, "swaps": 0, "seconds": 0.0, "compactions": 0}}
        return cls(data, TASKS / f"{name}.json")

    @classmethod
    def load(cls, path: Path) -> "Task":
        return cls(json.loads(path.read_text()), path)

    # ----------------------------------------------------------------- fields
    @property
    def id(self) -> str:
        return self.data["id"]

    @property
    def workspace(self) -> Path:
        return Path(self.data["workspace"])

    @property
    def status(self) -> str:
        return self.data["status"]

    @status.setter
    def status(self, v: str) -> None:
        self.data["status"] = v

    @property
    def messages(self) -> list[dict]:
        return self.data["messages"]

    @property
    def plan(self) -> list[dict]:
        return self.data["plan"]

    def open_steps(self) -> list[dict]:
        return [s for s in self.plan if s.get("status") not in ("done", "skipped")]

    def log(self, kind: str, text: str, **extra) -> dict:
        e = {"t": time.time(), "kind": kind, "text": text, **extra}
        self.data["log"].append(e)
        return e

    def add_files(self, files: list[str]) -> None:
        for f in files:
            if f not in self.data["files"]:
                self.data["files"].append(f)

    def save(self) -> None:
        self.data["updated"] = time.time()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1))
        os.replace(tmp, self.path)          # never half a file, even if the PC loses power


def tidy(task: "Task") -> None:
    """A task that made nothing leaves no empty folder behind."""
    try:
        task.workspace.rmdir()
    except OSError:
        pass


def recent(n: int = 20) -> list[Task]:
    out = []
    for f in sorted(TASKS.glob("*.json"), reverse=True)[:n] if TASKS.is_dir() else []:
        try:
            out.append(Task.load(f))
        except (OSError, ValueError, KeyError):
            continue
    return out


def unfinished() -> Task | None:
    """The newest task that was still running when the launcher stopped (or was stopped by the user)."""
    for t in recent(5):
        if t.status in ("running", "interrupted"):
            return t
    return None
