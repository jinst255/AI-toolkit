"""Scheduled jobs: "check this every 5 minutes", "at 6 pm make…", "when I'm done gaming, start…".

Each job is a request for the Agent and a rule for when to run it: every N minutes, at a time, or once the
computer is free (no game running and the graphics card not busy with other programs). Jobs run while the
launcher is open; one that came due while it was closed runs when it opens (once, not once per missed time).
Stored in home/schedules.json."""
from __future__ import annotations

import json
import time
import uuid

from . import DATA
from .hw import psutil

FILE = DATA / "home" / "schedules.json"
MIN_EVERY = 2                     # minutes: no faster than this
FREE_FOR = 120                    # seconds the computer must stay free before a "when free" job starts
GAME_HINTS = ("steamapps/common", "SteamLaunch", "proton", "wine-preloader", "wine64", "lutris", "heroic",
              "gamescope", "/Games/")


def load() -> list[dict]:
    try:
        return json.loads(FILE.read_text())
    except (OSError, ValueError):
        return []


def save(items: list[dict]) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=1))
    tmp.replace(FILE)


def add(request: str, title: str = "", every_minutes: float = 0, at: float = 0, when_free: bool = False,
        times: int = 0, until: float = 0, report: str = "changes") -> dict:
    """report: "always" (say each result) or "changes" (only when something is different from last time)."""
    if not (every_minutes or at or when_free):
        raise ValueError("say when: every_minutes, at, or when_free")
    if every_minutes and every_minutes < MIN_EVERY:
        raise ValueError(f"every {MIN_EVERY} minutes at the most often")
    j = {"id": "s" + uuid.uuid4().hex[:6], "request": request.strip(), "title": (title or request)[:70].strip(),
         "every": float(every_minutes or 0), "at": float(at or 0), "when_free": bool(when_free),
         "times": int(times or 0), "until": float(until or 0), "report": report if report in ("always", "changes")
         else "changes", "made": time.time(), "runs": 0, "last_run": 0.0, "last_result": "", "paused": False,
         "done": False}
    j["next"] = j["at"] or (time.time() if when_free else time.time() + j["every"] * 60)
    items = load()
    items.append(j)
    save(items)
    return j


def update(sid: str, **changes) -> dict | None:
    items = load()
    j = next((x for x in items if x["id"] == sid), None)
    if j is not None:
        j.update(changes)
        save(items)
    return j


def remove(sid: str) -> dict | None:
    items = load()
    j = next((x for x in items if x["id"] == sid), None)
    save([x for x in items if x["id"] != sid])
    return j


def active() -> list[dict]:
    return [j for j in load() if not j.get("done")]


# ------------------------------------------------------------------ "when I'm done gaming"
def game_running() -> str:
    """The name of a running game (or game launcher's game), or ""."""
    for q in psutil.process_iter(["name", "cmdline", "exe"]):
        try:
            line = " ".join(q.info.get("cmdline") or []) + " " + (q.info.get("exe") or "")
        except psutil.Error:
            continue
        if any(h in line for h in GAME_HINTS) and "steamwebhelper" not in line:
            return q.info.get("name") or "a game"
    return ""


def gpu_busy(kit_pids: set[int]) -> bool:
    """Other programs keep a graphics card busy (over 40%, while the kit is not using it)."""
    from . import hw
    try:
        gpus = hw.gpus()
        used = hw.gpu_used_by_pids(kit_pids) if kit_pids else {}
    except Exception:  # noqa: BLE001
        return False
    return any(g.util > 40 and used.get(g.index, 0) < 0.5 for g in gpus)


class FreeWatch:
    """Whether the computer has been free (no game, no busy card) for FREE_FOR seconds."""

    def __init__(self) -> None:
        self.since: float | None = None
        self.why = ""

    def check(self, kit_pids: set[int]) -> bool:
        game = game_running()
        busy = gpu_busy(kit_pids)
        if game or busy:
            self.since, self.why = None, (f"{game} is running" if game else "the graphics card is busy")
            return False
        self.since = self.since or time.time()
        self.why = ""
        return time.time() - self.since >= FREE_FOR


# ------------------------------------------------------------------ what is due
def due(free: FreeWatch, kit_pids: set[int]) -> list[dict]:
    now = time.time()
    out, items, changed = [], load(), False
    is_free = None
    for j in items:
        if j.get("done") or j.get("paused"):
            continue
        if j["until"] and now > j["until"]:
            j["done"], changed = True, True
            continue
        if now < j["next"]:
            continue
        if j["when_free"]:
            if is_free is None:
                is_free = free.check(kit_pids)
            if not is_free:
                continue
        out.append(j)
    if changed:
        save(items)
    return out


def ran(sid: str, result: str) -> None:
    """A run finished: count it and set the next time."""
    items = load()
    j = next((x for x in items if x["id"] == sid), None)
    if j is None:
        return
    j["runs"] += 1
    j["last_run"] = time.time()
    j["last_result"] = result[:2000]
    if j["every"] and not (j["times"] and j["runs"] >= j["times"]):
        j["next"] = time.time() + j["every"] * 60
        j["when_free"] = False                      # "when free, then every N minutes": only the start waits
    else:
        j["done"] = True
    save(items)


def describe(j: dict) -> str:
    """When it runs, in words."""
    if j.get("done"):
        return "finished"
    parts = []
    if j["when_free"]:
        parts.append("once the computer is free (no game, card not busy)")
    if j["every"]:
        e = j["every"]
        parts.append(f"every {e:g} minutes" if e < 120 else f"every {e / 60:g} hours")
    if j["at"] and not j["every"]:
        parts.append("at " + time.strftime("%a %H:%M", time.localtime(j["at"])))
    if j["times"]:
        parts.append(f"{j['runs']} of {j['times']} times")
    if j["until"]:
        parts.append("until " + time.strftime("%a %H:%M", time.localtime(j["until"])))
    nxt = "" if j["when_free"] else " · next " + time.strftime("%H:%M", time.localtime(j["next"]))
    return ", ".join(parts) + (" · paused" if j.get("paused") else nxt)
