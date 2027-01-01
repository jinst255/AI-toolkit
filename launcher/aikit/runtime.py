"""Starts and stops the tools. One tool at a time; voice typing may run next to it.

Every tool runs through sandbox.Sandboxes, so it sees the two live switches. The model server
stays loaded while you move between tools that use the same model settings.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

from . import DATA, KIT, OUTPUTS, PORTS, accounts, env_python, plat
from .engines import LlmChoice, LlmServer
from .own_chrome import OwnChrome
from .sandbox import HIDDEN, NO_CHECKS, EgressProxy, Sandboxes, Spec, Switches, full

ENVS = DATA / "envs"
HOME = DATA / "home"


def wait_http(url: str, proc: subprocess.Popen | None, timeout: float, what: str, on_line) -> None:
    t0 = time.time()
    while True:
        try:
            urllib.request.urlopen(url, timeout=2).read()
            return
        except Exception:
            pass
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"{what} stopped while starting (see home/logs)")
        if time.time() - t0 > timeout:
            raise RuntimeError(f"{what} did not start within {int(timeout)} s")
        on_line(f"Starting {what}… {int(time.time() - t0)} s")
        time.sleep(1)


def sweep_tmp(days: float = 1) -> int:
    """Folders that browsers and the picture reader left in the kit's temporary folder when they were stopped."""
    old, n = time.time() - days * 86400, 0
    for pattern in ("playwright-artifacts-*", "org.chromium.Chromium.*", "strata-vision-*"):
        for d in (DATA / "home/tmp").glob(pattern):
            if not d.is_symlink() and d.is_dir() and d.stat().st_mtime < old:
                shutil.rmtree(d, ignore_errors=True)
                n += 1
    for f in (DATA / "home/slots").glob("*-*-*.bin"):               # conversations put aside (kept-PID-…, task-PID-…) by a kit that is gone: 300 MB each
        pid = f.name.split("-")[1]
        if f.name.startswith(("kept-", "task-")) and pid.isdigit() and not plat.alive(int(pid)):
            f.unlink(missing_ok=True)
            n += 1
    return n


def stop_leftovers() -> list[str]:
    """After a crash: stop the kit's servers the crashed launcher left running (they hold the ports and
    the graphics memory). Only called when the launcher lock was left by a dead process, so nothing
    here belongs to a launcher that is open. Returns the names of what was stopped."""
    import psutil

    def ours(q) -> bool:
        line = " ".join(q.cmdline())
        return str(KIT) in line or str(DATA) in line

    def listener(port: int):
        for c in psutil.net_connections("tcp"):
            if c.laddr and c.laddr.port == port and c.status == "LISTEN" and c.pid:
                try:
                    p = psutil.Process(c.pid)
                    if ours(p):
                        return p
                except psutil.Error:
                    pass
        return None

    stopped = []
    if listener(PORTS["llm"]):
        LlmServer()._stop_strata()           # Strata: stops only the server on this port
        if not listener(PORTS["llm"]):
            stopped.append("llm")
    for name, port in PORTS.items():
        p = listener(port)
        if not p:
            continue
        top = p                              # climb to the sandbox or start script that holds it
        try:
            while (q := top.parent()) and q.pid > 1 and ours(q) \
                    and "strata_control" not in " ".join(q.cmdline()):
                top = q
            procs = [top] + top.children(recursive=True)
        except psutil.Error:
            procs = [p]
        for q in procs:
            try:
                q.terminate()
            except psutil.Error:
                pass
        _, alive = psutil.wait_procs(procs, timeout=15)
        for q in alive:
            try:
                q.kill()
            except psutil.Error:
                pass
        if name not in stopped:
            stopped.append(name)
    return stopped


class _Spawner(threading.Thread):
    """Starts the sandboxed tools. bubblewrap's --die-with-parent fires when the *thread* that
    started it ends, so tools must not be started from the short-lived worker threads: they would
    die the moment their Start finished. This thread lives as long as the launcher."""

    def __init__(self) -> None:
        super().__init__(daemon=True, name="spawner")
        self.q: queue.Queue = queue.Queue()
        self.start()

    def run(self) -> None:
        while True:
            fn, box = self.q.get()
            try:
                box["value"] = fn()
            except BaseException as e:  # handed back to the caller
                box["error"] = e
            box["done"].set()

    def call(self, fn):
        if threading.current_thread() is self:
            return fn()
        box = {"done": threading.Event()}
        self.q.put((fn, box))
        box["done"].wait()
        if "error" in box:
            raise box["error"]
        return box["value"]


def comfy_env(gpus: list[int]) -> Path:
    """The PyTorch build ComfyUI runs with on these cards. envs/comfy is built for CUDA 13, which covers RTX
    20xx and newer; CUDA 13 dropped GTX 9xx/10xx, so on those it is envs/comfy-gtx (the same PyTorch, built for
    CUDA 12.6: GTX 900 series to RTX 40 series)."""
    from . import hw
    cards = [g for g in hw.gpus() if g.index in gpus]
    gtx = ENVS / "comfy-gtx"
    if any(g.kind == "gtx" for g in cards) and plat.env_python(gtx).exists():
        return gtx
    return ENVS / "comfy"


def media_card_ok(g, svc: str = "comfy") -> bool:
    """This card can run pictures, video and music (svc "comfy") or voices ("speech"): NVIDIA RTX; GTX when the
    CUDA 12.6 build is there; AMD for pictures, video and music through Vulkan (vkmedia: stable-diffusion.cpp and
    acestep.cpp). Voices need CUDA (on AMD they run on the processor)."""
    if g.kind == "amd":
        from . import vkmedia
        return svc == "comfy" and vkmedia.sd_ok()
    return g.kind == "rtx" or (g.kind == "gtx" and not g.no_cuda and env_python("comfy-gtx").exists())


class Runtime:
    def __init__(self) -> None:
        self.spawner = _Spawner()
        self.switches = Switches()
        self.proxy = EgressProxy(self.switches)
        self.sandboxes = Sandboxes(self.switches)
        from .agent.admin import Admin
        self.admin = Admin()                   # administrator commands for "Work on my computer" (one password)
        self.switches.listeners.append(lambda name, on: self.admin.stop() if name == "system" and not on else None)
        self.switches.listeners.append(lambda name, on: self._browser_switch(name))
        self.own = OwnChrome(self.switches, self.sandboxes)      # the user's own Chrome: not connected until they say so
        self.own.listeners.append(lambda: self._browser_switch("chrome"))
        self.llm = LlmServer()
        self.procs: dict[str, subprocess.Popen] = {}
        self.keys: dict[str, tuple] = {}       # settings each service was started with
        self.current: str | None = None       # mode id of the running tool
        self.lock = threading.Lock()
        (HOME / "logs").mkdir(parents=True, exist_ok=True)
        OUTPUTS.mkdir(exist_ok=True)

    # ------------------------------------------------------------------ generic process start
    def _spawn(self, name: str, spec: Spec, log_name: str | None = None) -> subprocess.Popen:
        self._kill(name)
        argv, env = self.sandboxes.command(spec)
        log = open(HOME / "logs" / f"{log_name or name}.log", "w")
        log.write(" ".join(argv) + "\n\n")
        log.flush()
        p = self.spawner.call(lambda: subprocess.Popen(argv, env=env, stdout=log, stderr=subprocess.STDOUT,
                                                       stdin=subprocess.DEVNULL, cwd=spec.cwd or str(KIT),
                                                       start_new_session=True))
        log.close()
        self.procs[name] = p
        return p

    def _kill(self, name: str) -> None:
        p = self.procs.pop(name, None)
        if p and p.poll() is None and name == "browser":
            plat.ask_to_end(p, f"http://127.0.0.1:{PORTS['browser']}/api/quit")
        if p and p.poll() is None:
            try:
                plat.stop_group(p)
                p.wait(15)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    plat.stop_group(p, hard=True)
                except ProcessLookupError:
                    pass
        # only a tool this launcher started (never another launcher's or a test's); OpenCode also when left
        # over from an earlier run, as its terminal hands the sandbox to a terminal server that outlives us
        if p is not None or name == "opencode":
            self._kill_sandbox(name)
        self.sandboxes.stop(name)

    @staticmethod
    def _kill_sandbox(name: str) -> None:
        """A tool's bubblewrap can outlive the process we started: a terminal such as gnome-terminal
        hands the command to its server and returns at once. Find it by its own session folder."""
        import psutil
        mark = str(DATA / "home" / "run" / "sessions" / name / "")
        for q in psutil.process_iter(["name", "cmdline"]):
            try:
                if q.info["name"] == "bwrap" and any(a.startswith(mark) for a in q.info["cmdline"] or []):
                    q.terminate()
                    q.wait(10)
            except psutil.TimeoutExpired:
                q.kill()
            except psutil.Error:
                pass

    def tool_running(self, name: str) -> bool:
        """Like running(), but also sees a tool whose terminal handed it on (OpenCode)."""
        if self.running(name):
            return True
        import psutil
        mark = str(DATA / "home" / "run" / "sessions" / name / "")
        for q in psutil.process_iter(["name", "cmdline"]):
            try:
                if q.info["name"] == "bwrap" and any(a.startswith(mark) for a in q.info["cmdline"] or []):
                    return True
            except psutil.Error:
                pass
        return False

    def running(self, name: str) -> bool:
        p = self.procs.get(name)
        return p is not None and p.poll() is None

    # ------------------------------------------------------------------ the services
    def start_llm(self, choice: LlmChoice, on_line) -> None:
        self.make_ram_for_llm(choice, on_line)
        self.llm.start(choice, on_line)

    def make_ram_for_llm(self, choice: LlmChoice, on_line) -> None:
        """Loading a chat model that does not fit in the free RAM ends with the system killing programs (on
        17 Dec the picture tool's 3.7 GB plus the Balanced pack's 21 GB filled a 31 GB PC). So first unload
        the picture/video/music and voice tools if they hold RAM the model needs, then refuse plainly if it
        still does not fit."""
        from . import fit, hw
        if self.llm.choice is not None and self.llm.choice.key() == choice.key() and self.llm.ready():
            return
        def short() -> tuple[float, float]:
            live = hw.machine()
            r = fit.llm_fit(choice.model, choice.variant, choice.context, choice.gpus, live, choice.engine)
            return (r.ram_gb or 0.0) + keep - live.ram_free_gb, r.ram_gb or 0.0
        keep = fit.headroom(hw.machine())
        gap, need = short()
        if gap <= 0:
            return
        if self.llm.choice is not None:      # a reload: the old model goes first, so its RAM counts
            on_line("Unloading the old model first…")
            self.llm.stop()
        for svc in ("comfy", "speech"):
            if self.running(svc):
                on_line(f"Unloading {'the picture/video/music tool' if svc == 'comfy' else 'the voice tool'} "
                        "to make room in RAM for the chat model…")
                self._kill(svc)
        time.sleep(1)
        gap, need = short()
        if gap > 1.0:      # (Strata can read what does not fit from the drive; it plans with what is free)
            raise RuntimeError(f"not enough free RAM for this model: it needs about {need:.0f} GB and "
                               f"{need - gap + keep:.0f} GB is free (with "
                               f"{keep:.1f} GB kept for the desktop). Close other programs, pick a "
                               "smaller size or shorter chat memory, or tick a graphics card")

    def start_comfy(self, gpus: list[int], offload: str, on_line, helper: int = 0) -> int:
        """Gives the port it answers on. helper 1, 2, 3: another one beside the first, on a graphics card of its own, so that several pictures are made
        at the same time (NVIDIA cards)."""
        from . import comfy, hw
        name = f"comfy{helper + 1}" if helper else "comfy"
        port = PORTS[name]
        if not self.running(name):
            comfy.HOLDS.pop(port, None)                 # (a new one holds nothing yet)
        amd = [g for g in hw.gpus() if g.index in gpus and g.is_amd]
        # an AMD card: its jobs go to vkmedia through Vulkan; ComfyUI itself runs on the processor (idle helpers)
        if not helper:
            comfy.VULKAN = (hw.vulkan_names(amd) or [None])[0] if amd else None
        if amd:
            gpus = []
        env_dir = comfy_env(gpus)
        key = (tuple(gpus), offload, env_dir.name)
        if self.running(name) and self.keys.get(name) == key:   # pictures -> music: keep it loaded
            return port
        out = OUTPUTS / "media"
        user = HOME / name
        for d in (out, user / "input", user / "user", user / "temp", user / "triton"):
            d.mkdir(parents=True, exist_ok=True)
        cmd = [str(plat.env_python(env_dir)), str(DATA / "apps" / "ComfyUI" / "main.py"),
               "--listen", self.sandboxes.address(name), "--port", str(port), "--disable-auto-launch", "--offline",
               "--output-directory", str(out), "--input-directory", str(user / "input"),
               "--user-directory", str(user / "user"), "--temp-directory", str(user / "temp"),
               "--models-directory", str(DATA / "models" / "comfy"),
               "--database-url", f"sqlite:///{user.as_posix()}/comfyui.db",
               "--preview-method", "latent2rgb"]       # cheap preview frames while it works (the side bar shows them)
        # the kit's own nodes (launcher/comfy_nodes) are loaded from their folder; ComfyUI stays unchanged
        paths = user / "kit-paths.yaml"
        paths.write_text(f"aikit:\n  custom_nodes: {json.dumps(str(KIT / 'launcher' / 'comfy_nodes'))}\n")
        cmd += ["--extra-model-paths-config", str(paths)]
        if gpus:
            cmd += ["--cuda-device", ",".join(str(g) for g in gpus)]
        else:
            cmd += ["--cpu"]
        if offload == "low":
            cmd += ["--lowvram"]
        elif offload == "none":
            cmd += ["--novram"]
        spec = Spec(name, cmd, in_ports=[port], rw=[str(out), str(user)], gpu=True,
                    gate_shells=False, cwd=str(user), env={"TRITON_CACHE_DIR": str(user / "triton")})
        p = self._spawn(name, spec)
        wait_http(f"http://127.0.0.1:{port}/system_stats", p, 300, "ComfyUI", on_line)
        self.keys[name] = key
        return port

    def stop_helpers(self) -> None:
        for name in ("comfy2", "comfy3", "comfy4"):
            if name in self.procs:
                self._kill(name)
            self.keys.pop(name, None)

    def stop_comfy(self) -> None:
        self.stop_helpers()
        self._kill("comfy")
        self.keys.pop("comfy", None)

    def start_speech(self, gpus: list[int], on_line) -> None:
        key = tuple(gpus)
        if self.running("speech") and self.keys.get("speech") == key:
            return
        out = OUTPUTS / "speech"
        out.mkdir(parents=True, exist_ok=True)
        voices = HOME / "voices"
        voices.mkdir(parents=True, exist_ok=True)
        env = {"CUDA_VISIBLE_DEVICES": ",".join(str(g) for g in gpus) or plat.here.NO_CARD}
        cmd = [str(env_python("voice")), str(KIT / "tools" / "speech" / "server.py"),
               "--port", str(PORTS["speech"]), "--out", str(out), "--voices", str(voices)]
        spec = Spec("speech", cmd, in_ports=[PORTS["speech"]], rw=[str(out), str(voices)], gpu=True,
                    gate_shells=False, env=env)
        p = self._spawn("speech", spec)
        wait_http(f"http://127.0.0.1:{PORTS['speech']}/health", p, 300, "the speech worker", on_line)
        self.keys["speech"] = key

    def start_searxng(self, on_line) -> None:
        if self.running("searxng"):
            return
        sx = HOME / "searxng"
        sx.mkdir(parents=True, exist_ok=True)
        settings = sx / "settings.yml"
        tpl = (KIT / "tools" / "research" / "searxng-settings.yml").read_text()
        secret = (sx / "secret").read_text() if (sx / "secret").exists() else os.urandom(24).hex()
        (sx / "secret").write_text(secret)
        settings.write_text(tpl.replace("@SECRET@", secret).replace("@PORT@", str(PORTS["searxng"]))
                            .replace("@PROXY@", f"http://{self.sandboxes.address('searxng')}:{PORTS['proxy']}").replace("@AT@", self.sandboxes.address("searxng")))
        cmd = [str(env_python("searxng")), "-m", "searx.webapp"]
        spec = Spec("searxng", cmd, out_ports=[PORTS["proxy"]], in_ports=[PORTS["searxng"]], rw=[str(sx)],
                    gate_shells=False, env={"SEARXNG_SETTINGS_PATH": str(settings)}, cwd=str(sx))
        p = self._spawn("searxng", spec)
        wait_http(f"http://127.0.0.1:{PORTS['searxng']}/healthz", p, 120, "SearXNG", on_line)

    def start_pages(self) -> None:
        """Research's hidden page reader: a sandboxed Chromium for pages that need a real browser, and PDFs
        (tools/research/page_reader.py). It closes its browser by itself when it has nothing to do."""
        if self.running("pages"):
            return
        from .research import UA
        cmd = [str(env_python("browser")), str(KIT / "tools" / "research" / "page_reader.py"),
               "--port", str(PORTS["pages"]), "--proxy", f"http://127.0.0.1:{PORTS['proxy']}", "--ua", UA]
        spec = Spec("pages", cmd, out_ports=[PORTS["proxy"]], in_ports=[PORTS["pages"]], gate_shells=False,
                    env={"PLAYWRIGHT_BROWSERS_PATH": str(ENVS / "ms-playwright")})
        p = self._spawn("pages", spec)
        wait_http(f"http://127.0.0.1:{PORTS['pages']}/", p, 40, "the page reader", lambda line: None)

    def page_reader(self):
        """For research.run(pages=…): started when a page first needs it."""
        from .research import PageReader
        return PageReader(self.start_pages) if env_python("browser").exists() else None

    def browser_window(self) -> dict:
        """The user's two switches for the browser window, as its agent wants them."""
        return {"hidden": self.switches.get(HIDDEN), "no_checks": self.switches.get(NO_CHECKS)} | (
            {"chrome": self.own.rules.for_agent()} if self.keys.get("browser") == "chrome" else {})

    def _browser_switch(self, name: str) -> None:
        """A switch changed while the browser runs: it follows before its next step."""
        if name == "chrome" and self.keys.get("browser") == "chrome" and not self.own.connected:
            self.keys["browser"] = "gone"          # (the next job starts another browser; one that runs says what happened)
        if name not in (HIDDEN, NO_CHECKS, "chrome") or not self.running("browser"):
            return

        def tell() -> None:
            try:
                urllib.request.urlopen(urllib.request.Request(
                    f"http://127.0.0.1:{PORTS['browser']}/api/window", data=json.dumps(self.browser_window()).encode(),
                    headers={"Content-Type": "application/json"}), timeout=10).close()
            except OSError:
                pass                       # (it is just starting or closing; every job brings the switches along as well)
        threading.Thread(target=tell, daemon=True).start()

    def browser_is(self, signed_in: bool, chrome: bool = False) -> bool:
        """The browser agent runs, and is the kind that is wanted (the empty one, or the one with the user's sign-ins)."""
        return self.running("browser") and self.keys.get("browser") == (
            "chrome" if chrome else tuple(accounts.sites()) if signed_in else None)

    def start_browser_ui(self, model_name: str, on_line, window: bool = True, vision: bool = False,
                         signed_in: bool = False, chrome: bool = False) -> None:
        """The kit's browser agent (tools/browser/kit_browser.py): a Chromium window you can watch, driven by the
        chat model. Downloads go to outputs/downloads unless a job names its own folder. signed_in: the browser that
        keeps the user's sign-ins and opens only the sites on their list (accounts.py)."""
        if chrome and not self.own.connected:
            raise RuntimeError("Your own Chrome is not connected (My Chrome → Connect).")
        if signed_in and not accounts.available(self.sandboxes):
            raise RuntimeError("The signed-in browser needs the full sandbox (" + plat.FULL_SANDBOX + "): see the README.")
        self._kill("browser")                  # (before its profile is touched)
        shutil.rmtree(OUTPUTS / "downloads" / ".attached", ignore_errors=True)
        if signed_in:
            root = accounts.folder()
            for lock in (root / "profile").glob("Singleton*"):      # left behind when the computer was switched off
                lock.unlink(missing_ok=True)
        else:
            root = HOME / "browser"            # a throwaway profile: fresh every start
            if root.exists():
                shutil.rmtree(root, ignore_errors=True)
        prof = root / "profile"
        prof.mkdir(parents=True, exist_ok=True)
        if not self.running("searxng"):        # its search box: the kit's own search (no robot checks)
            try:
                self.start_searxng(on_line)
            except Exception as e:  # noqa: BLE001 - it can still open known sites
                on_line(f"search is not available ({e}); the browser starts without it")
        cmd = [str(env_python("browser")), str(KIT / "tools" / "browser" / "kit_browser.py"),
               "--port", str(PORTS["browser"]), "--profile", str(prof),
               "--llm", f"http://127.0.0.1:{PORTS['llm']}/v1", "--proxy", f"http://127.0.0.1:{PORTS['proxy']}",
               "--downloads", str(OUTPUTS / "downloads"), "--searx", f"http://127.0.0.1:{PORTS['searxng']}",
               "--memory", str(getattr(self.llm.choice, "context", 0) or 32768)]
        if os.environ.get("AIKIT_BROWSER_HEADLESS") == "1":     # tests: no window on the screen
            cmd.append("--headless")
        if self.switches.get(HIDDEN):
            cmd.append("--hidden")
        if vision:                            # the model reads pictures: it may look at the page
            cmd.append("--vision")
        allowed = accounts.sites() if signed_in else []
        if signed_in:
            cmd += ["--accounts", "--sites", ",".join(allowed)]
        own = {}
        if chrome:                            # (the key goes the way other users of this computer cannot see)
            own = {"KIT_CHROME": self.own.address(), "KIT_CHROME_RULES": json.dumps(self.own.rules.for_agent())}
        spec = Spec("browser", cmd, out_ports=[PORTS["llm"], PORTS["proxy"], PORTS["searxng"]] + ([PORTS["chrome"]] if chrome else []),
                    in_ports=[PORTS["browser"]], rw=[str(root), str(OUTPUTS)], display=True, gate_shells=True,
                    env={"PLAYWRIGHT_BROWSERS_PATH": str(ENVS / "ms-playwright"), **own})
        p = self._spawn("browser", spec)
        self.keys["browser"] = "chrome" if chrome else tuple(allowed) if signed_in else None
        wait_http(f"http://127.0.0.1:{PORTS['browser']}/", p, 120, "the browser agent", on_line)

    def open_opencode(self, folder: str, model_id: str, context: int, mode: str = "auto") -> None:
        from . import opencode_cfg
        if plat.ONLY_IN_SANDBOX and not full(self.sandboxes):
            raise RuntimeError(f"OpenCode needs the full sandbox ({plat.FULL_SANDBOX}), which does not work on this PC.")
        # with bubblewrap the gate blocks commands live; without it, OpenCode is told to refuse them
        opencode_cfg.write(model_id, context, mode, full(self.sandboxes) or self.switches.get("commands"), self.sandboxes.address("opencode"))
        term = plat.terminal()
        if term is None:
            raise RuntimeError(plat.TERMINAL_HINT)
        from .sandbox import kit_python
        cmd = [kit_python(), str(KIT / "tools" / "opencode" / "run.py"), str(PORTS["opencode"]),
               str(plat.opencode(DATA)), folder]
        spec = Spec("opencode", cmd, out_ports=[PORTS["llm"], PORTS["proxy"]], own_ports=[PORTS["opencode"]],
                    rw=[folder, str(HOME / ".local" / "share" / "opencode"), str(HOME / ".local" / "state"),
                        str(HOME / ".cache" / "opencode"), str(HOME / ".config" / "opencode")],
                    cwd=folder, gate_shells=True, env={} if not plat.WINDOWS else {     # (its settings and chats are the kit's, not the box's own)
                        "XDG_DATA_HOME": str(HOME / ".local" / "share"), "XDG_STATE_HOME": str(HOME / ".local" / "state"), "XDG_CACHE_HOME": str(HOME / ".cache"),
                        "XDG_CONFIG_HOME": str(HOME / ".config"),
                        # (PowerShell starts in the wrong folder inside a sandbox)
                        "SHELL": str(DATA / "apps" / "unix" / "bash.exe"), "PATH": plat.command_path(KIT, HOME / ".local", DATA / "home" / "toolchains"),
                        # it looks for settings in every folder up to C:\\, and stops at the first one that is closed to it: only the project's own file, then
                        "OPENCODE_DISABLE_PROJECT_CONFIG": "1", "OPENCODE_CONFIG_PROJECT_DISABLE": "1",
                        **{"OPENCODE_CONFIG": str(f) for f in (Path(folder) / "opencode.json", Path(folder) / "opencode.jsonc") if f.is_file()}})
        self._kill("opencode")
        argv, env = self.sandboxes.command(spec)
        p = self.spawner.call(lambda: subprocess.Popen(argv if not term else term + argv, env=env, start_new_session=True, cwd=folder if plat.WINDOWS else None, **plat.here.NEW_CONSOLE))
        self.procs["opencode"] = p

    @staticmethod
    def services_for(needs: list[str], mode_id: str) -> list[str]:
        """The processes a running tool cannot work without (to notice when one stops by itself)."""
        out = [n for n in ("comfy", "speech", "searxng") if n in needs]
        return out + (["browser"] if mode_id == "browser" else [])

    # ------------------------------------------------------------------ whole tools
    def stop_tool(self, keep_llm: bool = False, keep: tuple = ()) -> None:
        """Stop the running tool; `keep` names services the next tool reuses as they are."""
        for name in ("browser", "opencode", "searxng", "pages", "comfy", "speech"):
            if name not in keep:
                self._kill(name)
        self.stop_helpers()
        if not keep_llm:
            self.llm.stop()
        self.current = None

    def stop_all(self) -> None:
        self.admin.stop()
        self.own.gate.close()                  # first of all: the user's own Chrome is let go
        self.stop_tool()
        self.sandboxes.close()
        self.proxy.close()

    def pids(self) -> set[int]:
        import psutil
        out = set(self.llm.pids())
        for p in self.procs.values():
            if p.poll() is None:
                try:
                    q = psutil.Process(p.pid)
                    out |= {q.pid} | {c.pid for c in q.children(recursive=True)}
                except psutil.Error:
                    pass
        return out
