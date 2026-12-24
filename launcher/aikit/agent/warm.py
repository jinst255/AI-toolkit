"""The start of every request is the same: the instructions and the tool descriptions, about 9,000 tokens. With a graphics card reading them takes seconds,
on a processor minutes. So the model's state right after them is kept in a file (llama.cpp's slot files) and put back: when the model loads, at the start of
each job, and after older steps were condensed. Whatever differs from job to job stands after it, in the first message (see AgentLoop._about)."""
from __future__ import annotations

import hashlib
import json
import shutil
import threading
import urllib.request

from ..engines import slot_dir

KEEP = 3                     # files (one per model and set of tools)
_lock = threading.Lock()     # the window prepares it after loading; a job started meanwhile waits for that instead of reading twice


def _post(port: int, path: str, body: dict, timeout: float = 60) -> dict:
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=timeout) as f:
        return json.load(f)


def start_tokens(port: int, system: str, tools: list, thinking: bool = False) -> list[int]:
    """What every request with these instructions and tools begins with."""
    def tokens(first: str) -> list[int]:
        text = _post(port, "/apply-template", {"messages": [{"role": "system", "content": system}, {"role": "user", "content": first}], "tools": tools,
                                               "chat_template_kwargs": {"enable_thinking": thinking}})["prompt"]
        return _post(port, "/tokenize", {"content": text, "add_special": True, "parse_special": True})["tokens"]
    a, b = tokens("About"), tokens("[9]")
    n = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), 0)
    return a[:max(0, n - 2)]            # (two less: a word may join the line break before it)


def use(rt, system: str, tools: list, say=lambda s: None, thinking: bool = False) -> bool:
    """Put the state after the instructions and tools back into the model, or read them once and keep it. False: this engine cannot, or not worth it."""
    c = rt.llm.choice
    if not c or c.engine != "llama.cpp" or not tools:
        return False
    first = "Reading the instructions for the first time with this model (some minutes without a graphics card; they are kept for next time)…"
    if _lock.locked() and not c.gpus:
        say(first)
    with _lock:
        try:
            start = start_tokens(c.port, system, tools, thinking)
            if len(start) < 3000 or len(start) > c.context * 0.7:
                return False
            key = hashlib.sha256(json.dumps([start, c.variant.get("gguf"), c.variant["id"]]).encode()).hexdigest()[:20]
            f = slot_dir() / f"start-{key}.bin"
            if f.exists():
                if rt.llm.slot("restore", f.name):
                    f.touch()
                    return True
                f.unlink(missing_ok=True)               # (another version of llama.cpp wrote it)
            if not c.gpus:
                say(first)
            _post(c.port, "/completion", {"prompt": start, "n_predict": 0, "cache_prompt": True}, 3600)
            if shutil.disk_usage(slot_dir()).free > 4 * 2**30:
                if not rt.llm.slot("save", f.name):
                    f.unlink(missing_ok=True)
                for old in sorted(slot_dir().glob("start-*.bin"), key=lambda p: -p.stat().st_mtime)[KEEP:]:
                    old.unlink(missing_ok=True)
            return True
        except Exception:  # noqa: BLE001 - only a help: without it the model reads everything itself
            return False
