"""What fills the model's memory (context): the request split into parts, measured in characters and scaled
to the exact token count the server reports, so the parts add up to the real total."""
from __future__ import annotations

import json
import re

PARTS = [  # (key, label, colour) in the order they are shown
    ("system", "Instructions to the model", "#8b5cf6"),
    ("tools", "Tool descriptions", "#06b6d4"),
    ("user", "Your messages", "#3b82f6"),
    ("files", "Attached files and chips", "#22c55e"),
    ("notes", "Condensed earlier steps", "#a3a3a3"),
    ("reply", "The model's replies", "#f59e0b"),
    ("calls", "Tool calls", "#ec4899"),
    ("results", "Tool results (incl. web pages read)", "#ef4444"),
]
FILE_BLOCK = re.compile(r"\n\n(--- [^\n]+ ---\n```.*?```|\[What my message refers to\].*?)(?=\n\n--- |\Z)", re.S)


def _text(c) -> str:
    if isinstance(c, str):
        return c
    if isinstance(c, list):            # content parts
        return "".join(p.get("text", "") for p in c if isinstance(p, dict))
    return ""


def measure(messages: list[dict], tools: list | None = None) -> dict[str, int]:
    """Characters per part of one request."""
    n = {k: 0 for k, *_ in PARTS}
    n["tools"] = len(json.dumps(tools)) if tools else 0
    for m in messages:
        role, text = m.get("role"), _text(m.get("content"))
        if role == "system":
            n["system"] += len(text)
        elif role == "user":
            if text.startswith("[Notes on the earlier part"):
                n["notes"] += len(text)
                continue
            if text.startswith("[About this conversation"):       # (the app's part of the first message)
                about, _, text = text.partition("[The user's message]\n")
                n["system"] += len(about) + 21
            files = sum(len(b) for b in FILE_BLOCK.findall(text))
            n["files"] += files
            n["user"] += len(text) - files
        elif role == "assistant":
            n["reply"] += len(text)
            for c in m.get("tool_calls") or []:
                f = c.get("function", {})
                n["calls"] += len(f.get("name", "")) + len(str(f.get("arguments", "")))
        elif role == "tool":
            n["results"] += len(text)
    return n


def breakdown(chars: dict[str, int], total_tokens: int, reply_tokens: int = 0) -> list[tuple[str, str, str, int]]:
    """[(key, label, colour, tokens)] for the parts present; the prompt part is scaled to the exact count."""
    prompt = max(0, total_tokens - reply_tokens)
    all_chars = sum(chars.values()) or 1
    out = []
    for key, label, colour in PARTS:
        t = round(chars.get(key, 0) / all_chars * prompt)
        if key == "reply":
            t += reply_tokens            # what it wrote just now is in its memory too
        if t > 0:
            out.append((key, label, colour, t))
    return out
