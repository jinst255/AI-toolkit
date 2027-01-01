"""Is the installed AI Kit whole, and does it start? Any Python 3 on Windows:  python tools/check_windows_install.py [--app FOLDER] [--remove]
Looks at the program folder, opens "AI Kit.exe", waits for its window, and closes it again. --remove: then runs the uninstaller and checks
that the program is gone and the user's files are not."""
import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes as w
from pathlib import Path

bad = 0


def ok(what: str, good, more="") -> None:
    global bad
    bad += not good
    print(("PASS " if good else "FAIL ") + what + (f"   {more}" if more and not good else ""), flush=True)


def windows_of(folder: Path) -> list[tuple[int, str]]:
    """(window, title) of the visible windows that programs from this folder have."""
    u, k, out = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32"), []
    k.OpenProcess.restype = w.HANDLE

    @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    def each(h, _l):
        pid, buf, n, title = w.DWORD(), ctypes.create_unicode_buffer(1024), w.DWORD(1024), ctypes.create_unicode_buffer(300)
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        p = k.OpenProcess(0x1000, False, pid.value)
        if p:
            if k.QueryFullProcessImageNameW(w.HANDLE(p), 0, buf, ctypes.byref(n)) and buf.value.lower().startswith(str(folder).lower() + "\\") and u.IsWindowVisible(h):
                u.GetWindowTextW(h, title, 300)
                if title.value:
                    out.append((h, title.value))
            k.CloseHandle(w.HANDLE(p))
        return True
    u.EnumWindows(each, 0)
    return out


def still_open() -> bool:
    """The sign that the installer and the uninstaller look for, too: it goes when the program has stopped its engines and ended."""
    k = ctypes.WinDLL("kernel32")
    k.OpenMutexW.restype = w.HANDLE
    h = k.OpenMutexW(0x100000, False, "Local\\jinst255.AIKit.open")
    if h:
        k.CloseHandle(w.HANDLE(h))
    return bool(h)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--app", type=Path, default=Path(os.environ["USERPROFILE"]) / "AI-Kit")
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("--wait", type=int, default=90, help="seconds for the window to come")
    a = ap.parse_args()
    app = a.app
    ok(f"installed in {app}", (app / "AI Kit.exe").is_file())
    if bad:
        sys.exit(1)
    listed = json.loads((app / ".version.json").read_text(encoding="utf-8"))["files"]
    gone = [f for f in listed if not (app / f).is_file()]
    ok(f"all {len(listed)} files are there", not gone, gone[:5])
    data = app / (app / "data-folder.txt").read_text(encoding="utf-8").strip()
    ok("one folder, with outputs in it", data == app and (app / "outputs").is_dir(), data)
    r = subprocess.run([str(app / "runtime" / "python.exe"), "-c", "import PySide6.QtWidgets, PySide6.QtWebEngineWidgets, cryptography, psutil"], capture_output=True, text=True)
    ok("its own Python works", r.returncode == 0, r.stderr[-300:])
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AIKIT", "PYTHON")) and k not in ("KIT", "HOME")}
    subprocess.run([str(app / "AI Kit.exe")], env=env, timeout=60)
    t, found = time.time(), []
    while time.time() - t < a.wait and not found:
        time.sleep(1)
        found = windows_of(app)
    ok(f"AI Kit.exe opens its window ({time.time() - t:.0f} s)", any("AI Kit" in t_ or "parts" in t_ for _h, t_ in found), found)
    time.sleep(6)                                # (an update counts as good, and "crashes at once" shows)
    found = windows_of(app)
    ok("and it stays open", bool(found))
    print("     windows: " + ", ".join(t_ for _h, t_ in found))
    for h, _t in reversed(found):
        ctypes.windll.user32.PostMessageW(w.HWND(h), 0x10, 0, 0)
    t = time.time()
    while time.time() - t < 40 and windows_of(app):
        time.sleep(1)
    ok("it closes", not windows_of(app))
    t = time.time()                              # (stopping the engines takes some seconds after the window is gone)
    while time.time() - t < 60 and still_open():
        time.sleep(0.5)
    ok("and the program ends", not still_open(), "still open after 60 s, or another AI Kit is")
    log = data / "home" / "logs" / "launcher.log"
    said = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    ok("nothing went wrong on the way", "Traceback" not in said, said[-600:])
    if a.remove:
        kept = {p.name for p in data.iterdir()} & {"home", "models", "outputs", "envs", "engines", "apps", "bin"}
        subprocess.run([str(app / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES"], timeout=300)
        t = time.time()
        while time.time() - t < 60 and any((app / f).exists() for f in ("AI Kit.exe", "launcher", "runtime")):
            time.sleep(1)
        ok("removed: the program is gone", not (app / "AI Kit.exe").exists() and not (app / "launcher").exists() and not (app / "runtime").exists())
        ok("and the user's files are not", (data / "outputs").is_dir() and (data / "home").is_dir() and kept <= {p.name for p in data.iterdir()})
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
