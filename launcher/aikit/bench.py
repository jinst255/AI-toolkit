"""Benchmark this PC: every feature, tried for real on this computer.

Each test runs the same code the Agent and the pages use, checks that the result is right (the words are heard back,
the picture is not blank, the answers are correct), times it and measures its memory. At the end the numbers become
plain words, advice with buttons, and better estimates for the rest of the kit (home/measured.json).

Quick: the parts you use every day. Full: also the other downloaded models, each graphics card by itself, video, voice
copying, splitting songs, a web question, the browser agent and a small real Agent job.

    python -m aikit.bench [--full] [--only chat,pictures] [--catalog]      (from launcher/, with envs/launcher)
"""
from __future__ import annotations

import json
import mmap
import os
import random
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import KIT, OUTPUTS, PORTS, REAL_HOME, fit, hw
from .engines import LlmChoice

RUNS = KIT / "home" / "benchmarks"           # one JSON file per run (for "compared with last time")
REPORTS = OUTPUTS / "benchmarks"             # the report and the samples it made, for the user
WORDS = 0.75                                 # words per token (English)
GROUPS = [("pc", "This computer"), ("chat", "Chat model"), ("listen", "Voices and listening"),
          ("documents", "Documents and apps"), ("pictures", "Pictures"), ("music", "Music"), ("video", "Video"),
          ("web", "Internet"), ("agent", "The Agent"), ("models", "Other models and cards")]

QUESTIONS = [        # one exact answer each; the first 12 are the Quick test
    ("What is 17 * 23 - 45? Answer with the number only.", r"\b346\b"),
    ("A train leaves at 09:40 and arrives at 13:15. How many minutes is the trip? Number only.", r"\b215\b"),
    ("What does this Python print?\nx = [1, 2, 3, 4]\nprint(sum(v * v for v in x if v % 2 == 0))\nAnswer with the "
     "number only.", r"\b20\b"),
    ("Reverse the word 'stressed'. Answer with the word only.", r"\bdesserts\b"),
    ("Return a JSON object with keys \"name\" set to \"Sam\" and \"age\" set to 30. Output only the JSON.", "JSON"),
    ("What is the capital of Australia? One word.", r"canberra"),
    ("Tom is older than Ann. Ann is older than Ben. Who is the youngest? One word.", r"\bben\b"),
    ("Mary has twice as many apples as John. Together they have 18. How many does Mary have? Number only.", r"\b12\b"),
    ("Today is Wednesday. What day is it 10 days from today? One word.", r"\bsaturday\b"),
    ("Which is larger: 0.9 or 0.11? Answer with the number only.", r"\b0\.9\b"),
    ("Is 91 a prime number? Answer yes or no.", r"^\W*no\b"),
    ("Put these words in alphabetical order, comma separated: pear, apple, mango, banana",
     r"apple,\s*banana,\s*mango,\s*pear"),
    ("A shop sells pens at 3 for $2. How many dollars do 27 pens cost? Answer with the number only.", r"\b18\b"),
    ("If all bloops are razzies and all razzies are lazzies, are all bloops definitely lazzies? Answer yes or no.",
     r"\byes\b"),
    ("What does this Python print?\ns = 'banana'\nprint(s.count('an'), s[::-1][:3])\nAnswer exactly as Python prints it.",
     r"2 nan"),
    ("How many letters 'r' are in the word 'strawberry'? Number only.", r"\b3\b"),
    ("Sort these numbers ascending and answer as a comma-separated list: 42, 7, 19, 3, 25", r"3,\s*7,\s*19,\s*25,\s*42"),
    ("A rectangle is 12 cm by 5 cm. What is the length of its diagonal in cm? Number only.", r"\b13\b"),
    ("Write the SQL keyword used to remove duplicate rows from a SELECT result. One word, uppercase.", r"\bDISTINCT\b"),
    ("What is the next number: 2, 6, 12, 20, 30, ? Number only.", r"\b42\b"),
    ("What is 15% of 240? Number only.", r"\b36\b"),
    ("A car travels 150 km in 2.5 hours. What is its average speed in km/h? Number only.", r"\b60\b"),
    ("What is the smallest prime number greater than 50? Number only.", r"\b53\b"),
    ("What does this Python print?\nprint(len({1, 2, 2, 3, 3, 3}))\nAnswer with the number only.", r"\b3\b"),
    ("What does this Python print?\nprint('-'.join(sorted('cab')))\nAnswer exactly as Python prints it.", r"a-b-c"),
    ("What does this JavaScript print?\nconsole.log([1,2,3].map(x => x * 2).join(','))\nAnswer exactly as printed.",
     r"2,4,6"),
    ("Write 13 in binary. Digits only.", r"\b1101\b"),
    ("What is 2 to the power of 10? Number only.", r"\b1024\b"),
    ("What is the chemical symbol for gold? Symbol only.", r"\bAu\b"),
    ("How many vowels (a, e, i, o, u) are in the word 'education'? Number only.", r"\b5\b"),
    ("A clock shows exactly 3:00. What is the angle in degrees between the hands? Number only.", r"\b90\b"),
    ("What is the greatest common divisor of 48 and 36? Number only.", r"\b12\b"),
]
SPEECH = ("Good morning. The library opens after breakfast and closes in the evening. Please bring back the blue umbrella "
          "before the rain starts on Thursday.")
LYRICS = "[verse]\nWalking down the morning road\nSunlight on my shoulders\n[chorus]\nWe keep on going, going home"
PICTURE = "A red fox sitting in fresh snow at sunrise, soft light, detailed fur, photo"
RATING = {4: "Great", 3: "Good", 2: "Usable", 1: "Weak", 0: "Problem"}


class Cancelled(Exception):
    pass


class Skip(Exception):
    """This test cannot run here; the text says why, in plain words."""


@dataclass
class Test:
    id: str
    group: str
    title: str
    fn: object
    guess: float                     # seconds, until this PC has been measured
    skip: str = ""                   # why it will not run ("" = it runs)
    ids: list = field(default_factory=list)


def seconds(s: float) -> str:
    """12.3 s, 48 s, 3 min 5 s, 1 h 10 min"""
    if s < 10:
        return f"{s:.1f} s"
    if s < 90:
        return f"{s:.0f} s"
    if s < 3600:
        m, r = divmod(int(round(s)), 60)
        return f"{m} min {r} s" if r and m < 10 else f"{m} min"
    return f"{int(s // 3600)} h {int(s % 3600 // 60)} min"


def grade(value: float, great: float, good: float, usable: float, low_is_good: bool = False) -> int:
    if low_is_good:
        value, great, good, usable = -value, -great, -good, -usable
    return 4 if value >= great else 3 if value >= good else 2 if value >= usable else 1


# --------------------------------------------------------------------------- watching the hardware
class Watch(threading.Thread):
    """Peaks while a test runs: graphics memory and RAM of the kit's programs, load, heat, slowing down, slot speed."""

    def __init__(self, rt) -> None:
        super().__init__(daemon=True, name="benchmark-watch")
        self.rt, self.halt = rt, threading.Event()
        self.base = {g.index: g.used_gb for g in hw.gpus()}
        self.vram, self.ram, self.cpu = 0.0, 0.0, 0.0
        self.cards: dict[int, dict] = {}
        hw.psutil.cpu_percent()

    def run(self) -> None:
        while not self.halt.wait(0.5):
            try:
                self.look()
            except Exception:  # noqa: BLE001 - a missed sample must not stop a benchmark
                pass

    def look(self) -> None:
        pids = self.rt.pids()
        cards = hw.gpus()
        by_pid = hw.gpu_used_by_pids(pids)
        grown = {g.index: max(0.0, g.used_gb - self.base.get(g.index, 0)) for g in cards if g.is_amd}
        self.vram = max(self.vram, sum(by_pid.values()) + sum(grown.values()))
        self.ram = max(self.ram, hw.rss_gb(pids))
        self.cpu = max(self.cpu, hw.psutil.cpu_percent())
        for g in cards:
            c = self.cards.setdefault(g.index, {"name": g.name, "temp": 0, "load": 0, "used": 0.0, "slowed": False,
                                                "link": (0, 0)})
            c["temp"], c["load"] = max(c["temp"], g.temp), max(c["load"], g.util)
            c["used"] = max(c["used"], g.used_gb)
            if not g.is_amd:
                gen, width, hot = link(g.index)
                c["link"] = max(c["link"], (gen, width))
                c["slowed"] = c["slowed"] or (hot and g.temp >= 75)       # cool cards set the flag for a moment too

    def stop(self) -> "Watch":
        self.halt.set()
        self.join(5)
        return self

    def numbers(self) -> dict:
        return {"vram_gb": round(self.vram, 2), "ram_gb": round(self.ram, 1),
                "temp": max((c["temp"] for c in self.cards.values()), default=0)}


def link(index: int) -> tuple[int, int, bool]:
    """(PCIe generation, lanes, slowed down by heat) of an NVIDIA card right now."""
    try:
        import pynvml
        h = pynvml.nvmlDeviceGetHandleByIndex(index)
        why = getattr(pynvml, "nvmlDeviceGetCurrentClocksEventReasons", None) or \
            pynvml.nvmlDeviceGetCurrentClocksThrottleReasons
        reasons = why(h)                                    # 0x20: software, 0x40: hardware thermal slowdown
        return (pynvml.nvmlDeviceGetCurrPcieLinkGeneration(h), pynvml.nvmlDeviceGetCurrPcieLinkWidth(h),
                bool(reasons & 0x60))
    except Exception:  # noqa: BLE001 - old driver or card: not told
        return 0, 0, False


# --------------------------------------------------------------------------- the chat model
def ask(messages: list, max_tokens: int, stopped, think: bool = False, extra: dict | None = None,
        limit: float = 600) -> dict:
    """One streamed answer with its times: {"text", "first", "total", "read", "written", "tps", "calls"}."""
    body = {"model": "local", "messages": messages, "max_tokens": max_tokens, "stream": True, "temperature": 0.2,
            "stream_options": {"include_usage": True}, "chat_template_kwargs": {"enable_thinking": think}, **(extra or {})}
    if not think:
        body["reasoning_effort"] = "none"
    req = urllib.request.Request(f"http://127.0.0.1:{PORTS['llm']}/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Authorization": "Bearer local"})
    t0, first, text, usage, n, calls = time.time(), None, "", {}, 0, []
    with urllib.request.urlopen(req, timeout=limit) as r:
        for raw in r:
            if stopped():
                raise Cancelled()
            line = raw.decode(errors="replace").strip()
            if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                continue
            j = json.loads(line[5:])
            usage = j.get("usage") or usage
            for ch in j.get("choices", []):
                d = ch.get("delta", {})
                piece = (d.get("content") or "") + (d.get("reasoning_content") or d.get("reasoning") or "")
                if piece or d.get("tool_calls"):
                    first = first or time.time()
                    n += 1
                text += d.get("content") or ""
                for c in d.get("tool_calls") or []:
                    f = c.get("function", {})
                    while len(calls) <= c.get("index", 0):
                        calls.append({"name": "", "arguments": ""})
                    calls[c.get("index", 0)]["name"] += f.get("name") or ""
                    calls[c.get("index", 0)]["arguments"] += f.get("arguments") or ""
    end = time.time()
    first = first or end
    written = usage.get("completion_tokens") or n
    return {"text": text, "first": first - t0, "total": end - t0, "read": usage.get("prompt_tokens") or 0,
            "written": written, "tps": (written - 1) / max(end - first, 1e-3) if written > 1 else 0.0, "calls": calls}


def right(answer: str, pattern: str) -> bool:
    a = answer.strip()
    if pattern == "JSON":
        m = re.search(r"\{.*\}", a, re.S)
        try:
            return bool(m) and json.loads(m.group(0)) == {"name": "Sam", "age": 30}
        except ValueError:
            return False
    return re.search(pattern, a, re.I) is not None


def long_text(tokens: int, seed: int) -> tuple[str, str]:
    """About this many tokens of plain sentences that never repeat, with one fact hidden in the middle: (text, code)."""
    r = random.Random(seed)
    who = "The baker,A pilot,My neighbour,The museum,Our teacher,The old captain,A young doctor,The gardener".split(",")
    did = "repaired,sold,painted,remembered,delivered,measured,borrowed,described,counted,moved".split(",")
    what = ("wooden boats,copper lamps,winter coats,maps,garden chairs,letters,clocks,bicycles,violins,stone bridges,"
            "paper kites,silver coins").split(",")
    where = ("near the harbour,behind the station,in the northern valley,at the edge of town,by the river,under the arches,"
             "on the third floor").split(",")
    when = "in early spring,after the storm,before sunrise,on a quiet Sunday,during the festival,last autumn".split(",")
    code = str(r.randrange(1000, 9999))
    n = max(4, int(tokens / 17))
    out = [f"{r.choice(who)} {r.choice(did)} {r.randrange(2, 90)} {r.choice(what)} {r.choice(where)} {r.choice(when)}."
           for _ in range(n)]
    out.insert(n // 2, f"The number written on the green locker is {code}.")
    return " ".join(out), code


def chat_sets(machine: hw.Machine) -> list[list[int]]:
    """The groups of cards worth trying a chat model on: all, the RTX ones, each by itself, none."""
    nv = [g.index for g in machine.gpus if not g.is_amd]
    rtx = [g.index for g in machine.gpus if g.is_rtx]
    amd = [g.index for g in machine.gpus if g.is_amd]
    out: list[list[int]] = []
    for s in (nv, rtx, amd, *[[g.index] for g in machine.gpus], []):
        if s not in out and (s or not out or not machine.gpus or s == []):
            out.append(s)
    return [s for s in out if s] + [[]]


def candidates(cat: dict, machine: hw.Machine, have, context: int = 65536) -> list[tuple]:
    """Every downloaded chat model with the best way to run it here: (model, variant, engine, cards, context, Fit),
    the one to recommend first."""
    out = []
    for m in cat["llms"]:
        for v in m["variants"]:
            if not have(v):
                continue
            best = None
            for gpus in chat_sets(machine):
                for engine in fit.engines_allowed(v, gpus, machine):
                    for ctx in (context, 32768):
                        f = fit.llm_fit(m, v, ctx, gpus, machine, engine)
                        if f.level == "no":
                            continue
                        # as fast on fewer cards: the free one can make pictures meanwhile
                        key = (f.level != "slow", round((f.est_tps or 0) / 1.1), -len(gpus))
                        if best is None or key > best[0]:
                            best = (key, (m, v, engine, gpus, ctx, f))
                        break
            if best:
                out.append(best[1])
    top = max((fit.quality(c[1]) for c in out if c[5].usable), default=0)

    def order(c):
        f = c[5]
        near = fit.quality(c[1]) >= top - fit.NEAR_QUALITY
        return (not f.usable, not near, -(f.est_tps or 0), -fit.quality(c[1]))
    return sorted(out, key=order)


# --------------------------------------------------------------------------- the benchmark
class Bench:
    """run(emit): emit("tests", [Test]) · ("start", id) · ("result", dict) · ("step", text) · ("report", dict)"""

    def __init__(self, rt, cat: dict, full: bool = False, have=None, only=None, settings: dict | None = None) -> None:
        from .downloads import files_for
        self.rt, self.cat, self.full, self.only = rt, cat, full, set(only or [])
        self.settings = settings or {}            # the user's present choice, to say whether the advice changes it
        items = {d["id"]: d for d in cat["downloads"]}

        def got(did: str | None) -> bool:
            it = items.get(did or "")
            return bool(it) and all(f.done() for i in [it] + [items[n] for n in it.get("needs", []) if n in items]
                                    for f in files_for(i))
        self.got = got
        self.have = have or (lambda v: got(v.get("download")) if v.get("download") else True)
        self.machine = hw.machine()
        self.cancel = False
        self.results: list[dict] = []
        self.samples: dict[str, Path] = {}        # pictures, sounds… one test makes and the next one uses
        self.stamp = time.strftime("%Y%m%d-%H%M%S")
        self.dir = REPORTS / self.stamp
        self.emit = lambda *_: None
        self.choice: LlmChoice | None = None
        self.chat_numbers: list[dict] = []        # one per measured model and set of cards
        self.found = candidates(cat, self.machine, self.have, self.settings.get("context") or 65536)
        self.last = last_run(self.machine)
        self.measured: dict = {"llm_runs": [], "media": {}}
        self.slot: dict[int, dict] = {}
        self.media = self._media_card("comfy")
        self.tests = self._plan()

    # ------------------------------------------------------------------ what will run
    def _media_card(self, svc: str) -> hw.Gpu | None:
        from .runtime import media_card_ok
        cards = [g for g in self.machine.gpus if media_card_ok(g, svc)]
        return max(cards, key=lambda g: (g.is_rtx, g.total_gb, g.free_gb), default=None)

    def _plan(self) -> list[Test]:
        rt, full, got = self.rt, self.full, self.got
        online = bool(rt.switches.get("internet"))
        chat = "" if self.found else "No downloaded chat model fits on this PC (see Downloads)."
        no = "Not downloaded."
        card = "" if self.media else "Needs a graphics card."
        from . import vkmedia
        amd = self.media is not None and self.media.is_amd
        music_id = "ace-step-15-gguf" if amd else "ace-step-15"

        def media(did: str, job: dict | None = None) -> str:
            if amd and job and (why := vkmedia.why_not(job)):
                return why
            return (no if not got(did) else "") or card

        def t(tid, group, title, fn, guess, skip="", only_full=False):
            if only_full and not full:
                return
            if self.only and group not in self.only and group != "pc":
                return
            if chat and group in ("agent",) or (chat and tid in ("web.research", "web.browser")):
                skip = skip or chat
            guess = (self.last or {}).get("took", {}).get(tid, guess)
            out.append(Test(tid, group, title, fn, guess, skip))
        out: list[Test] = []
        t("pc.speed", "pc", "Processor, memory and drive", self.t_machine, 6)
        t("pc.safety", "pc", "The closed-off folder for AI programs", self.t_safety, 2)
        t("chat.load", "chat", "Loading the model from the drive", self.t_load, 60, chat)
        t("chat.write", "chat", "Writing answers", self.t_write, 25, chat)
        t("chat.read", "chat", "Reading long texts", self.t_read, 25, chat)
        t("chat.answers", "chat", "Right answers", self.t_answers, 20 if not full else 60, chat)
        t("chat.tools", "chat", "Using tools", self.t_tools, 6, chat)
        t("chat.see", "chat", "Seeing pictures", self.t_see, 12, chat)
        voice = got("kokoro")
        t("agent.job", "agent", "A small job from start to finish", self.t_agent, 240, chat, True)
        web = "" if online else "The Internet switch is off."
        t("web.search", "web", "Searching the web", self.t_search, 8, web)
        t("web.research", "web", "Answering a question from the web", self.t_research, 60, web, True)
        t("web.browser", "web", "Browsing a shop for you", self.t_browser, 90, web, True)
        t("listen.speak", "listen", "Reading aloud", self.t_speak, 15, "" if voice else no)
        t("listen.hear", "listen", "Writing down speech", self.t_hear, 8,
          no if not got("whisper-base") else "" if voice else "Needs the read-aloud voices for its test sentence.")
        t("documents.ocr", "documents", "Reading text in pictures and scans", self.t_ocr, 10)
        t("documents.app", "documents", "Testing an app it made", self.t_app, 8)
        cpu_picture = "" if self.media or full else "Without a graphics card a picture takes many minutes: only in the Full benchmark."
        flux = no if not got("flux2-klein-4b") else cpu_picture
        t("pictures.first", "pictures", "The first picture (loads the tool)", self.t_picture_first, 45, flux)
        t("pictures.next", "pictures", "Each next picture", self.t_picture_next, 12, flux)
        t("pictures.bigger", "pictures", "Making a picture bigger", self.t_bigger, 12,
          media("realesrgan-x4", {"mode": "upscale"}) or (flux and "Needs a picture from the test before."))
        t("pictures.cutout", "pictures", "Cutting out the background", self.t_cutout, 15,
          no if not got("birefnet-lite") else flux and "Needs a picture from the test before.")
        t("music.song", "music", "A 30-second song", self.t_song, 90, media(music_id, {"mode": "music"}))
        t("music.split", "music", "Splitting a song into its parts", self.t_split, 40,
          no if not got("demucs-htdemucs") else media(music_id) and "Needs a song from the test before.", True)
        clone = self._media_card("speech")
        t("listen.clone", "listen", "Copying a voice", self.t_clone, 60,
          no if not got("chatterbox") else "" if voice and clone else "Needs an NVIDIA card.", True)
        need = (fit.media_gb("video", "preview") or {}).get("ram_gb", 24)
        short = self.machine.ram_total_gb < need + 1 and not amd
        t("video.clip", "video", "A 2-second video", self.t_video, 180, media("wan22-14b", {"mode": "video"}) or (
            f"Needs about {need:.0f} GB of free RAM; this PC has {self.machine.ram_total_gb:.0f} GB." if short else ""), True)
        if full and not (self.only and "models" not in self.only):
            for c, title in self._more():
                out.append(Test(f"models.{c[1]['id']}.{'-'.join(map(str, c[3])) or 'cpu'}", "models", title,
                                lambda c=c: self.t_model(c), 110))
            from .runtime import media_card_ok
            others = [g for g in self.machine.gpus if self.media and g.index != self.media.index and media_card_ok(g)]
            for g in others if not flux else []:
                out.append(Test(f"models.pictures.{g.index}", "models", f"Pictures on the {short_name(g.name)} (card {g.index})",
                                lambda g=g: self.t_picture_card(g), 90))
        return out

    def _more(self) -> list[tuple]:
        """Full: the first model on other groups of cards, then the other downloaded models (at most 8 in all)."""
        if not self.found:
            return []
        others = [(c, f"{c[0]['title']} · {c[1]['title']}") for c in self.found[1:]]
        rows = []
        m, v, engine, gpus, ctx, _ = self.found[0]
        for s in chat_sets(self.machine):
            if s == gpus or (not s and self.machine.gpus) or engine not in fit.engines_allowed(v, s, self.machine):
                continue
            f = fit.llm_fit(m, v, ctx, s, self.machine, engine)
            if f.level != "no":
                names = " + ".join(short_name(g.name) + f" ({g.index})" for g in self.machine.gpus if g.index in s)
                rows.append(((m, v, engine, s, ctx, f), f"{m['title']} · {v['title']} on {names}"))
        return (rows[:4] + others)[:8]

    def total_guess(self) -> float:
        return sum(t.guess for t in self.tests if not t.skip)

    # ------------------------------------------------------------------ running it
    def stopped(self) -> bool:
        return self.cancel

    def step(self, text: str) -> None:
        if self.cancel:
            raise Cancelled()
        self.emit("step", str(text)[:160])

    def run(self, emit) -> dict:
        self.emit = emit
        self.dir.mkdir(parents=True, exist_ok=True)
        emit("tests", self.tests)
        started = time.time()
        others = {g.index: g.used_gb for g in hw.gpus()}         # other programs' share, before the kit loads anything
        try:
            self.rt.stop_tool()
            for t in self.tests:
                if self.cancel:
                    break
                emit("start", t.id)
                t0 = time.time()
                r = {"id": t.id, "group": t.group, "title": t.title, "status": "skipped", "value": "", "means": t.skip,
                     "rating": None, "numbers": {}}
                if not t.skip:
                    watch = Watch(self.rt)
                    watch.start()
                    try:
                        r.update(status="ok", **t.fn())
                    except Cancelled:
                        break
                    except Skip as e:
                        r["means"] = str(e)
                    except Exception as e:  # noqa: BLE001 - one broken feature must not end the benchmark
                        if self.cancel:
                            break
                        r.update(status="failed", rating=0, value="Did not work", means=plain_error(e))
                    finally:
                        watch.stop()
                    self._cards(watch)
                    r["numbers"] = {**watch.numbers(), **r["numbers"]}
                r["seconds"] = round(time.time() - t0, 1)
                self.results.append(r)
                emit("result", r)
        finally:
            emit("step", "Unloading…")
            self.rt.stop_tool()
        rep = self.report(others, time.time() - started)
        emit("report", rep)
        return rep

    def _cards(self, w: Watch) -> None:
        for i, c in w.cards.items():
            s = self.slot.setdefault(i, dict(c))
            for k in ("temp", "load", "used", "link", "slowed"):
                s[k] = max(s[k], c[k])

    def result(self, tid: str) -> dict:
        return next((r for r in self.results if r["id"] == tid and r["status"] == "ok"), {})

    def n(self, tid: str, key: str, default=0.0):
        return self.result(tid).get("numbers", {}).get(key, default)

    # ------------------------------------------------------------------ this computer
    def t_machine(self) -> dict:
        self.step("Measuring the memory and the drive…")
        m = self.machine
        drive, kind = drive_speed(self.cat)
        ram = m.ram_gbps
        means = (f"RAM {ram:.0f} GB/s: " + ("fast enough for models that share work with the processor. " if ram >= 25 else
                 "models that do not fit on the graphics cards are limited by this. ") +
                 (f"Drive {drive:.1f} GB/s ({kind}): " + ("models load quickly." if drive >= 1.5 else "loading a big model takes a "
                  "minute or so." if drive >= 0.4 else "loading a big model takes several minutes.") if drive else "The drive could not be measured."))
        return {"value": f"RAM {ram:.0f} GB/s · drive {drive:.1f} GB/s" if drive else f"RAM {ram:.0f} GB/s", "means": means,
                "rating": min(grade(ram, 40, 20, 10), grade(drive or 1, 1.5, 0.4, 0.12)),
                "numbers": {"ram_gbps": ram, "drive_gbps": drive, "drive_kind": kind}}

    def t_safety(self) -> dict:
        """The sandbox a tool gets, tried from inside: no way out, no look at the user's files, no changing the system."""
        from .sandbox import Spec, kit_python
        self.step("Checking that AI programs are closed off…")
        code = ("import json,os,socket,sys\nr={}\n"
                "try:\n s=socket.create_connection(('1.1.1.1',443),3); r['net']=True\nexcept OSError: r['net']=False\n"
                "r['home']=False\n"
                "for n in sys.argv[3:]:\n"
                " p=os.path.join(sys.argv[1],n)\n"
                " try:\n"
                "  if os.path.isdir(p): os.listdir(p)\n"
                "  else: open(p,'rb').close()\n"
                "  r['home']=True\n"
                " except OSError: pass\n"
                "try:\n open(os.path.join(sys.argv[2],'x'),'w').close(); r['write']=True\nexcept OSError: r['write']=False\n"
                "print(json.dumps(r))")
        work = self.dir / "tmp"
        work.mkdir(exist_ok=True)
        target = KIT / "launcher"                              # a folder it must never change
        # some of the user's own files and folders (not the one the kit is in: its path exists inside)
        mine = [n for n in os.listdir(REAL_HOME) if (REAL_HOME / n) not in KIT.parents and REAL_HOME / n != KIT][:200]
        argv, env = self.rt.sandboxes.command(Spec("benchmark", [kit_python(), "-I", "-c", code, str(REAL_HOME), str(target), *mine],
                                                   rw=[str(work)], gate_shells=False))
        out = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=40)
        self.rt.sandboxes.stop("benchmark")
        shutil.rmtree(work, ignore_errors=True)
        (target / "x").unlink(missing_ok=True)
        try:
            j = json.loads(out.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise RuntimeError("the sandbox did not start: " + out.stderr.strip()[-200:])
        bad = [w for k, w in (("net", "it could reach the internet directly"), ("home", "it could see your files"),
                              ("write", "it could change the kit")) if j.get(k)]
        mode = self.rt.sandboxes.mode
        return {"value": "Closed" if not bad else "Partly open", "rating": 4 if not bad else 1,
                "means": ("AI programs could not reach the internet by themselves, see your files or change the kit." if not bad
                          else "From inside, " + ", ".join(bad) + ". Run setup.sh again to add full protection."),
                "numbers": {"mode": mode, **j}}

    # ------------------------------------------------------------------ chat model
    def load(self, c: tuple, cold: bool) -> float:
        m, v, engine, gpus, ctx, _ = c
        self.rt.stop_tool()
        if cold:
            forget_files(model_files(self.cat, v))
        choice = LlmChoice(m, v, ctx, gpus, engine, -1, True, vision=True)
        t0 = time.time()
        self.step(f"Loading {m['title']} · {v['title']}…")
        self.rt.start_llm(choice, self.step)
        if not self.rt.llm.ready():
            raise RuntimeError("the model server stopped while starting")
        self.choice = choice
        return time.time() - t0

    def need_chat(self) -> None:
        if not self.choice and self.found and self.only and "chat" not in self.only:     # only this group was asked for
            self.load(self.found[0], cold=False)
        if not self.choice or not self.rt.llm.ready():
            raise Skip("The chat model did not start.")

    def t_load(self) -> dict:
        c = self.found[0]
        took = self.load(c, cold=True)
        where = " + ".join(short_name(g.name) for g in self.machine.gpus if g.index in c[3]) or "the processor"
        return {"value": seconds(took), "rating": grade(took, 45, 120, 300, True),
                "means": f"{c[0]['title']} · {c[1]['title']} on {where} with {c[2]}. You wait this long once, when you first use it.",
                "numbers": {"load_s": round(took, 1), "model": c[0]["title"], "size": c[1]["title"], "variant": c[1]["id"],
                            "engine": c[2], "gpus": c[3], "context": c[4], "estimate_tps": c[5].est_tps}}

    def speeds(self) -> dict:
        """Writing speed for prose and for code. The length follows the speed, so a slow PC does not wait for ever."""
        warm = ask([{"role": "user", "content": "Count from 1 to 12 in words."}], 40, self.stopped)
        n = int(min(320, max(60, warm["tps"] * 11)))
        self.step("Writing a story…")
        prose = ask([{"role": "user", "content": "Write a story of about 250 words about a lighthouse keeper."}], n, self.stopped)
        self.step("Writing a small program…")
        code = ask([{"role": "user", "content": "Write a small web page (one HTML file) with a button that counts clicks. Code only."}],
                   n, self.stopped)
        return {"tps": round(prose["tps"], 1), "code_tps": round(code["tps"], 1), "first_s": round(prose["first"], 2)}

    def t_write(self) -> dict:
        self.need_chat()
        s = self.speeds()
        w = Watch(self.rt)
        w.look()
        s.update({k: v for k, v in w.numbers().items() if k != "temp"})
        tps = s["tps"]
        reader = "faster than you can read" if tps >= 8 else "about as fast as you read" if tps >= 4 else "slower than you read"
        return {"value": f"{tps:.0f} tokens/s" if tps >= 10 else f"{tps:.1f} tokens/s", "rating": grade(tps, 20, 9, 4),
                "means": f"About {tps * WORDS:.0f} words a second, {reader}. A one-page answer (400 words) takes "
                         f"{seconds(400 / WORDS / max(tps, .1))}; code comes at {s['code_tps']:.0f} tokens/s.", "numbers": s}

    def reading(self) -> dict:
        self.step("Reading a short text…")
        text, _ = long_text(900, int(time.time()))
        a = ask([{"role": "user", "content": text + "\n\nReply with OK."}], 4, self.stopped)
        rate = a["read"] / max(a["first"], 1e-3)
        n = int(min(8000, max(900, rate * 18), (self.choice.context if self.choice else 32768) * 0.6))
        self.step(f"Reading {n * WORDS:,.0f} words and finding one fact in them…")
        text, code = long_text(n, int(time.time()) + 1)
        b = ask([{"role": "user", "content": text + "\n\nWhat number is written on the green locker? Then list three things "
                  "that people sold, in one sentence."}], 80, self.stopped, limit=1800)
        return {"read_tps": round(b["read"] / max(b["first"], 1e-3)), "read_tokens": b["read"], "found": code in b["text"],
                "long_tps": round(b["tps"], 1)}

    def t_read(self) -> dict:
        self.need_chat()
        r = self.reading()
        page = 500 / WORDS
        rate = r["read_tps"]
        tps = self.n("chat.write", "tps", r["long_tps"]) or 1
        step = 1500 / rate + 250 / tps
        return {"value": f"{rate:,} tokens/s", "rating": min(grade(rate, 400, 120, 40), 4 if r["found"] else 1),
                "means": f"A 10-page document takes {seconds(10 * page / rate)} to read. " + (
                    "It found the one fact hidden in the text. " if r["found"] else
                    "It did NOT find the fact hidden in the text, so do not trust it with long documents. ") +
                f"An ordinary Agent step takes about {seconds(step)}.", "numbers": {**r, "agent_step_s": round(step, 1)}}

    def score(self, n: int, budget: float) -> tuple[int, int, list[str]]:
        t0, ok, wrong, asked = time.time(), 0, [], 0
        for q, pat in QUESTIONS[:n]:
            if time.time() - t0 > budget and asked >= 6:
                break
            self.step(f"Question {asked + 1} of {n}…")
            a = ask([{"role": "user", "content": q}], 120, self.stopped)["text"]
            asked += 1
            if right(a, pat):
                ok += 1
            else:
                wrong.append(f"{q.splitlines()[0][:60]} → {a.strip()[:40]}")
        return ok, asked, wrong

    def t_answers(self) -> dict:
        self.need_chat()
        ok, asked, wrong = self.score(len(QUESTIONS) if self.full else 12, 180 if self.full else 75)
        share = ok / max(asked, 1)
        return {"value": f"{ok} of {asked} right", "rating": 4 if share >= .9 else 3 if share >= .8 else 2 if share >= .6 else 0,
                "means": "Short sums, logic and code questions, answered without thinking first. " + (
                    "The model works as it should here." if share >= .8 else
                    "This is lower than it should be: download the model again or choose another size."),
                "numbers": {"right": ok, "asked": asked, "wrong": wrong}}

    def t_tools(self) -> dict:
        self.need_chat()
        self.step("Asking it to use a tool…")
        tools = [{"type": "function", "function": {"name": n, "description": d, "parameters": {
            "type": "object", "properties": p, "required": list(p)}}} for n, d, p in (
            ("get_weather", "The weather forecast for a city.", {"city": {"type": "string"}, "days": {"type": "integer"}}),
            ("send_letter", "Send a letter by post.", {"to": {"type": "string"}, "text": {"type": "string"}}))]
        a = ask([{"role": "user", "content": "What will the weather be in Oslo for the next 3 days? Use your tools."}], 300,
                self.stopped, extra={"tools": tools})
        good = False
        for c in a["calls"]:
            try:
                args = json.loads(c["arguments"] or "{}")
                good |= c["name"] == "get_weather" and "oslo" in str(args.get("city", "")).lower() and int(args.get("days", 0)) == 3
            except (ValueError, TypeError, AttributeError):
                pass
        return {"value": "Works" if good else "Wrong", "rating": 4 if good else 0,
                "means": f"It chose the right tool with the right details in {seconds(a['total'])}. The Agent is built on this."
                         if good else "It did not call the right tool, so the Agent will not work well with this model.",
                "numbers": {"tool_s": round(a["total"], 1)}}

    def t_see(self) -> dict:
        self.need_chat()
        from .agent import tools as T
        if not T.can_see(self.rt):
            raise Skip("The part that reads pictures is not downloaded for this model (Downloads: picture reader).")
        self.step("Showing it a picture…")
        p = self.dir / "shapes.png"
        draw_shapes(p)
        t0 = time.time()
        a = T.look(self.rt, "How many red circles and how many blue squares are in the picture, and what does the sign say? "
                   "Answer like: circles=N, squares=N, sign=TEXT", [("", T.picture_jpeg(p))], 60)
        took = time.time() - t0
        parts = [bool(re.search(r"circles\D{0,4}3\b", a, re.I)), bool(re.search(r"squares\D{0,4}2\b", a, re.I)),
                 "lantern 47" in a.lower()]
        k = sum(parts)
        return {"value": f"{k} of 3 right", "rating": 4 if k == 3 else 2 if k == 2 else 0,
                "means": f"It counted shapes and read a sign in {seconds(took)}. The Agent uses this to check its own pictures and pages.",
                "numbers": {"see_s": round(took, 1), "said": a[:120]}}

    def t_model(self, c: tuple) -> dict:
        """Full: another downloaded model, or the same one on other cards."""
        self.rt.llm.stop()
        self.choice = None
        left = hw.machine().ram_free_gb - c[5].ram_gb
        if left < fit.headroom(self.machine) + .5:             # it would run, but a browser opened next to it could end in a crash
            raise Skip(f"It would leave only {max(left, 0):.0f} GB of RAM for everything else, so it is not a good choice on this PC.")
        try:
            took = self.load(c, cold=False)
        except RuntimeError as e:
            if "too little free memory" in str(e):             # does not fit after all: an answer, not a fault
                raise Skip(str(e))
            raise
        s = self.speeds()
        r = self.reading()
        ok, asked, wrong = self.score(12, 60)
        w = Watch(self.rt)
        w.look()
        s.update({k: v for k, v in w.numbers().items() if k != "temp"}, **r, load_s=round(took, 1), right=ok, asked=asked,
                 wrong=wrong, model=c[0]["title"], size=c[1]["title"], variant=c[1]["id"], engine=c[2], gpus=c[3], context=c[4])
        self.chat_numbers.append(s)
        return {"value": f"{s['tps']:.0f} tokens/s", "rating": min(grade(s["tps"], 20, 9, 4), 4 if ok / max(asked, 1) >= .8 else 1),
                "means": f"Reads {r['read_tps']:,} tokens/s, {ok} of {asked} answers right, loads in {seconds(took)}, uses "
                         f"{s['vram_gb']:.1f} GB of graphics memory and {s['ram_gb']:.0f} GB of RAM.", "numbers": s}

    # ------------------------------------------------------------------ the Agent's own tools, on a scratch task
    def ctx(self):
        from .agent import store
        from .agent import tools as T
        from .agent.resources import Resources
        ws = self.dir / "work"
        ws.mkdir(exist_ok=True)
        if getattr(self, "_ctx", None) is None:
            task = store.Task({"id": "benchmark", "title": "Benchmark", "request": "", "created": time.time(), "updated": 0,
                               "status": "running", "workspace": str(ws), "plan": [], "messages": [], "log": [], "files": [],
                               "summary": "", "stats": {"llm_calls": 0, "tool_calls": 0, "swaps": 0, "seconds": 0.0,
                                                        "compactions": 0}}, self.dir / "work" / ".task.json")
            c = self.choice or (LlmChoice(*self.found[0][:2], self.found[0][4], self.found[0][3], self.found[0][2])
                                if self.found else LlmChoice({"id": "", "title": ""}, {"id": "", "title": ""}))
            self._ctx = T.Ctx(task, Resources(self.rt, c, True, self.step), self.rt, self.step, self.stopped, lambda: set(T.GROUPS))
        return self._ctx

    def tool(self, name: str, **args) -> str:
        from .agent import tools as T
        try:
            text, _ = T.HANDLERS[name](self.ctx(), **args)
        except T.Stopped:
            raise Cancelled()
        return text

    def t_agent(self) -> dict:
        self.need_chat()
        from .agent import store
        from .agent.loop import Agent
        ws = self.dir / "agent job"
        ws.mkdir(exist_ok=True)
        ask_for = ("Make a small web app in the folder app: a tip calculator. Fields for the bill (id bill) and the tip in percent "
                   "(id tip), a button Calculate, and the total in an element with id total. Test it with a bill of 80 and a tip "
                   "of 25: the total must show 100.")
        task = store.Task({"id": "benchmark-job", "title": "Benchmark job", "request": ask_for, "created": time.time(), "updated": 0,
                           "status": "running", "workspace": str(ws), "plan": [], "messages": [], "log": [], "files": [],
                           "summary": "", "stats": {"llm_calls": 0, "tool_calls": 0, "swaps": 0, "seconds": 0.0, "compactions": 0}},
                          self.dir / "agent-job.json")
        end = time.time() + 1200
        t0 = time.time()
        Agent(task, self.rt, self.choice, True, lambda k, v=None: self.step(v) if k == "say" else None,
              lambda: self.cancel or time.time() > end, thinking=False,
              groups=lambda: {"files", "commands"}).run()
        if self.cancel:
            raise Cancelled()
        took = time.time() - t0
        page = next(iter(sorted(ws.rglob("*.html"))), None)
        if not page:
            raise RuntimeError("the Agent made no page" + (" in 20 minutes" if time.time() > end else ""))
        steps = [{"do": "type", "on": "#bill", "text": "80"}, {"do": "type", "on": "#tip", "text": "25"},
                 {"do": "click", "on": "Calculate"}, {"do": "expect", "text": "100", "on": "#total"}]
        j = run_app(page, steps, self.dir / "agent-app.png")
        good = not j["errors"] and all(s.get("ok") for s in j.get("tried", [])) and bool(j.get("tried"))
        calls = task.data["stats"]["llm_calls"]
        return {"value": seconds(took), "rating": min(grade(took, 150, 400, 900, True), 4 if good else 0),
                "means": f"It planned, wrote and tested a small web app in {calls} steps. " + (
                    "Tried afterwards by the benchmark: it works." if good else "Tried afterwards by the benchmark: the app did NOT "
                    "give the right total."), "numbers": {"job_s": round(took), "steps": calls, "works": good}}

    # ------------------------------------------------------------------ internet
    def t_search(self) -> dict:
        from . import research
        self.step("Starting the search tool…")
        self.rt.start_searxng(self.step)
        t0 = time.time()
        hits = research.search("height of Mount Everest in metres")
        took = time.time() - t0
        if not hits:
            raise RuntimeError(research.no_results_reason())
        return {"value": f"{len(hits)} results", "rating": grade(took, 3, 7, 15, True),
                "means": f"One search takes {seconds(took)}. Searches go through the kit's own SearXNG, without an account.",
                "numbers": {"search_s": round(took, 1), "hits": len(hits)}}

    def t_research(self) -> dict:
        self.need_chat()
        from . import research
        box = {"a": "", "pages": 0}

        def emit(k, v=None):
            if k == "answer":
                box["a"] = v or ""
            elif k == "step":
                self.step(v)
            elif k == "source" and (v or {}).get("state") == "used":
                box["pages"] += 1
        self.rt.start_searxng(self.step)
        t0 = time.time()
        research.run("In which year was the first Raspberry Pi 4 released, and with how many GB of memory at most in that year?", "quick", False,
                     emit, Deadline(self, 600), self.rt.page_reader())
        took = time.time() - t0
        good = "2019" in box["a"] and bool(re.search(r"\b4 ?GB", box["a"], re.I))
        return {"value": seconds(took), "rating": min(grade(took, 60, 150, 400, True), 4 if good else 1),
                "means": ("The answer was right" if good else "The answer was wrong or incomplete") + ", with its sources. "
                "Deeper questions take several times as long.", "numbers": {"research_s": round(took), "right": good}}

    def t_browser(self) -> dict:
        self.need_chat()
        t0 = time.time()
        a = self.tool("browse_web", task="On https://books.toscrape.com open the category Travel and find the cheapest book there. "
                                         "Give its title and price.")
        took = time.time() - t0
        self.rt._kill("browser")
        good = "23.21" in a or "little dribbling" in a.lower()
        return {"value": seconds(took), "rating": min(grade(took, 60, 150, 400, True), 4 if good else 1),
                "means": f"It {'found' if good else 'did NOT find'} the cheapest book in one part of a practice shop by itself.",
                "numbers": {"browse_s": round(took), "right": good}}

    # ------------------------------------------------------------------ voices and listening
    def say(self, body: dict) -> dict:
        req = urllib.request.Request(f"http://127.0.0.1:{PORTS['speech']}/speak", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=900) as r:
            j = json.load(r)
        if j.get("error"):
            raise RuntimeError(j["error"])
        return j

    def t_speak(self) -> dict:
        self.chat_off()
        self.step("Starting the voices on the processor…")
        self.free("comfy")
        self.rt.start_speech([], self.step)
        body = {"engine": "kokoro", "voice": "af_heart", "speed": 1.0, "exaggeration": .5, "cfg": .5}
        self.keep(self.say({**body, "text": "Hello there, this is the first sentence."})["path"], "first.wav")     # loads the voice
        self.step("Reading a text aloud…")
        t0 = time.time()
        j = self.say({**body, "text": SPEECH})
        took = time.time() - t0
        self.samples["speech"] = self.keep(j["path"], "read aloud.wav")
        (self.dir / "first.wav").unlink(missing_ok=True)
        x = j["seconds"] / max(took, 1e-3)
        return {"value": f"{x:.1f}× as fast as speech", "rating": grade(x, 3, 1.2, 0.6),
                "means": f"{j['seconds']:.0f} seconds of speech took {seconds(took)} on the processor, so it does not need the "
                         f"graphics card. A 10-minute text takes about {seconds(600 / x)}.", "numbers": {"speak_x": round(x, 2)}}

    def t_hear(self) -> dict:
        from .agent import checks
        f = self.samples.get("speech")
        if not f:
            raise Skip("Reading aloud did not work, so there was nothing to listen to.")
        self.step("Writing down what was said…")
        t0 = time.time()
        text = checks.transcribe(f, False, self.stopped)["text"]
        took = time.time() - t0
        from . import audio
        x = audio.duration(f) / max(took, 1e-3)
        share = checks.heard_share(SPEECH, text)
        return {"value": f"{share:.0%} of the words", "rating": min(grade(x, 2, 0.8, 0.3), 4 if share >= .9 else 3 if share >= .75 else 1),
                "means": f"It wrote down the sentence read aloud before, {x:.1f}× as fast as it was spoken.",
                "numbers": {"hear_x": round(x, 2), "heard": round(share, 2)}}

    def t_clone(self) -> dict:
        f = self.samples.get("speech")
        card = self._media_card("speech")
        if not f or not card:
            raise Skip("Reading aloud did not work, so there was no voice to copy.")
        from .agent import checks
        from .runtime import HOME
        self.rt.stop_tool()
        voice = HOME / "voices" / "benchmarkvoice.wav"
        voice.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, voice)                                   # the kit's own computer voice, nobody's real one
        try:
            self.step("Loading the voice copier…")
            self.rt.start_speech([card.index], self.step)
            body = {"engine": "chatterbox", "voice": "benchmarkvoice", "speed": 1.0, "exaggeration": .5, "cfg": .5}
            t0 = time.time()
            self.keep(self.say({**body, "text": "This is a first try of the copied voice."})["path"], "first.wav")
            load = time.time() - t0
            self.step("Speaking with the copied voice…")
            t0 = time.time()
            text = "The blue umbrella is still in the library, and the rain starts on Thursday."
            j = self.say({**body, "text": text})
            took = time.time() - t0
        finally:
            voice.unlink(missing_ok=True)
        out = self.keep(j["path"], "copied voice.wav")
        (self.dir / "first.wav").unlink(missing_ok=True)
        share = checks.heard_share(text, checks.listen(out, 60, self.stopped) or text)
        x = j["seconds"] / max(took, 1e-3)
        self.free("speech")
        return {"value": f"{x:.1f}× as fast as speech", "rating": min(grade(x, 1.5, .7, .3), 4 if share >= .7 else 1),
                "means": f"{share:.0%} of the words were understood. The first use waits {seconds(load)} for loading.",
                "numbers": {"clone_x": round(x, 2), "heard": round(share, 2)}}

    # ------------------------------------------------------------------ documents and apps
    def t_ocr(self) -> dict:
        self.chat_off()
        self.step("Reading a scanned page…")
        ctx = self.ctx()
        p = ctx.ws / "page.png"
        lines = ["Invoice 2047", "Two garden chairs   58.00", "One copper lamp   31.50", "Total to pay   89.50"]
        draw_page(p, lines)
        t0 = time.time()
        text = self.tool("read_text", file="page.png")
        took = time.time() - t0
        want = [w for ln in lines for w in ln.lower().split()]
        share = sum(w in text.lower() for w in want) / len(want)
        return {"value": f"{share:.0%} of the words", "rating": min(grade(took, 8, 20, 60, True), 4 if share >= .9 else 2 if share >= .7 else 0),
                "means": f"A small scanned bill was read in {seconds(took)} on the processor.",
                "numbers": {"ocr_s": round(took, 1), "read": round(share, 2)}}

    def t_app(self) -> dict:
        self.chat_off()
        self.step("Trying a small web app in the test browser…")
        ws = self.ctx().ws / "app"
        ws.mkdir(exist_ok=True)
        (ws / "index.html").write_text("<!doctype html><title>Counter</title><h1>Counter</h1><button onclick=\"n.textContent="
                                       "+n.textContent+1\">Add one</button><p id=n>0</p>")
        steps = [{"do": "click", "on": "Add one"}, {"do": "click", "on": "Add one"}, {"do": "expect", "text": "2", "on": "#n"}]
        t0 = time.time()
        j = run_app(ws / "index.html", steps, self.ctx().ws / "app.png")
        took = time.time() - t0
        good = not j["errors"] and len(j.get("tried", [])) == 3 and all(s.get("ok") for s in j["tried"])
        return {"value": "Works" if good else "Wrong", "rating": grade(took, 10, 25, 60, True) if good else 0,
                "means": f"It opened the app, pressed its button twice and saw the right number, in {seconds(took)}." if good else
                "The test browser did not see the right result: " + json.dumps(j.get("tried"))[:200], "numbers": {"app_s": round(took, 1)}}

    # ------------------------------------------------------------------ pictures, music, video
    def chat_off(self) -> None:
        """The chat tests are over: its memory and processor time go to the tests that follow."""
        if self.rt.llm.choice is not None:
            self.step("Unloading the chat model…")
            self.rt.llm.stop()
            self.free("browser", "searxng", "pages")

    def free(self, *names: str) -> None:
        for n in names:
            if self.rt.running(n):
                self.rt._kill(n)

    def keep(self, path: str, name: str) -> Path:
        """Move a result out of the user's own media folder into this benchmark's folder."""
        dst = self.dir / name
        shutil.move(path, dst)
        return dst

    def comfy_up(self, gpu: hw.Gpu | None = None) -> None:
        g = gpu or self.media
        if self.rt.llm.choice is not None or self.rt.running("speech"):
            self.step("Unloading the chat model to give the picture tool the card…")
            self.rt.llm.stop()
            self.free("speech", "browser", "searxng", "pages")
            time.sleep(1)
        self.step("Starting the picture and music tool…")
        self.rt.start_comfy([g.index] if g else [], "auto", self.step)

    def make(self, job: dict, name: str, limit: float) -> tuple[Path, float]:
        from . import comfy
        self.comfy_up()
        box: dict = {}

        def emit(k, v=None):
            if k == "result":
                box["f"] = v
            elif k == "step" and not self.cancel:
                self.emit("step", f"{name}: {v}")
        w = Deadline(self, limit)
        t0 = time.time()
        try:
            comfy.run_job(job, emit, w)
        except RuntimeError:
            if self.cancel:
                raise Cancelled()
            if w.late():
                raise RuntimeError(f"it was not finished after {seconds(limit)}")
            raise
        if "f" not in box:
            raise RuntimeError("no file came back")
        took = time.time() - t0
        f = Path(box["f"])
        return self.keep(str(f), name + f.suffix), took

    def record_media(self, key: str, took: float, first: bool) -> None:
        g = self.media
        self.measured["media"][key] = {"seconds": round(took), "gpu": short_name(g.name) if g else "processor", "offload": "auto",
                                       "when": time.strftime("%Y-%m-%d %H:%M"), "first_run_includes_loading": first, "here": True}

    def t_picture_first(self) -> dict:
        from .agent import checks
        f, took = self.make({"mode": "image", "preset": "draft", "prompt": PICTURE, "seed": 7}, "Draft picture", 2400)
        chk = checks.check_picture(f)
        if "PROBLEM" in chk:
            raise RuntimeError(chk)
        self.samples["picture"] = f
        self.record_media("image/draft", took, True)
        return {"value": seconds(took), "rating": grade(took, 60, 150, 400, True),
                "means": "Includes loading the picture model. Later pictures are faster (next line).", "numbers": {"first_s": round(took, 1)}}

    def t_picture_next(self) -> dict:
        from .agent import checks
        f, took = self.make({"mode": "image", "preset": "std", "prompt": PICTURE, "seed": 8}, "Standard picture", 2400)
        chk = checks.check_picture(f, 1024, 1024)
        if "PROBLEM" in chk:
            raise RuntimeError(chk)
        self.samples["picture"] = f
        self.record_media("image/std", took, False)
        return {"value": seconds(took), "rating": grade(took, 15, 45, 120, True),
                "means": f"1024 × 1024 pixels on {short_name(self.media.name) if self.media else 'the processor'}: about "
                         f"{max(1, 3600 / took):.0f} pictures an hour.", "numbers": {"next_s": round(took, 1)}}

    def t_picture_card(self, g: hw.Gpu) -> dict:
        self.free("comfy")
        keep, self.media = self.media, g
        try:
            self.make({"mode": "image", "preset": "draft", "prompt": PICTURE, "seed": 7}, f"Draft picture card {g.index}", 1800)
            _, took = self.make({"mode": "image", "preset": "std", "prompt": PICTURE, "seed": 8}, f"Standard picture card {g.index}", 1800)
        finally:
            self.media = keep
            self.free("comfy")
        return {"value": seconds(took), "rating": grade(took, 15, 45, 120, True), "means": "Each picture after the first, at 1024 × 1024.",
                "numbers": {"next_s": round(took, 1), "card": g.index, "card_name": g.name}}

    def t_bigger(self) -> dict:
        f = self.samples.get("picture")
        if not f:
            raise Skip("There was no picture to make bigger.")
        out, took = self.make({"mode": "upscale", "image": str(f), "scale": 2, "preset": ""}, "Bigger picture", 900)
        from .agent import checks
        chk = checks.check_picture(out)
        if "PROBLEM" in chk:
            raise RuntimeError(chk)
        return {"value": seconds(took), "rating": grade(took, 12, 40, 120, True), "means": "Twice as wide and twice as high, sharpened.",
                "numbers": {"bigger_s": round(took, 1)}}

    def t_cutout(self) -> dict:
        f = self.samples.get("picture")
        if not f:
            raise Skip("There was no picture to cut out.")
        self.step("Cutting out the subject…")
        src = self.ctx().ws / "fox.png"
        shutil.copy2(f, src)
        t0 = time.time()
        text = self.tool("cut_out", file="fox.png")
        took = time.time() - t0
        if "PROBLEM" in text:
            raise RuntimeError(text.split("PROBLEM: ")[-1])
        shutil.move(self.ctx().ws / "fox-cutout.png", self.dir / "Cut out.png")
        return {"value": seconds(took), "rating": grade(took, 12, 40, 120, True),
                "means": "Runs on the processor, so it works on any PC, also while the card is busy.", "numbers": {"cutout_s": round(took, 1)}}

    def t_song(self) -> dict:
        from .agent import checks
        f, took = self.make({"mode": "music", "preset": "30s", "prompt": "upbeat indie pop, acoustic guitar, hand claps, warm male "
                             "vocals, 110 bpm", "lyrics": LYRICS, "seed": 7}, "Song", 3000)
        chk = checks.check_audio(f, "song", "", 30, self.stopped)
        if "PROBLEM" in chk:
            raise RuntimeError(chk.split("PROBLEM: ")[-1])
        self.samples["song"] = f
        self.record_media("music/30s", took, False)
        return {"value": seconds(took), "rating": grade(took, 60, 180, 500, True),
                "means": f"With singing. Time per minute of music, roughly: {seconds(took * 1.3)}.", "numbers": {"song_s": round(took, 1)}}

    def t_split(self) -> dict:
        f = self.samples.get("song")
        if not f:
            raise Skip("There was no song to split.")
        self.free("comfy")
        self.step("Splitting the song into singing, drums, bass and the rest…")
        shutil.copy2(f, self.ctx().ws / f"song{f.suffix}")
        t0 = time.time()
        text = self.tool("split_song", file=f"song{f.suffix}", keep=["vocals"])
        took = time.time() - t0
        if "PROBLEM" in text:
            raise RuntimeError(text.split("PROBLEM: ")[-1])
        return {"value": seconds(took), "rating": grade(took, 40, 90, 240, True), "means": "For 30 seconds of music, on the processor.",
                "numbers": {"split_s": round(took, 1)}}

    def t_video(self) -> dict:
        from .agent import checks
        meas = fit.media_gb("video", "preview") or {}
        self.free("comfy", "speech")
        self.rt.llm.stop()
        time.sleep(1)
        free = hw.machine().ram_free_gb
        if not (self.media and self.media.is_amd) and free < meas.get("ram_gb", 24) - 1:
            raise Skip(f"Needs about {meas.get('ram_gb', 24):.0f} GB of free RAM; {free:.0f} GB is free now. Close other programs and try again.")
        f, took = self.make({"mode": "video", "preset": "preview", "prompt": "A paper boat floating down a rain-filled street gutter, "
                             "close-up, gentle camera follow", "seed": 7}, "Video", 3600)
        chk = checks.check_video(f)
        if "PROBLEM" in chk:
            raise RuntimeError(chk.split("PROBLEM: ")[-1])
        self.record_media("video/preview", took, True)
        five = took * ((fit.media_gb("video", "best") or {}).get("seconds", 394) / 175)
        return {"value": seconds(took), "rating": grade(took, 200, 480, 1200, True),
                "means": f"2 seconds at 480p. A 5-second video in the Best setting takes about {seconds(five)}.",
                "numbers": {"video_s": round(took)}}

    # ------------------------------------------------------------------ what it all means
    def report(self, others: dict, took: float) -> dict:
        r = self.result("chat.write")
        if r:
            load = self.result("chat.load")["numbers"]
            self.chat_numbers.insert(0, {**load, **self.result("chat.read").get("numbers", {}), **self.result("chat.answers").get(
                "numbers", {}), **r["numbers"]})
        for x in self.chat_numbers:
            self._calibrate(x)
        for key, tid in (("image/draft", "pictures.first"), ("image/std", "pictures.next"), ("music/30s", "music.song"),
                         ("video/preview", "video.clip")):
            if key in self.measured["media"]:
                nums = self.result(tid).get("numbers", {})
                self.measured["media"][key].update(vram_gb=nums.get("vram_gb", 0), ram_gb=nums.get("ram_gb", 0))
        m = self.machine
        rep = {"when": time.time(), "stamp": self.stamp, "full": self.full, "cancelled": self.cancel, "seconds": round(took),
               "key": machine_key(m), "folder": str(self.dir),
               "machine": {"cpu": m.cpu_name, "threads": m.cpu_threads, "ram_gb": round(m.ram_total_gb), "ram_gbps": m.ram_gbps,
                           "driver": hw.nvidia_driver(), "gpus": [
                               {"index": g.index, "name": g.name, "gb": round(g.total_gb, 1), "kind": g.kind,
                                "others_gb": round(others.get(g.index, 0), 1),
                                **{k: self.slot.get(g.index, {}).get(k) for k in ("temp", "load", "link", "slowed")}} for g in m.gpus]},
               "results": self.results, "chat": self.chat_numbers,
               "took": {**(self.last or {}).get("took", {}), **{x["id"]: x["seconds"] for x in self.results if x["status"] == "ok"}}}
        rep["changes"] = compare(rep, self.last)
        rep["advice"] = advice(rep, self)
        rep["headline"] = headline(rep)
        for junk in ("work", "tmp"):
            shutil.rmtree(self.dir / junk, ignore_errors=True)
        for f in ("shapes.png", "agent-app.png", "agent-app-phone.png", "agent-app-try.png", "agent-job.json"):
            (self.dir / f).unlink(missing_ok=True)
        if not self.results or (self.cancel and len(self.results) < 3):
            shutil.rmtree(self.dir, ignore_errors=True)
            return rep
        RUNS.mkdir(parents=True, exist_ok=True)
        (RUNS / f"{self.stamp}.json").write_text(json.dumps(rep, indent=1))
        (self.dir / "report.md").write_text(as_text(rep))
        save_measured(self.measured, machine_key(m))
        return rep

    def _calibrate(self, x: dict) -> None:
        """A measured chat model, in the form the launcher's estimates use (fit.py)."""
        found = next(((m, v) for m in self.cat["llms"] for v in m["variants"] if v["id"] == x.get("variant")), None)
        if not found or not x.get("tps"):
            return
        m, v = found
        cards = [g for g in self.machine.gpus if g.index in x["gpus"]]
        body = v["weights_gb"] - v.get("table_gb", 0) + fit.kv_gb(m["id"], x["context"])[0]
        self.measured["llm_runs"].append(dict(
            variant=v["id"], engine=x["engine"], when=time.strftime("%Y-%m-%d %H:%M"), context=x["context"], gpus=x["gpus"],
            gpu_names=[g.name for g in cards], gpu_gbps=min((g.mem_gbps or 300.0 for g in cards), default=0.0),
            ram_gbps=self.machine.ram_gbps, ram_total_gb=round(self.machine.ram_total_gb), gpu_gb=x.get("vram_gb"), ram_gb=x.get("ram_gb"),
            tok_s=x["tps"], prompt_tps=x.get("read_tps"), active_gb=v.get("active_gb", v["weights_gb"]),
            frac_ram=round(min(1.0, max(0.0, 1 - (x.get("vram_gb") or 0) / body)), 3) if cards else 1.0,
            quality=f"{x['right']}/{x['asked']}" if x.get("asked") else None, source="Benchmark"))


class Deadline:
    """What the tools call their worker: .cancelled turns true on Cancel or when the time is up."""

    def __init__(self, bench: Bench, limit: float) -> None:
        self.bench, self.end = bench, time.time() + limit

    def late(self) -> bool:
        return time.time() > self.end

    @property
    def cancelled(self) -> bool:
        return self.bench.cancel or self.late()


# --------------------------------------------------------------------------- helpers
def short_name(name: str) -> str:
    return name.replace("NVIDIA GeForce ", "").replace("NVIDIA ", "").replace("AMD ", "")


def plain_error(e: Exception) -> str:
    s = " ".join(str(e).split()) or type(e).__name__
    low = s.lower()
    if "out of memory" in low:
        s = "The graphics card ran out of memory. Close other programs that use it, then try again."
    elif "refused" in low or "remote end closed" in low or "reset by peer" in low:
        s = "The tool stopped by itself while working (see home/logs)."
    return s[:300]


def machine_key(m: hw.Machine) -> str:
    return "|".join([m.cpu_name, str(round(m.ram_total_gb))] + [g.name for g in m.gpus])


def last_run(machine: hw.Machine) -> dict | None:
    """The newest benchmark of this same hardware."""
    key = machine_key(machine)
    for f in sorted(RUNS.glob("*.json"), reverse=True) if RUNS.is_dir() else []:
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if d.get("key") == key and not d.get("cancelled"):
            return d
    return None


def save_measured(new: dict, key: str) -> None:
    """Numbers from this PC, which fit.py uses before the ones that came with the kit."""
    f = fit.LOCAL
    try:
        d = json.loads(f.read_text())
    except (OSError, ValueError):
        d = {}
    if d.get("key") != key:                      # other hardware: the old numbers no longer count
        d = {"key": key}
    same = {(r["variant"], r["engine"], tuple(r["gpus"])) for r in new["llm_runs"]}
    d["llm_runs"] = new["llm_runs"] + [r for r in d.get("llm_runs", []) if (r["variant"], r["engine"], tuple(r["gpus"])) not in same]
    d["media"] = {**d.get("media", {}), **new["media"]}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, indent=1))


def model_files(cat: dict, v: dict) -> list[Path]:
    from .downloads import files_for
    items = {d["id"]: d for d in cat["downloads"]}
    it = items.get(v.get("download") or "")
    return [f.dest for i in ([it] + [items[n] for n in it.get("needs", []) if n in items] if it else []) for f in files_for(i)]


def forget_files(files: list[Path]) -> None:
    """Drop the files from the system's memory cache, so loading is timed as after switching the PC on."""
    for f in files:
        try:
            fd = os.open(f.resolve(), os.O_RDONLY)
            os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            os.close(fd)
        except OSError:
            pass


def drive_speed(cat: dict) -> tuple[float, str]:
    """GB/s for reading a big model file straight from the drive (no cache), and what kind of drive it is."""
    files = [f for f in (KIT / "models").rglob("*") if f.is_file() and not f.is_symlink()] if (KIT / "models").is_dir() else []
    big = max(files, key=lambda f: f.stat().st_size, default=None)
    if not big or big.stat().st_size < 64 << 20:
        return 0.0, ""
    size, block = big.stat().st_size, 8 << 20
    try:
        fd = os.open(big, os.O_RDONLY | os.O_DIRECT)
    except OSError:
        return 0.0, ""
    buf, done, t0 = mmap.mmap(-1, block), 0, time.time()
    try:
        at = int(random.random() * max(0, size - (1 << 30))) // block * block
        while done < 1 << 30 and time.time() - t0 < 3:
            got = os.preadv(fd, [buf], at + done)
            if got <= 0:
                break
            done += got
    except OSError:
        return 0.0, ""
    finally:
        os.close(fd)
    rate = done / max(time.time() - t0, 1e-6) / 1e9
    return round(rate, 2), drive_kind(big)


def drive_kind(path: Path) -> str:
    dev = os.stat(path).st_dev
    sys_dev = Path(f"/sys/dev/block/{os.major(dev)}:{os.minor(dev)}").resolve()
    disk = sys_dev.parent if (sys_dev / "partition").exists() else sys_dev
    if "/usb" in str(disk):
        return "USB drive"
    try:
        if (disk / "queue" / "rotational").read_text().strip() == "1":
            return "hard disk"
    except OSError:
        return "drive"
    return "NVMe SSD" if disk.name.startswith("nvme") else "SSD"


def draw_shapes(path: Path) -> None:
    """3 red circles, 2 blue squares and a sign with LANTERN 47."""
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    img = QImage(800, 600, QImage.Format_RGB32)
    img.fill(QColor("#f4f1e8"))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#d42020"))
    for x, y in ((60, 60), (330, 210), (620, 70)):
        p.drawEllipse(x, y, 110, 110)
    p.setBrush(QColor("#2050d0"))
    for x, y in ((210, 70), (520, 240)):
        p.drawRect(x, y, 100, 100)
    p.setBrush(QColor("#ffffff"))
    p.setPen(QColor("#222222"))
    p.drawRect(180, 430, 440, 110)
    f = QFont("DejaVu Sans")
    f.setPixelSize(56)
    f.setBold(True)
    p.setFont(f)
    p.drawText(QRect(180, 430, 440, 110), Qt.AlignCenter, "LANTERN 47")
    p.end()
    img.save(str(path))


def draw_page(path: Path, lines: list[str]) -> None:
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    img = QImage(1000, 120 + 90 * len(lines), QImage.Format_RGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    f = QFont("DejaVu Serif")
    f.setPixelSize(36)
    p.setFont(f)
    p.setPen(QColor("#1a1a1a"))
    for i, ln in enumerate(lines):
        p.drawText(80, 110 + 90 * i, ln)
    p.end()
    img.save(str(path))


def run_app(page: Path, steps: list[dict], shot: Path) -> dict:
    """The app tester (tools/check/web_app.py) on one page."""
    plan = shot.with_suffix(".steps.json")
    plan.write_text(json.dumps(steps))
    r = subprocess.run([str(KIT / "envs/browser/bin/python"), str(KIT / "tools/check/web_app.py"), str(page), str(page.parent), str(shot),
                        "-", str(plan)], capture_output=True, text=True, timeout=240)
    plan.unlink(missing_ok=True)
    if r.returncode != 0:
        raise RuntimeError("the test browser failed: " + r.stderr.strip()[-200:])
    return json.loads(r.stdout)


# --------------------------------------------------------------------------- results in words
HEAVY = ("chat.write", "pictures.next", "music.song", "video.clip", "listen.clone")      # whose memory is worth telling
COMPARE = [("chat.write", "tps", "Writing", True), ("chat.read", "read_tps", "Reading", True), ("chat.load", "load_s", "Loading the model", False),
           ("pictures.next", "next_s", "Pictures", False), ("music.song", "song_s", "Songs", False), ("video.clip", "video_s", "Videos", False),
           ("listen.speak", "speak_x", "Reading aloud", True), ("pc.speed", "ram_gbps", "RAM", True), ("pc.speed", "drive_gbps", "The drive", True)]


def compare(new: dict, old: dict | None) -> list[str]:
    """What became 15% or more faster or slower since the last run on this hardware."""
    if not old:
        return []

    def num(rep, tid, key):
        return next((r["numbers"].get(key) for r in rep["results"] if r["id"] == tid and r["status"] == "ok"), None)
    out = []
    for tid, key, name, up in COMPARE:
        a, b = num(old, tid, key), num(new, tid, key)
        if key in ("tps", "read_tps", "load_s") and num(old, "chat.load", "variant") != num(new, "chat.load", "variant"):
            continue                                          # another model: not comparable
        if not a or not b:
            continue
        ratio = b / a if up else a / b
        if ratio >= 1.15:
            out.append(f"{name}: {ratio - 1:.0%} faster than last time")
        elif ratio <= 0.87:
            out.append(f"{name}: {1 - ratio:.0%} slower than last time")
    return out


def headline(rep: dict) -> str:
    by = {r["id"]: r for r in rep["results"]}
    good = [r for r in rep["results"] if r["status"] == "ok"]
    bad = [r for r in rep["results"] if r["status"] == "failed" or (r["status"] == "ok" and r["rating"] == 0)]
    bits = []
    if by.get("chat.write", {}).get("status") == "ok":
        bits.append(f"chats at {by['chat.write']['numbers']['tps'] * WORDS:.0f} words a second")
    for tid, word in (("pictures.next", "makes a picture in"), ("music.song", "a 30-second song in"), ("video.clip", "a short video in")):
        if by.get(tid, {}).get("status") == "ok":
            bits.append(f"{word} {by[tid]['value']}")
    s = "This PC " + (", ".join(bits) if bits else f"passed {len(good)} tests") + "."
    if bad:
        names = [r["title"] if r["group"] == "models" else r["title"][0].lower() + r["title"][1:] for r in bad[:4]]
        s += f" {len(bad)} thing{'s' if len(bad) > 1 else ''} did not work: " + ", ".join(names) + "."
    return s


def best_chat(rep: dict, cat: dict) -> dict | None:
    """The measured model to use: right answers first, then quality, among those that write fast enough."""
    q = {v["id"]: fit.quality(v) for m in cat["llms"] for v in m["variants"]}
    rows = [c for c in rep["chat"] if c.get("tps") and c.get("right", 0) >= 0.75 * c.get("asked", 0)]
    fast = [c for c in rows if c["tps"] >= fit.GOOD_TPS]
    if not fast:
        return max(rows, key=lambda c: c["tps"], default=None)
    top = max(q.get(c["variant"], 0) for c in fast)
    near = [c for c in fast if q.get(c["variant"], 0) >= top - fit.NEAR_QUALITY]
    quick = max(c["tps"] for c in near)
    ok = [c for c in near if c["tps"] * fit.WORTH_SLOWER >= quick]
    return max(ok, key=lambda c: (round(q.get(c["variant"], 0), 1), c["tps"]))


def advice(rep: dict, b: Bench) -> list[dict]:
    """[{"level": "good"|"tip"|"warn", "text", "action": {...} | None}], the most useful first."""
    out: list[dict] = []

    def add(level, text, action=None):
        out.append({"level": level, "text": text, "action": action})
    by = {r["id"]: r for r in rep["results"]}
    m = rep["machine"]
    # --- things that are broken or hold everything back
    for r in rep["results"]:
        if r["status"] == "failed":
            add("warn", f"{r['title']} did not work: {r['means']}", {"kind": "feedback", "label": "Report it"})
    safety = by.get("pc.safety", {})
    if safety.get("status") == "ok" and safety["rating"] < 3:
        add("warn", "AI programs are not fully closed off on this PC. Run setup.sh again; until then keep “Run commands” off.")
    for g in m["gpus"]:
        name = short_name(g["name"])
        gen, width = g.get("link") or (0, 0)
        if g.get("slowed") or (g.get("temp") or 0) >= 86:
            add("warn", f"The {name} got hot ({g['temp']} °C) and slowed itself down. Clean its fans and filters, and give the case more air.")
        if width and width <= 4 and len(m["gpus"]) >= 1:
            add("tip" if width == 4 else "warn", f"The {name} is connected with only {width} PCIe lane{'s' if width > 1 else ''}. Models that "
                "fit completely on it are not affected; models shared with RAM or another card are slower. A slot with 8 or 16 lanes helps.")
        if g["others_gb"] >= 1.2:
            add("tip", f"Other programs hold {g['others_gb']:.1f} GB of the {name}'s memory. Closing them (browsers mostly) leaves more for the AI.")
    # --- which chat model to use
    best = best_chat(rep, b.cat)
    if best:
        s = b.settings
        same = s.get("variant") == best["variant"] and s.get("engine") == best["engine"] and list(s.get("gpus") or []) == list(best["gpus"])
        cards = " + ".join(short_name(g["name"]) for g in m["gpus"] if g["index"] in best["gpus"]) or "the processor"
        text = f"Best chat model of those measured: {best['model']} · {best['size']} on {cards} ({best['tps']:.0f} tokens/s)."
        if best["tps"] < fit.GOOD_TPS:
            text += " It is slow here."
        act = None if same else {"kind": "chat", "label": "Use these settings", "model": next(
            (x["id"] for x in b.cat["llms"] if any(v["id"] == best["variant"] for v in x["variants"])), ""), "variant": best["variant"],
            "engine": best["engine"], "gpus": best["gpus"], "context": best["context"]}
        add("good" if same else "tip", text + (" You already use it." if same else ""), act)
        quick = max((c for c in rep["chat"] if c.get("tps") and c.get("asked")), key=lambda c: c["tps"], default=best)
        if quick["tps"] >= 2.5 * best["tps"]:
            add("good", f"For short, simple questions {quick['size']} ({quick['model']}) is {quick['tps'] / best['tps']:.0f}× faster "
                f"({quick['tps']:.0f} tokens/s); it had {quick.get('right', 0)} of {quick['asked']} answers right, the best model "
                f"{best.get('right', 0)} of {best.get('asked', 0)}.")
        free = [g for g in m["gpus"] if g["index"] not in best["gpus"] and g["gb"] >= 7]
        if free and best["gpus"]:
            add("good", f"The {short_name(free[0]['name'])} stays free, so pictures, songs and videos run on it while the chat model stays loaded.")
    pics = [(r["numbers"]["next_s"], r["numbers"].get("card", b.media.index if b.media else 0)) for r in rep["results"]
            if r["status"] == "ok" and "next_s" in r["numbers"]]
    if len(pics) > 1:
        s, i = min(pics)
        name = short_name(next(g["name"] for g in m["gpus"] if g["index"] == i))
        add("good", f"The {name} (card {i}) is the fastest for pictures: {seconds(s)} each.")
    # --- what limits this PC
    sp = by.get("pc.speed", {}).get("numbers", {})
    chat = rep["chat"][0] if rep["chat"] else {}
    if chat and chat.get("tps", 99) < 9:
        if chat.get("gpus") and chat.get("ram_gb", 0) > 6 and m["ram_gbps"] < 20:
            add("tip", f"Your RAM ({m['ram_gbps']:.0f} GB/s) is what slows the chat model down: part of it does not fit on the cards. A smaller "
                "model that fits completely on the cards is much faster.", {"kind": "downloads", "label": "See models"})
        elif not chat.get("gpus"):
            add("tip", "The chat model runs on the processor. Any NVIDIA card with 8 GB or more makes it many times faster.")
    if sp.get("drive_gbps") and sp["drive_gbps"] < 0.25:
        add("tip", f"The kit is on a slow {sp['drive_kind']} ({sp['drive_gbps'] * 1000:.0f} MB/s). Moving its folder to an SSD makes loading "
            "models several times faster; once loaded, the speed is the same.")
    if m["ram_gb"] < 15:
        add("tip", f"{m['ram_gb']} GB of RAM is little for AI: with 32 GB, bigger models and video would work.")
    # --- what is missing and would run here
    vram = max((g["gb"] for g in m["gpus"]), default=0)
    items = {d["id"]: d for d in b.cat["downloads"]}
    miss = [("flux2-klein-4b", "pictures", vram >= 5.5), ("ace-step-15", "songs", vram >= 5.5), ("kokoro", "reading aloud", True),
            ("whisper-base", "writing down speech", True), ("birefnet-lite", "cutting out backgrounds", True),
            ("wan22-14b", "videos", vram >= 7.5 and m["ram_gb"] >= 30)]
    lack = [(i, w) for i, w, fits in miss if fits and i in items and not b.got(i)]
    if lack:
        add("tip", "Not downloaded yet, but it would run here: " + ", ".join(w for _, w in lack) + ".", {"kind": "downloads", "label": "Downloads"})
    see = by.get("chat.see", {})
    if see.get("status") == "skipped" and "picture reader" in see.get("means", ""):
        add("tip", "Your chat model cannot see pictures yet: its picture reader is a small download.", {"kind": "downloads", "label": "Downloads"})
    order = {"warn": 0, "tip": 1, "good": 2}
    return sorted(out, key=lambda a: order[a["level"]])


def as_text(rep: dict) -> str:
    """The report as Markdown (saved next to the samples; also what Copy gives)."""
    m = rep["machine"]
    out = [f"# Benchmark of this PC, {time.strftime('%d %b %Y %H:%M', time.localtime(rep['when']))} ({'full' if rep['full'] else 'quick'}, "
           f"{seconds(rep['seconds'])})", "", rep["headline"], "",
           f"- Processor: {m['cpu']} ({m['threads']} threads), {m['ram_gb']} GB RAM at {m['ram_gbps']:.0f} GB/s"]
    for g in m["gpus"]:
        gen, width = g.get("link") or (0, 0)
        out.append(f"- Card {g['index']}: {g['name']}, {g['gb']:.0f} GB" + (f", PCIe {gen}.0 x{width}" if width else "") +
                   (f", up to {g['temp']} °C" if g.get("temp") else "") + (f", {g['others_gb']:.1f} GB used by other programs" if g["others_gb"] >= .3 else ""))
    if m["driver"]:
        out.append(f"- NVIDIA driver {m['driver']}")
    if rep["advice"]:
        out += ["", "## What to do with this", ""] + [f"- {a['text']}" for a in rep["advice"]]
    if rep["changes"]:
        out += ["", "## Since last time", ""] + [f"- {c}" for c in rep["changes"]]
    for gid, title in GROUPS:
        rows = [r for r in rep["results"] if r["group"] == gid]
        if not rows:
            continue
        out += ["", f"## {title}", "", "| Test | Result | | What it means |", "|---|---|---|---|"]
        for r in rows:
            mark = RATING[r["rating"]] if r["rating"] is not None else "Skipped"
            mem = r["numbers"].get("vram_gb") or 0
            extra = f" Peak memory: {mem:.1f} GB on the cards, {r['numbers'].get('ram_gb', 0):.0f} GB RAM." if mem >= .5 and r["id"] in HEAVY else ""
            out.append(f"| {r['title']} | {r['value'] or '–'} | {mark} | {(r['means'] + extra).replace('|', '/')} |")
    return "\n".join(out) + "\n"


def main() -> None:
    import argparse
    import sys
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--only", default="", help="groups, e.g. chat,pictures: " + ", ".join(g for g, _ in GROUPS))
    ap.add_argument("--catalog", action="store_true", help="also keep the numbers in catalog/measured.json (for the developers)")
    a = ap.parse_args()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QGuiApplication
    keep = QGuiApplication(sys.argv[:1])      # (the test pictures need fonts)
    assert keep is not None
    from .downloads import load_catalog
    from .runtime import Runtime
    rt = Runtime()
    b = Bench(rt, load_catalog(), a.full, only=[x for x in a.only.split(",") if x])
    print(f"{sum(not t.skip for t in b.tests)} tests, about {seconds(b.total_guess())}", flush=True)

    def emit(k, v):
        if k == "result":
            print(f"  {v['title']}: {v['value'] or v['status']} ({v['seconds']} s) {v['means']}", flush=True)
        elif k == "report":
            print("\n" + as_text(v), flush=True)
    try:
        b.run(emit)
        if a.catalog:
            f = KIT / "catalog" / "measured.json"
            d = json.loads(f.read_text())
            new = {(r["variant"], r["engine"], tuple(r["gpu_names"])) for r in b.measured["llm_runs"]}
            d["llm_runs"] = b.measured["llm_runs"] + [r for r in d["llm_runs"] if (r["variant"], r["engine"], tuple(r["gpu_names"])) not in new]
            d["media"].update({k: {x: y for x, y in v.items() if x != "here"} for k, v in b.measured["media"].items()})
            f.write_text(json.dumps(d, indent=1))
    finally:
        rt.stop_all()


if __name__ == "__main__":
    main()
