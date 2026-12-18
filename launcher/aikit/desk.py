"""Talking to the user's desktop: open a file or folder in their own apps, show a file in the file manager,
and pop up a notification when a long job finishes while the window is in the background."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import KIT, REAL_HOME

ICON = KIT / "launcher" / "icon.svg"


def real_env() -> dict:
    """The launcher runs with HOME inside the kit; the user's own apps get the real home folder and settings."""
    env = dict(os.environ, HOME=str(REAL_HOME))
    for k in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "TMPDIR"):
        env.pop(k, None)
    return env


def _run(cmd: list[str]) -> None:
    subprocess.Popen(cmd, env=real_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def open_path(path: str | Path) -> None:
    """Open a file with its usual app (picture viewer, video player…) or a folder in the file manager."""
    _run(["xdg-open", str(path)])


def show_in_folder(path: str | Path) -> None:
    """Open the file manager with this file selected (falls back to just opening its folder)."""
    p = Path(path)
    if p.is_file() and shutil.which("dbus-send"):
        r = subprocess.run(["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.FileManager1",
                            "--type=method_call", "/org/freedesktop/FileManager1",
                            "org.freedesktop.FileManager1.ShowItems", f"array:string:{p.as_uri()}", "string:"],
                           env=real_env(), capture_output=True, timeout=5)
        if r.returncode == 0:
            return
    open_path(p if p.is_dir() else p.parent)


def notify(title: str, text: str) -> None:
    if shutil.which("notify-send"):
        _run(["notify-send", "-a", "AI Kit", "-i", str(ICON), title, text])
