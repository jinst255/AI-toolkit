#!/usr/bin/env python3
"""Publish a new version: every installed kit offers it to its user the next time it starts.

    1. write what changed at the top of CHANGES.md (short lines under ### New, ### Better, ### Fixed), commit everything
    2. python3 tools/release.py        lists and signs the kit's files, and commits that as "Release 1.2 (…)"
    3. git push

Commits without a release are fine to push: kits wait for the next signed one.

The signature is what keeps updates safe: kits install only what was signed with the key in home/keys/release-key. That
file never goes to GitHub or onto a stick. Keep a copy somewhere safe (kits accept no other key, so without it they can
get no more updates), and show it to nobody.  python3 tools/release.py --new-key  makes one, for a kit of your own;
a password for it:  ssh-keygen -p -f home/keys/release-key"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "launcher" / "aikit"))
import update as U  # noqa: E402 - the same code that checks it on the other side

PRIVATE = U.DATA / "home" / "keys" / "release-key"      # (U.DATA: the kit's own folder on Linux, the data folder on Windows)


def git(*a: str) -> str:
    return subprocess.run(["git", "-C", str(KIT), *a], capture_output=True, text=True, check=True).stdout


def new_key() -> None:
    if PRIVATE.exists() or (KIT / U.KEY).exists():
        sys.exit(f"There is a key already ({PRIVATE} or {U.KEY}). Kits out there trust only that one.")
    PRIVATE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", U.PURPOSE, "-f", str(PRIVATE)], check=True)
    kind, key = PRIVATE.with_suffix(".pub").read_text().split()[:2]
    (KIT / U.KEY).write_text(f'{U.WHO} namespaces="{U.PURPOSE}" {kind} {key}\n', newline="\n")
    print(f"Made {PRIVATE} (secret: keep a copy somewhere safe) and {U.KEY} (public: commit it).")


def files() -> dict[str, list]:
    """What the last commit holds, as [mode, size, SHA-256] of each file."""
    out = {}
    for path, mode, size, read in U._from_git("HEAD"):
        if path not in (U.RELEASE, U.SIGNATURE):
            out[path] = [mode, size, hashlib.sha256(read()).hexdigest()]
    return out


STEPS = """How a change reaches the people who have the kit:
  1. CHANGES.md: a new "## 1.3 (date)" at the top, with one short line for each change under ### New, ### Better or ### Fixed.
     People read exactly this list before they press Install, so write it for them.
  2. bash tests/auto/run.sh      everything has to say ok
  3. git commit                  all of it
  4. python3 tools/release.py    signs this version (kits refuse anything that is not signed)
  5. git push
Pushing without step 4 is fine for unfinished work: nobody is offered it. Agents: do steps 4 and 5 only when the user asks for a release."""


def remind() -> None:
    """The steps, and where things stand (tests/auto/run.sh ends with this)."""
    if not (KIT / ".git").exists():
        return                                           # an installed copy: nothing to publish
    print("\n" + STEPS)
    try:
        old = json.loads((KIT / U.RELEASE).read_text())
        now = files()
        n = sum(old["files"].get(f) != now.get(f) for f in old["files"].keys() | now.keys())
        dirty = len(git("status", "--porcelain").splitlines())
        print(f"Now: the last release is {old['version']}. " + (f"{n} files changed since then, not released yet." if n else "Nothing changed since then.") +
              (f" {dirty} files are not committed." if dirty else ""))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        print("Now: there is no release yet.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--new-key", action="store_true", help="make the key that signs releases (once)")
    p.add_argument("--remind", action="store_true", help="only show the steps, and what is not released yet")
    a = p.parse_args()
    if a.remind:
        return remind()
    if a.new_key:
        return new_key()
    if not PRIVATE.exists():
        sys.exit(f"The key that signs releases is not here ({PRIVATE}).")
    branch = U.project()["branch"]
    if git("branch", "--show-current").strip() != branch:
        sys.exit(f"Releases are made from {branch}.")
    if git("status", "--porcelain").strip():
        sys.exit("There are changes that are not committed. Commit them first.\n\n" + STEPS)
    listed = files()
    before = json.loads((KIT / U.RELEASE).read_text()) if (KIT / U.RELEASE).exists() else {"serial": 0, "files": {}}
    if listed == before["files"]:
        sys.exit("Nothing changed since the last release.")
    if listed.get("CHANGES.md") == before["files"].get("CHANGES.md"):
        sys.exit("CHANGES.md says nothing new. Write down what changed (people see that list before they install), commit, and run this again.\n\n" + STEPS)
    data = json.dumps({"kit": U.WHO, "serial": max(before["serial"] + 1, int(time.time())), "version": U.version(), "files": listed}, indent=1).encode() + b"\n"
    sig = subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", str(PRIVATE), "-n", U.PURPOSE], input=data, stdout=subprocess.PIPE, check=True).stdout
    try:
        U.read_release(data, sig)                        # with the public key that kits have
    except U.UpdateError:
        sys.exit(f"{PRIVATE} does not belong to {U.KEY}: kits would refuse this. Nothing was released.")
    (KIT / U.RELEASE).write_bytes(data)
    (KIT / U.SIGNATURE).write_bytes(sig)
    git("add", U.RELEASE, U.SIGNATURE)
    git("commit", "-q", "-m", f"Release {U.version()}", "--", U.RELEASE, U.SIGNATURE)
    print(f"Release {U.version()} is signed and committed ({len(listed)} files). Publish it with  git push")


if __name__ == "__main__":
    main()
