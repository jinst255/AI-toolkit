"""Update the kit from its GitHub page, and go back if the new version is no good.

    python3 launcher/aikit/update.py check | apply | rollback

Only the kit's own code is replaced (what is in the repository). Models, results, chats and settings are never touched.
* The new version is downloaded over https as one archive of one exact commit, unpacked beside the kit, and checked
  (all the parts are there, every program file can be read) before anything is replaced.
* The files it replaces are kept in home/update/previous. start.sh puts them back by itself when the new version does
  not manage to open its window; "Go back" does it by hand.
* If the new version needs other program parts (Python packages, llama.cpp…), tools/build.sh --update gets only those.
* A git clone is updated with git; one with changes of its own is left alone.

Standard library only, and no imports from the rest of the kit: an old copy of this file must be able to undo a broken
new version."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

KIT = Path(os.environ.get("AIKIT_UPDATE_KIT") or Path(__file__).resolve().parents[2])
if not (KIT / "launcher").is_dir() or "previous" in KIT.parts:      # run from the kept copy in home/update/previous
    KIT = Path(os.environ.get("KIT", KIT))
DIR = KIT / "home" / "update"
STAMP = KIT / ".version.json"                    # {"commit", "date", "files"}: which version this copy is
NEEDED = ("start.sh", "env.sh", "setup.sh", "catalog/catalog.json", "launcher/aikit/app.py", "launcher/aikit/update.py")
API = os.environ.get("AIKIT_UPDATE_API", "https://api.github.com")
FILES = os.environ.get("AIKIT_UPDATE_FILES", "https://codeload.github.com")
RAW = os.environ.get("AIKIT_UPDATE_RAW", "https://raw.githubusercontent.com")
MAX_ARCHIVE = 200 * 2**20


class UpdateError(Exception):
    """Shown to the user as it is."""


def project() -> dict:
    return json.loads((KIT / "catalog" / "project.json").read_text())


def _git(*a: str, timeout: float = 120) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/bin/false", "SSH_ASKPASS": "/bin/false"}
    return subprocess.run(["git", "-C", str(KIT), *a], capture_output=True, text=True, timeout=timeout, env=env)


def is_clone() -> bool:
    return (KIT / ".git").exists()


def own_changes() -> bool:
    """A clone somebody works in: files changed, or commits that are not on GitHub."""
    if _git("status", "--porcelain").stdout.strip():
        return True
    return not _git("branch", "-r", "--contains", "HEAD").stdout.strip()


def installed() -> dict:
    if is_clone():
        out = _git("log", "-1", "--format=%H %cI").stdout.split()
        return {"commit": out[0] if out else "", "date": out[1] if len(out) > 1 else ""}
    try:
        return json.loads(STAMP.read_text())
    except (OSError, ValueError):
        return {"commit": "", "date": ""}


def version(root: Path = KIT) -> str:
    """The newest heading of CHANGES.md: "1.0 (22 Dec 2026)"."""
    try:
        m = re.search(r"^## (.+)$", (root / "CHANGES.md").read_text(), re.M)
        return m.group(1).strip() if m else ""
    except OSError:
        return ""


def _get(url: str, timeout: float = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "ai-kit-updater", "Accept": "application/vnd.github+json, */*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(5_000_000)


def check() -> dict:
    """{"state": "new" | "same", "commit", "date", "notes", "version"}; UpdateError says why it could not look."""
    p = project()
    try:
        j = json.loads(_get(f"{API}/repos/{p['repo']}/commits/{p['branch']}"))
    except urllib.error.HTTPError as e:
        if e.code in (401, 404):
            raise UpdateError(f"The kit's page (github.com/{p['repo']}) cannot be seen from here. It may still be private: "
                              "updates work once it is public.")
        if e.code in (403, 429):
            raise UpdateError("GitHub is asking to slow down. Try again in an hour.")
        raise UpdateError(f"GitHub answered with an error ({e.code}). Try again later.")
    except (OSError, ValueError):
        raise UpdateError("GitHub could not be reached. Is this computer online?")
    sha, date = j["sha"], j["commit"]["committer"]["date"]
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise UpdateError("GitHub's answer could not be read.")
    now = installed()
    if sha == now.get("commit"):
        return {"state": "same", "commit": sha, "date": date, "notes": "", "version": version()}
    # what is published is older than this copy (a stick made before the maker published it): never "update" backwards
    if now.get("date") and (_when(date) < _when(now["date"]) or is_clone() and _when(date) == _when(now["date"])):
        return {"state": "same", "commit": sha, "date": date, "notes": "", "version": version()}
    notes, ver = "", ""
    try:
        text = _get(f"{RAW}/{p['repo']}/{sha}/CHANGES.md").decode(errors="replace")
        ver = (re.search(r"^## (.+)$", text, re.M) or [None, ""])[1].strip()
        parts, mine = [], version()
        for part in re.split(r"^(?=## )", text, flags=re.M)[1:]:
            if mine and part.startswith(f"## {mine}\n"):
                break
            parts.append(part.strip())
        notes = "\n\n".join(parts)[:6000]
    except (OSError, ValueError):
        pass
    return {"state": "new", "commit": sha, "date": date, "notes": notes, "version": ver}


def _when(iso: str) -> float:
    from datetime import datetime
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


# ---------------------------------------------------------------- applying
def _download(url: str, dest: Path, say) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "ai-kit-updater"})
    n = 0
    with urllib.request.urlopen(req, timeout=60) as r, dest.open("wb") as f:
        while chunk := r.read(1 << 18):
            n += len(chunk)
            if n > MAX_ARCHIVE:
                raise UpdateError("The download is far bigger than the kit's code should be: stopped.")
            f.write(chunk)
            say(f"Downloading… {n / 2**20:.1f} MB")


def _unpack(archive: Path, to: Path) -> Path:
    """Unpack safely (nothing outside the folder, no devices) and return the kit's folder inside."""
    shutil.rmtree(to, ignore_errors=True)
    to.mkdir(parents=True)
    with tarfile.open(archive) as t:
        t.extractall(to, filter="data")
    tops = [d for d in to.iterdir() if d.is_dir()]
    if len(tops) != 1:
        raise UpdateError("The download is not what was expected: nothing was changed.")
    return tops[0]


def _verify(new: Path) -> list[str]:
    """Its files, after checking that it is a whole kit whose programs can at least be read."""
    gone = [n for n in NEEDED if not (new / n).is_file()]
    if gone:
        raise UpdateError(f"The new version is not complete ({gone[0]} is missing): nothing was changed.")
    try:
        json.loads((new / "catalog/catalog.json").read_text())
        for f in new.rglob("*.py"):
            compile(f.read_text(), str(f), "exec")
        for f in new.rglob("*.sh"):
            if subprocess.run(["bash", "-n", str(f)], capture_output=True).returncode:
                raise SyntaxError(f.name)
    except (SyntaxError, ValueError) as e:
        raise UpdateError(f"The new version has a mistake in it ({str(e)[:120]}): nothing was changed.")
    return sorted(str(f.relative_to(new)) for f in new.rglob("*") if f.is_file() or f.is_symlink())


def _tracked() -> list[str]:
    """The kit's own files now (what an update may replace or remove)."""
    if is_clone():
        return [f for f in _git("ls-files").stdout.splitlines() if f]
    files = installed().get("files")
    if files:
        return files
    top = ("launcher", "tools", "sandbox", "skills", "docs", "catalog", "tests")      # an old copy without a list
    out = [f.name for f in KIT.iterdir() if f.is_file() and not f.name.startswith(".")]
    for d in top:
        out += [str(f.relative_to(KIT)) for f in (KIT / d).rglob("*") if f.is_file() and "__pycache__" not in f.parts]
    return out


def _swap(src: Path, files: list[str], old: list[str]) -> None:
    for f in files:
        dst = KIT / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(f".{dst.name}.new")
        tmp.unlink(missing_ok=True)
        shutil.copy2(src / f, tmp, follow_symlinks=False)
        os.replace(tmp, dst)
    for f in set(old) - set(files):
        p = KIT / f
        if (p.is_file() or p.is_symlink()) and not any(x in Path(f).parts for x in ("home", "models", "outputs", "envs")):
            p.unlink()
    for d in (KIT / "launcher").rglob("__pycache__"):
        shutil.rmtree(d, ignore_errors=True)


def _keep_previous(old: list[str]) -> None:
    prev = DIR / "previous"
    shutil.rmtree(prev, ignore_errors=True)
    for f in old:
        if (KIT / f).is_file():
            (prev / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(KIT / f, prev / f, follow_symlinks=False)
    (prev / ".installed.json").write_text(json.dumps({**installed(), "files": old, "version": version()}))


def _same(a: Path, b: Path) -> bool:
    try:
        return a.read_bytes() == b.read_bytes()
    except OSError:
        return a.exists() == b.exists()


def apply(info: dict, say=print) -> dict:
    """Install the version `info` (from check()). Returns {"setup": bool} (setup.sh should be run again)."""
    p = project()
    DIR.mkdir(parents=True, exist_ok=True)
    if is_clone() and own_changes():
        raise UpdateError("This is a working copy with changes of its own. Update it with git instead.")
    if shutil.disk_usage(KIT).free < 2 * 2**30:
        raise UpdateError("Less than 2 GB is free on the disk: make room first.")
    old = _tracked()
    archive = DIR / "new.tar.gz"
    try:
        _download(f"{FILES}/{p['repo']}/tar.gz/{info['commit']}", archive, say)
        new = _unpack(archive, DIR / "new")
    except (OSError, tarfile.TarError) as e:
        raise UpdateError(f"The download did not work ({str(e)[:120]}): nothing was changed.")
    say("Checking the new version…")
    files = _verify(new)
    setup = any(not _same(KIT / f, new / f) for f in ("sandbox/apparmor-ai-kit.in",)) or \
        _packages(KIT / "setup.sh") != _packages(new / "setup.sh")
    parts = any(not _same(KIT / f, new / f) for f in ["tools/build.sh"] + [f for f in files if f.startswith("docs/env-versions/")])
    say("Keeping the version you have…")
    _keep_previous(old)
    say("Installing…")
    if is_clone():
        r = _git("fetch", "--depth", "1", "origin", p["branch"], timeout=600)
        r = r if r.returncode else _git("reset", "--hard", info["commit"])
        if r.returncode:
            raise UpdateError(f"git could not update it: {r.stderr.strip()[-200:]}")
    else:
        try:
            _swap(new, files, old)
        except OSError as e:                     # half done is worse than old: back at once
            _swap(DIR / "previous", [f for f in old if (DIR / "previous" / f).exists()], files)
            raise UpdateError(f"The new version could not be written ({e}). The old one was put back.")
        STAMP.write_text(json.dumps({"commit": info["commit"], "date": info["date"], "files": files}))
    (DIR / "tried").unlink(missing_ok=True)
    (DIR / "pending").write_text(info["commit"])          # until the new version's window has opened (see start.sh)
    if parts:
        say("Getting the program parts it needs (this can take a while)…")
        run_build(say)
    shutil.rmtree(DIR / "new", ignore_errors=True)
    archive.unlink(missing_ok=True)
    return {"setup": setup}


def _packages(f: Path) -> str:
    try:
        m = re.search(r"^PKGS=\((.*?)\)", f.read_text(), re.S | re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


def run_build(say) -> None:
    p = subprocess.Popen(["bash", str(KIT / "tools" / "build.sh"), "--update"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, stdin=subprocess.DEVNULL)
    tail = []
    for ln in p.stdout:
        ln = re.sub(r"\x1b\[[0-9;]*m", "", ln).strip()
        if ln:
            tail = (tail + [ln])[-6:]
            say(ln[:140])
    if p.wait():
        rollback()
        raise UpdateError("The program parts for the new version could not be installed, so the old version was put back. "
                          "Last messages:\n" + "\n".join(tail))


def can_go_back() -> dict | None:
    try:
        return json.loads((DIR / "previous" / ".installed.json").read_text())
    except (OSError, ValueError):
        return None


def went_back_from() -> str:
    """The version that was taken off again: it is not offered by itself a second time."""
    try:
        return (DIR / "went-back-from").read_text().strip()
    except OSError:
        return ""


def rollback() -> bool:
    was = can_go_back()
    if not was:
        return False
    (DIR / "went-back-from").write_text(installed().get("commit") or "")
    prev, files = DIR / "previous", [f for f in was["files"] if (DIR / "previous" / f).exists()]
    if is_clone():
        _git("reset", "--hard", was["commit"])
    else:
        _swap(prev, files, _tracked())
        STAMP.write_text(json.dumps({k: was.get(k) for k in ("commit", "date", "files")}))
    for n in ("pending", "tried"):
        (DIR / n).unlink(missing_ok=True)
    shutil.rmtree(prev, ignore_errors=True)
    return True


def started() -> None:
    """The window is open and working: the new version stays."""
    for n in ("pending", "tried"):
        (DIR / n).unlink(missing_ok=True)


def main() -> None:
    what = sys.argv[1:2] or ["check"]
    try:
        if what == ["rollback"]:
            print("The version before is back." if rollback() else "There is no version to go back to.")
            return
        info = check()
        print(f"Installed: {version() or '?'} · on GitHub: {info['version'] or info['commit'][:8]} ({info['date'][:10]}) · " +
              ("up to date" if info["state"] == "same" else "there is a new version"))
        if what == ["apply"] and info["state"] == "new":
            r = apply(info)
            print("Updated. Start the AI Kit again." + (" Also run  bash setup.sh  once (it needs other system packages)." if r["setup"] else ""))
    except UpdateError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    t0 = time.time()
    main()
