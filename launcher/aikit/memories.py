"""Persistent memory: short facts the AI keeps between chats (who the user is, what they like, how they want things
done, project details). Saved in home/memory/memories.json, all on this computer.

Controls: memory as a whole on or off; whether the AI may save memories by itself (each one is shown in the
chat with Undo) or only when asked; per chat "Don't use memory in this chat"; a manager to read, edit, pin,
switch off, delete, add, search, export and clear. A task reads the memories once when it starts (a memory saved
during it is not added to its instructions: that would make the model re-read the whole conversation)."""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path

from . import KIT

DIR = KIT / "home" / "memory"
FILE = DIR / "memories.json"
KINDS = {"about": "About you", "likes": "Likes and style", "how": "How to work", "project": "Projects", "other": "Other"}
BUDGET = 3000              # characters of memories put in front of the model at most (~850 tokens)
MAX_ONE = 400              # one memory is one short fact


def load() -> list[dict]:
    try:
        return json.loads(FILE.read_text())
    except (OSError, ValueError):
        return []


def save(items: list[dict]) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=1))
    tmp.replace(FILE)


def _norm(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", s.lower()) if len(w) > 2}


def similar(a: str, b: str) -> float:
    x, y = _norm(a), _norm(b)
    return len(x & y) / max(1, min(len(x), len(y)))


def add(text: str, kind: str = "other", source: str = "", by: str = "ai") -> tuple[dict, dict | None]:
    """Save a memory. Returns (it, the older memory it replaced or None): a near-copy of an existing one updates
    that one instead of adding a second."""
    text = " ".join(str(text).split())[:MAX_ONE]
    if not text:
        raise ValueError("empty memory")
    items = load()
    old = next((m for m in items if similar(m["text"], text) >= 0.8), None)
    if old is not None:
        before = dict(old)
        old.update(text=text, t=time.time(), source=source or old.get("source", ""))
        save(items)
        return old, before
    m = {"id": "m" + uuid.uuid4().hex[:6], "text": text, "kind": kind if kind in KINDS else "other", "t": time.time(),
         "source": source, "by": by, "pinned": False, "off": False, "used": 0}
    items.append(m)
    save(items)
    return m, None


def update(mid: str, **changes) -> dict | None:
    items = load()
    m = next((x for x in items if x["id"] == mid), None)
    if m is None:
        return None
    if "text" in changes:
        changes["text"] = " ".join(str(changes["text"]).split())[:MAX_ONE]
    m.update(changes)
    save(items)
    return m


def delete(mid: str) -> dict | None:
    items = load()
    m = next((x for x in items if x["id"] == mid), None)
    if m is not None:
        save([x for x in items if x["id"] != mid])
    return m


def restore(m: dict) -> None:
    """Undo a delete (or put an older version back)."""
    items = [x for x in load() if x["id"] != m["id"]]
    items.append(m)
    save(sorted(items, key=lambda x: x["t"]))


def find(query: str) -> list[dict]:
    q = query.lower().strip()
    items = load()
    if not q:
        return items
    words = _norm(q)
    return [m for m in items if q in m["text"].lower() or (words and words <= _norm(m["text"]))]


def chosen(request: str = "") -> list[dict]:
    """The memories to give the model: pinned ones first, then the ones that match the request, then the newest,
    up to BUDGET characters. Switched-off memories are never given."""
    on = [m for m in load() if not m.get("off")]
    words = _norm(request)

    def score(m):
        return (m.get("pinned", False), len(words & _norm(m["text"])), m["t"])
    out, size = [], 0
    for m in sorted(on, key=score, reverse=True):
        if size + len(m["text"]) > BUDGET:
            continue
        out.append(m)
        size += len(m["text"]) + 8
    return out


def block(request: str = "", mark: bool = True) -> tuple[str, list[str]]:
    """The memories as text for the system prompt, and their ids."""
    picked = chosen(request)
    if not picked:
        return "", []
    if mark:
        used([m["id"] for m in picked])
    lines = "\n".join(f"- [{m['id']}] {m['text']}" for m in picked)
    return ("What you remember about the user from earlier chats (saved memories; use them when they help, do not "
            "recite them, and say so if one seems out of date):\n" + lines), [m["id"] for m in picked]


def used(ids: list[str]) -> None:
    """Count that these memories were given to the model (shown in Manage memory)."""
    ids = set(ids)
    items = load()
    for m in items:
        if m["id"] in ids:
            m["used"] = m.get("used", 0) + 1
            m["last_used"] = time.time()
    save(items)


def export(path: Path) -> None:
    lines = ["# What the AI remembers", ""]
    for k, title in KINDS.items():
        ms = [m for m in load() if m.get("kind") == k]
        if ms:
            lines += [f"## {title}", ""] + [f"- {m['text']}" + (" (pinned)" if m.get("pinned") else "") +
                                             (" (switched off)" if m.get("off") else "") for m in ms] + [""]
    path.write_text("\n".join(lines))
