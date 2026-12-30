"""Skills: ready-made know-how for jobs that come up often, in the open SKILL.md format other AI tools use too
(a folder with SKILL.md: a short header with name and description, then the instructions; other files in the
folder are examples or templates it may point to).

The kit's own skills are in skills/ (on the USB); the user's own, and ones the Agent saved for them, in home/skills.
The Agent sees each skill's name and one-line description and reads the whole skill when a job fits it (tool
use_skill). Typing /name in the chat uses that skill on purpose. Skills can be switched off in Manage skills."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from . import DATA, KIT

BUILTIN = KIT / "skills"
MINE = DATA / "home" / "skills"
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")


def _parse(md: str) -> tuple[dict, str]:
    head, body = {}, md
    if md.startswith("---"):
        end = md.find("\n---", 3)
        if end > 0:
            for line in md[3:end].strip().splitlines():
                k, _, v = line.partition(":")
                if v:
                    head[k.strip()] = v.strip().strip("\"'")
            body = md[end + 4:].lstrip("\n")
    return head, body


def all_skills(state: dict | None = None) -> list[dict]:
    """[{name, description, path, builtin, on}], the user's own first (one of theirs with a kit skill's name wins)."""
    off = set((state or {}).get("skills.off", []))
    out, seen = [], set()
    for root, builtin in ((MINE, False), (BUILTIN, True)):
        if not root.is_dir():
            continue
        for f in sorted(root.glob("*/SKILL.md")):
            try:
                head, body = _parse(f.read_text())
            except OSError:
                continue
            name = head.get("name") or f.parent.name
            if name in seen:
                continue
            seen.add(name)
            out.append({"name": name, "description": head.get("description", body.strip().split("\n")[0][:200]),
                        "path": f, "builtin": builtin, "on": name not in off, "think": head.get("think", "").strip().lower() == "yes"})
    return out


def get(name: str, state: dict | None = None) -> dict | None:
    name = name.strip().lstrip("/").lower()
    return next((s for s in all_skills(state) if s["name"] == name), None)


def body(s: dict) -> str:
    """The instructions, plus the other files in the skill's folder (to read when they are needed)."""
    _head, text = _parse(s["path"].read_text())
    extra = [p for p in sorted(s["path"].parent.rglob("*")) if p.is_file() and p.name != "SKILL.md"]
    if extra:
        text += "\n\nFiles that come with this skill (read them with read_file when needed):\n" + "\n".join(
            f"- {p}" for p in extra[:30])
    return text


def renames(names: list[str], text: str, most: int = 12) -> str:
    """The rows of these skills' tables (| old | new |) whose old name stands in this text: the right hint at the moment it is needed."""
    rows = []
    for n in names:
        s = get(n)
        for old, new in re.findall(r"^\s*\|(.+?)\|(.+)\|\s*$", body(s) if s else "", re.M):
            found = {w for code in re.findall(r"`([^`]+)`", old) for w in re.findall(r"[A-Za-z_]\w{4,}", code)}
            # names that only the new side explains ("it was called from_timer before 6.16")
            found |= {w for code in re.findall(r"(?:was called|until|formerly) `([^`]+)`", new) for w in re.findall(r"[A-Za-z_]\w{4,}", code)}
            if any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text) for w in found):
                rows.append(f"- {old.strip()} → {new.strip()}")
    return "\n".join(rows[:most])


def listing(state: dict | None = None) -> str:
    """For the system prompt: the switched-on skills, one line each."""
    on = [s for s in all_skills(state) if s["on"]]
    if not on:
        return ""
    return ("Skills (ready-made know-how; when a job fits one, call use_skill with its name first and follow it):\n"
            + "\n".join(f"- {s['name']}: {s['description']}" for s in on))


def question(request: str, state: dict | None = None) -> list[dict]:
    """Which skill was made for this job? Asked in a few words before the work starts: a model busy with a job rarely looks at the list."""
    on = [s for s in all_skills(state) if s["on"]]
    if not on:
        return []
    return [{"role": "user", "content": "Skills:\n" + "\n".join(f"- {s['name']}: {s['description']}" for s in on) + "\n- none: no skill is made for this job\n\n"
             f"Job:\n\"\"\"\n{request.strip()[:3000]}\n\"\"\"\n\nWhich one skill was made for a job like this? A skill on a loosely related subject does not count: "
             "then it is none. Reply with only its name."}]


def answer(reply: str, state: dict | None = None) -> str:
    """The skill's name in the reply, or ""."""
    said = reply.strip().strip("`*\"'. ").lower()
    return next((s["name"] for s in all_skills(state) if s["on"] and s["name"] == said), "")


def save(name: str, description: str, instructions: str) -> Path:
    """Write (or replace) one of the user's own skills."""
    name = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:40]
    if not NAME.match(name):
        raise ValueError("a skill name is 2-40 letters, digits or dashes")
    d = MINE / name
    d.mkdir(parents=True, exist_ok=True)
    desc = " ".join(description.split())[:300]
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\n---\n\n{instructions.strip()}\n")
    return d / "SKILL.md"


def delete(name: str) -> bool:
    d = MINE / name
    if (d / "SKILL.md").is_file():
        shutil.rmtree(d)
        return True
    return False


TEMPLATE = """---
name: {name}
description: One line: what this skill is for, and when to use it.
---

# {title}

Steps the AI should follow, in order. Be concrete:

1. …
2. …

What a good result looks like:
- …
"""
