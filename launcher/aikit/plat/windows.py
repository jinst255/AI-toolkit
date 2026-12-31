"""Windows 10 and 11, 64-bit. Every function here is also in linux.py."""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import sys
import threading
import urllib.parse
import winreg
from ctypes import wintypes as w
from pathlib import Path

from . import appcontainer
from .winjob import Job, k32, resume

NAME = "Windows"
TERMINAL_HINT = "No console window could be opened."
FFMPEG_HINT = "Quick edits need ffmpeg: get the part “Sound and video files” (Downloads → Program parts)."
FULL_SANDBOX = "AppContainer"
WEB_AGENT = "Windows NT 10.0; Win64; x64"
CAN_WORK_ON_COMPUTER = False                    # until its last two parts are proven: undo in the registry, and the administrator helper (docs/WINDOWS-STATUS.md)
ONLY_IN_SANDBOX = ("files", "commands")        # tool groups that stay off when there is no full sandbox
NEW_CONSOLE = {"creationflags": subprocess.CREATE_NEW_CONSOLE}                # a program in a window of its own


def opencode(data: Path) -> Path:
    return data / "apps" / "opencode" / "opencode.exe"


# ---------------------------------------------------------------- starting programs
CREATE_SUSPENDED = 0x4
_jobs: list[tuple[object, Job]] = []            # jobs of running programs: they end with the launcher
_jobs_lock = threading.Lock()


class Popen(subprocess.Popen):
    """Two differences with Python's own, so that the rest of the kit can start programs the same way on both systems:
    no black console window for each little program, and start_new_session=True puts the program in a job of its own
    (stop_group ends it with everything it started)."""

    def __init__(self, *args, creationflags: int = 0, start_new_session: bool = False, **kw) -> None:
        if not creationflags & (subprocess.CREATE_NEW_CONSOLE | subprocess.DETACHED_PROCESS):
            creationflags |= subprocess.CREATE_NO_WINDOW
        self.job: Job | None = None
        if isinstance(args[0] if args else kw.get("args"), appcontainer.Command):      # (it gets its job when it is started: _execute_child)
            super().__init__(*args, creationflags=creationflags, **kw)
            return
        job = Job() if start_new_session else None
        super().__init__(*args, creationflags=creationflags | (CREATE_SUSPENDED if job else 0), **kw)
        if job:
            try:
                job.add(int(self._handle))      # before its first instruction, so nothing it starts is outside
                self._keep(job)
            finally:
                resume(int(self._handle))

    def kill(self) -> None:
        """A box ends as a whole (as bubblewrap does when it is killed)."""
        if self.job and isinstance(self.args, appcontainer.Command):
            self.job.kill()
        else:
            super().kill()

    terminate = kill

    def _keep(self, job: Job) -> None:
        self.job = job
        with _jobs_lock:
            for old in [x for x in _jobs if not x[1].active() and x[0] is not self]:
                _jobs.remove(old)
                old[1].close()
            _jobs.append((self, job))

    def _execute_child(self, args, executable, preexec_fn, close_fds, pass_fds, cwd, env, startupinfo, creationflags, shell,
                       p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite, *rest) -> None:
        """(Python's own method, 3.12: a Command for a box is started by appcontainer.start, anything else as always.)"""
        if not isinstance(args, appcontainer.Command):
            return super()._execute_child(args, executable, preexec_fn, close_fds, pass_fds, cwd, env, startupinfo, creationflags, shell,
                                          p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite, *rest)
        console = bool(creationflags & subprocess.CREATE_NEW_CONSOLE)
        opened = []
        try:
            if not console and -1 in (p2cread, c2pwrite, errwrite):          # (a box never gets the launcher's own console or files)
                import msvcrt
                nul = open(os.devnull, "r+b")
                opened.append(nul)
                h = msvcrt.get_osfhandle(nul.fileno())
                p2cread, c2pwrite, errwrite = (h if x == -1 else x for x in (p2cread, c2pwrite, errwrite))
            hp, ht, pid, job = appcontainer.start(args, p2cread, c2pwrite, errwrite, env, None if cwd is None else os.fsdecode(cwd), creationflags, console)
        finally:
            for f in opened:
                f.close()
                c2pwrite, errwrite, p2cread = (-1 if x == h else x for x in (c2pwrite, errwrite, p2cread))
            self._close_pipe_fds(p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite)
        self._child_created = True
        self._handle = subprocess.Handle(hp)
        self.pid = pid
        k32.CloseHandle(ht)
        self._keep(job)
        args.started(job)


subprocess.Popen = Popen                        # (subprocess.run and check_output use it too)


# ---------------------------------------------------------------- folders and environment
def data_root(kit: Path) -> Path:
    """Where models, settings, results and program parts are. An installed AI Kit is one folder with everything in it, as on Linux: its
    data-folder.txt says ".", this folder (a full path there: a folder of its own). A copy of the code uses AI-Kit in the user's folder.
    AIKIT_DATA goes first. (update.py, tools/build_windows.py and installer/AIKit.cs find it the same way.)"""
    if os.environ.get("AIKIT_DATA"):
        return Path(os.environ["AIKIT_DATA"])
    try:
        return kit / (kit / "data-folder.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return Path(os.environ.get("USERPROFILE") or Path.home()) / "AI-Kit"


def setup_env(kit: Path, data: Path) -> None:
    """What env.sh does on Linux: settings and caches of everything the kit starts stay in the data folder."""
    if not sys.flags.utf8_mode:
        raise SystemExit("Start the kit's Python with -X utf8 (or PYTHONUTF8=1): its files are UTF-8.")
    home = data / "home"
    if os.environ.get("KIT") == str(kit) and os.environ.get("HOME") == str(home):
        return
    tmp = home / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    e = os.environ
    e.setdefault("REAL_HOME", e.get("USERPROFILE") or str(Path.home()))
    path = [data / "bin", data / "apps" / "ffmpeg" / "bin"]
    e.update(KIT=str(kit), AIKIT_DATA=str(data), HOME=str(home), TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp), PYTHONUTF8="1",
             XDG_CONFIG_HOME=str(home / ".config"), XDG_DATA_HOME=str(home / ".local" / "share"), XDG_CACHE_HOME=str(home / ".cache"),
             XDG_STATE_HOME=str(home / ".local" / "state"), UV_CACHE_DIR=str(home / ".cache" / "uv"),
             PLAYWRIGHT_BROWSERS_PATH=str(data / "envs" / "ms-playwright"), HF_HOME=str(home / ".cache" / "huggingface"),
             STRATA_DATA_DIR=str(data / "models" / "strata"), PATH=os.pathsep.join([*map(str, path), e.get("PATH", "")]),
             # no telemetry, no update nags, no cloud
             DO_NOT_TRACK="1", ANONYMIZED_TELEMETRY="false", BROWSER_USE_TELEMETRY="false", BROWSER_USE_NO_UPDATE_CHECK="1",
             OPENCODE_DISABLE_AUTOUPDATE="1", OPENCODE_DISABLE_SHARE="1", HF_HUB_DISABLE_TELEMETRY="1", GRADIO_ANALYTICS_ENABLED="False",
             DISABLE_TELEMETRY="1", LLM_BASE_URL="http://127.0.0.1:47080/v1", LLM_API_KEY="local")
    for k in ("PYTHONHOME", "PYTHONPATH"):      # (another Python's settings would break the kit's own)
        e.pop(k, None)
    import tempfile
    tempfile.tempdir = None
    ca = Path(sys.base_prefix) / "Lib" / "site-packages" / "certifi" / "cacert.pem"
    if ca.exists():                             # Windows fetches root certificates only when one of its own programs asks: Python needs a list
        e.setdefault("SSL_CERT_FILE", str(ca))


def env_python(folder: Path) -> Path:
    return folder / "python.exe"


def site_packages(folder: Path) -> Path | None:
    d = folder / "Lib" / "site-packages"
    return d if d.is_dir() else None


def kit_python(data: Path) -> str | None:
    """The Python the window runs with (python.exe: the one that can print)."""
    p = Path(sys.base_prefix) / "python.exe"
    return str(p) if p.exists() else sys.executable


def program(path: Path) -> Path:
    return path.with_name(path.name + ".exe")


def strata_env(data: Path) -> dict[str, str]:
    """Strata's own parts, settings and logs stay in the data folder, at the same places as on Linux. (It would take the user's AppData, and the kit
    would find neither its engine's log nor the settings of its models.)"""
    home = data / "home"
    return {"STRATA_COMPONENTS_DIR": str(home / ".local" / "share" / "strata" / "components"), "LOCALAPPDATA": str(home / ".local" / "state"),
            "APPDATA": str(home / ".config")}


def strata(data: Path) -> Path:
    return data / "engines" / "strata" / "terminal" / "current" / "bin" / "strata.cmd"


def shell(command: str) -> list[str]:
    """busybox-w32: bash's usual language and the Unix commands, as an ordinary Windows program."""
    return ["busybox.exe", "bash", "-c", command]


READ_ON = r"""_on() { eval "local l=\${$#}"; [ $# -gt 0 ] && [ -f "$l" ] || command head -c 300000000 >/dev/null; }
head() { command head "$@"; local r=$?; _on "$@"; return $r; }
grep() { command grep "$@"; local r=$?; case " $* " in *" -m"*|*" -q"*) _on "$@";; esac; return $r; }
"""
SHELL_NOTE = (" This computer runs Windows. The shell is busybox's bash with the usual Unix commands (ls, grep, sed, awk, find, tar, unzip, wget…), not full bash: no "
              "arrays, no {1..9}, no process substitution; do more than a few lines in python3. Windows programs work too (powershell -c \"…\", curl). Write paths "
              "with forward slashes (C:/Users/…). There is no apt, sudo or /usr. /tmp is $TMPDIR here.")


def command_path(kit: Path, user_packages: Path, chain: Path) -> str:
    data = data_root(kit)
    system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    return os.pathsep.join(map(str, [user_packages / "Python312" / "Scripts", chain / "bin", chain / "cargo" / "bin", data / "envs" / "commands",
                                     data / "envs" / "commands" / "Scripts", data / "bin", kit / "tools" / "hardware", data / "apps" / "ffmpeg" / "bin",
                                     data / "apps" / "unix",
                                     system / "System32", system, system / "System32" / "WindowsPowerShell" / "v1.0", *(chain / "packages" / x for x in ("", "Library/bin", "Library/mingw-w64/bin", "Library/usr/bin", "Scripts"))]))


def alias(target: str, dest: Path) -> None:
    """A hard link: symbolic links need extra rights on Windows."""
    os.link(dest.parent / target, dest)


# ---------------------------------------------------------------- processes
def stop_group(p, hard: bool = False) -> None:
    """End a program and all it started. (Windows has no polite way for programs without a window: hard or not is the same.)"""
    if p.poll() is not None and not (getattr(p, "job", None) and p.job.active()):
        raise ProcessLookupError(p.pid)
    job = getattr(p, "job", None)
    job.kill() if job else p.kill()


NO_CARD = "-1"                  # CUDA_VISIBLE_DEVICES for a program that has to stay on the processor (an empty one counts as none here)


def ask_to_end(p, url: str) -> None:
    """Before stop_group, which ends a program without a word: ask it over its own address, so that it can save what it holds."""
    import urllib.request
    try:
        urllib.request.urlopen(urllib.request.Request(url, b"{}", {"Content-Type": "application/json"}), timeout=5).close()
        p.wait(10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _tree(pid: int) -> list:
    import psutil
    try:
        q = psutil.Process(pid)
        return [q, *q.children(recursive=True)]
    except psutil.Error:
        return []


def pause_group(p) -> None:
    for q in _tree(p.pid):
        q.suspend()


def go_on_group(p) -> None:
    for q in _tree(p.pid):
        q.resume()


def interrupt(p) -> None:
    p.terminate()


def alive(pid: int) -> bool:
    import psutil
    return psutil.pid_exists(pid)


def busy(pid: int) -> int | None:
    import psutil
    n = 0
    for q in _tree(pid):
        try:
            t, io = q.cpu_times(), q.io_counters()
            n += int((t.user + t.system) * 100) + (io.read_bytes + io.write_bytes + io.other_bytes) // 100_000
        except psutil.Error:
            pass
    return n


def lock_file(fh) -> None:
    import msvcrt
    fh.seek(0)
    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)


def keep_awake():
    CONTINUOUS, SYSTEM = 0x80000000, 0x1
    over = threading.Event()

    def hold() -> None:                         # (it counts for the thread that asked, as long as that lives)
        k32.SetThreadExecutionState(w.DWORD(CONTINUOUS | SYSTEM))
        over.wait()
        k32.SetThreadExecutionState(w.DWORD(CONTINUOUS))
    threading.Thread(target=hold, daemon=True, name="keep awake").start()
    return over.set


def restart(kit: Path, data: Path, pid: int, env: dict) -> None:
    exe = kit / "AI Kit.exe"
    cmd = [str(exe), "--after", str(pid)] if exe.exists() else [sys.executable, "-X", "utf8", str(kit / "tools" / "start_windows.py"), "--after", str(pid)]
    subprocess.Popen(cmd, env=env, cwd=str(kit), creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def terminal() -> list[str] | None:
    return []                                   # (the program gets a console of its own: NEW_CONSOLE)


# ---------------------------------------------------------------- the user's desktop
# Double-clicking one of these runs it. What the AI made is shown in its folder instead, so that running it is the user's own step.
RUNS = {".exe", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".msi", ".msp", ".mst", ".scr", ".pif",
        ".hta", ".cpl", ".reg", ".lnk", ".url", ".jar", ".py", ".pyw", ".pyz", ".appref-ms", ".application", ".gadget", ".msc", ".chm", ".scf",
        ".inf", ".settingcontent-ms", ".library-ms", ".search-ms", ".appx", ".msix", ".appinstaller", ".iso", ".img", ".vhd", ".vhdx", ".xll", ".ws"}


def _explorer(*args: str) -> None:
    """Through the desktop's own Explorer, so the program that opens gets the user's settings and not the kit's."""
    exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "explorer.exe"
    subprocess.Popen(f'"{exe}" ' + " ".join(args), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_path(path, home: Path) -> None:
    p = Path(path)
    if p.is_file() and p.suffix.lower() in RUNS:
        show_in_folder(p, home)
    elif p.exists():
        _explorer(f'"{p.resolve()}"')


def show_in_folder(path, home: Path) -> None:
    p = Path(path).resolve()
    if p.is_file():
        _explorer(f'/select,"{p}"')
    else:
        _explorer(f'"{p if p.is_dir() else p.parent}"')


def clicked_path(text: str) -> str:
    """The path in a clicked link of the chat ("open:C:\\Users\\…"): Qt gives each backslash back as %5C."""
    return urllib.parse.unquote(text)


def uri_path(url: str) -> str:
    """The path in a file:// address (file:///C:/Users/…, or file://server/share/… for a network folder)."""
    p = urllib.parse.unquote(url.removeprefix("file://"))
    return p[1:] if re.match(r"/[A-Za-z]:", p) else p if p.startswith("/") else "//" + p


_tray = None


def notify(title: str, text: str, icon: Path, home: Path) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon
    app = QApplication.instance()
    if app is None:
        return

    def show() -> None:
        global _tray
        if _tray is None:
            _tray = QSystemTrayIcon(QIcon(str(icon)), app)
            _tray.setToolTip("AI Kit")
            _tray.messageClicked.connect(lambda: [x.activateWindow() for x in app.topLevelWidgets() if x.isVisible()][:1])
        _tray.show()
        _tray.showMessage(title, text, QIcon(str(icon)), 8000)
        QTimer.singleShot(15000, _tray.hide)
    QTimer.singleShot(0, app, show)


def recorder(path) -> list[str] | None:
    return None                                 # Qt records (media.py)


def browsers(home: Path) -> list[tuple[str, Path]]:
    local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    known = [("Google Chrome", "Google/Chrome/User Data"), ("Brave", "BraveSoftware/Brave-Browser/User Data"), ("Chromium", "Chromium/User Data"),
             ("Microsoft Edge", "Microsoft/Edge/User Data"), ("Vivaldi", "Vivaldi/User Data")]
    return [(name, local / d) for name, d in known if (local / d).is_dir()]


# ---------------------------------------------------------------- this PC
def _reg(path: str, name: str, root=winreg.HKEY_LOCAL_MACHINE):
    try:
        with winreg.OpenKey(root, path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


def system_name() -> str:
    v = sys.getwindowsversion()
    edition = _reg(r"SOFTWARE\Microsoft\Windows NT\CurrentVersion", "EditionID") or ""
    return f"Windows {'11' if v.build >= 22000 else '10'} {edition} (build {v.build})"


def cpu_name() -> str:
    return " ".join((_reg(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString") or "CPU").split())


def has_avx2() -> bool:
    return bool(k32.IsProcessorFeaturePresent(40))


def _display_cards() -> list[dict]:
    """Graphics cards that are in the PC now, from their drivers' entries in the registry."""
    base, out = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}", []
    for i in range(32):
        key = rf"{base}\{i:04d}"
        dev = (_reg(key, "MatchingDeviceId") or "").lower()
        m = re.search(r"ven_([0-9a-f]{4})", dev)
        if not m:
            continue
        size = _reg(key, "HardwareInformation.qwMemorySize") or _reg(key, "HardwareInformation.MemorySize") or 0
        if isinstance(size, bytes):
            size = int.from_bytes(size[:8], "little")
        out.append({"vendor": "0x" + m[1], "name": _reg(key, "DriverDesc") or "graphics card", "total": int(size)})
    return out


def gpu_vendors() -> set[str]:
    return {c["vendor"] for c in _display_cards()}


def amd_cards(vulkan) -> list[dict]:
    """AMD cards that Vulkan sees now (the registry also remembers cards that were taken out). How much of their memory is
    in use is not known: half a GB is taken for the desktop."""
    cards = [c for c in _display_cards() if c["vendor"] == "0x1002" and c["total"]]
    if not cards:
        return []
    seen = " ".join(d[1].lower() for d in vulkan())
    return [{"name": c["name"] if c["name"].startswith("AMD") else "AMD " + c["name"], "total": c["total"], "used": 1 << 29, "util": 0, "temp": 0}
            for c in cards if c["name"].lower().replace("(tm)", "").split("amd ")[-1].strip() in seen.replace("(tm)", "") or len(cards) == 1 and "amd" in seen]


class _PdhItem(ctypes.Structure):
    _fields_ = [("name", w.LPWSTR), ("status", w.DWORD), ("value", ctypes.c_int64)]


class _Luid(ctypes.Structure):
    _fields_ = [("low", w.DWORD), ("high", w.LONG)]


_buses: dict[tuple[int, int], int | None] = {}


def _bus_of(high: int, low: int) -> int | None:
    """The PCI bus of a graphics card that Windows names by a number of its own."""
    if (high, low) not in _buses:
        gdi, bus = ctypes.WinDLL("gdi32"), None

        class Open(ctypes.Structure):
            _fields_ = [("luid", _Luid), ("handle", w.UINT)]

        class Ask(ctypes.Structure):
            _fields_ = [("handle", w.UINT), ("kind", ctypes.c_int), ("data", ctypes.c_void_p), ("size", w.UINT)]
        o = Open(_Luid(low, high))
        if gdi.D3DKMTOpenAdapterFromLuid(ctypes.byref(o)) == 0:
            where = (w.UINT * 3)()
            if gdi.D3DKMTQueryAdapterInfo(ctypes.byref(Ask(o.handle, 6, ctypes.addressof(where), 12))) == 0:
                bus = where[0]
            gdi.D3DKMTCloseAdapter(ctypes.byref(w.UINT(o.handle)))
        _buses[(high, low)] = bus
    return _buses[(high, low)]


def card_memory() -> dict[tuple[int, int], int] | None:
    """{(process, PCI bus of the card): bytes of its own memory}, from the counters Task Manager shows. (NVIDIA's driver does not tell it on Windows.)"""
    pdh, q, c, out = ctypes.WinDLL("pdh"), ctypes.c_void_p(), ctypes.c_void_p(), {}
    if pdh.PdhOpenQueryW(None, None, ctypes.byref(q)):
        return None
    try:
        size, n = w.DWORD(0), w.DWORD(0)
        if pdh.PdhAddEnglishCounterW(q, "\\GPU Process Memory(*)\\Dedicated Usage", None, ctypes.byref(c)) or pdh.PdhCollectQueryData(q):
            return None
        pdh.PdhGetFormattedCounterArrayW(c, 0x400, ctypes.byref(size), ctypes.byref(n), None)
        buf = ctypes.create_string_buffer(size.value or 1)
        if pdh.PdhGetFormattedCounterArrayW(c, 0x400, ctypes.byref(size), ctypes.byref(n), buf):
            return None
        for x in ctypes.cast(buf, ctypes.POINTER(_PdhItem))[:n.value]:
            m = re.match(r"pid_(\d+)_luid_0x([0-9A-F]+)_0x([0-9A-F]+)", x.name or "", re.I)
            if m and x.status in (0, 1) and x.value > 0 and (bus := _bus_of(int(m[2], 16), int(m[3], 16))) is not None:
                out[(int(m[1]), bus)] = out.get((int(m[1]), bus), 0) + x.value
        return out
    finally:
        pdh.PdhCloseQuery(q)


def ran_out_of_ram(minutes: int = 3) -> bool:
    """Windows warns in its event log when programs may get no more memory."""
    q = ("*[System[Provider[@Name='Microsoft-Windows-Resource-Exhaustion-Detector'] and "
         f"TimeCreated[timediff(@SystemTime) <= {minutes * 60000}]]]")
    try:
        return bool(subprocess.run(["wevtutil", "qe", "System", f"/q:{q}", "/c:1", "/f:text"], capture_output=True, text=True,
                                   errors="replace", timeout=5).stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return False


GENERIC_READ, SHARE_ALL, OPEN_EXISTING, NO_BUFFERING = 0x80000000, 7, 3, 0x20000000
k32.CreateFileW.restype = w.HANDLE
k32.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
k32.ReadFile.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, ctypes.c_void_p]
k32.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, ctypes.c_void_p]
_BAD = w.HANDLE(-1).value


class _At(ctypes.Structure):                    # OVERLAPPED
    _fields_ = [("Internal", ctypes.c_size_t), ("InternalHigh", ctypes.c_size_t), ("Offset", w.DWORD), ("OffsetHigh", w.DWORD), ("hEvent", w.HANDLE)]


class RawFile:
    """Reads a file straight from the drive, past the memory cache."""

    def __init__(self, path: Path) -> None:
        self.h = k32.CreateFileW(str(path), GENERIC_READ, SHARE_ALL, None, OPEN_EXISTING, NO_BUFFERING, None)
        if self.h == _BAD:
            raise OSError(ctypes.get_last_error(), "the file could not be opened")

    def read_into(self, buf, at: int) -> int:
        n, o = w.DWORD(), _At(Offset=at & 0xFFFFFFFF, OffsetHigh=at >> 32)
        c = (ctypes.c_char * len(buf)).from_buffer(buf)
        try:
            if not k32.ReadFile(self.h, c, len(buf), ctypes.byref(n), ctypes.byref(o)):
                raise OSError(ctypes.get_last_error(), "the file could not be read")
            return n.value
        finally:
            del c

    def close(self) -> None:
        k32.CloseHandle(self.h)


def forget_file(path: Path) -> None:
    RawFile(path).close()                       # (opening a file past the cache makes Windows drop what it had of it)


def drive_kind(path: Path) -> str:
    drive = Path(path).resolve().drive
    h = k32.CreateFileW(rf"\\.\{drive}", 0, SHARE_ALL, None, OPEN_EXISTING, 0, None)
    if h == _BAD:
        return "drive"

    def ask(prop: int, size: int) -> bytes:
        q, out, n = (ctypes.c_uint32 * 3)(prop, 0, 0), ctypes.create_string_buffer(size), w.DWORD()
        ok = k32.DeviceIoControl(h, 0x2D1400, q, 12, out, size, ctypes.byref(n), None)      # IOCTL_STORAGE_QUERY_PROPERTY
        return out.raw[:n.value] if ok else b""
    try:
        about, seek = ask(0, 1024), ask(7, 12)
        bus = int.from_bytes(about[28:32], "little") if len(about) >= 32 else 0
        if bus == 7:
            return "USB drive"
        if bus == 17:
            return "NVMe SSD"
        if len(seek) >= 9:
            return "hard disk" if seek[8] else "SSD"
        return "drive"
    finally:
        k32.CloseHandle(h)


# ---------------------------------------------------------------- folders the user may name
FOLDER_RE = re.compile(r"(?<![\w\\/~.:])((?:~|[A-Za-z]:)(?:[\\/][^\s'\"`,;:!?*<>|()\[\]{}]+)*[\\/]?)(?=[\s'\"`,;:!?.)\]}]|$)")


def on_other_drive(p: Path) -> bool:
    system = os.environ.get("SystemDrive", "C:").lower()
    return bool(p.drive) and p.drive.lower() != system and len(p.parts) > 1
