#!/usr/bin/env python3
"""Get the kit's program parts on Windows (tools/build.sh does this on Linux). Standard library only.

    python tools/build_windows.py                    everything this PC can use
    python tools/build_windows.py chat sound         only these parts
    python tools/build_windows.py --list             what there is, and what is installed
    python tools/build_windows.py --update           renew only what is here and whose pinned version changed
    python tools/build_windows.py --runtime FOLDER   only the Python the window itself runs with, into FOLDER

Every download is a pinned version checked against its SHA-256 (tools/windows-parts.json), and every Python package
against the hashes in docs/env-versions/windows/. Nothing is installed into Windows: no administrator rights, no registry,
no PATH. Parts go to the data folder (--data, or AIKIT_DATA; normally "AI-Kit" in your user folder). Safe to run again:
what is there already is skipped, and a part only appears in its place when it is complete.

Each environment is a whole Python of its own (not a venv, which only points at another folder), so the data folder can
be moved."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
FILES = json.loads((KIT / "tools" / "windows-parts.json").read_text(encoding="utf-8"))["files"]
REQS = KIT / "docs" / "env-versions" / "windows"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
INDEX = {"comfy": "https://download.pytorch.org/whl/cu130", "comfy-gtx": "https://download.pytorch.org/whl/cu126",
         "voice": "https://download.pytorch.org/whl/cu124"}

# part: (what it is for, about how big it is on the disk in GB, small models that belong to it)
PARTS = {
    "chat": ("Chat and the Agent (llama.cpp)", 1.4, []),
    "strata": ("The fast chat engine for RTX cards (Strata)", 1.6, []),
    "sound": ("Sound and video files (ffmpeg)", 0.3, []),
    "shell": ("The Agent's commands (shell and Python)", 0.2, []),
    "read": ("Read scans and pictures of text", 0.6, ["birefnet-lite"]),
    "listen": ("Speech to text", 0.2, ["whisper-base", "whisper-small"]),
    "browser": ("Browse for me, page checks and PDFs (Chromium)", 0.9, []),
    "research": ("Web search (SearXNG)", 0.3, []),
    "voice": ("Read aloud and voice cloning", 6.0, ["kokoro", "chatterbox"]),
    "pictures": ("Pictures, music and video (ComfyUI)", 7.0, ["realesrgan-x4", "demucs-htdemucs"]),
    "code": ("The Code tool (OpenCode)", 0.2, []),
    "vulkan-media": ("Pictures, video and songs on AMD cards", 0.3, ["ace-step-15-gguf"]),
}
ACESTEP = "dea01b490beb0a58dfd6d4b8d37bfb8392236176"      # acestep.cpp has no releases: tools/build_acestep_windows.py builds this commit, the installer brings it along


class BuildError(Exception):
    """Shown to the user as it is."""


def data_folder() -> Path:
    if os.environ.get("AIKIT_DATA"):
        return Path(os.environ["AIKIT_DATA"])
    try:
        return KIT / (KIT / "data-folder.txt").read_text(encoding="utf-8").strip()     # (".": the kit's own folder)
    except OSError:
        return Path(os.environ.get("USERPROFILE") or Path.home()) / "AI-Kit"


def say(text: str) -> None:
    print(text, flush=True)


# ---------------------------------------------------------------- downloads
def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


def fetch(name: str, dl: Path) -> Path:
    """The pinned file, checked. It goes on where it stopped when the connection breaks."""
    f = FILES[name]
    end = f["url"].rpartition("/")[2]
    dest = dl / (name + next((x for x in (".tar.gz", ".exe", ".ps1") if end.endswith(x)), ".zip"))
    if dest.exists() and sha256(dest) == f["sha256"]:
        return dest
    dl.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    part.unlink(missing_ok=True)
    fails, url = 0, f["url"]
    while True:
        have = part.stat().st_size if part.exists() else 0
        req = urllib.request.Request(url, headers={"User-Agent": "ai-kit-build"} | ({"Range": f"bytes={have}-"} if have else {}))
        try:
            with urllib.request.urlopen(req, timeout=60) as r, part.open("ab" if have and r.status == 206 else "wb") as out:
                have = have if r.status == 206 else 0
                size, last = have + int(r.headers.get("Content-Length") or 0), 0.0
                while chunk := r.read(1 << 20):
                    out.write(chunk)
                    have += len(chunk)
                    if time.time() - last > 2:
                        last = time.time()
                        say(f"  {name}: {have / 2**20:.0f}" + (f" of {size / 2**20:.0f} MB" if size else " MB"))
            if size and have < size:
                raise OSError("the connection ended early")
            break
        except (urllib.error.URLError, OSError) as e:
            fails += 1
            if url != f.get("also", url) and (fails > 2 or isinstance(e, urllib.error.HTTPError)):
                say(f"  {name}: its own site does not give it ({e}); trying the archived copy")          # (the checksum below is the same)
                fails, url = 0, f["also"]
                part.unlink(missing_ok=True)
                continue
            if fails > 5 or isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404, 410):
                raise BuildError(f"{name} could not be downloaded ({e}).") from None
            time.sleep(3 * fails)
    if sha256(part) != f["sha256"]:
        part.unlink()
        raise BuildError(f"{name}: the download is not the file that was tested (checksum mismatch). Nothing was installed.")
    os.replace(part, dest)
    return dest


def _safe(name: str) -> bool:
    p = Path(name)
    return not (p.is_absolute() or p.drive or ".." in p.parts)


def unpack(archive: Path, to: Path, strip: int = 0) -> None:
    """Into an empty folder; `strip` leading folders are left out."""
    shutil.rmtree(to, ignore_errors=True)
    to.mkdir(parents=True)
    if archive.name.endswith(".tar.gz"):
        with tarfile.open(archive) as t:
            for m in t:
                m.name = "/".join(m.name.split("/")[strip:])
                if m.name and _safe(m.name) and (m.isdir() or m.isreg()):
                    t.extract(m, to, filter="data")
        return
    with zipfile.ZipFile(archive) as z:
        for i in z.infolist():
            name = "/".join(i.filename.split("/")[strip:])
            if not name or name.endswith("/"):
                continue
            if not _safe(name):
                raise BuildError(f"{archive.name} holds a file outside its own folder: not unpacked.")
            dst = to / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as a, open("\\\\?\\" + str(dst.resolve()) if os.name == "nt" else dst, "wb") as b:
                shutil.copyfileobj(a, b, 1 << 20)


def remove(p: Path) -> None:
    """A folder with anything in it (long names, read-only files); one that is in use is reported, not half deleted."""
    if not p.exists():
        return
    away = p.with_name(f".old-{p.name}-{int(time.time() * 1000)}")
    try:
        os.replace(p, away)
    except OSError:
        raise BuildError(f"{p} is in use. Close the AI Kit and try again.") from None

    def again(fn, path, _exc):
        os.chmod(path, 0o700)
        fn(path)
    try:
        shutil.rmtree("\\\\?\\" + str(away.resolve()) if os.name == "nt" else away, onexc=again)
    except OSError:
        pass                                      # (a leftover folder does no harm; tidy() takes it next time)


# ---------------------------------------------------------------- this PC
def cards() -> list[tuple[int, int]]:
    """The CUDA compute capability of each NVIDIA card: 7.5 and up is RTX."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=compute_cap", "--format=csv,noheader"], capture_output=True, text=True,
                             timeout=30, creationflags=NO_WINDOW).stdout
        return [tuple(map(int, ln.strip().split("."))) for ln in out.splitlines() if ln.strip().replace(".", "").isdigit()]
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


# An AppContainer may only make pipes whose names begin with LOCAL (a corner of its own). Two programs of the browser part name theirs
# otherwise: Node retries for ever, Chromium stops. Each is one text in the program file, and the allowed name is shorter.
# Node: its library libuv does this by itself since 1.53 (24 Sep 2026, "fix unique named pipes to work inside Windows AppContainer"), but no
# Node has that version yet. Chromium: the pipe of its crash reporter, which has nowhere to report to in the sandbox anyway.
PIPES = {"node.exe": (rb"\\?\pipe\uv\%llu-%lu", rb"\\?\pipe\LOCAL\%llu"),
         "chrome.exe": (rb"\\.\pipe\crashpad_%lu_", rb"\\.\pipe\LOCAL\cr%lu_"), "chrome_elf.dll": (rb"\\.\pipe\crashpad_%lu_", rb"\\.\pipe\LOCAL\cr%lu_")}


def fit_for_box(f: Path) -> None:
    old, new = PIPES[f.name]
    data = f.read_bytes()
    if new in data:
        return
    if data.count(old) != 1 or len(new) > len(old):
        raise BuildError(f"{f.name} is not the version this was written for (its pipe names were not found).")
    tmp = f.with_name(f.name + ".new")
    tmp.write_bytes(data.replace(old, new.ljust(len(old), b"\0")))
    os.replace(tmp, f)


def amd_card() -> bool:
    """Is there an AMD graphics card? (build.sh asks /sys/class/drm.)"""
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}") as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    with winreg.OpenKey(k, winreg.EnumKey(k, i)) as card:
                        if "ven_1002" in str(winreg.QueryValueEx(card, "MatchingDeviceId")[0]).lower():
                            return True
                except OSError:
                    continue
    except OSError:
        pass
    return False


class Build:
    def __init__(self, data: Path) -> None:
        self.data = data
        self.dl = data / "home" / "dl"
        self.caps = cards()
        self.rtx = any(c >= (7, 5) for c in self.caps)
        self.gtx = any((5, 0) <= c < (7, 5) for c in self.caps)

    # ------------------------------------------------------------ versions
    def _want(self, part: str) -> str:
        """What this part consists of now: another text means it has to be renewed."""
        env = {"read": ["ocr"], "listen": ["listen"], "browser": ["browser"], "research": ["searxng"], "voice": ["voice"],
               "pictures": self._comfy_envs()}.get(part, [])
        files = {"strata": ["strata-installer"], "chat": ["llama-cpu", "llama-vulkan"] + self._cuda(), "sound": ["ffmpeg"], "listen": ["whisper"], "shell": ["busybox"], "code": ["opencode"],
                 "research": ["searxng"], "pictures": ["comfyui"], "vulkan-media": ["sd-vulkan"]}.get(part, [])
        h = hashlib.sha256()
        for e in env:
            h.update((REQS / f"{e}.txt").read_bytes())
        for f in files + (["python"] if env or part == "shell" else []):
            h.update(FILES[f]["sha256"].encode())
        if part == "vulkan-media":
            h.update(ACESTEP.encode())
        return h.hexdigest()[:16]

    def _cuda(self) -> list[str]:
        return ["llama-cuda13", "cudart13"] if self.caps and not self.gtx else ["llama-cuda12", "cudart12"] if self.caps else []

    def _comfy_envs(self) -> list[str]:
        return ["comfy"] + (["comfy-gtx"] if self.gtx else [])

    def _stamp(self, part: str) -> Path:
        return self.data / "parts" / f"{part}.json"

    def installed(self, part: str) -> str:
        """"", "old" or "ok"."""
        try:
            return "ok" if json.loads(self._stamp(part).read_text(encoding="utf-8"))["is"] == self._want(part) else "old"
        except (OSError, ValueError, KeyError):
            return ""

    def useful(self) -> list[str]:
        """The parts this PC can use. (Without an NVIDIA card ComfyUI works on the processor, and helps the AMD card's programs.)"""
        return [p for p in PARTS if (p != "strata" or self.rtx) and (p != "vulkan-media" or not self.caps or amd_card())]

    # ------------------------------------------------------------ Python environments
    def uv(self) -> Path:
        exe = self.data / "bin" / "uv.exe"
        mark = self.data / "bin" / "uv.version"
        if not exe.exists() or not mark.exists() or mark.read_text() != FILES["uv"]["version"]:
            unpack(fetch("uv", self.dl), self.dl / "uv")
            exe.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.dl / "uv" / "uv.exe", exe)
            mark.write_text(FILES["uv"]["version"])
        return exe

    def _python(self, to: Path) -> None:
        unpack(fetch("python", self.dl), to, strip=1)
        for f in to.glob("Lib/EXTERNALLY-MANAGED"):
            f.unlink()
        shutil.copy2(KIT / "sandbox" / "sitecustomize.py", to / "Lib" / "sitecustomize.py")        # (see there: tempfile in the sandbox)

    def env(self, name: str, to: Path | None = None) -> None:
        """A complete Python with exactly the packages of its list."""
        to = to or self.data / "envs" / name
        uv = self.uv()
        new = to.with_name(f".new-{to.name}")
        say(f"-- Python for {name}")
        remove(new)
        self._python(new)
        cmd = [str(uv), "pip", "install", "--python", str(new / "python.exe"), "--no-deps", "--require-hashes", "--link-mode", "copy",
               "--no-config", "--index-strategy", "unsafe-best-match", "-r", str(REQS / f"{name}.txt")]
        if name in INDEX:
            cmd += ["--extra-index-url", INDEX[name]]
        env = {**os.environ, "UV_CACHE_DIR": str(self.data / "home" / ".cache" / "uv"), "UV_PYTHON_INSTALL_DIR": str(self.data / "home" / "dl" / "none"),
               "UV_PYTHON_DOWNLOADS": "never", "UV_NO_PROGRESS": "1", "UV_HTTP_TIMEOUT": "120", "NO_COLOR": "1"}
        self._run(cmd, env)
        self.compiled(new / "python.exe", new / "Lib")
        remove(to)
        os.replace(new, to)

    def compiled(self, python: Path, *folders: Path) -> None:
        """Python keeps what it compiled beside each file. In the sandbox it may not, and would compile everything again at every start (a minute
        and a half for ComfyUI): so it is done here, once. (Marked by content, not by date, so that a copied folder keeps it.)"""
        say("  compiling")
        subprocess.run([str(python), "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash", *map(str, folders)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)        # (some packages carry files for other Pythons: those fail)

    def _run(self, cmd: list[str], env: dict | None = None, cwd: Path | None = None) -> None:
        p = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                             encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        tail: list[str] = []
        for ln in p.stdout:
            if ln.strip():
                tail = (tail + [ln.rstrip()])[-12:]
                say("  " + ln.rstrip()[:200])
        if p.wait():
            raise BuildError(f"{Path(cmd[0]).name} did not finish:\n" + "\n".join(tail))

    # ------------------------------------------------------------ the parts
    def _put(self, name: str, to: Path, strip: int = 0, more: tuple = ()) -> None:
        """Unpack a program beside its place, then switch over."""
        new = to.with_name(f".new-{to.name}")
        remove(new)
        unpack(fetch(name, self.dl), new, strip)
        for extra in more:
            unpack(fetch(extra, self.dl), self.dl / "extra")
            for f in (self.dl / "extra").rglob("*"):
                if f.is_file():
                    shutil.move(str(f), new / f.name)
        to.parent.mkdir(parents=True, exist_ok=True)
        remove(to)
        os.replace(new, to)

    def do_chat(self) -> None:
        root = self.data / "engines" / "llama.cpp"
        self._put("llama-cpu", root / "cpu")
        self._put("llama-vulkan", root / "vulkan")
        if cuda := self._cuda():
            self._put(cuda[0], root / "cuda", more=(cuda[1],))
        (root / "VERSION").write_text(FILES["llama-cpu"]["version"] + "\n")

    def do_strata(self) -> None:
        """Its official installer from one fixed release, as tools/build.sh does: it checks its own downloads and the release's
        signature. Then the newest engine for this card, so that the first start needs no Internet switch."""
        src = self.dl / "strata"
        src.mkdir(parents=True, exist_ok=True)
        script = shutil.copy2(fetch("strata-installer", self.dl), src / "install.ps1")
        feed = FILES["strata-installer"]["url"].rpartition("/")[0]
        root, home = self.data / "engines" / "strata", self.data / "home"
        env = {**os.environ, "STRATA_FEED": feed, "STRATA_DATA_DIR": str(root), "STRATA_NO_PATH": "1"}
        shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        self._run([str(shell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)], env)
        try:
            self._run([str(root / "terminal/current/bin/strata.cmd"), "update", "--yes", "--want-engine", "--feed",
                       "https://github.com/Niko1221/Strata/releases/latest/download"], {**env, "STRATA_DATA_DIR": str(self.data / "models" / "strata"),
                       # (its parts, logs and settings: the same places as in plat/windows.py, strata_env)
                       "STRATA_COMPONENTS_DIR": str(home / ".local" / "share" / "strata" / "components"),
                       "LOCALAPPDATA": str(home / ".local" / "state"), "APPDATA": str(home / ".config")})
        except BuildError as e:
            say(f"The engine did not come along: switch Internet on in AI Kit the first time you load a Qwen4 model. ({str(e)[-300:]})")

    def do_sound(self) -> None:
        self._put("ffmpeg", self.data / "apps" / "ffmpeg", strip=1)

    def do_shell(self) -> None:
        dst = self.data / "bin" / "busybox.exe"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fetch("busybox", self.dl), dst)
        # grep, sed, seq… as programs of their own, for scripts that start them (the shell itself has them built in)
        unix = self.data / "apps" / "unix"
        remove(unix)
        unix.mkdir(parents=True)
        self._run([str(dst), "--install", str(unix)])
        # the Python its commands run with: nothing in it but pip, like a system's own; what a job installs stays with that job
        to = self.data / "envs" / "commands"
        new = to.with_name(".new-commands")
        remove(new)
        self._python(new)
        shutil.copy2(new / "python.exe", new / "python3.exe")
        (new / "Scripts").mkdir(exist_ok=True)
        for n in ("pip", "pip3"):
            (new / "Scripts" / n).write_bytes(b"#!/usr/bin/env python3\nimport sys\nfrom pip._internal.cli.main import main\nsys.exit(main())\n")
            (new / "Scripts" / f"{n}.cmd").write_bytes(b'@"%~dp0..\\python.exe" -m pip %*\r\n')
        remove(to)
        os.replace(new, to)

    def do_read(self) -> None:
        self.env("ocr")

    def do_listen(self) -> None:
        self.env("listen")
        self._put("whisper", self.data / "engines" / "whisper", 1)

    def do_browser(self) -> None:
        self.env("browser")
        fit_for_box(self.data / "envs/browser/Lib/site-packages/playwright/driver/node.exe")
        say("-- Chromium (Playwright's build)")
        self._run([str(self.data / "envs/browser/python.exe"), "-m", "playwright", "install", "chromium"],
                  {**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(self.data / "envs" / "ms-playwright")})
        for f in ("chrome.exe", "chrome_elf.dll"):
            for p in (self.data / "envs" / "ms-playwright").glob(f"chromium-*/chrome-win*/{f}"):
                fit_for_box(p)

    def do_research(self) -> None:
        self._put("searxng", self.data / "apps" / "searxng", strip=1)
        self.env("searxng")
        site = self.data / "envs" / "searxng" / "Lib" / "site-packages"
        (site / "searxng.pth").write_text("../../../../apps/searxng\n")            # (relative: the data folder can be moved)
        self.compiled(site.parents[1] / "python.exe", self.data / "apps" / "searxng" / "searx")
        # which version it is: it would ask git, which is not here
        (self.data / "apps" / "searxng" / "searx" / "version_frozen.py").write_text(
            'VERSION_STRING = VERSION_TAG = DOCKER_TAG = "' + FILES["searxng"]["version"] + '"\nGIT_URL = "https://github.com/searxng/searxng"\nGIT_BRANCH = "master"\n')
        # it asks who the user is only to connect to a database that the kit does not use; Windows' Python does not have this module
        (site / "pwd.py").write_text("def getpwuid(uid):\n    raise KeyError(uid)\n")

    def do_voice(self) -> None:
        self.env("voice")

    def do_pictures(self) -> None:
        self._put("comfyui", self.data / "apps" / "ComfyUI", strip=1)
        for e in self._comfy_envs():
            self.env(e)
        self.compiled(self.data / "envs" / "comfy" / "python.exe", self.data / "apps" / "ComfyUI")

    def do_code(self) -> None:
        self._put("opencode", self.data / "apps" / "opencode")

    def do_vulkan_media(self) -> None:
        self._put("sd-vulkan", self.data / "engines" / "sd.cpp" / "vulkan")
        src = next((d for d in (KIT / "parts" / "acestep.cpp", KIT / "dist" / "acestep.cpp") if (d / "VERSION").is_file() and (d / "VERSION").read_text().strip() == ACESTEP), None)
        if src is None:
            say("Songs on this card are not in this copy of the kit: python -X utf8 tools/build_acestep_windows.py builds that program.")
            return
        to = self.data / "engines" / "acestep.cpp"
        remove(to / "vulkan")
        shutil.copytree(src, to / "vulkan")
        (to / "VERSION").write_text(ACESTEP + "\n")

    def make(self, part: str) -> None:
        if self.installed(part) == "ok":
            say(f"{part}: there already")
            return
        what, gb, _models = PARTS[part]
        self.data.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.data).free < (gb * 2.2 + 2) * 2**30:         # (the download, the unpacked copy, and some air)
            raise BuildError(f"Not enough space on {self.data.drive or self.data} for “{what}”: about {gb * 2.2 + 2:.0f} GB free is needed.")
        say(f"== {what}")
        getattr(self, "do_" + part.replace("-", "_"))()
        st = self._stamp(part)
        st.parent.mkdir(parents=True, exist_ok=True)
        st.write_text(json.dumps({"is": self._want(part), "when": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")

    def tidy(self) -> None:
        shutil.rmtree(self.dl, ignore_errors=True)
        shutil.rmtree(self.data / "home" / ".cache" / "uv", ignore_errors=True)
        for d in (self.data / "envs", self.data / "apps", self.data / "engines", self.data / "engines" / "llama.cpp"):
            for old in list(d.glob(".old-*")) + list(d.glob(".new-*")) if d.is_dir() else []:
                shutil.rmtree(old, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("parts", nargs="*", metavar="PART", help=", ".join(PARTS))
    ap.add_argument("--data", type=Path, help="the data folder")
    ap.add_argument("--runtime", type=Path, help="put the window's own Python here, and nothing else")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--keep-downloads", action="store_true")
    ap.add_argument("--no-models", action="store_true", help="leave out the small models that belong to a part")
    a = ap.parse_args()
    b = Build((a.data or data_folder()).resolve())
    try:
        if a.list:
            for p, (what, gb, _m) in PARTS.items():
                say(f"{p:14}{b.installed(p) or '-':5}{gb:5.1f} GB  {what}")
            return
        if a.runtime:
            a.runtime.parent.mkdir(parents=True, exist_ok=True)
            b.env("launcher", a.runtime.resolve())
        else:
            if unknown := [p for p in a.parts if p not in PARTS]:
                sys.exit(f"There is no part called {unknown[0]}. Parts: {', '.join(PARTS)}")
            todo = [p for p in PARTS if b.installed(p) == "old"] if a.update else a.parts or b.useful()
            say(f"Data folder: {b.data}")
            models: list[str] = []
            for p in todo:
                b.make(p)
                models += PARTS[p][2]
            if models and not a.update and not a.no_models:
                say("== Small models these parts need")
                env = {**os.environ, "AIKIT_DATA": str(b.data), "PYTHONPATH": str(KIT / "launcher"), "PYTHONUTF8": "1"}
                b._run([sys.executable, "-m", "aikit.downloads", "get", *models], env, KIT / "launcher")
        if not a.keep_downloads:
            b.tidy()
        say("Done.")
    except BuildError as e:
        sys.exit(f"{e}")


if __name__ == "__main__":
    main()
