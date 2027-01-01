"""Will a choice fit on the chosen graphics cards / RAM, how fast, how many GB each option costs,
and which build of a model is the best this PC can run.

Measured numbers live in catalog/measured.json (they came with the kit): chat memory per 1K words, and
calibration runs (speed, graphics memory, RAM). Speeds for other PCs are scaled from those runs by the
memory speeds of the PC in front of us, and labelled as estimates. "Benchmark this PC" (bench.py) writes
this PC's own numbers to home/measured.json; they come first.
"""
from __future__ import annotations

import itertools
import json
from dataclasses import dataclass

from . import DATA, KIT
from .hw import Machine

MEASURED = KIT / "catalog" / "measured.json"
LOCAL = DATA / "home" / "measured.json"      # this PC's own numbers, from its benchmark
GPU_OVERHEAD_GB = 0.6     # CUDA context + scratch, per card
RAM_HEADROOM_GB = 3.0     # leave this much RAM for the desktop (less on small PCs: see headroom())


def headroom(machine) -> float:
    """RAM kept free for the desktop and other programs: 3 GB, or 15 % of the RAM on smaller PCs (1.2 GB on
    an 8 GB PC, where a fixed 3 GB would leave room for no model at all)."""
    return min(RAM_HEADROOM_GB, max(1.0, 0.15 * (machine.ram_total_gb or 0)))
SLOW_TPS = 2.0            # below this a choice is flagged "slow"
GOOD_TPS = 6.0            # the recommendation must reach this
DISK_GBPS = 1.5           # Strata can read what fits nowhere else from the drive (an SSD)
STRATA_MIN_VRAM = 5.4     # "every pack starts on a 6 GB card"
STRATA_RESERVE = 1.2      # prompt buffers + driver slack Strata needs beside a build's always-on weights
                          # (measured: Ultra, 4.8 GB always on, starts on an 8 GB RTX 2070 only with 1.2 GB kept free)
STRATA_CACHE = 0.6        # the smallest expert cache it starts with (its log: 257 slots, 598 MiB)
NEAR_QUALITY = 1.0        # a build at most this much better is not worth being...
WORTH_SLOWER = 1.5        # ...this many times slower (Ultra vs Balanced on an 8 GB card: +0.8 points, 2.2x slower)
# Each word reads only a few rows of the word table, so only part of it stays in RAM and the rest can
# come from the drive without slowing words down. Measured: Balanced on the RTX 2070 used 22.1 GB of RAM
# = 16.1 GB of pack + 6.0 GB of the 11.5 GB table.
TABLE_RESIDENT = 0.52


_cache: dict = {}


def _read(f) -> dict:
    """A JSON file, read again only when it changed (asked for many times a second)."""
    try:
        at = f.stat().st_mtime_ns
        if _cache.get(f, (0,))[0] != at:
            _cache[f] = (at, json.loads(f.read_text()))
        return _cache[f][1]
    except (OSError, json.JSONDecodeError):
        return {}


def measured() -> dict:
    d, mine = _read(MEASURED), _read(LOCAL)
    if not mine or mine.get("key") != _this_pc():     # never benchmarked, or the hardware has changed since
        return d
    return {**d, "llm_runs": mine.get("llm_runs", []) + d.get("llm_runs", []),
            "media": {**d.get("media", {}), **mine.get("media", {})}}


_pc = ""


def _this_pc() -> str:
    global _pc
    if not _pc:
        from . import hw
        from .bench import machine_key
        _pc = machine_key(hw.machine())
    return _pc


def kv_gb(model_id: str, context: int) -> tuple[float, bool]:
    """Chat memory (KV cache) in GB for a context size, and whether it was measured."""
    m = measured().get("kv_gb_per_1k", {})
    if model_id in m:
        return m[model_id] * context / 1024, True
    if model_id.startswith("custom-"):        # a model you added: from its file's header (an estimate)
        from .custom_models import load
        mm = next((x for x in load()["llms"] if x["id"] == model_id), {})
        if mm.get("kv_bytes_per_token"):
            return mm["kv_bytes_per_token"] * context / 2**30, False
    per_tok = {"qwen4-35b": 10560, "gemma4-26b": 20000, "qwen3.8-27b": 34816,
               "gemma4-small": 12000}.get(model_id, 40000)
    return per_tok * context / 2**30, False


CONTEXTS = [(32768, "32K"), (65536, "64K"), (131072, "128K"), (262144, "256K"), (524288, "512K"), (1048576, "1M")]
STRATA_CONTEXT = 262144    # above this Strata stretches the model ("rope scaling, experimental"); llama.cpp runs Qwen4 as it was trained


def context_max(model: dict, variant: dict | None = None) -> int:
    """The most tokens a model was trained to read at once (128K when nobody says)."""
    return (variant or {}).get("context_max") or model.get("context_max") or max((v.get("context_max", 0) for v in model.get("variants", [])), default=0) or 131072


def contexts(model: dict) -> list[tuple[int, str]]:
    """The memory sizes to offer for a model: up to what it was trained for."""
    most = context_max(model)
    return [c for c in CONTEXTS if c[0] <= most] or [(most, f"{most // 1024}K")]


def context_for(model: dict, want: int) -> int:
    """The size to use when `want` was chosen, maybe for another model: the same, or the most this one can read."""
    sizes = [n for n, _ in contexts(model)]
    return max((n for n in sizes if n <= want), default=sizes[0])


def quality(v: dict) -> float:
    return v.get("quality") or v.get("rank_quality") or 0.0


@dataclass
class Fit:
    level: str          # "gpu", "split", "slow", "no"
    text: str           # the badge text
    detail: str         # one line under it
    gpu_gb: float = 0.0
    ram_gb: float = 0.0
    est_tps: float | None = None
    cpu_moe_layers: int = 0
    measured: bool = False

    @property
    def usable(self) -> bool:
        return self.level in ("gpu", "split") and (self.est_tps is None or self.est_tps >= GOOD_TPS)


def engines_allowed(v: dict, gpus: list[int], machine: Machine) -> list[str]:
    cards = [g for g in machine.gpus if g.index in gpus]
    out = []
    for e in v["engines"]:
        if e == "strata" and (not cards or any(not g.is_rtx for g in cards) or not machine.avx2):
            continue
        out.append(e)
    return out


def llm_fit(model: dict, variant: dict, context: int, gpus: list[int], machine: Machine,
            engine: str, ram_ok: bool = True) -> Fit:
    """As _llm_fit; Strata on a GTX (Pascal) card is allowed but marked experimental."""
    cards = [g for g in machine.gpus if g.index in gpus]
    if engine == "strata" and any(g.is_amd for g in cards):
        return Fit("no", "Strata needs NVIDIA cards",
                   "Strata runs on NVIDIA cards only. On the AMD card the kit uses llama.cpp (through Vulkan): pick "
                   "a GGUF size, or llama.cpp under Advanced.")
    if engine == "strata" and not machine.avx2:
        return Fit("no", "Strata needs a newer processor",
                   "Strata's engine uses processor instructions (AVX2) this one does not have. Pick a GGUF size: llama.cpp runs on any processor.")
    if engine == "strata" and context > STRATA_CONTEXT:
        return Fit("no", "Strata goes up to 256K",
                   "For more, pick a GGUF version (llama.cpp), which runs Qwen4 up to 1M. Or choose 256K Memory.")
    if engine == "strata" and context > 131072 and cards:
        # Strata keeps the conversation on the cards. An 8 GB card took no more than 16-65K tokens, whatever was chosen (15 and
        # 24 Dec 2026), so big sizes are offered only with plenty of room (a cautious guess: not measured on bigger cards)
        room = sum(g.free_gb - GPU_OVERHEAD_GB for g in cards)
        need = variant.get("gpu_base_gb", 0.0) + STRATA_RESERVE + STRATA_CACHE + 3 * kv_gb(model["id"], context)[0]
        if room < need:
            return Fit("no", "Too long for Strata on these cards",
                       f"Strata keeps the whole conversation on the graphics cards and would need about {need:.0f} GB free there. Pick a GGUF version "
                       "(llama.cpp), which keeps part of it in RAM. Or choose 128K Memory or less.")
    gtx = engine == "strata" and cards and any(not g.is_rtx for g in cards)
    r = _llm_fit(model, variant, context, gpus, machine, engine, ram_ok, allow_gtx=bool(gtx))
    if gtx and r.level != "no":
        names = ", ".join(g.name.replace("NVIDIA GeForce ", "") for g in cards if not g.is_rtx)
        r = Fit("slow", "Experimental on GTX", r.detail + f" Strata on the {names} (no tensor cores) is "
                "experimental: if it fails or is slow, choose llama.cpp under Advanced.", r.gpu_gb, r.ram_gb,
                r.est_tps, r.cpu_moe_layers, r.measured)
    return r


def _llm_fit(model: dict, variant: dict, context: int, gpus: list[int], machine: Machine,
             engine: str, ram_ok: bool = True, allow_gtx: bool = False) -> Fit:
    cards = [g for g in machine.gpus if g.index in gpus]
    vram = max(0.0, sum(g.free_gb - GPU_OVERHEAD_GB for g in cards))
    ram = max(0.0, machine.ram_free_gb - headroom(machine)) if ram_ok else 0.0
    kv, _ = kv_gb(model["id"], context)
    table = variant.get("table_gb", 0.0)          # word table: always in RAM (or read from the drive)
    body = variant["weights_gb"] - table + kv + variant.get("overhead_gb", 0.0)   # the part that can go on the cards
    if engine == "strata":
        if not cards or (any(not g.is_rtx for g in cards) and not allow_gtx):
            return Fit("no", "Strata needs RTX cards",
                       "Strata runs only on RTX cards: untick the GTX card, or pick a GGUF size (llama.cpp runs on "
                       "any card)." if cards else
                       "Strata needs an RTX card: tick one, or pick a GGUF size to run on the CPU (llama.cpp).")
        need = max(STRATA_MIN_VRAM, variant.get("gpu_base_gb", 0.0) + STRATA_RESERVE + STRATA_CACHE)
        if vram < need:
            return Fit("no", "Not enough graphics memory free",
                       f"This build needs about {need + GPU_OVERHEAD_GB:.1f} GB free on the cards; {vram + GPU_OVERHEAD_GB:.1f} GB "
                       "free now (other programs use the rest).")
    if variant.get("gpu_only"):
        if body + table <= vram:
            return _with_speed(Fit("gpu", "Fits on the graphics cards", f"{body + table:.1f} GB of {vram:.1f} GB free",
                                   body + table, 0.0), variant, engine, machine, cards, 0.0, 0.0)
        return Fit("no", "Too big for these cards",
                   f"Needs {body + table:.1f} GB of graphics memory, {vram:.1f} GB free. In RAM it would crawl "
                   "(under 1 word a second), so it is not offered.")
    if engine == "llama.cpp" and cards and context > 131072 and kv > vram - 1.0:
        # llama.cpp keeps the conversation on the cards; when it is bigger than they are, it starts and then crashes on the
        # first text (Qwen4 at 1M, 10.6 GB, on an 8 GB card; 512K, 5.3 GB, worked: 24 Dec 2026)
        return Fit("no", "Too much memory for these cards",
                   f"So long a conversation needs {kv:.1f} GB on the graphics cards; {vram:.1f} GB is free. Choose a smaller Memory.")
    on_gpu = min(body, vram)
    body_ram = body - on_gpu
    table_ram = table * TABLE_RESIDENT
    # llama.cpp maps the model file: under pressure the system drops and re-reads those pages instead of running
    # out of memory, so the model's weights may use the desktop's reserve too (measured: Gemma 4 E2B on the CPU
    # holds 4.4 GB, of which only about 1 GB is not the file)
    slack = headroom(machine) if engine == "llama.cpp" and ram_ok else 0.0
    ram += slack
    short = max(0.0, body_ram + table_ram - ram)
    body_disk = max(0.0, short - table_ram)        # the table gives way first: its rows are cheap to read
    if body_disk and engine != "strata":
        return Fit("no", "Too big", f"Needs {body + table_ram:.1f} GB; cards {vram:.1f} GB + RAM {ram:.1f} GB free.")
    on_ram = min(body_ram + table_ram, ram)
    from_disk = body_disk
    frac_ram = (body_ram - body_disk) / body if body else 0.0
    frac_disk = body_disk / body if body else 0.0
    layers = 0
    if engine == "llama.cpp" and variant.get("moe_layers") and frac_ram > 0:
        layers = min(variant["moe_layers"], int(variant["moe_layers"] * frac_ram) + 2)
    where = (f"{on_gpu:.1f} GB on the cards, {on_ram:.1f} GB in RAM" if cards
             else f"{on_ram:.1f} GB in RAM (CPU only)")
    if from_disk:
        where += f", {from_disk:.1f} GB read from the drive"
    level = "gpu" if body_ram <= 0.05 else "split"
    text = {"gpu": "Fits on the graphics cards", "split": "Fits: cards + RAM"}[level]
    if not cards:
        text = "Runs on the CPU"
    f = _with_speed(Fit(level, text, where, on_gpu, on_ram, None, layers), variant, engine, machine, cards,
                    frac_ram, frac_disk)
    if f.est_tps is not None and f.est_tps < SLOW_TPS:
        f.level, f.text = "slow", "Fits, but slow"
    return f


# ------------------------------------------------------------------ speed
def _gpu_gbps(cards) -> float:
    return min((getattr(g, "mem_gbps", 0) or 300.0) for g in cards) if cards else 0.0


def _seconds_per_word(active: float, frac_ram: float, frac_disk: float, gpu_bw: float, ram_bw: float) -> float:
    """Each word reads the active weights once; the parts in RAM / on the drive are the bottleneck."""
    if not gpu_bw:
        return active / ram_bw
    return active * (1 - frac_ram - frac_disk) / gpu_bw + active * frac_ram / ram_bw + active * frac_disk / DISK_GBPS


VULKAN_FACTOR = 0.65


def _with_speed(f: Fit, variant: dict, engine: str, machine: Machine, cards, frac_ram: float, frac_disk: float) -> Fit:
    """Calibrated estimate: real engines keep busy experts on the card, so they beat the naive bound by a
    factor measured on real hardware (catalog/measured.json "llm_runs"); scale that to this PC."""
    ram_bw = machine.ram_gbps or 15.0
    gpu_bw = _gpu_gbps(cards)
    active = variant.get("active_gb", variant["weights_gb"])
    t = _seconds_per_word(active, frac_ram, frac_disk, gpu_bw, ram_bw)
    runs = [r for r in measured().get("llm_runs", []) if r["engine"] == engine and bool(r["gpus"]) == bool(cards)]
    same = [r for r in runs if r["variant"] == variant["id"]]
    here = next((r for r in same if r.get("source") == "Benchmark" and r["gpus"] == [g.index for g in cards]), None)
    if here:                                  # benchmarked on this very PC and these cards: that is the answer
        f.est_tps, f.measured = here["tok_s"], True
        return f
    anchor = (same or runs or [None])[0]
    if anchor:
        t_anchor = _seconds_per_word(anchor["active_gb"], anchor["frac_ram"], 0.0, anchor["gpu_gbps"], anchor["ram_gbps"])
        eff = anchor["tok_s"] * t_anchor
        tps = min(eff / t, anchor["tok_s"] * 2.5)
        exact = bool(same) and abs(anchor["ram_gbps"] - ram_bw) < 1 and anchor["gpu_names"] == [g.name for g in cards]
        f.est_tps, f.measured = round(tps, 1), exact
    else:   # nothing measured for this engine: a cautious bound (cards ~30%, RAM ~60% of their speed)
        t = _seconds_per_word(active, frac_ram, frac_disk, gpu_bw * 0.3, ram_bw * 0.6) if gpu_bw else active / (ram_bw * 0.6)
        f.est_tps, f.measured = round(1 / t, 1), False
    if f.est_tps and any(getattr(g, "is_amd", False) for g in cards):
        # llama.cpp through Vulkan (AMD): 13.2 vs 20.4 tok/s through CUDA, same card and model (RTX 2070, Qwen4
        # 35B IQ3_XXS, 17 Dec 2026); its prompt reading was ten times slower (86 vs 833 tok/s)
        f.est_tps, f.measured = round(f.est_tps * VULKAN_FACTOR, 1), False
    return f


# ------------------------------------------------------------------ recommendation
def ranked(model: dict, context: int, gpus: list[int], machine: Machine, ram_ok: bool = True) -> list[tuple[dict, str, Fit]]:
    """Every (build, engine) for this model with its fit, best quality first."""
    out = []
    for v in model["variants"]:
        for e in engines_allowed(v, gpus, machine):
            out.append((v, e, llm_fit(model, v, context, gpus, machine, e, ram_ok)))
    out.sort(key=lambda x: (-quality(x[0]), -(x[2].est_tps or 0)))
    return out


def recommend(model: dict, context: int, gpus: list[int], machine: Machine, have, ram_ok: bool = True):
    """(best this PC can run well, best among the downloaded ones). Highest quality that is usably fast
    (GOOD_TPS); builds within half a point of quality count as equal, and then the faster one wins.
    A build up to NEAR_QUALITY points worse also wins if it is WORTH_SLOWER times faster.
    If nothing is that fast, the fastest build that runs."""
    def pick(cands):
        good = [c for c in cands if c[2].usable]
        if not good:   # nothing is comfortably fast: take the fastest that runs at all
            runs = [c for c in cands if c[2].level in ("gpu", "split", "slow")]
            return max(runs, key=lambda c: c[2].est_tps or 0) if runs else None
        top = quality(good[0][0])
        near = [c for c in good if quality(c[0]) >= top - 0.5]
        best = max(near, key=lambda c: c[2].est_tps or 0)
        much_faster = [c for c in good if quality(c[0]) >= top - NEAR_QUALITY
                       and (c[2].est_tps or 0) >= WORTH_SLOWER * (best[2].est_tps or 0)]
        return max(much_faster, key=lambda c: c[2].est_tps or 0) if much_faster else best
    allc = ranked(model, context, gpus, machine, ram_ok)
    return pick(allc), pick([c for c in allc if have(c[0])])


MEDIA_CARD_GB = 7.4        # a card with this much makes pictures, songs and video by itself (measured: 6.6 GB at most)
SHARE_SPEED = 0.7          # the chat model may lose this much of its speed when that leaves a card free for everything else
FAST_ENOUGH = 25.0         # ...or more, when it stays at least this fast (faster than one reads)


def share(model: dict, context: int, machine: Machine, media_ok=lambda g: True) -> tuple[list[int], list[int]]:
    """How to divide several graphics cards: (the chat model's, the ones for pictures, video, music and voices). The chat model gets the cards it needs to
    be good and fast; if one can stay free without hurting it much, pictures and songs run beside it and nothing is loaded and unloaded in turn.
    Nothing to divide with one card: both use it."""
    every = [g.index for g in machine.gpus]
    media = lambda left: [g.index for g in sorted((g for g in machine.gpus if g.index in left and media_ok(g)),  # noqa: E731
                                                   key=lambda g: (not g.is_rtx, -g.total_gb, g.index))]
    if len(every) < 2:
        return every, media(every)
    tries = []
    for n in range(1, len(every) + 1):
        for cards in itertools.combinations(every, n):
            best, _ = recommend(model, context, list(cards), machine, lambda v: False)
            if best and best[2].est_tps:
                left = [g for g in machine.gpus if g.index not in cards and media_ok(g) and g.total_gb >= MEDIA_CARD_GB]
                tries.append((list(cards), quality(best[0]), best[2].est_tps, left))
    if not tries:
        return every, media(every)
    good = [t for t in tries if t[2] >= GOOD_TPS] or tries
    top = max(t[1] for t in good)
    good = [t for t in good if t[1] >= top - NEAR_QUALITY]
    fastest = max(t[2] for t in good)
    able = [t for t in good if t[2] >= min(SHARE_SPEED * fastest, FAST_ENOUGH)]
    # a free card first (a fast one before a slow one); then the faster chat, then fewer cards
    best = max(able, key=lambda t: (bool(t[3]), t[2] >= SHARE_SPEED * fastest, any(g.is_rtx for g in t[3]), round(t[2], 1), -len(t[0])))
    left = [i for i in every if i not in best[0]]
    return best[0], media(left) or media(every)


def media_gb(mode_id: str, preset_id: str) -> dict | None:
    """Measured peak graphics memory / RAM / time for a picture, video or music preset."""
    return measured().get("media", {}).get(f"{mode_id}/{preset_id}")
