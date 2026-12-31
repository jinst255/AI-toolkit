"""Start, stop and watch the model servers.

* Strata: RTX cards (Turing or newer). Runs Strata packs and the GGUF builds it supports.
* llama.cpp: any NVIDIA card (CUDA 12.8 build: Pascal GTX 10xx and newer), Vulkan, or CPU only.

Both speak the OpenAI API on 127.0.0.1:PORTS["llm"]. The launcher keeps a server loaded while
you switch between tools that use the same model and settings (loading takes minutes).
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from . import DATA, PORTS, fit, hw, plat

LOGS = DATA / "home" / "logs"


@dataclass
class LlmChoice:
    model: dict                 # catalog entry of the model
    variant: dict               # catalog entry of the size/build
    context: int = 32768
    gpus: list[int] = field(default_factory=list)   # chosen GPU indexes; [] = CPU only
    engine: str = "strata"      # "strata" or "llama.cpp"
    cpu_moe_layers: int = -1    # llama.cpp: expert layers kept in RAM; -1 = let llama.cpp fit it (--fit)
    thinking: bool = True
    port: int = PORTS["llm"]
    vision: bool = False        # the model can look at pictures (when its picture reader is here)

    def key(self) -> tuple:
        return (self.variant["id"], self.context, tuple(self.gpus), self.engine, self.cpu_moe_layers, self.port,
                self.vision and bool(vision_file(self.model, self.variant, self.engine)))


def vision_file(model: dict, variant: dict, engine: str) -> Path | None:
    """The picture reader for this model and engine, if it is downloaded (Strata: *-Vision.strata next to its
    packs; llama.cpp: an mmproj*.gguf next to the model file)."""
    if engine == "strata":
        root = DATA / "models" / "strata" / "models"
        for d in sorted(root.glob(model.get("id", "?") + "*")) if root.is_dir() else []:
            for f in d.glob("*-Vision.strata"):
                if f.with_name(f.name + ".done").exists() or f.with_name(f.name + ".ok").exists():
                    return f
        return None
    g = variant.get("gguf")
    if not g:
        return None
    for f in sorted((DATA / g).parent.glob("mmproj*.gguf")):
        if f.with_name(f.name + ".ok").exists():
            return f
    return None


def slot_dir() -> Path:
    """Where the chat model parks a conversation while a tool has the graphics card (deleted when put back)."""
    d = DATA / "home" / "slots"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def strata_slot_path(variant: dict) -> None:
    """Strata turns slot save/restore on with "slot_save_path" in the model's installed config (strata launch
    builds each start's config from it). Written once; a config that cannot be read is left alone."""
    model = variant.get("strata_model")
    if not model:
        return
    folder = DATA / "home" / ".local" / "share" / "strata" / "install"
    f = folder / f"strata-{variant.get('strata_family', '')}-{model}.json".lower()   # Strata's tag: family + build
    try:
        cfg = json.loads(f.read_text())
        if cfg.get("slot_save_path") == str(slot_dir()):
            return
        cfg["slot_save_path"] = str(slot_dir())
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=2))
        tmp.replace(f)
    except (OSError, ValueError):
        pass


def _get(url: str, timeout: float = 2.0):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        body = r.read().decode()
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return body


def _engine_log_tail(lines: int = 60) -> str:
    """The end of Strata's newest engine log (the reason a start failed)."""
    logs = sorted((DATA / "home" / ".local" / "state" / "strata" / "launch").glob("*.engine.log"),
                  key=lambda p: p.stat().st_mtime)
    if not logs:
        return ""
    try:
        tail = logs[-1].read_text(errors="replace").splitlines()[-lines:]
    except OSError:
        return ""
    return f"--- end of {logs[-1].name} ---\n" + "\n".join(tail) + "\n"


def strata_env() -> dict:
    """Strata runs outside the tool sandboxes (it only serves 127.0.0.1), and `strata launch` can fetch
    engine updates by itself. While "No internet" is on it is told not to (Strata's own switch, which
    refuses every download for the whole process tree)."""
    from .sandbox import SWITCHES
    env = {**os.environ, **plat.strata_env(DATA)}
    try:
        online = (SWITCHES / "internet").read_text().strip() == "allow"
    except OSError:
        online = False
    if not online:
        env.update(STRATA_NO_ACQUIRE="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    return env


def llama_server_bin(vulkan: bool = False) -> Path | None:
    """vulkan: an AMD card is used, or an NVIDIA one the CUDA build cannot drive (cuda_works)."""
    for flavour in (("vulkan", "cpu") if vulkan else ("cuda", "vulkan", "cpu")):
        p = plat.program(DATA / "engines" / "llama.cpp" / flavour / "llama-server")
        if p.exists():
            return p
    return None


_cuda: bool | None = None


def cuda_works() -> bool:
    """Does the CUDA build of llama.cpp start here and see a card? Not on systems with an older C library (Debian 12), with an old driver, or for cards
    before the GTX 9xx: then the Vulkan build does the job. Asked once."""
    global _cuda
    if _cuda is None:
        exe = plat.program(DATA / "engines" / "llama.cpp" / "cuda" / "llama-server")
        try:
            out = subprocess.run([str(exe), "--list-devices"], capture_output=True, text=True, timeout=60).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        _cuda = "CUDA0" in out and not os.environ.get("AIKIT_NO_CUDA")
    return _cuda


class LlmServer:
    def __init__(self) -> None:
        self.proc: subprocess.Popen | None = None
        self.launching: subprocess.Popen | None = None   # `strata launch` while it loads (killed by Cancel)
        self.choice: LlmChoice | None = None
        self.log_path: Path | None = None
        self._last = (0.0, 0, None)  # (time, tokens of the reply so far, which reply) for the live speed
        self._pids: tuple = (0.0, None, set())      # (when, for which model, process ids): see pids()

    # ----------------------------------------------------------- commands
    def _strata_cmd(self, c: LlmChoice) -> list[str]:
        v = c.variant
        strata_slot_path(v)
        cmd = [str(plat.strata(DATA)), "launch", "--family", v["strata_family"], "--model", v["strata_model"],
               "--context", str(c.context), "--vision", self._vision_mode(c), "--tune", "skip", "--access", "local",
               "--port", str(c.port), "--data-dir", str(DATA / "models" / "strata"), "--yes", "--no-tui",
               "--restart", "--effort", "high" if c.thinking else "off"]
        if v.get("strata_ple"):
            cmd += ["--ple", v["strata_ple"]]
        if c.gpus:
            cmd += ["--gpu", ",".join(str(g) for g in c.gpus)]
            cards = [g for g in hw.gpus() if g.index in c.gpus]
            if v.get("gpu_base_gb", 0) >= 4 and cards and min(g.total_gb for g in cards) < 10:
                # a big always-on part on an 8 GB card: keep room for the prompt buffers (measured, RTX 2070)
                cmd += ["--set", "vram-reserve-mib=1200"]
        return cmd

    @staticmethod
    def _vision_mode(c: LlmChoice) -> str:
        """Strata: the picture reader on the CPU (on cards under 24 GB the graphics memory is for the model)."""
        if not (c.vision and vision_file(c.model, c.variant, "strata")):
            return "off"
        cards = [g for g in hw.gpus() if g.index in c.gpus]
        return "on" if cards and min(g.total_gb for g in cards) >= 24 else "cpu"

    def _llama_cmd(self, c: LlmChoice) -> tuple[list[str], dict]:
        cards = [g for g in hw.gpus() if g.index in c.gpus]
        amd = any(g.is_amd or g.no_cuda for g in cards) or bool(cards) and not cuda_works()       # through Vulkan
        binp = llama_server_bin(vulkan=amd)
        if not binp:
            raise RuntimeError("llama.cpp is not installed (engines/llama.cpp)")
        v = c.variant
        ctx = min(c.context, fit.context_max(c.model, v))      # (never more than the model was trained for)
        cmd = [str(binp), "-m", str(DATA / v["gguf"]), "--host", "127.0.0.1", "--port", str(c.port),
               "-c", str(ctx), "--jinja", "--metrics", "--flash-attn", "on", "--no-webui",
               "-a", v["id"], "--cache-type-k", "q8_0", "--cache-type-v", "q8_0", "-np", "1",
               "--slot-save-path", str(slot_dir()),
               # recent conversations kept in RAM (a title or a page read in between does not force a re-read):
               # llama.cpp's default 8 GB is too much on an 8-16 GB PC
               "--cache-ram", str(max(256, min(8192, int(hw.machine().ram_total_gb * 1024 * 0.12))))]
        env = dict(os.environ)
        if c.gpus and amd:          # Vulkan: name the cards (an NVIDIA card next to it works through Vulkan too)
            names = hw.vulkan_names(cards)
            if not names:
                raise RuntimeError("The graphics card is not usable through Vulkan. An AMD card needs the amdgpu driver and Mesa's Vulkan driver "
                                   "(package mesa-vulkan-drivers); an NVIDIA card needs NVIDIA's driver with its Vulkan part. Or untick the card: the "
                                   "processor can run the model.")
            cmd += ["--device", ",".join(names)]
        if c.gpus:
            if not amd:
                env["CUDA_VISIBLE_DEVICES"] = ",".join(str(g) for g in c.gpus)
            # big prompt batches: 87 -> 817 prompt words/s with experts in RAM (measured, RTX 2070)
            # Above 128K the batches shrink as the memory grows, and more of the card stays free: the work space for one batch
            # grows with both, llama.cpp does not count it, and it crashed on the first long text (256K, 8 GB card; measured)
            batch = str(max(512, min(4096, 4096 * 131072 // ctx)))
            cmd += ["-b", batch, "-ub", batch]
            if c.cpu_moe_layers < 0:   # llama.cpp places layers itself, keeping 768 MiB free per card
                cmd += ["--fit", "on", "--fit-target", "768" if ctx <= 131072 else "1536"]
            else:
                cmd += ["-ngl", "999", "--n-cpu-moe", str(c.cpu_moe_layers)]
        else:
            env["CUDA_VISIBLE_DEVICES"] = plat.here.NO_CARD
            cmd += ["-ngl", "0"]
        if not c.thinking:
            cmd += ["--reasoning-budget", "0"]
        mm = vision_file(c.model, c.variant, "llama.cpp") if c.vision else None
        if mm:      # the picture reader on the card (on the CPU it took over a minute a picture; measured)
            cmd += ["--mmproj", str(mm)] + ([] if c.gpus else ["--no-mmproj-offload"])
        cmd += v.get("llama_args", [])
        return cmd, env

    # ----------------------------------------------------------- lifecycle
    def start(self, c: LlmChoice, on_line=lambda s: None) -> None:
        """Blocks until the server answers (call it from a worker thread)."""
        if self.choice and self.choice.key() == c.key() and self.ready():
            return
        self.stop()
        LOGS.mkdir(parents=True, exist_ok=True)
        self.log_path = LOGS / f"llm-{c.engine}.log"
        log = open(self.log_path, "w")
        if c.engine == "strata":
            # strata launch starts the server in the background and returns when it answers
            p = subprocess.Popen(self._strata_cmd(c), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 start_new_session=True, env=strata_env())
            self.launching = p
            try:
                for line in p.stdout:
                    log.write(line)
                    log.flush()
                    on_line(line.rstrip())
                code = p.wait()
                if code == 5:       # Strata's "acquisition refused": it wanted to download a missing part
                    raise RuntimeError("Strata needs to download a part this PC is missing. Allow Internet (bottom of the side bar) "
                                       "and press Load model again, or pick the llama.cpp engine under Advanced.")
                if code != 0:
                    # Strata rewrites its engine log on the next try, and so does this log: keep the reason
                    failed = LOGS / "llm-strata-failed.log"
                    failed.write_text(self.log_path.read_text(errors="replace") + "\n" + _engine_log_tail())
                    if "no VRAM is left" in failed.read_text(errors="replace"):
                        raise RuntimeError("The graphics card has too little free memory for this size. Choose a smaller size, or close "
                                           "programs that use the card.")
                    raise RuntimeError("Strata did not start; see " + str(failed))
            finally:
                self.launching = None
            self.proc = None
        else:
            cmd, env = self._llama_cmd(c)
            log.write(" ".join(cmd) + "\n")
            log.flush()
            proc = self.proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env,
                                                start_new_session=True)
            t0 = time.time()
            while not self.ready():
                if proc.poll() is not None:
                    raise RuntimeError("llama.cpp stopped while loading; see " + str(self.log_path))
                if time.time() - t0 > 1800:
                    raise RuntimeError("llama.cpp took too long to load")
                on_line("Loading the model…")
                time.sleep(2)
        self.choice = c

    def slot(self, action: str, name: str) -> bool:
        """Save the conversation the model holds to a file (action "save"), or put it back ("restore"), so a
        reload after a swap does not read the whole conversation again. False when the engine cannot."""
        if not self.choice:
            return False
        req = urllib.request.Request(f"http://127.0.0.1:{self.choice.port}/slots/0?action={action}",
                                     json.dumps({"filename": name}).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return 200 <= r.status < 300
        except Exception:  # noqa: BLE001 - an older engine, nothing held, a full drive: read it again instead
            return False

    def ready(self) -> bool:
        port = self.choice.port if self.choice else PORTS["llm"]
        try:
            h = _get(f"http://127.0.0.1:{port}/health")
            return isinstance(h, dict) and (h.get("status") == "ok" or h.get("loaded") is True)
        except Exception:
            return False

    def stop(self) -> None:
        p = self.launching
        if p and p.poll() is None:       # still loading: stop `strata launch` first, then its server below
            try:
                plat.stop_group(p)
                p.wait(10)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass
        if self.choice and self.choice.engine == "strata" or self.choice is None:
            self._stop_strata()
        if self.proc and self.proc.poll() is None:
            plat.stop_group(self.proc)
            try:
                self.proc.wait(30)
            except subprocess.TimeoutExpired:
                plat.stop_group(self.proc, hard=True)
        self.proc, self.choice = None, None

    def _stop_strata(self) -> None:
        """Stop the Strata server on this launcher's port, and only that one: a plain `strata launch --stop`
        stops every server Strata started on this computer (another launcher's, or a test's)."""
        port = self.choice.port if self.choice else PORTS["llm"]
        strata = str(plat.strata(DATA))
        if not os.path.exists(strata):       # not installed: nothing of it runs here
            return
        try:
            r = subprocess.run([strata, "launch", "--status", "--output", "json"], capture_output=True, text=True,
                               timeout=60, env=strata_env())
            # (a line of text follows the JSON)
            running = json.JSONDecoder().raw_decode(r.stdout.lstrip())[0].get("running", [])
        except (OSError, ValueError, subprocess.TimeoutExpired):
            running = None
        if running is None:                  # cannot tell which is which: stop it only if it answers here
            if self._answers(port):
                subprocess.run([strata, "launch", "--stop"], capture_output=True, timeout=120, env=strata_env())
            return
        for s in running:
            if s.get("port") == port:
                r = subprocess.run([strata, "launch", "--stop", "--preset", s["name"]], capture_output=True,
                                   timeout=120, env=strata_env())
                if r.returncode != 0 and len(running) == 1:
                    subprocess.run([strata, "launch", "--stop"], capture_output=True, timeout=120, env=strata_env())

    @staticmethod
    def _answers(port: int) -> bool:
        try:
            _get(f"http://127.0.0.1:{port}/health")
            return True
        except Exception:
            return False

    # ----------------------------------------------------------- live numbers
    def speed(self) -> float | None:
        """Tokens written per second right now (None when idle or unknown)."""
        if not self.choice:
            return None
        port = self.choice.port
        try:
            if self.choice.engine == "strata":
                m = _get(f"http://127.0.0.1:{port}/metrics")
                live = (m.get("live") or {}).get("tok_s")
                return float(live) if live else None
            # llama.cpp: how many tokens the reply has now, against the last look. (Its total in /metrics grows only when a reply ends: a whole
            # reply in one second looked like 100 tokens/s and more.)
            now, last, self._last = time.time(), self._last, (0.0, 0, None)
            for sl in _get(f"http://127.0.0.1:{port}/slots"):
                nt = sl.get("next_token")
                n = (nt[0] if isinstance(nt, list) and nt else nt or {}).get("n_decoded", 0)
                if sl.get("is_processing") and n:
                    self._last = (now, n, sl.get("id_task"))
                    if last[2] == sl.get("id_task") and now > last[0] and n >= last[1]:
                        return (n - last[1]) / (now - last[0]) or None
                    break
        except Exception:
            return None
        return None

    def reading(self) -> dict | None:
        """While the model reads the prompt before writing (prefill: the card is busy, no words come out yet):
        {"read", "total", "reused", "rate"} (any may be None when the engine does not say). None otherwise."""
        if not self.choice:
            return None
        port = self.choice.port
        try:
            if self.choice.engine == "strata":
                met = _get(f"http://127.0.0.1:{port}/metrics") or {}
                live, tot = met.get("live") or {}, met.get("totals") or {}
                if tot.get("prompt_ms"):                    # reading speed so far: new prompt tokens per second
                    fresh = float(tot.get("prompt_tokens") or 0) - float(tot.get("reused") or 0)
                    if fresh > 0:
                        self._prefill_rate = fresh / (float(tot["prompt_ms"]) / 1000)
                if live.get("state") in (None, "idle") or live.get("tok_s"):
                    return None
                phase = str(live.get("phase") or "").lower()
                read, total = live.get("prompt_read"), live.get("prompt_total") or live.get("prompt_tokens")
                prefill = (any(w in phase for w in ("prefill", "prompt", "read", "ingest"))
                           or (total and read is not None and read < total) or not live.get("generated"))
                if not prefill or any(w in phase for w in ("decod", "generat", "queue", "load")):
                    return None
                # Strata 0.1.83 says state "reading", phase "reading the prompt", prompt_tokens, reused and elapsed_s,
                # but not how far it has read: estimate that from the last measured reading speed.
                rate = live.get("prefill_tok_s_mean") or getattr(self, "_prefill_rate", None)
                reused = int(live.get("reused") or 0)
                if read is None and total and rate and live.get("elapsed_s") is not None:
                    read = min(int(total) - 1, reused + int(float(live["elapsed_s"]) * float(rate)))
                    left = max(0.0, (int(total) - read) / float(rate))
                    return {"read": read, "total": total, "reused": reused, "rate": rate, "estimate": True,
                            "left": left}
                return {"read": read, "total": total, "reused": reused, "rate": rate}
            slots = _get(f"http://127.0.0.1:{port}/slots")      # llama.cpp
            for sl in slots if isinstance(slots, list) else []:
                nt = sl.get("next_token")
                decoded = (nt[0] if isinstance(nt, list) and nt else nt or {}).get("n_decoded", 0)
                if sl.get("is_processing") and not decoded:
                    return {"read": None, "total": sl.get("n_prompt_tokens"), "reused": None, "rate": None}
        except Exception:
            return None
        return None

    def pids(self) -> set[int]:
        """Process ids of the running server (for its memory use). Looking them up reads every process on the
        computer, and a page change asks several times: the answer is kept for a few seconds."""
        choice = self.choice
        if not choice:
            return set()
        t, key, out = self._pids
        if key == id(choice) and time.time() - t < 5:
            return set(out)
        import psutil
        out = set()
        for conn in psutil.net_connections("tcp"):
            if conn.laddr and conn.laddr.port == choice.port and conn.status == "LISTEN" and conn.pid:
                try:
                    p = psutil.Process(conn.pid)
                    out |= {p.pid} | {q.pid for q in p.children(recursive=True)}
                except psutil.Error:
                    pass
        self._pids = (time.time(), id(choice), out)
        return set(out)


class LiveNumbers(threading.Thread):
    """Asks the model server for its speed once a second, in its own thread: a server that is busy, swapping or
    being unloaded can take seconds to answer, and the window must not wait for it."""

    def __init__(self, llm: LlmServer) -> None:
        super().__init__(daemon=True, name="live-numbers")
        self.llm = llm
        self.tps: float | None = None
        self.reading: dict | None = None
        self.stopped = threading.Event()
        self.start()

    def run(self) -> None:
        while not self.stopped.wait(1.0):
            if not self.llm.choice:
                self.tps = self.reading = None
                continue
            self.tps = self.llm.speed()
            self.reading = None if self.tps else self.llm.reading()
