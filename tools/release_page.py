#!/usr/bin/env python3
"""The page of a release on GitHub: one file for Linux and one for Windows, with a table on top that says which. Always a draft: a person publishes it.

    python3 tools/release_page.py v1.4 FOLDER        makes the draft with the setup files in FOLDER (GitHub does this for a tag, tests.yml),
                                                     or gives the draft that is there this text and the files it does not have yet
    python3 tools/release_page.py v1.4 FOLDER --show only prints the text

A release that is public already is left alone."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
REPO = json.loads((KIT / "catalog" / "project.json").read_text())["repo"]
PAGE = """## Install: get one file

| Your computer | File | Then |
|---|---|---|
| **Windows** 10 or 11 (experimental) | **[{exe}]({at}/{exe})** | Open it. Windows warns once, because the file has no paid certificate: More info, Run anyway |
| **Linux** (64-bit) | **[{run}]({at}/{run})** | Open a terminal in the folder you saved it in and type `bash {run}` |

You need 16 GB of RAM and 35 GB of free disk space, and more for the models you choose. The setup gets the program parts from their official pages; chat and picture models come later with a click in the app.
The `.sha256` files are checksums. "Source code" below is for developers: **you do not need it**.

**You have AI Kit already?** Then there is nothing to download here: it offers you this version when it starts.

## What's new in {version}

{news}

[What you need and what it can do](https://github.com/{repo}#readme) · [What is tested on Windows](https://github.com/{repo}/blob/{tag}/docs/WINDOWS-STATUS.md)
"""


def gh(*a: str) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *a, "--repo", REPO], capture_output=True, text=True)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        sys.exit(__doc__)
    tag, folder = args[0], Path(args[1])
    version = tag.removeprefix("v")
    exe, run = f"AI-Kit-Setup-{version}.exe", f"AI-Kit-Setup-{version}-Linux.run"
    for f in (exe, run):
        for g in (f, f + ".sha256"):
            if not (folder / g).is_file():
                sys.exit(f"{g} is not in {folder}.")
    parts = re.split(r"^## ", (KIT / "CHANGES.md").read_text(encoding="utf-8"), flags=re.M)
    news = next((p.partition("\n")[2].strip() for p in parts if p.split()[:1] == [version]), "")
    if not news:
        sys.exit(f"CHANGES.md says nothing about {version}.")
    text = PAGE.format(exe=exe, run=run, at=f"https://github.com/{REPO}/releases/download/{tag}", version=version, news=re.sub(r"^### (.+)$", r"**\1**", news, flags=re.M), repo=REPO, tag=tag)
    if "--show" in sys.argv:
        return print(text)
    with tempfile.NamedTemporaryFile("w", suffix=".md", encoding="utf-8") as n:
        n.write(text)
        n.flush()
        files = [f"{folder / exe}#Windows 10 and 11: {exe}", str(folder / f"{exe}.sha256"), f"{folder / run}#Linux: {run}", str(folder / f"{run}.sha256")]
        there = gh("release", "view", tag, "--json", "isDraft,assets")
        if there.returncode:
            r = gh("release", "create", tag, "--draft", "--verify-tag", "--title", f"AI Kit {version}", "--notes-file", n.name, *files)
        else:
            old = json.loads(there.stdout)
            if not old["isDraft"]:
                sys.exit(f"{tag} is public already: nothing was changed.")
            have = {a["name"] for a in old["assets"]}
            files = [f for f in files if Path(f.partition("#")[0]).name not in have]
            r = gh("release", "upload", tag, *files) if files else there
            if not r.returncode:
                r = gh("release", "edit", tag, "--draft", "--title", f"AI Kit {version}", "--notes-file", n.name)
        print((r.stdout + r.stderr).strip())
        sys.exit(r.returncode)


if __name__ == "__main__":
    main()
