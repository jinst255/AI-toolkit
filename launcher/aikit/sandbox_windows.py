"""The tools' sandbox on Windows, with the same switches and the same interface as sandbox.py's for Linux.

* Each tool runs in an AppContainer of its own (plat/appcontainer.py). It may read the kit's programs, models and results,
  change only its own folders, and has no network at all. (Unlike on Linux it cannot see your chats and settings either.)
* The only ways out are bridges the launcher makes (named pipes that only this one box may open): to the model server, and
  to the internet proxy, which is the "No internet" switch.
* "Can't run commands": the Agent's command that runs is stopped at once. Tools that could start a shell are watched, and what
  is not one of their own programs is ended as it starts.
* A box is let into a folder of yours only while it needs it; the kit writes down which, and takes the right back afterwards
  (after a crash: at the next start)."""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import DATA, KIT, PORTS, plat
from .plat import appcontainer as ac
from .plat import winpipe
from .plat.winjob import Watch

PREFIX = "jinst255.AIKit."
KIT_PARTS = ("launcher", "tools", "sandbox", "skills", "docs", "catalog", "runtime")
READ_PARTS = ("envs", "engines", "apps", "bin", "models", "outputs")
KEEP_ENV = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER",
            "OS", "LANG", "TERM", "COLORTERM", "KIT", "AIKIT_DATA", "PYTHONUTF8", "PLAYWRIGHT_BROWSERS_PATH", "HF_HOME", "DO_NOT_TRACK",
            "ANONYMIZED_TELEMETRY", "BROWSER_USE_TELEMETRY", "BROWSER_USE_NO_UPDATE_CHECK", "OPENCODE_DISABLE_AUTOUPDATE", "OPENCODE_DISABLE_SHARE",
            "HF_HUB_DISABLE_TELEMETRY", "GRADIO_ANALYTICS_ENABLED", "DISABLE_TELEMETRY", "LLM_BASE_URL", "LLM_API_KEY", "CUDA_VISIBLE_DEVICES",
            "SSL_CERT_FILE", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "COMMONPROGRAMFILES", "PUBLIC"}
SWEEP = 3000                                     # files of a task folder looked at before a command (moved in from elsewhere?)


def works(line: str = "exit 7") -> bool:
    """Can this PC start a program in a box? (Tried for real, once per start.)"""
    try:
        cmd = ac.Command([os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe"), "/c", line], PREFIX + "check", ())
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20,
                              cwd=os.environ.get("SystemRoot", r"C:\Windows")).returncode == 7
    except (OSError, subprocess.SubprocessError, AttributeError):
        return False


def without_null(command: str) -> str:
    """The same command where a box may not open the null device (Windows Server 2025 is like that): files of its own take its place.
    (Not in a text that the command writes to a file with <<: that belongs to the file.)"""
    at = command.find("\n", command.find("<<")) if "<<" in command else -1
    command, rest = (command, "") if at < 0 else (command[:at], command[at:])
    command = re.sub(r"(>[>|]?\s*)/dev/null\b", r"\1$AIKIT_NOWHERE", command)
    return re.sub(r"(<\s*)/dev/null\b", r"\1$AIKIT_NOTHING", command) + rest


class _OutBridge(threading.Thread):
    """From the box to a port of the launcher's."""

    def __init__(self, box: str, name: str, port: int) -> None:
        super().__init__(daemon=True, name=f"bridge out {port}")
        self.port = port
        self.sec = ac.only_for(box)
        self.server = winpipe.Server(name, self.sec)
        self.start()

    def run(self) -> None:
        while (p := self.server.accept()) is not None:
            threading.Thread(target=self._one, args=(p,), daemon=True).start()

    def _one(self, p: winpipe.Pipe) -> None:
        try:
            s = socket.create_connection(("127.0.0.1", self.port), 20)
            s.settimeout(None)
        except OSError:
            p.close()
            return
        winpipe.join(s, p)

    def stop(self) -> None:
        self.server.stop()


class _InBridge(threading.Thread):
    """From a port of the launcher's to the tool in the box. The box keeps some connections ready; one is used for each caller."""

    def __init__(self, box: str, name: str, port: int) -> None:
        super().__init__(daemon=True, name=f"bridge in {port}")
        self.sec = ac.only_for(box)
        self.server = winpipe.Server(name, self.sec)
        self.ready: list[winpipe.Pipe] = []
        self.have = threading.Condition()
        self.stopped = False
        self.lis = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.lis.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)       # (nobody else may listen there as well)
        for _ in range(50):                      # a tool that was just stopped may hold the port a moment longer
            try:
                self.lis.bind(("127.0.0.1", port))
                break
            except OSError:
                time.sleep(0.1)
        else:
            self.server.stop()
            raise OSError(f"port {port} is in use by another program")
        self.lis.listen(64)
        threading.Thread(target=self._collect, daemon=True).start()
        self.start()

    def _collect(self) -> None:
        while (p := self.server.accept()) is not None:
            with self.have:
                self.ready.append(p)
                self.have.notify()

    def run(self) -> None:
        while not self.stopped:
            try:
                c, _ = self.lis.accept()
            except OSError:
                return
            threading.Thread(target=self._one, args=(c,), daemon=True).start()

    def _one(self, c: socket.socket) -> None:
        end = time.monotonic() + 10
        while not self.stopped:
            with self.have:
                if not self.ready and not self.have.wait(max(0.0, end - time.monotonic())):
                    break
                p = self.ready.pop(0) if self.ready else None
            if p is None:
                continue
            try:
                p.write(b"\x01")
            except OSError:                      # (that one was from a tool that ended)
                p.close()
                continue
            winpipe.join(c, p)
            return
        c.close()

    def stop(self) -> None:
        self.stopped = True
        self.server.stop()
        self.lis.close()
        with self.have:
            for p in self.ready:
                p.close()
            self.ready.clear()
            self.have.notify_all()


class WindowsSandboxes:
    """Builds sandboxed command lines and keeps the bridges of running tools."""

    def __init__(self, switches) -> None:
        from . import sandbox
        self.sb = sandbox
        self.switches = switches
        self.mode = "appcontainer" if works() else "none"
        self.null = self.mode == "none" or works("echo x>nul&&exit 7")
        self._bridges: dict[str, list] = {}
        self._jobs: dict[str, tuple] = {}         # tool -> (its spec, its job)
        self._given: set[tuple[str, str]] = set()
        self._ready = threading.Event()
        self.grants = ac.Grants(sandbox.RUN / "folder-rights.json")
        if self.mode != "none":
            self.grants.take_back()               # what a crashed session left
            threading.Thread(target=self._prepare, daemon=True, name="sandbox rights").start()
            switches.listeners.append(self._switched)

    def _prepare(self) -> None:
        """The kit's programs and models may be read by its boxes. Done once per folder; new files in it get it by themselves."""
        try:
            right = ac.right_sid(ac.READERS)
            # (everything in one folder: only the program's own parts of it, never the chats, keys and settings in home)
            mine = [KIT] if KIT != DATA and KIT not in DATA.parents else [KIT / d for d in KIT_PARTS if (KIT / d).is_dir()]
            for p in mine + [DATA / d for d in READ_PARTS]:
                p.mkdir(parents=True, exist_ok=True)
                if not ac.may(p, right):
                    try:
                        ac.allow(p, right)
                    except OSError as e:          # (a program folder that only an administrator may change: every box may read those anyway)
                        print("sandbox:", e)
        finally:
            self._ready.set()

    def describe(self) -> str:
        return "Sandbox: AppContainer (full)" if self.mode != "none" else "Sandbox: NOT AVAILABLE"

    def switch_path(self, name: str) -> str:
        return str(self.sb.SWITCHES / name)

    @staticmethod
    def address(name: str) -> str:
        """The loopback address of a tool's box: programs in it find each other and the bridges there."""
        n = int.from_bytes(hashlib.sha256(name.encode()).digest()[:2], "big")
        return f"127.77.{n >> 8}.{(n & 255) or 1}"

    # ------------------------------------------------------------ folders
    def _let_in(self, box: str, path: Path, rights: int) -> None:
        if (box, str(path)) not in self._given:
            self.grants.give(box, path, rights)
            self._given.add((box, str(path)))

    def _strays(self, box: str, folder: Path) -> None:
        """Files that were moved here from somewhere else kept that place's rights: let the box in as well."""
        mine, right, n = ac.box_sid(box), ac.right_sid(ac.READERS), 0
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in (".git", "node_modules", ".python-packages", "__pycache__", ".venv", "venv")]
            for f in files:
                n += 1
                if n > SWEEP:
                    return
                p = Path(root, f)
                try:
                    if not ac.may(p, mine) and not ac.may(p, right):
                        ac.allow(p, mine, ac.CHANGE)
                except OSError:
                    pass

    # ------------------------------------------------------------ starting and stopping
    def stop(self, name: str) -> None:
        for b in self._bridges.pop(name, []):
            b.stop()
        self._jobs.pop(name, None)

    def close(self) -> None:
        """The launcher closes: the user's folders are theirs alone again."""
        for name in list(self._bridges):
            self.stop(name)
        self.grants.take_back()
        self._given.clear()

    def command(self, spec) -> tuple[list[str], dict[str, str]]:
        """argv and environment to start the tool in its box (windows.Popen sees to that)."""
        # (the kit's own folder is closed to a box when everything is in it, and Node starts nothing from there: "spawn chrome.exe ENOENT")
        spec.cwd = spec.cwd or str(KIT / "tools")
        sb = self.sb
        env = {k: v for k, v in os.environ.items() if k.upper() in KEEP_ENV}
        proxy = f"http://127.0.0.1:{PORTS['proxy']}"
        at = self.address(spec.name) if self.mode != "none" else "127.0.0.1"
        near = "127.0.0.1,localhost" + ("" if at == "127.0.0.1" else f",{at}")
        env.update(HTTP_PROXY=proxy, HTTPS_PROXY=proxy, ALL_PROXY=proxy, NO_PROXY=near, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        sess = sb.RUN / "sessions" / spec.name
        home, tmp = sess / "home", Path(spec.tmp) if spec.tmp else sess / "tmp"
        if not spec.tmp:
            shutil.rmtree(tmp, ignore_errors=True)               # (an empty one each time)
        for d in (tmp, sess / "cache", home / "AppData" / "Local", home / "AppData" / "Roaming"):
            d.mkdir(parents=True, exist_ok=True)
        env.update(TMPDIR=str(tmp), TEMP=str(tmp), TMP=str(tmp), XDG_CACHE_HOME=str(sess / "cache"), HOME=str(home), USERPROFILE=str(home),
                   LOCALAPPDATA=str(home / "AppData" / "Local"), APPDATA=str(home / "AppData" / "Roaming"), XDG_CONFIG_HOME=str(home / ".config"),
                   XDG_DATA_HOME=str(home / ".local" / "share"), XDG_STATE_HOME=str(home / ".local" / "state"), AIKIT_BIND=at)
        env.update(NUMBA_CACHE_DIR=str(sess / "cache" / "numba"))      # (numba would ask Windows for the user's own folder, which is closed to it)
        env.update(spec.env)
        if self.mode == "none":
            return spec.cmd, env
        env["AIKIT_BOX"] = "1"
        # Node looks at every folder above its program, up to C:\, which a box may not: with these it takes paths as they are
        env["NODE_OPTIONS"] = "--preserve-symlinks --preserve-symlinks-main"
        self._ready.wait(600)
        self.stop(spec.name)
        # the Agent's commands: a box for each set of folders, so that one job's commands cannot reach into another's
        box = PREFIX + spec.name
        if spec.name == "task-command":
            box += "." + hashlib.sha256("|".join(sorted(spec.rw)).encode()).hexdigest()[:12]
        for p in dict.fromkeys(spec.rw + [str(sess), str(tmp)]):
            Path(p).mkdir(parents=True, exist_ok=True)
            self._let_in(box, Path(p), ac.CHANGE)
        for p in spec.ro:
            if Path(p).exists():
                self._let_in(box, Path(p), ac.READ)
        if spec.name == "task-command":
            for p in spec.rw:
                self._strays(box, Path(p))
        pipe = rf"\\.\pipe\aikit-{secrets.token_hex(8)}"
        bridges = self._bridges[spec.name] = []
        try:
            for p in spec.out_ports:
                bridges.append(_OutBridge(box, f"{pipe}-out-{p}", p))
            for p in spec.in_ports:
                bridges.append(_InBridge(box, f"{pipe}-in-{p}", p))
        except OSError:
            self.stop(spec.name)
            raise

        def here(text: str) -> str:              # what the tool is told to connect to is at its box's own address
            for p in spec.out_ports:
                text = text.replace(f"127.0.0.1:{p}", f"{at}:{p}")
            return text
        cmd = [here(c) for c in spec.cmd]
        if spec.name == "task-command" and not self.null:
            cmd = [without_null(c) for c in cmd]
            for k, n in (("AIKIT_NOWHERE", ".nowhere"), ("AIKIT_NOTHING", ".nothing")):
                (tmp / n).write_bytes(b"")
                env[k] = (tmp / n).as_posix()
        env = {k: here(v) for k, v in env.items()}
        argv = [sb.kit_python(), "-X", "utf8", "-I", str(sb.SANDBOX_DIR / "inside_windows.py"), "--at", at, "--pipe", pipe]
        for p in spec.out_ports:
            argv += ["--out", str(p)]
        for p in spec.in_ports:
            argv += ["--in", str(p)]
        c = ac.Command(argv + ["--", *cmd], box, window=spec.display)
        c.started = lambda job: self._started(spec, job)
        return c, env

    # ------------------------------------------------------------ "Can't run commands"
    def _started(self, spec, job) -> None:
        self._jobs[spec.name] = (spec, job)
        if spec.gate_shells and spec.name != "task-command":
            Watch(job, lambda pid, exe: self._seen(job, pid, exe))
        elif spec.name == "task-command" and not self.switches.get("commands"):
            job.kill()

    def _seen(self, job, pid: int, exe: str) -> None:
        """A program started in a tool's box. While commands are off, only the tool's own programs may."""
        if self.switches.get("commands") or self._own(exe):
            return
        job.end(pid)

    @staticmethod
    def _own(exe: str) -> bool:
        p = exe.lower().replace("/", "\\")
        if p.startswith(tuple(str(DATA / d).lower() + "\\" for d in ("apps/unix", "envs/commands"))):      # (the shell and Python that commands are made of)
            return False
        roots = [str(DATA / d).lower() + "\\" for d in ("envs", "apps")] + [str(Path(plat.kit_python(DATA)).parent).lower() + "\\"]
        return any(p.startswith(r) for r in roots) or p.endswith(("\\system32\\conhost.exe", "\\system32\\werfault.exe"))

    def _switched(self, name: str, on: bool) -> None:
        if name != "commands" or on:
            return
        for tool, (spec, job) in list(self._jobs.items()):
            if tool == "task-command":
                job.kill()
            elif spec.gate_shells:
                for pid in job.pids():
                    if (exe := job.image(pid)) and not self._own(exe):
                        job.end(pid)
