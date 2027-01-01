"""Persistent memory: short facts the AI keeps between chats (who the user is, what they like, how they want things
done, project details). Saved in home/memory/memories.json, all on this computer.

Controls: memory as a whole on or off; whether the AI may save memories by itself (each one is shown in the
chat with Undo) or only when asked; per chat "Don't use memory in this chat"; a manager to read, edit, pin,
switch off, delete, add, search, import, export and clear. A task reads the memories once when it starts (a memory saved
during it is not added to its instructions: that would make the model re-read the whole conversation)."""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path

from . import DATA

DIR = DATA / "home" / "memory"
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


# ---------------------------------------------------------------- moving memories between AIs
# Claude, ChatGPT and Gemini have no file format in common: memory moves as text. You ask one AI to write out what it remembers, in
# categories with one "[date] - memory" per line, and paste that into the other. Claude's own export is a ZIP of Markdown files.
TITLES = {"how": "Instructions", "about": "Personal details", "project": "Projects and goals", "likes": "Preferences", "other": "Other"}
QUESTION = """I want to take what you remember about me to another assistant. Please write out all of it: every saved memory, and what you \
learned about me from our earlier chats.

Put everything in one code block, under these headings, in this order:
## Instructions (how I want you to answer: tone, format, things to always or never do)
## Personal details (name, place, work, family, interests)
## Projects and goals
## Tools (programs, languages and devices I use)
## Preferences (what I like, and corrections I gave you)
## Other

One line for each memory: [YYYY-MM-DD] - the memory. Write [unknown] when you have no date. Use my own words where you can. Do not \
summarise, merge or leave anything out. After the code block, say whether that was everything."""
HEADS = [("how", r"instruction|how to (work|respond|answer)|respon[sd]|behaviou?r|rules"), ("project", r"project|goal|topic|current work|on your mind|top of mind"),
         ("likes", r"prefer|likes|style|correction"), ("about", r"personal|about|detail|background|context|tool|language|framework|profile|work\b"), ("other", r"other|misc")]
ENTRY = re.compile(r"^\s*(?:[-*•]\s+|\d+[.)]\s+)?(?:\[([^\]\n]{1,40})\]\s*(?:[-–—:]\s*)?)?(.*)$")
MAX_FILE, MAX_ITEMS = 5_000_000, 1000


def _kind_of(title: str) -> str:
    return next((k for k, pat in HEADS if re.search(pat, title.lower())), "other")


def _when(s: str) -> float | None:
    m = re.search(r"\d{4}-\d\d-\d\d", s or "")
    try:
        return time.mktime(time.strptime(m[0], "%Y-%m-%d")) if m else None
    except (ValueError, OverflowError):
        return None


def _pieces(text: str) -> list[str]:
    """A long paragraph as several memories, cut between sentences."""
    out = [""]
    for part in re.split(r"(?<=[.!?])\s+", text):
        if out[-1] and len(out[-1]) + len(part) + 1 > MAX_ONE:
            out.append("")
        out[-1] = (out[-1] + " " + part).strip()
    return [x[:MAX_ONE] for x in out if x]


def read_text(text: str, kind: str = "other") -> list[dict]:
    """The memories in what another AI wrote (or in the kit's own export): [{text, kind, t, pinned, off}]. Nothing is saved."""
    text = text.replace("\r\n", "\n").lstrip("\ufeff")
    if text.lstrip()[:1] in "[{":
        try:
            return _from_json(json.loads(text), kind)
        except ValueError:
            pass                                      # ("[2026-01-02] - ..." starts like that too)
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)                  # a Markdown file's header
    blocks = [b for b in re.findall(r"^\s*```[^\n]*\n(.*?)(?:^\s*```|\Z)", text, flags=re.S | re.M) if b.strip()]
    if blocks:                                        # what stands around the code block is talk ("Here is everything…")
        text = "\n\n".join(blocks)
    out: list[dict] = []
    fresh = True                                      # the next plain line starts a new paragraph
    for raw in text.split("\n"):
        line = raw.strip()
        if not line or line.startswith("```") or re.fullmatch(r"[-*_=]{3,}", line):
            fresh = True
            continue
        bare = re.sub(r"\*\*|__", "", line)
        head = re.fullmatch(r"#{1,6}\s+(.+)", bare) or (re.fullmatch(r"(?:\d+[.)]\s*)?([^\[\]]{2,60}?):?", bare)
                                                         if (line.startswith("**") and line.rstrip(":").endswith("**")) or
                                                         (bare.endswith(":") and not line.startswith(("-", "*", "•"))) else None)
        if head:
            kind, fresh = _kind_of(head[1]), True
            continue
        listed = re.match(r"([-*•]|\d+[.)])\s|\[", line)
        date, words = ENTRY.match(bare).groups()
        if date and not (_when(date) or re.search(r"date|unknown|n/?a|none|no ", date.lower())):
            date, words = None, f"[{date}] {words}"      # brackets that belong to the memory
        words = words.strip()
        flags = {"pinned": False, "off": False}
        for word, key in ((" (switched off)", "off"), (" (pinned)", "pinned")):
            if words.endswith(word):
                words, flags[key] = words[:-len(word)], True
        if not words or words.lower().strip(".()") in ("none", "n/a", "nothing", "nothing stored"):
            continue
        if not listed and not fresh and out:          # a line that goes on
            out[-1]["text"] += " " + words
        else:
            out.append({"text": words, "kind": kind, "t": _when(date or ""), **flags})
        fresh = False
    out = [{**m, "text": p} for m in out for p in _pieces(" ".join(m["text"].split()))]
    seen: set[str] = set()
    return [m for m in out if not (m["text"].lower() in seen or seen.add(m["text"].lower()))][:MAX_ITEMS]


def _from_json(data, kind: str = "other", inside: bool = True) -> list[dict]:
    """The kit's memories.json, a list of texts, or a provider's file with memories somewhere in it."""
    if isinstance(data, str):
        return read_text(data, kind) if inside and data.strip()[:1] not in ("[", "{") else []
    if isinstance(data, list):
        return [m for x in data[:MAX_ITEMS] for m in _from_json(x, kind, inside)][:MAX_ITEMS]
    if not isinstance(data, dict):
        return []
    text = next((data[k] for k in ("text", "memory", "content", "value") if isinstance(data.get(k), str)), None)
    if text is not None and inside:
        k = data.get("kind") if data.get("kind") in KINDS else _kind_of(str(data.get("category") or data.get("type") or "")) if "category" in data or "type" in data else kind
        t = data.get("t")
        t = float(t) if isinstance(t, (int, float)) else _when(str(data.get("date") or data.get("created_at") or data.get("updated_at") or ""))
        return [{**m, "t": m["t"] or t, "pinned": data.get("pinned") is True, "off": data.get("off") is True} for m in read_text(text, k)]
    return [m for key, v in data.items() if isinstance(v, (dict, list, str)) for m in _from_json(v, kind, "memor" in key.lower() or (inside and not isinstance(v, str)))]


def read_file(path: Path) -> list[dict]:
    """A .md, .txt or .json file, or a ZIP of them (Claude's export). ValueError says in plain words what is wrong."""
    path = Path(path)
    if path.suffix.lower() != ".zip":
        if path.stat().st_size > MAX_FILE:
            raise ValueError("This file is too big for a list of memories.")
        return read_text(path.read_text(errors="replace"))
    import zipfile
    out: list[dict] = []
    try:
        with zipfile.ZipFile(path) as z:
            left = MAX_FILE
            for info in sorted(z.infolist(), key=lambda i: i.filename):
                name = info.filename.lower()
                if info.is_dir() or "__macosx" in name or not (name.endswith((".md", ".txt")) or (name.endswith(".json") and "memor" in name)):
                    continue
                with z.open(info) as f:               # (never more than it may be, whatever the ZIP says about itself)
                    data = f.read(left + 1)
                left -= len(data)
                if left < 0:
                    raise ValueError("The files in this ZIP are too big for a list of memories.")
                out += read_text(data.decode(errors="replace"), _kind_of(Path(name).stem))
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError) as e:
        raise ValueError(f"This ZIP cannot be read: {e}") from None
    if not out:
        raise ValueError("There are no saved memories in this ZIP (chats alone are not memories). Ask the other AI for them instead: step 1.")
    return out[:MAX_ITEMS]


def known(text: str, items: list[dict] | None = None) -> bool:
    return any(similar(m["text"], text) >= 0.8 for m in (load() if items is None else items))


def take_in(found: list[dict], source: str = "another AI") -> list[str]:
    """Save the memories the user ticked, each as its own; their ids (for Undo)."""
    items, ids = load(), []
    for m in found:
        new = {"id": "m" + uuid.uuid4().hex[:6], "text": " ".join(m["text"].split())[:MAX_ONE], "kind": m["kind"] if m["kind"] in KINDS else "other",
               "t": m.get("t") or time.time(), "source": source, "by": "import", "pinned": bool(m.get("pinned")), "off": bool(m.get("off")), "used": 0}
        items.append(new)
        ids.append(new["id"])
    save(items)
    return ids


def as_text(everything: bool = True) -> str:
    """All memories in the layout the other AIs ask for. everything=False: without the switched-off ones and the marks only the kit knows."""
    items = [m for m in load() if everything or not m.get("off")]
    lines: list[str] = []
    for k, title in TITLES.items():
        ms = [m for m in items if (m.get("kind") if m.get("kind") in TITLES else "other") == k]
        if ms:
            lines += [f"## {title}", ""]
            for m in ms:
                marks = (" (pinned)" if m.get("pinned") else "") + (" (switched off)" if m.get("off") else "") if everything else ""
                lines.append(f"[{time.strftime('%Y-%m-%d', time.localtime(m['t']))}] - {m['text']}{marks}")
            lines.append("")
    return "\n".join(lines)


def export(path: Path) -> None:
    path.write_text(as_text())
