"""Talking to the user's desktop: open a file or folder in their own apps, show a file in the file manager,
and pop up a notification when a long job finishes while the window is in the background."""
from __future__ import annotations

from pathlib import Path

from . import KIT, REAL_HOME, plat

ICON = KIT / "launcher" / "icon.svg"


def open_path(path: str | Path) -> None:
    """Open a file with its usual app (picture viewer, video player…) or a folder in the file manager."""
    plat.open_path(path, REAL_HOME)


def show_in_folder(path: str | Path) -> None:
    """Open the file manager with this file selected."""
    plat.show_in_folder(path, REAL_HOME)


def notify(title: str, text: str) -> None:
    plat.notify(title, text, ICON, REAL_HOME)
