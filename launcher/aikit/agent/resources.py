"""Who gets the graphics card while a task runs.

The chat model drives the task; pictures, video, music (ComfyUI) and voices (speech worker) need a card
too. In order of preference:
1. a card the chat model does not use, with room (e.g. the chat model on two cards, tools on a third)
2. room left beside the chat model on its own card (small tools such as Kokoro)
3. "keep the chat model loaded" (the user's choice, only with enough RAM): ComfyUI keeps its weights in RAM
   and uses the little graphics memory that is left
4. otherwise swap: unload the chat model, run the tool, load the chat model again when it is needed
   (a minute or two each way; the task batches tool calls to swap rarely)
"""
from __future__ import annotations

import os
import shutil
import time

from .. import hw
from ..engines import LlmChoice, slot_dir

# peak graphics memory / RAM in GB (catalog/measured.json, RTX 2070); speech: Kokoro + Chatterbox loaded
GPU_NEED = {"comfy": 6.6, "speech": 3.2}
RAM_NEED = {"comfy": 19.5, "speech": 5.0}
HELPER_RAM = 12.0          # GB of RAM for each further picture tool on another card (it reads the picture model once more)
SIDE_MARGIN = 0.4          # GB kept free on a shared card
MIN_NOVRAM = 1.2           # GB ComfyUI needs on the card with its weights in RAM


class Resources:
    def __init__(self, rt, choice: LlmChoice, keep_llm: bool, say) -> None:
        self.rt = rt
        self.choice = choice
        self.keep_llm = keep_llm
        self.say = say
        self.placed: dict[str, tuple[list[int], str]] = {}   # service -> (cards, offload)
        self.swaps = 0
        self.swap_seconds = 0.0
        self.started: set[str] = set()        # services this task started (stopped again at the end)
        self.parked: str | None = None        # the conversation saved to a file while a tool had the card
        self.restored = 0                     # swaps that did not have to read the conversation again

    # ----------------------------------------------------------------- the chat model
    def llm_up(self) -> bool:
        return self.rt.llm.choice is not None and self.rt.llm.choice.key() == self.choice.key() and self.rt.llm.ready()

    def need_llm(self) -> None:
        if self.llm_up():
            return
        t0 = time.time()
        self.rt.stop_helpers()
        for svc in ("comfy", "speech"):            # the chat model's cards must be empty for it to load as measured
            cards, where = self.placed.get(svc, ([], ""))
            if where == "cpu" or (svc == "speech" and self.rt.keys.get("speech") == ()):
                continue                           # on the CPU: not in the way
            if self.rt.running(svc) and (not cards or set(cards) & set(self.choice.gpus)):
                self.say(f"Unloading {self.name(svc)} to load the chat model again…")
                self.rt._kill(svc)
                self.placed.pop(svc, None)
        self.say("Loading the chat model…")
        last = None
        for attempt in range(3):
            try:
                self.rt.start_llm(self.choice, lambda line: self.say(line[:160]))
                if self.rt.llm.ready():
                    break
            except Exception as e:     # a crashed or half-started server: stop it and try again
                last = e
                self.say(f"The chat model did not start ({e}); trying again…")
                try:
                    self.rt.llm.stop()
                except Exception:
                    pass
                time.sleep(5 * (attempt + 1))
        else:
            raise RuntimeError(f"the chat model would not start: {last}")
        self.unpark()
        self.swap_seconds += time.time() - t0

    def park(self) -> None:
        """Before the chat model unloads: save the conversation it holds (Qwen4 on Strata: about 40 KB a token, so
        up to a few GB for a long task), so that after the reload it carries on instead of reading everything again.
        Skipped when the drive is nearly full: reading it again is slower, but fills nothing."""
        self.drop_parked()
        if shutil.disk_usage(slot_dir()).free < 8 * 2**30:
            return
        name = f"task-{os.getpid()}-{int(time.time())}.bin"
        t0 = time.time()
        if self.rt.llm.slot("save", name):
            self.parked = name
            self.say(f"Saved the conversation the model holds ({time.time() - t0:.0f} s).")
        else:
            (slot_dir() / name).unlink(missing_ok=True)   # a save cut short (a full drive) leaves nothing behind

    def unpark(self) -> None:
        if not self.parked:
            return
        t0 = time.time()
        if self.rt.llm.slot("restore", self.parked):
            self.restored += 1
            self.say(f"Put the conversation back ({time.time() - t0:.0f} s); nothing to read again.")
        self.drop_parked()

    def keep(self, tokens: int) -> str | None:
        """Another conversation is about to use the chat model (research's page reader, the browser agent, a look
        at pictures, the fresh-eyes review). The server holds one conversation, so afterwards it would read the
        whole task again (measured: 12-18 s after each research, 200 s on a long task). Save it first (a few
        seconds); give() puts it back. None: not worth it (short) or not possible."""
        if tokens < 6000 or not self.llm_up() or self.parked:
            return None
        try:
            if shutil.disk_usage(slot_dir()).free < 8 * 2**30:
                return None
        except OSError:
            return None
        name = f"kept-{os.getpid()}-{int(time.time() * 1000)}.bin"
        if self.rt.llm.slot("save", name):
            return name
        (slot_dir() / name).unlink(missing_ok=True)
        return None

    def give(self, name: str | None) -> bool:
        """Put a conversation saved by keep() back. True when the next step needs no reading again. Only into
        the same model (a swap in between loads it again: the file still fits)."""
        if not name:
            return False
        try:
            return self.llm_up() and self.rt.llm.slot("restore", name)
        finally:
            (slot_dir() / name).unlink(missing_ok=True)

    def drop_parked(self) -> None:
        if self.parked:
            (slot_dir() / self.parked).unlink(missing_ok=True)
            self.parked = None

    # ----------------------------------------------------------------- tools
    @staticmethod
    def name(svc: str) -> str:
        return {"comfy": "the picture/video/music tool", "speech": "the voice tool"}.get(svc, svc)

    def need(self, svc: str, cpu: bool = False, signed_in: bool = False, chrome: bool = False) -> None:
        """Start a service for a tool. cpu=True (Kokoro voices): the CPU is fine, so the chat model
        stays loaded; a voice tool already running on a card is used as it is."""
        if svc == "speech":
            on_cpu = self.rt.running("speech") and self.rt.keys.get("speech") == ()
            if cpu:
                if self.rt.running("speech"):
                    return
                self.say("Starting the voice tool on the CPU…")
                self.rt.start_speech([], lambda line: self.say(line))
                self.placed["speech"] = ([], "cpu")
                self.started.add("speech")
                return
            if on_cpu:                             # a recorded voice (Chatterbox) needs a graphics card
                self.rt._kill("speech")
                self.placed.pop("speech", None)
        if svc == "llm":
            return self.need_llm()
        if svc == "searxng":
            if not self.rt.running("searxng"):
                self.started.add("searxng")
            return self.rt.start_searxng(lambda line: self.say(line))
        if svc == "browser":
            if not self.rt.browser_is(signed_in, chrome):
                self.need_llm()
                self.started.add("browser")
                self.rt.start_browser_ui(f"{self.choice.model['title']} {self.choice.variant['title']}",
                                         lambda line: self.say(line), window=False,
                                         vision=bool(getattr(self.choice, "vision", False)), signed_in=signed_in, chrome=chrome)
            return
        if self.rt.running(svc):
            return
        cards, offload = self.place(svc)
        self.say(f"Starting {self.name(svc)}…")
        if svc == "comfy":
            self.rt.start_comfy(cards, offload, lambda line: self.say(line))
        else:
            self.rt.start_speech(cards, lambda line: self.say(line))
        self.placed[svc] = (cards, offload)
        self.started.add(svc)

    def place(self, svc: str) -> tuple[list[int], str]:
        need = GPU_NEED[svc]
        from ..runtime import media_card_ok
        gpus = [g for g in hw.gpus() if media_card_ok(g, svc)]   # RTX; GTX with the CUDA 12.6 build; AMD (Vulkan)
        if not gpus:
            return [], "auto"
        llm_on = self.rt.llm.ready()
        mine = set(self.choice.gpus) if llm_on else set()
        for svc2, (cards, _) in self.placed.items():   # a tool already running holds its card too
            if svc2 != svc and self.rt.running(svc2):
                mine |= set(cards)
        free = sorted(gpus, key=lambda g: (not g.is_rtx, -g.free_gb))   # RTX first: far faster
        for g in free:                                 # 1. a card of its own
            if g.index not in mine and g.free_gb >= need:
                return [g.index], "auto"
        if llm_on:
            for g in free:                             # 2. room beside the chat model
                if g.free_gb >= need + SIDE_MARGIN:
                    return [g.index], "auto"
            ram = hw.machine().ram_free_gb
            if self.keep_llm and svc == "comfy" and ram >= RAM_NEED[svc] + 3 and free[0].free_gb >= MIN_NOVRAM:
                self.say("Keeping the chat model loaded; the picture/music tool works from RAM (slower).")
                return [free[0].index], "none"         # 3. weights in RAM
            self.swap_out(svc)                         # 4. swap
        for svc2 in ("comfy", "speech"):              # the other GPU tool goes too if it blocks the card
            if svc2 != svc and self.rt.running(svc2) and self.rt.keys.get(svc2) != ():
                left = max((g.free_gb for g in hw.gpus() if media_card_ok(g, svc)), default=0)
                if left < need:
                    self.rt._kill(svc2)
                    self.placed.pop(svc2, None)
        best = max(gpus, key=lambda g: (g.is_rtx, g.free_gb))
        return [best.index], "auto"

    def helpers(self, jobs: int) -> list[int]:
        """Several pictures to make: start the picture tool on further free NVIDIA cards too. Gives the ports to use, the main one first."""
        from .. import PORTS
        from ..runtime import media_card_ok
        ports, busy = [PORTS["comfy"]], set(self.choice.gpus) if self.rt.llm.ready() else set()
        for cards, _ in self.placed.values():
            busy |= set(cards)
        main = self.rt.keys.get("comfy") or ((),)
        if jobs < 2 or not main[0]:                 # (on an AMD card or the processor: one after another)
            return ports
        busy |= set(main[0])
        for g in sorted(hw.gpus(), key=lambda g: (not g.is_rtx, -g.free_gb)):
            n = len(ports)
            if n >= min(jobs, 4) or hw.machine().ram_free_gb < HELPER_RAM + 2:
                break
            if g.is_amd or g.index in busy or g.free_gb < GPU_NEED["comfy"] or not media_card_ok(g):
                continue
            try:
                self.say(f"Using {g.name} as well…")
                ports.append(self.rt.start_comfy([g.index], "auto", lambda line: self.say(line), helper=n))
            except Exception as e:  # noqa: BLE001 - the main one does the work alone then
                self.say(f"{g.name} could not help ({str(e)[:80]}).")
                break
        return ports

    def release(self) -> None:
        """The task is over: stop the tools it started (the chat model stays loaded for the chat)."""
        self.rt.stop_helpers()
        for svc in ("comfy", "speech", "browser", "searxng"):
            if svc in self.started and self.rt.running(svc):
                self.rt._kill(svc)
        if "searxng" in self.started:
            self.rt._kill("pages")                 # research's hidden page reader (started when a page needs it)
        self.placed.clear()
        self.drop_parked()

    def swap_out(self, svc: str) -> None:
        self.say(f"Unloading the chat model so {self.name(svc)} fits on the graphics card…")
        t0 = time.time()
        self.park()
        self.rt.llm.stop()
        for _ in range(20):                       # give the driver a moment to hand the memory back
            if max((g.free_gb for g in hw.gpus()), default=0) >= GPU_NEED[svc]:
                break
            time.sleep(0.5)
        self.swaps += 1
        self.swap_seconds += time.time() - t0

    def make_room(self, svc: str) -> None:
        """A tool ran out of graphics memory beside the chat model: give it the card to itself."""
        self.rt._kill(svc)
        self.placed.pop(svc, None)
        if self.rt.llm.ready():
            self.swap_out(svc)
        self.need(svc)
