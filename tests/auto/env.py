"""For every automatic test: other ports, scratch state, no windows, sounds or desktop actions. Import this first.
The kit's real switches, chats and tasks are never touched, so the tests can run while the AI Kit is open."""
import atexit
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
os.environ.update(AIKIT_MUTE="1", AIKIT_BROWSER_HEADLESS="1", QT_QPA_PLATFORM=os.environ.get("AIKIT_TEST_QPA", "offscreen"))
WINDOWS = os.name == "nt"
SCRATCH = Path(tempfile.mkdtemp(prefix="aikit-", dir=None if WINDOWS else "/tmp")).resolve()        # short: socket paths have a length limit


@atexit.register
def _clean() -> None:
    for _ in range(10):                       # (a browser that is closing may still write a last file)
        shutil.rmtree(SCRATCH, ignore_errors=True)
        time.sleep(0.3)
        if not SCRATCH.exists():
            break


FAKE_HOME = SCRATCH / "home"
FAKE_HOME.mkdir()
sys.path.insert(0, str(KIT / "launcher"))
import aikit  # noqa: E402

aikit.REAL_HOME = FAKE_HOME
for _i in range(40):                          # a set of ports of its own, held while this test runs
    _slot = (os.getpid() + _i) % 40
    _lock = open(f"{tempfile.gettempdir()}/aikit-test-ports-{_slot}", "w")
    try:
        aikit.plat.lock_file(_lock)
        break
    except OSError:
        _lock.close()
SLOT = _slot                                  # (0 to 39, no two running tests have the same: a process's number is no such thing on Windows)
for _k in aikit.PORTS:
    aikit.PORTS[_k] += -21000 + 200 * _slot
from aikit import DATA, accounts, desk, env_python, plat, sandbox  # noqa: E402, F401

PY = {n: str(env_python(n)) for n in ("browser", "ocr", "comfy")}
PW = str(DATA / "envs" / "ms-playwright")


def kill_by(text: str) -> None:
    """Stop every program with this in its command line (Chromium, when it outlives its helper)."""
    import psutil
    for q in psutil.process_iter(["cmdline"]):
        if q.pid != os.getpid() and text in " ".join(q.info["cmdline"] or []):
            try:
                q.kill()
            except psutil.Error:
                pass


def wait_gone(text: str, secs: float = 20) -> bool:
    """Until no program with this in its command line is left: Chromium still writes its profile when its helper has ended."""
    import psutil
    end = time.time() + secs
    while time.time() < end:
        if not any(text in " ".join(q.info["cmdline"] or []) for q in psutil.process_iter(["cmdline"]) if q.pid != os.getpid()):
            return True
        time.sleep(0.2)
    return False


def chromium() -> Path:
    return sorted([*Path(PW).glob("chromium-*/chrome-linux*/chrome"), *Path(PW).glob("chromium-*/chrome-win*/chrome.exe")])[-1]



accounts.ROOT = SCRATCH / "browser-accounts"
sandbox.RUN = SCRATCH / "run"
sandbox.RUN.mkdir()
sandbox.SWITCHES = SCRATCH / "sw"
for _n in ("open_path", "show_in_folder", "notify"):
    if hasattr(desk, _n):
        setattr(desk, _n, lambda *a, **k: None)
from aikit.agent import admin, store, system  # noqa: E402

store.TASKS, store.WORK = SCRATCH / "tasks", SCRATCH / "work"
system.BACKUPS = SCRATCH / "backups"


# A read-only disk is not enough: over these sockets a command could still restart the real user's services, or change
# their mouse and screen (it happened once).
NO_DESKTOP = ["--tmpfs", "/run/user", "--tmpfs", "/run/dbus", "--tmpfs", "/run/systemd", *(["--tmpfs", "/tmp/.X11-unix"] if os.path.isdir("/tmp/.X11-unix") else []),
              "--unsetenv", "DISPLAY", "--unsetenv", "WAYLAND_DISPLAY", "--unsetenv", "XAUTHORITY", "--unsetenv", "DBUS_SESSION_BUS_ADDRESS"]


_box = None


def _boxed_windows(command: str, admin: bool, net: bool) -> list[str]:
    """The same on Windows, with the kit's own sandbox: the command sees only what every program may read, and can change only the scratch folder."""
    global _box
    if admin:
        return ["cmd", "/c", "exit", "1"]
    if not net and not system.W.stays_offline(command):
        return []
    if _box is None:
        from types import SimpleNamespace         # (a real set of switches would put "Work on my computer" off again, as every start does)
        _box = sandbox.Sandboxes(SimpleNamespace(get=lambda n: n == "commands", listeners=[]))
        if _box.mode != "appcontainer":
            raise SystemExit("FAIL the sandbox does not work here: the commands of this test do not run without it")
    return _box.command(sandbox.Spec("task-command", system.W.ps(system.W.script(command, True)), rw=[str(SCRATCH)], cwd=str(FAKE_HOME)))[0]


def _boxed(command: str, admin: bool, net: bool, timeout: int, bwrap: bool) -> list[str]:
    """Tests never run a command on the real system: the whole computer is read-only, only the scratch folder can
    change, there is no network, and administrator commands are not run at all."""
    if WINDOWS:
        return _boxed_windows(command, admin, net)
    if admin:
        return ["false"]
    return ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--bind", str(SCRATCH), str(SCRATCH),
            *NO_DESKTOP, "--unshare-net", "--unshare-pid", "--die-with-parent", "--", "bash", "-c", command]


admin.PKEXEC = []                    # the administrator helper runs as this user: no password window, no root
real_command_line, system.command_line = system.command_line, _boxed
if WINDOWS:
    real_plain, system.W.plain = system.W.plain, lambda command, admin=False: _boxed_windows(command, admin, True)
failed: list[str] = []


def ok(name: str, cond) -> bool:
    print(("PASS " if cond else "FAIL ") + name, flush=True)
    if not cond:
        failed.append(name)
    return bool(cond)


def done() -> None:
    print("all good" if not failed else f"{len(failed)} FAILED: " + "; ".join(failed), flush=True)
    sys.stdout.flush()
    shutil.rmtree(SCRATCH, ignore_errors=True)
    os._exit(1 if failed else 0)
