"""The signed-in browser: a second profile for "Browse for me" that keeps the user's sign-ins.

The normal browser starts empty every time. This one is only used when the user turns it on (Browse for me → Sign-ins) or
says yes to the agent. What keeps it safe:
* the user signs in themselves, in the window; the model never types a password, and never sees one;
* the model only gets pages of the sites on the user's list: while a job runs, the browser refuses every other address
  (extension/sw.js, kitFence), so a page cannot send it somewhere else with what it read;
* Submit, Send, Buy and Delete ask first; files are attached only after a yes;
* the folder is hidden from every other tool of the kit (sandbox.py). That needs bubblewrap: without it there is no
  signed-in browser.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from . import DATA

ROOT = DATA / "home" / "browser-accounts"


def folder() -> Path:
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    ROOT.chmod(0o700)
    return ROOT


def site(text: str) -> str:
    """The site of what was typed: "https://www.example.org/login" -> "example.org"; "" when it is not an address."""
    t = text.strip().lower()
    host = (urlsplit(t if "://" in t else "https://" + t).hostname or "").removeprefix("www.")
    if re.fullmatch(r"(\d+\.){3}\d+", host):
        return host
    return host if re.fullmatch(r"([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]", host) else ""


def sites() -> list[str]:
    try:
        return [s for x in (ROOT / "sites.txt").read_text().split() if (s := site(x))]
    except OSError:
        return []


def set_sites(names: list[str]) -> list[str]:
    out = list(dict.fromkeys(s for x in names if (s := site(x))))
    (folder() / "sites.txt").write_text("\n".join(out) + "\n")
    return out


def available(sandboxes) -> bool:
    from .sandbox import full
    return full(sandboxes)


def forget() -> None:
    """Every sign-in, cookie and the list of sites. (The browser must be closed.)"""
    shutil.rmtree(ROOT, ignore_errors=True)
