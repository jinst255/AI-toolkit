"""Open the AI Kit on Windows (start.sh does this on Linux). "AI Kit.exe" runs it with the kit's own Python; from a copy of the
code:  python -X utf8 tools\\start_windows.py      --after PID: wait until that process has ended (after an update)"""
import ctypes
import hashlib
import os
import sys
import traceback
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path[0] = str(KIT / "launcher")             # (not tools/: its files must not stand in for Python's own modules)
sys.path = [p for p in sys.path if Path(p or ".").resolve() != KIT / "tools"]


def main() -> None:
    os.chdir(KIT / "launcher")
    if "--after" in sys.argv:
        i = sys.argv.index("--after")
        pid = int(sys.argv[i + 1])
        del sys.argv[i:i + 2]
        k = ctypes.WinDLL("kernel32")
        k.OpenProcess.restype = ctypes.c_void_p
        if h := k.OpenProcess(0x100000, False, pid):
            k.WaitForSingleObject(ctypes.c_void_p(h), 180_000)
            k.CloseHandle(ctypes.c_void_p(h))
    # "AI Kit.exe" and the installer see by this that the window is open (it ends with the program)
    main.open = [ctypes.windll.kernel32.CreateMutexW(None, False, n) for n in (
        "Local\\jinst255.AIKit.open",                 # (for the installer: any copy)
        "Local\\jinst255.AIKit.open." + hashlib.sha256(str(KIT).lower().encode()).hexdigest()[:16])]       # (for "AI Kit.exe": this copy)
    # its own entry in the task bar, with the kit's icon instead of Python's
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("jinst255.AIKit")
    from aikit import DATA
    if sys.stdout is None or sys.stderr is None:         # started without a console: what it says goes to a log
        logs = DATA / "home" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        log = logs / "launcher.log"
        if log.exists() and log.stat().st_size > 2_000_000:
            log.replace(logs / "launcher-old.log")
        sys.stdout = sys.stderr = open(log, "a", encoding="utf-8", buffering=1, errors="replace")
    from aikit.app import main as window
    window()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        if "--quiet" not in sys.argv:
            ctypes.windll.user32.MessageBoxW(None, "The AI Kit could not start:\n\n" + traceback.format_exc()[-1500:], "AI Kit", 0x10)
        sys.exit(1)
