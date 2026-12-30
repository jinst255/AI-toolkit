"""Prompt-cache check: how much of each request the model server could reuse from the last one.

A step that reuses its conversation starts in ~1 s; one that has to read it all again (a "miss") takes
20-40 s for a 30K-token conversation on an RTX 2070. Misses are expected after condensing earlier steps or
when another chat used the model in between; anywhere else they mean something in the prompt changes from
step to step (that is a bug: it makes every task 2-4x slower).

Strata reports it in its engine log ("prompt N tokens = R reused + X read in T ms"); llama.cpp sends
"timings" (cache_n, prompt_n, prompt_ms) with the last streamed chunk."""
from __future__ import annotations

import re
from pathlib import Path

from .. import DATA

LINE = re.compile(r"prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms")


def strata_log() -> Path | None:
    logs = sorted((DATA / "home" / ".local" / "state" / "strata" / "launch").glob("*.engine.log"),
                  key=lambda p: p.stat().st_mtime)
    return logs[-1] if logs else None


class CacheWatch:
    """Call mark() before a request and read() after it: {"prompt", "reused", "read", "ms"} or None."""

    def __init__(self) -> None:
        self.path: Path | None = None
        self.pos = 0

    def mark(self) -> None:
        self.path = strata_log()
        try:
            self.pos = self.path.stat().st_size if self.path else 0
        except OSError:
            self.pos = 0

    def read(self, timings: dict | None = None) -> dict | None:
        if timings and "prompt_n" in timings:          # llama.cpp
            n, cached = int(timings.get("prompt_n") or 0), int(timings.get("cache_n") or 0)
            return {"prompt": n + cached, "reused": cached, "read": n, "ms": int(timings.get("prompt_ms") or 0)}
        if not self.path:
            return None
        try:
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                new = f.read(200_000).decode(errors="replace")
        except OSError:
            return None
        hits = LINE.findall(new)
        if not hits:
            return None
        p, r, x, ms = (int(v) for v in hits[-1])
        return {"prompt": p, "reused": r, "read": x, "ms": ms}


    def kv_full(self) -> int | None:
        """After a reply broke off: did the engine run out of graphics memory for the conversation ("the K/V
        cannot grow")? Returns the most it held (tokens), or None. Strata on an 8 GB card restarts itself then;
        it happened at 57-65K tokens of a 131K context (19 Dec 2026)."""
        if not self.path:
            return None
        try:
            with open(self.path, "rb") as f:
                f.seek(self.pos)
                new = f.read(2_000_000).decode(errors="replace")
        except OSError:
            return None
        if "K/V cannot grow" not in new and "K/V could not grow" not in new:
            return None
        grown = re.findall(r"K/V grown to (\d+) cells", new)
        prompts = LINE.findall(new)
        return int(grown[-1]) if grown else (int(prompts[-1][0]) if prompts else 0)


def is_miss(c: dict) -> bool:
    """A miss worth a note: most of a long prompt read again."""
    return c["prompt"] > 6000 and c["read"] > 0.5 * c["prompt"]


def summary(stats: dict) -> str:
    """'Prompt cache: 94% reused (2 misses, 61 s re-reading)' from a task's stats."""
    tot, re_ = stats.get("cache_prompt", 0), stats.get("cache_reused", 0)
    if not tot:
        return ""
    misses = stats.get("cache_misses", 0)
    return (f"Prompt cache: {re_ / tot:.0%} reused" +
            (f" ({misses} miss{'es' * (misses != 1)}, {stats.get('cache_miss_s', 0):.0f} s re-reading)" if misses else ""))
