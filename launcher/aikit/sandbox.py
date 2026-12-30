"""Run each tool in a sandbox, with two live switches: "No internet" and "Can't run commands".

How it works
* bubblewrap (when this PC allows it): the tool gets its own empty network, a read-only view of
  the system and the kit, and write access only to its own folders. The only ways out are
  bridges the launcher makes (Unix sockets): to the model server, and to the internet proxy
  below. Shells inside are replaced by sandbox/gate.py, which reads the commands switch.
* Landlock fallback (no bubblewrap): writes limited to the tool's folders and TCP limited to
  the kit's ports. Weaker; the launcher shows which mode is active.
* The internet proxy (in this process) lets connections through only while "No internet" is
  off, and cuts the open ones the moment it is switched back on.
"""
from __future__ import annotations

import glob
import os
import select
import shutil
import socket
import socketserver
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import DATA, KIT, PORTS, accounts, hw, plat

RUN = DATA / "home" / "run"
SWITCHES = RUN / "switches"
HIDDEN, NO_CHECKS = "hidden_browser", "skip_robot_checks"     # the browser's window (both off to start with)
SANDBOX_DIR = KIT / "sandbox"
SHELLS = ["sh", "bash", "dash", "zsh", "fish"]


def kit_python() -> str:
    """The kit's own Python (inside the kit folder, so it is visible in every sandbox)."""
    return plat.kit_python(DATA)


FULL = ("bwrap", "appcontainer")        # sandboxes that hold everything they promise


def full(sandboxes) -> bool:
    return sandboxes.mode in FULL


# ---------------------------------------------------------------- switches
class Switches:
    """The switches, kept in files so sandboxed tools see changes immediately."""

    def __init__(self) -> None:
        SWITCHES.mkdir(parents=True, exist_ok=True)
        self.listeners: list = []
        if not (SWITCHES / "internet").exists():
            self.set("internet", False)
        if not (SWITCHES / "commands").exists():
            self.set("commands", False)
        self.set("system", False)          # "Work on my computer": off at every start (agent/system.py)

    def get(self, name: str) -> bool:
        try:
            return (SWITCHES / name).read_text().strip() == "allow"
        except OSError:
            return False

    def set(self, name: str, allow: bool) -> None:
        tmp = SWITCHES / f".{name}.tmp"
        tmp.write_text("allow\n" if allow else "block\n")
        os.replace(tmp, SWITCHES / name)
        for fn in self.listeners:
            fn(name, allow)


# ---------------------------------------------------------------- internet proxy
class _ProxyHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        srv: EgressProxy = self.server.owner  # type: ignore[attr-defined]
        line = self.rfile.readline(65536).decode("latin-1")
        if not line:
            return
        method, target, _ = (line.split(" ", 2) + ["", ""])[:3]
        headers = []
        while (h := self.rfile.readline(65536)) not in (b"\r\n", b"\n", b""):
            headers.append(h)
        if method.upper() == "CONNECT":
            host, _, port = target.rpartition(":")
            port = int(port or 443)
        else:  # plain http://host/path
            from urllib.parse import urlsplit
            u = urlsplit(target)
            host, port = u.hostname or "", u.port or 80
        host = host.strip("[]")
        if not srv.switches.get("internet"):
            srv.log(host, port, False)
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain\r\nConnection: close\r\n\r\n"
                             b"Internet is switched off in the AI Kit launcher.\r\n")
            return
        if host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.startswith("127."):
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
            return
        try:
            up = socket.create_connection((host, port), timeout=20)
        except OSError:
            self.wfile.write(b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n")
            return
        srv.log(host, port, True)
        if method.upper() == "CONNECT":
            self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        else:
            from urllib.parse import urlsplit
            u = urlsplit(target)
            path = (u.path or "/") + (f"?{u.query}" if u.query else "")
            up.sendall(f"{method} {path} HTTP/1.1\r\n".encode() + b"".join(
                h for h in headers if not h.lower().startswith(b"proxy-")) + b"\r\n")
        srv.track(up, self.connection)
        try:
            socks = [self.connection, up]
            while srv.switches.get("internet"):
                r, _, _ = select.select(socks, [], [], 1.0)
                if not r:
                    continue
                for s in r:
                    data = s.recv(65536)
                    if not data:
                        return
                    (up if s is self.connection else self.connection).sendall(data)
        except OSError:
            pass
        finally:
            srv.untrack(up)
            up.close()


class _TServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


class EgressProxy:
    """HTTP/HTTPS proxy on 127.0.0.1 that obeys the "No internet" switch."""

    def __init__(self, switches: Switches, port: int = PORTS["proxy"]) -> None:
        self.switches = switches
        self.port = port
        self.recent: list[tuple[float, str, bool]] = []
        self._open: set = set()
        self._lock = threading.Lock()
        self.srv = _TServer(("127.0.0.1", port), _ProxyHandler)
        self.srv.owner = self
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        switches.listeners.append(self._on_switch)

    def log(self, host: str, port: int, allowed: bool) -> None:
        with self._lock:
            self.recent.append((time.time(), f"{host}:{port}", allowed))
            del self.recent[:-200]

    def track(self, *socks) -> None:
        with self._lock:
            self._open.update(socks)

    def untrack(self, s) -> None:
        with self._lock:
            self._open.discard(s)

    def _on_switch(self, name: str, allow: bool) -> None:
        if name == "internet" and not allow:  # cut every open connection now
            with self._lock:
                for s in list(self._open):
                    try:
                        s.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                self._open.clear()

    def close(self) -> None:
        self.srv.shutdown()


# ---------------------------------------------------------------- bridges (host side)
def _pump(a: socket.socket, b: socket.socket) -> None:
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class _Listener(threading.Thread):
    def __init__(self, lis: socket.socket, connect) -> None:
        super().__init__(daemon=True)
        self.lis, self.connect = lis, connect
        self.stopped = False
        self.start()

    def run(self) -> None:
        while not self.stopped:
            try:
                c, _ = self.lis.accept()
            except OSError:
                return
            try:
                u = self.connect()
            except OSError:
                c.close()
                continue
            threading.Thread(target=_pump, args=(c, u), daemon=True).start()
            threading.Thread(target=_pump, args=(u, c), daemon=True).start()

    def stop(self) -> None:
        self.stopped = True
        try:   # shutdown wakes the thread blocked in accept(); close alone leaves the port taken
            self.lis.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.lis.close()
        except OSError:
            pass


# ---------------------------------------------------------------- sandbox spec
@dataclass
class Spec:
    name: str                      # e.g. "opencode"
    cmd: list[str]
    out_ports: list[int] = field(default_factory=list)   # tool -> launcher (model, proxy)
    in_ports: list[int] = field(default_factory=list)    # launcher -> tool (its web server)
    rw: list[str] = field(default_factory=list)          # folders the tool may change
    ro: list[str] = field(default_factory=list)          # extra folders it may read
    gpu: bool = False
    display: bool = False
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None
    gate_shells: bool = True       # obey "Can't run commands"
    own_ports: list[int] = field(default_factory=list)   # ports used only inside the tool (Landlock must allow them)
    devices: list[str] = field(default_factory=list)     # e.g. a board's serial port, /dev/kvm
    tmp: str | None = None         # a folder that is /tmp inside (kept between commands); None: an empty /tmp each time


class Sandboxes:
    """Builds sandboxed command lines and keeps the bridges of running tools."""

    def __new__(cls, switches: Switches):
        if plat.WINDOWS:                         # an AppContainer instead: the same interface
            from .sandbox_windows import WindowsSandboxes
            return WindowsSandboxes(switches)
        return super().__new__(cls)

    @staticmethod
    def address(name: str) -> str:
        """Where a tool finds the bridges and its own servers: with a network of its own, the usual address."""
        return "127.0.0.1"

    def close(self) -> None:
        for name in list(self._listeners):
            self.stop(name)

    def __init__(self, switches: Switches) -> None:
        self.switches = switches
        self.mode = "bwrap" if hw.bwrap_works() else ("landlock" if hw.has_landlock_net() >= 4 else "none")
        self._listeners: dict[str, list[_Listener]] = {}

    def describe(self) -> str:
        return {"bwrap": "Sandbox: bubblewrap (full)",
                "landlock": "Sandbox: Landlock (limited – see README)",
                "none": "Sandbox: NOT AVAILABLE"}[self.mode]

    # host side of the bridges
    def _bridges(self, spec: Spec, netdir: Path) -> None:
        self.stop(spec.name)
        netdir.mkdir(parents=True, exist_ok=True)
        ls = []
        for p in spec.out_ports:
            path = netdir / f"out-{p}.sock"
            path.unlink(missing_ok=True)
            u = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            u.bind(str(path))
            u.listen(64)
            ls.append(_Listener(u, lambda p=p: socket.create_connection(("127.0.0.1", p))))
        for p in spec.in_ports:
            t = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            t.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            t.bind(("127.0.0.1", p))
            t.listen(64)

            def conn(p=p):
                u = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                u.connect(str(netdir / f"in-{p}.sock"))
                return u
            ls.append(_Listener(t, conn))
        self._listeners[spec.name] = ls

    def stop(self, name: str) -> None:
        for lis in self._listeners.pop(name, []):
            lis.stop()

    def switch_path(self, name: str) -> str:
        """Where a tool sees a switch file: bubblewrap mounts them at /run/aikit/switches."""
        return f"/run/aikit/switches/{name}" if self.mode == "bwrap" else str(SWITCHES / name)

    def command(self, spec: Spec) -> tuple[list[str], dict[str, str]]:
        """argv and environment to start the tool sandboxed."""
        py = kit_python()
        env = {k: v for k, v in os.environ.items()
               if k in ("PATH", "LANG", "LC_ALL", "TERM", "DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR",
                        "XAUTHORITY", "COLORTERM", "KIT", "HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                        "XDG_CACHE_HOME", "XDG_STATE_HOME", "TMPDIR", "UV_CACHE_DIR",
                        "PLAYWRIGHT_BROWSERS_PATH", "HF_HOME", "DO_NOT_TRACK", "ANONYMIZED_TELEMETRY",
                        "BROWSER_USE_TELEMETRY", "BROWSER_USE_NO_UPDATE_CHECK", "OPENCODE_DISABLE_AUTOUPDATE",
                        "OPENCODE_DISABLE_SHARE", "HF_HUB_DISABLE_TELEMETRY", "GRADIO_ANALYTICS_ENABLED",
                        "DISABLE_TELEMETRY", "LLM_BASE_URL", "LLM_API_KEY", "CUDA_VISIBLE_DEVICES")}
        proxy = f"http://127.0.0.1:{PORTS['proxy']}"
        env.update(HTTP_PROXY=proxy, HTTPS_PROXY=proxy, http_proxy=proxy, https_proxy=proxy,
                   ALL_PROXY=proxy, NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost",
                   HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        sess = RUN / "sessions" / spec.name
        for d in ("tmp", "cache"):
            (sess / d).mkdir(parents=True, exist_ok=True)
        # each tool gets its own temp + cache folder (writable inside the sandbox, nothing shared)
        env.update(TMPDIR=str(sess / "tmp"), XDG_CACHE_HOME=str(sess / "cache"))
        env.update(spec.env)
        if self.mode == "none":
            return spec.cmd, env
        if self.mode == "landlock":
            env["AIKIT_RW"] = ":".join(spec.rw + [str(sess)])
            ports = ",".join(str(p) for p in set(spec.out_ports + spec.in_ports + spec.own_ports))
            return [py, "-I", str(SANDBOX_DIR / "inside.py"), "--landlock-ports", ports, "--", *spec.cmd], env

        netdir = sess / "net"
        self._bridges(spec, netdir)
        a = ["bwrap", "--die-with-parent", "--new-session", "--unshare-all", "--hostname", "aikit",
             "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc", "--ro-bind", "/sys", "/sys",
             "--ro-bind-try", "/opt", "/opt"]
        for d in ("bin", "lib", "lib64", "lib32", "sbin"):
            if os.path.islink(f"/{d}"):
                a += ["--symlink", os.readlink(f"/{d}"), f"/{d}"]
            elif os.path.isdir(f"/{d}"):
                a += ["--ro-bind", f"/{d}", f"/{d}"]
        if spec.tmp:
            Path(spec.tmp).mkdir(parents=True, exist_ok=True, mode=0o700)
        a += ["--proc", "/proc", "--dev", "/dev"] + (["--bind", spec.tmp, "/tmp"] if spec.tmp else ["--tmpfs", "/tmp"]) + [
              "--tmpfs", "/run", "--ro-bind", str(KIT), str(KIT)]
        for p in spec.ro:
            a += ["--ro-bind-try", p, p]
        for p in spec.rw + [str(sess)]:
            Path(p).mkdir(parents=True, exist_ok=True)
            a += ["--bind", p, p]
        secret = str(accounts.folder())        # the signed-in browser's cookies: no other tool sees them
        if not any(r == secret or r.startswith(secret + "/") for r in spec.rw):
            a += ["--tmpfs", secret]
        if (DATA / "home" / "keys").is_dir():    # the key that signs releases (only its maker's copy has one)
            a += ["--tmpfs", str(DATA / "home" / "keys")]
        a += ["--ro-bind", str(SWITCHES), "/run/aikit/switches", "--bind", str(netdir), "/run/aikit/net"]
        if spec.gpu:
            for dev in glob.glob("/dev/nvidia*") + ["/dev/dri"]:
                if os.path.exists(dev):
                    a += ["--dev-bind", dev, dev]
        for dev in spec.devices:
            a += ["--dev-bind-try", dev, dev]
        if spec.display:
            a += ["--ro-bind-try", "/tmp/.X11-unix", "/tmp/.X11-unix"]
            if env.get("XAUTHORITY"):
                a += ["--ro-bind-try", env["XAUTHORITY"], env["XAUTHORITY"]]
            rt = env.get("XDG_RUNTIME_DIR")
            if rt and env.get("WAYLAND_DISPLAY"):
                w = f"{rt}/{env['WAYLAND_DISPLAY']}"
                a += ["--ro-bind-try", w, w]
            a += ["--dev-bind-try", "/dev/shm", "/dev/shm"]
        if spec.gate_shells:
            gate_dir = RUN / "gate"
            gate_dir.mkdir(parents=True, exist_ok=True)
            gate = gate_dir / "gate"
            src = (SANDBOX_DIR / "gate.py").read_text()
            gate.write_text(f"#!{py} -I\n{src}")
            gate.chmod(0o755)
            for sh in SHELLS:
                real = shutil.which(sh, path="/usr/bin:/bin")
                if real:
                    real = os.path.realpath(real)
                    a += ["--ro-bind", real, f"/run/aikit/real/{sh}"]
                    for loc in {f"/usr/bin/{sh}", real}:
                        a += ["--ro-bind", str(gate), loc]
        a += ["--chdir", spec.cwd or str(sess)]
        a += ["--", py, "-I", str(SANDBOX_DIR / "inside.py")]
        for p in spec.out_ports:
            a += ["--out", str(p)]
        for p in spec.in_ports:
            a += ["--in", str(p)]
        return a + ["--", *spec.cmd], env
