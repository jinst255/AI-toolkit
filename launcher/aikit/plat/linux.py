"""Linux. Every function here is also in windows.py."""
from __future__ import annotations

import fcntl
import os
import re
import shutil
import signal
import subprocess
import urllib.parse
from pathlib import Path

NAME = "Linux"
TERMINAL_HINT = "No terminal program found (install gnome-terminal or xterm)."
FFMPEG_HINT = "Quick edits need ffmpeg (sudo apt install ffmpeg)."
FULL_SANDBOX = "bubblewrap"                     # its name in sentences for the user
WEB_AGENT = "X11; Linux x86_64"                 # in the page reader's user agent
CAN_WORK_ON_COMPUTER = True                     # "Work on my computer" (agent/system.py)
ONLY_IN_SANDBOX = ()                            # tool groups that stay off when there is no full sandbox
NEW_CONSOLE = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}      # a program in a terminal() window


# ---------------------------------------------------------------- folders and environment
def data_root(kit: Path) -> Path:
    """Where models, settings, results and program parts are: the kit folder itself."""
    return kit


def setup_env(kit: Path, data: Path) -> None:
    """Everything the kit starts must keep its settings and caches inside the kit (env.sh sets HOME and friends). start.sh
    sources env.sh; anything that imports the package without it (tests, scripts) gets the same environment here, so
    nothing is written to the real home folder by mistake."""
    if os.environ.get("HOME") != str(kit / "home"):
        out = subprocess.run(["bash", "-c", f'source "{kit}/env.sh" >/dev/null && env -0'],
                             capture_output=True, check=True).stdout
        os.environ.update(dict(kv.split("=", 1) for kv in out.decode().split("\0") if "=" in kv))


def env_python(folder: Path) -> Path:
    """The Python of an environment (envs/<name>)."""
    return folder / "bin" / "python"


def site_packages(folder: Path) -> Path | None:
    return next(iter((folder / "lib").glob("python3*/site-packages")), None)


def kit_python(data: Path) -> str | None:
    """The kit's own Python (inside the kit folder, so it is visible in every sandbox)."""
    hits = sorted((data / "envs" / "python").glob("cpython-3.12*/bin/python3.12"))
    return str(hits[-1]) if hits else shutil.which("python3")


def strata_env(data: Path) -> dict[str, str]:
    """What Strata must be told to keep its parts in the kit: nothing, it follows the XDG folders of env.sh."""
    return {}


def opencode(data: Path) -> Path:
    return data / "bin" / "opencode"


def program(path: Path) -> Path:
    """A program among the kit's parts, with this system's ending."""
    return path


def strata(data: Path) -> Path:
    return data / "bin" / "strata"


def shell(command: str) -> list[str]:
    """How the Agent's commands are run."""
    return ["bash", "-c", command]


# head and grep that read on to the end after they have what they want (for builds: see BUILDS in agent/tools.py)
READ_ON = r"""_on() { [ -p /dev/stdin ] && [ ! -e "${@: -1}" ] && command head -c 300000000 >/dev/null; }
head() { command head "$@"; local r=$?; _on "$@"; return $r; }
grep() { command grep "$@"; local r=$?; case " $* " in *" -m"*|*" -q"*) _on "$@";; esac; return $r; }
"""
SHELL_NOTE = ""                                 # what the model has to know about it


def command_path(kit: Path, user_packages: Path, chain: Path) -> str:
    """PATH for the Agent's commands: what it installed for this job, its compilers, then the system's."""
    return (f"{user_packages}/bin:{chain}/bin:{chain}/cargo/bin:{kit}/tools/hardware:" + os.environ.get("PATH", "/usr/bin:/bin") +
            f":/usr/sbin:/sbin:{chain}/packages/bin")


def alias(target: str, dest: Path) -> None:
    """A second name `dest` for the file `target` (written relative to dest)."""
    dest.symlink_to(target)


# ---------------------------------------------------------------- processes
def stop_group(p, hard: bool = False) -> None:
    """End a program started with start_new_session=True, and all it started. ProcessLookupError when it is gone."""
    os.killpg(p.pid, signal.SIGKILL if hard else signal.SIGTERM)


NO_CARD = ""                    # CUDA_VISIBLE_DEVICES for a program that has to stay on the processor


def card_memory() -> dict[tuple[int, int], int] | None:
    """What the driver itself does not tell about programs' graphics memory: nothing here."""
    return None


def ask_to_end(p, url: str) -> None:
    """Before stop_group: nothing to do here, SIGTERM is a request already."""


def pause_group(p) -> None:
    os.killpg(p.pid, signal.SIGSTOP)


def go_on_group(p) -> None:
    os.killpg(p.pid, signal.SIGCONT)


def interrupt(p) -> None:
    """What Ctrl+C does: a recorder finishes its file."""
    p.send_signal(signal.SIGINT)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def busy(pid: int) -> int | None:
    """A number that grows while a command and the programs it started do anything (processor ticks, data read and
    written). None: this system cannot tell."""
    n, todo = 0, [pid]
    if not os.path.exists(f"/proc/{pid}/task/{pid}/children"):
        return None
    while todo:
        i = todo.pop()
        try:
            f = Path(f"/proc/{i}/stat").read_text().rpartition(")")[2].split()
            n += sum(map(int, f[11:15]))
            for t in os.listdir(f"/proc/{i}/task"):
                todo += map(int, Path(f"/proc/{i}/task/{t}/children").read_text().split())
        except (OSError, ValueError, IndexError):
            continue
        try:
            n += sum(int(x.split()[1]) for x in Path(f"/proc/{i}/io").read_text().splitlines()[:2]) // 100_000
        except (OSError, ValueError, IndexError):
            pass
    return n


def lock_file(fh) -> None:
    """Only one program at a time holds it, until it is closed. OSError when another one does."""
    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)


def keep_awake():
    """Keep the computer from going to sleep. Gives a function that ends it, or None when it cannot."""
    exe = shutil.which("systemd-inhibit")
    if not exe:
        return None
    try:
        # held by `tail --pid`, so the lock also ends if the launcher itself is killed
        p = subprocess.Popen([exe, "--what=sleep:idle", "--who=AI Kit", "--why=A task is running",
                              "--mode=block", "tail", f"--pid={os.getpid()}", "-f", "/dev/null"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return None

    def end() -> None:
        try:
            os.killpg(p.pid, 15)                 # the lock and the process holding it
        except ProcessLookupError:
            pass
    return end


def restart(kit: Path, data: Path, pid: int, env: dict) -> None:
    """Open the kit again when process `pid` has ended."""
    import shlex
    subprocess.Popen(["bash", "-c", f"tail --pid={pid} -f /dev/null; exec {shlex.quote(str(kit / 'start.sh'))}"], env=env,
                     start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def terminal() -> list[str] | None:
    """A terminal window to run a program in: what goes before its command line."""
    for t, args in (("x-terminal-emulator", ["-e"]), ("gnome-terminal", ["--"]), ("konsole", ["-e"]),
                    ("xfce4-terminal", ["-x"]), ("kitty", []), ("alacritty", ["-e"]), ("xterm", ["-e"])):
        p = shutil.which(t)
        if p:
            return [p] + args
    return None


# ---------------------------------------------------------------- the user's desktop
def _user_env(home: Path) -> dict:
    """The launcher runs with HOME inside the kit; the user's own apps get the real home folder and settings."""
    env = dict(os.environ, HOME=str(home))
    for k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "TMPDIR"):
        env.pop(k, None)
    return env


def _run(cmd: list[str], home: Path) -> None:
    subprocess.Popen(cmd, env=_user_env(home), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def open_path(path, home: Path) -> None:
    """Open a file with its usual app (picture viewer, video player…) or a folder in the file manager."""
    _run(["xdg-open", str(path)], home)


def show_in_folder(path, home: Path) -> None:
    """Open the file manager with this file selected (falls back to just opening its folder)."""
    p = Path(path)
    if p.is_file() and shutil.which("dbus-send"):
        r = subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
                            "--type=method_call", "/org/freedesktop/FileManager1",
                            "org.freedesktop.FileManager1.ShowItems", f"array:string:{p.as_uri()}", "string:"],
                           env=_user_env(home), capture_output=True, timeout=5)
        if r.returncode == 0:
            return
    open_path(p if p.is_dir() else p.parent, home)


def clicked_path(text: str) -> str:
    """The path in a clicked link of the chat ("open:/home/…"), as Qt gives it back."""
    return text


def uri_path(url: str) -> str:
    """The path in a file:// address."""
    return urllib.parse.unquote(url.removeprefix("file://"))


def notify(title: str, text: str, icon: Path, home: Path) -> None:
    if shutil.which("notify-send"):
        _run(["notify-send", "-a", "AI Kit", "-i", str(icon), title, text], home)


def recorder(path) -> list[str] | None:
    """The command that records the default microphone to a 24 kHz mono WAV file. None: Qt does it (media.py)."""
    if shutil.which("pw-record"):
        return ["pw-record", "--rate", "24000", "--channels", "1", "--format", "s16", str(path)]
    if shutil.which("arecord"):
        return ["arecord", "-q", "-f", "S16_LE", "-r", "24000", "-c", "1", str(path)]
    return ["ffmpeg", "-loglevel", "quiet", "-y", "-f", "pulse", "-i", "default", "-ac", "1", "-ar", "24000", str(path)]


def browsers(home: Path) -> list[tuple[str, Path]]:
    """The Chrome-like browsers this user has used: (name, folder with their settings)."""
    known = [("Google Chrome", ("google-chrome", "google-chrome-stable"), ".config/google-chrome"),
             ("Brave", ("brave-browser", "brave"), ".config/BraveSoftware/Brave-Browser"),
             ("Chromium", ("chromium", "chromium-browser"), ".config/chromium"),
             ("Microsoft Edge", ("microsoft-edge", "microsoft-edge-stable"), ".config/microsoft-edge"),
             ("Vivaldi", ("vivaldi", "vivaldi-stable"), ".config/vivaldi"),
             ("Google Chrome (Flatpak)", (), ".var/app/com.google.Chrome/config/google-chrome"),
             ("Brave (Flatpak)", (), ".var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser"),
             ("Chromium (Flatpak)", (), ".var/app/org.chromium.Chromium/config/chromium"),
             ("Chromium (Snap)", (), "snap/chromium/common/chromium")]
    return [(name, home / d) for name, cmds, d in known if (home / d).is_dir() and (not cmds or any(map(shutil.which, cmds)))]


# ---------------------------------------------------------------- this PC
def system_name() -> str:
    import platform
    distro = ""
    try:
        for ln in open("/etc/os-release"):
            if ln.startswith("PRETTY_NAME="):
                distro = ln.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return f"{distro or platform.system()}, Linux {platform.release()}"


def cpu_name() -> str:
    try:
        for line in open("/proc/cpuinfo"):
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return "CPU"


def has_avx2() -> bool:
    try:
        return " avx2 " in f" {next(ln for ln in open('/proc/cpuinfo') if ln.startswith('flags')).strip()} "
    except (OSError, StopIteration):
        return True


DRM = Path("/sys/class/drm")
PCI_IDS = [Path("/usr/share/misc/pci.ids"), Path("/usr/share/hwdata/pci.ids")]
_amd_names: dict[str, str] = {}


def _read(p: Path) -> str:
    try:
        return p.read_text().strip()
    except OSError:
        return ""


def gpu_vendors() -> set[str]:
    """The PCI vendor numbers of the graphics cards ("0x10de" NVIDIA, "0x1002" AMD, "0x8086" Intel)."""
    try:
        return {_read(c / "device" / "vendor") for c in DRM.iterdir() if re.fullmatch(r"card\d+", c.name)}
    except OSError:
        return set()


def _amd_name(dev: Path) -> str:
    """The card's marketing name from the PCI ID list (subsystem name when it has one), e.g. "Radeon RX 580"."""
    did, sub = _read(dev / "device")[2:].lower(), (_read(dev / "subsystem_vendor")[2:] + " " +
                                                    _read(dev / "subsystem_device")[2:]).lower()
    key = f"{did}|{sub}"
    if key in _amd_names:
        return _amd_names[key]
    name = ""
    for f in PCI_IDS:
        try:
            lines = f.read_text(errors="replace").splitlines()
        except OSError:
            continue
        in_amd = in_dev = False
        for ln in lines:
            if ln.startswith("1002 "):
                in_amd = True
                continue
            if in_amd and ln and not ln.startswith(("\t", "#")):
                break
            if in_amd and ln.startswith("\t") and not ln.startswith("\t\t"):
                in_dev = ln[1:5].lower() == did
                if in_dev:
                    name = ln[7:].strip()
            elif in_dev and ln.startswith("\t\t") and ln[2:11].lower() == sub:
                name = ln[13:].strip() or name
                break
        if name:
            break
    if "[" in name and "]" in name:            # "Ellesmere [Radeon RX 470/480/570/570X/580/580X/590]"
        name = name[name.index("[") + 1:name.rindex("]")]
    _amd_names[key] = "AMD " + (name or f"Radeon (1002:{did})")
    return _amd_names[key]


def amd_cards(vulkan) -> list[dict]:
    """AMD cards with the amdgpu driver (what Vulkan needs), read from the kernel's files: no extra library.
    {"name", "total", "used" (bytes), "util" (%), "temp"}; vulkan (the list of Vulkan devices) is not needed here."""
    out: list[dict] = []
    try:
        cards = sorted(c for c in DRM.iterdir() if c.name.startswith("card") and c.name[4:].isdigit())
    except OSError:
        return out
    for c in cards:
        dev = c / "device"
        if _read(dev / "vendor") != "0x1002" or not (dev / "mem_info_vram_total").exists():
            continue                            # not AMD, or the old "radeon" driver (no Vulkan)
        try:
            total = int(_read(dev / "mem_info_vram_total"))
            used = int(_read(dev / "mem_info_vram_used") or 0)
        except ValueError:
            continue
        util = int(_read(dev / "gpu_busy_percent") or 0) if _read(dev / "gpu_busy_percent").isdigit() else 0
        temp = 0
        for t in sorted(dev.glob("hwmon/hwmon*/temp1_input")):
            v = _read(t)
            temp = int(v) // 1000 if v.isdigit() else 0
            break
        out.append({"name": _amd_name(dev), "total": total, "used": used, "util": util, "temp": temp})
    return out


def ran_out_of_ram(minutes: int = 3) -> bool:
    """True if the system killed a program for lack of RAM in the last few minutes (kernel log, if readable)."""
    try:
        out = subprocess.run(["journalctl", "-k", "-q", "--no-pager", f"--since=-{minutes}min", "-g",
                              "Out of memory: Killed"], capture_output=True, text=True, timeout=5).stdout
        return "Killed process" in out
    except (OSError, subprocess.SubprocessError):
        return False


def forget_file(path: Path) -> None:
    """Drop a file from the system's memory cache, so loading it is timed as after switching the PC on."""
    fd = os.open(path, os.O_RDONLY)
    os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    os.close(fd)


class RawFile:
    """Reads a file straight from the drive, past the memory cache. OSError when the drive does not allow it."""

    def __init__(self, path: Path) -> None:
        self.fd = os.open(path, os.O_RDONLY | os.O_DIRECT)

    def read_into(self, buf, at: int) -> int:
        return os.preadv(self.fd, [buf], at)

    def close(self) -> None:
        os.close(self.fd)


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


# ---------------------------------------------------------------- folders the user may name
FOLDER_RE = re.compile(r"(?<![\w/~.])((?:~|/home/[^/\s]+|/media|/mnt|/run/media)(?:/[^\s'\"`,;:!?()<>\[\]{}|]+)*/?)")


def on_other_drive(p: Path) -> bool:
    """On a USB drive or another disk (not the one with the system)."""
    return any(Path(r) in p.parents for r in ("/media", "/mnt", "/run/media"))
