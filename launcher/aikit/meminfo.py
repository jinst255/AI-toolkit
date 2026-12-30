"""Who uses the graphics memory and the RAM: each part of the kit (the chat model, ComfyUI, the voices, the
browser, search, this window), the other programs on the computer, and the rest.

VRAM comes from nvidia-smi (per program on each card); what no program owns (the desktop's own drawing,
driver reserves) is shown as "Desktop and driver". RAM is each kit program's PSS (its share of the memory it
uses, so shared memory such as a model's weights is not counted twice); other programs by their resident size."""
from __future__ import annotations

import os
import subprocess

from . import DATA, KIT, PORTS
from .hw import psutil

KIT_NAMES = {"llm": "Chat model", "comfy": "Media engine (no model yet)", "comfy-image": "Pictures", "comfy-video": "Video", "comfy-music": "Music", "speech": "Voices (speech)",
             "browser": "Browser agent", "searxng": "Search (SearXNG)", "opencode": "OpenCode", "launcher": "This window",
             "reader": "Research reader", "pages": "Page reader (research)"}
COLOURS = {"llm": "#8b5cf6", "comfy": "#94a3b8", "comfy-image": "#d13c86", "comfy-video": "#8447d6", "comfy-music": "#d9552b", "speech": "#f59e0b", "browser": "#06b6d4", "searxng": "#10b981",
           "opencode": "#3b82f6", "launcher": "#64748b", "reader": "#a855f7", "pages": "#14b8a6", "other": "#94a3b8", "rest": "#cbd5e1"}


def media_key(port: int) -> str:
    """One program (ComfyUI) makes the pictures, the videos and the music, one model at a time: named by the model it holds."""
    from . import comfy
    kind = comfy.HOLDS.get(port, "")
    return f"comfy-{kind}" if kind else "comfy"


def kit_pids(rt) -> dict[int, str]:
    """Each process of the kit (and every child of it) -> its part's key."""
    out: dict[int, str] = {}

    def add(pid: int, key: str) -> None:
        try:
            q = psutil.Process(pid)
            out[pid] = key
            for ch in q.children(recursive=True):
                out.setdefault(ch.pid, key)
        except psutil.Error:
            pass
    if rt is not None:
        for pid in rt.llm.pids():
            add(pid, "llm")
        for name, p in list(rt.procs.items()):
            if p.poll() is None:
                key = media_key(PORTS.get(name, 0)) if name.startswith("comfy") else name
                add(p.pid, key if key in KIT_NAMES else "other")
    me = os.getpid()
    out[me] = "launcher"
    try:
        for ch in psutil.Process(me).children(recursive=True):
            out.setdefault(ch.pid, "launcher")
    except psutil.Error:
        pass
    return out


PATTERNS = [("strata", "llm"), ("llama-server", "llm"), ("ComfyUI/main.py", "comfy"), ("tools/speech/server.py", "speech"),
            ("kit_browser.py", "browser"), ("page_reader.py", "pages"), ("searx", "searxng"), ("opencode", "opencode"), ("aikit", "launcher")]


def by_path(pid: int) -> str | None:
    """A kit program found by what it runs (also one another launcher window started)."""
    try:
        q = psutil.Process(pid)
        line = " ".join(q.cmdline()) or q.exe()
    except psutil.Error:
        return None
    line = line.replace("\\", "/")
    if KIT.as_posix() not in line and DATA.as_posix() not in line and "strata" not in line:
        return None
    return next((key for pat, key in PATTERNS if pat in line), None)


def _proc_name(pid: int) -> str:
    try:
        q = psutil.Process(pid)
        name, cmd = q.name(), q.cmdline()
        if name.startswith("python") and len(cmd) > 1:
            name = cmd[2] if cmd[1] == "-m" and len(cmd) > 2 else os.path.basename(cmd[1]) or name
        return name
    except psutil.Error:
        return f"pid {pid}"


def vram(rt, index: int, used_gb: float, total_gb: float) -> list[tuple[str, str, float]]:
    """[(label, colour, GB)] for card `index`, largest first; the last row is what no listed program owns."""
    try:
        uuids = dict(line.split(", ") for line in subprocess.run(
            ["nvidia-smi", "--query-gpu=uuid,index", "--format=csv,noheader"], capture_output=True, text=True,
            timeout=5).stdout.strip().splitlines())
        apps = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,gpu_uuid,used_memory", "--format=csv,noheader,nounits"],
                              capture_output=True, text=True, timeout=5).stdout.strip().splitlines()
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    owners = kit_pids(rt)
    parts: dict[str, list] = {}
    for line in apps:
        try:
            pid, uuid, mib = [x.strip() for x in line.split(",")]
            if int(uuids.get(uuid, -1)) != index:
                continue
            gb = int(mib) / 1024
        except ValueError:
            continue
        key = owners.get(int(pid)) or by_path(int(pid))
        label = KIT_NAMES[key] if key in KIT_NAMES else _proc_name(int(pid))
        colour = COLOURS.get(key or "other", COLOURS["other"])
        parts.setdefault(label, [label, colour, 0.0])[2] += gb
    rows = sorted((tuple(v) for v in parts.values()), key=lambda r: -r[2])
    rest = used_gb - sum(r[2] for r in rows)
    if rest > 0.05:
        rows.append(("Desktop and driver", COLOURS["rest"], rest))
    return rows


def ram(rt) -> list[tuple[str, str, float]]:
    """[(label, colour, GB)]: the kit's parts, then the biggest other programs, then the rest of what is used."""
    owners = kit_pids(rt)
    kit: dict[str, float] = {}
    for pid, key in owners.items():
        try:
            m = psutil.Process(pid).memory_full_info()
            kit[key] = kit.get(key, 0.0) + getattr(m, "pss", m.rss) / 2**30
        except psutil.Error:
            continue
    others: dict[str, float] = {}
    for q in psutil.process_iter(["pid", "name", "memory_info"]):
        if q.info["pid"] in owners or not q.info.get("memory_info"):
            continue
        key = by_path(q.info["pid"])
        if key:                                     # a kit program this window did not start
            try:
                m = q.memory_full_info()
                kit[key] = kit.get(key, 0.0) + getattr(m, "pss", m.rss) / 2**30
                continue
            except psutil.Error:
                pass
        name = q.info["name"] or "?"
        others[name] = others.get(name, 0.0) + q.info["memory_info"].rss / 2**30
    vm = psutil.virtual_memory()
    used = (vm.total - vm.available) / 2**30
    rows = [(KIT_NAMES.get(k, k), COLOURS.get(k, COLOURS["other"]), gb) for k, gb in kit.items() if gb >= 0.01]
    rows.sort(key=lambda r: -r[2])
    big = sorted(others.items(), key=lambda kv: -kv[1])[:4]
    rows += [(f"{n} (not the kit)", COLOURS["other"], gb) for n, gb in big if gb >= 0.15]
    rest = used - sum(r[2] for r in rows)
    if rest > 0.05:
        rows.append(("Other programs and the system", COLOURS["rest"], rest))
    return rows
