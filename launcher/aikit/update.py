"""Update the kit from its GitHub page, and go back if the new version is no good.

    python3 launcher/aikit/update.py check | apply | rollback

Only the kit's own code is replaced (what is in the repository). Models, results, chats and settings are never touched.
* A version counts only when its maker signed it. catalog/release.json lists every file with its size and SHA-256;
  release.json.sig is the maker's signature on that list (tools/release.py makes both). It is checked with the public
  key that THIS copy came with, so somebody who gets into the GitHub page, or between it and this computer, cannot get
  code onto it. An older signed version is not accepted either: the number in the list has to go up.
* It is downloaded over https, from GitHub's own addresses only. Nothing is unpacked: each file is taken out of the
  download only when the signed list has it, and only when it is exactly that file.
* The files it replaces are kept in home/update/previous. start.sh puts them back by itself when the new version does
  not manage to open its window; "Go back" does it by hand.
* If the new version needs other program parts (Python packages, llama.cpp…), tools/build.sh --update gets only those.
* Each system takes its own files from the list: on Windows the parts come from tools/build_windows.py --update, and a new
  Python for the window waits in "runtime.new" until "AI Kit.exe" puts it in place at the next start (which also does what
  start.sh does above).
* A git clone is updated with git; one with changes of its own is left alone.

Standard library only, and no imports from the rest of the kit: an old copy of this file must be able to undo a broken
new version."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

KIT = Path(os.environ.get("AIKIT_UPDATE_KIT") or Path(__file__).resolve().parents[2])
if not (KIT / "launcher").is_dir() or "previous" in KIT.parts:      # run from the kept copy in home/update/previous
    KIT = Path(os.environ.get("KIT", KIT))
WINDOWS = os.name == "nt"


def _data() -> Path:
    """Where the kit's data is: with the kit (a copy of the code on Windows has it in a folder of its own; plat/windows.py finds it the same way)."""
    if not WINDOWS:
        return KIT
    if os.environ.get("AIKIT_DATA"):
        return Path(os.environ["AIKIT_DATA"])
    try:
        return KIT / (KIT / "data-folder.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return Path(os.environ.get("USERPROFILE") or Path.home()) / "AI-Kit"


DATA = _data()
DIR = DATA / "home" / "update"
STAMP = KIT / ".version.json"                    # {"commit", "date", "files"}: which version this copy is
NEEDED = ("start.sh", "env.sh", "setup.sh", "catalog/catalog.json", "launcher/aikit/app.py", "launcher/aikit/update.py") + (
    ("tools/start_windows.py", "tools/build_windows.py", "tools/windows-parts.json") if WINDOWS else ())
API = os.environ.get("AIKIT_UPDATE_API", "https://api.github.com")
FILES = os.environ.get("AIKIT_UPDATE_FILES", "https://codeload.github.com")
RAW = os.environ.get("AIKIT_UPDATE_RAW", "https://raw.githubusercontent.com")
MAX_ARCHIVE = 200 * 2**20


class UpdateError(Exception):
    """Shown to the user as it is."""


def project() -> dict:
    return json.loads((KIT / "catalog" / "project.json").read_text())


def _git(*a: str, timeout: float = 120) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", **({"GCM_INTERACTIVE": "never"} if WINDOWS else {"GIT_ASKPASS": "/bin/false", "SSH_ASKPASS": "/bin/false"})}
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


class _Stay(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to one of GitHub's addresses above, never to another site or to plain http."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith(tuple(f"{base}/" for base in (API, FILES, RAW))):
            raise urllib.error.URLError("sent to another address")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": "ai-kit-updater", "Accept": "application/vnd.github+json, */*"})
    for wait in (1.5, 4, 0):                     # GitHub is sometimes busy for a moment (502, 503…): that is no reason to give up
        try:
            return urllib.request.build_opener(_Stay).open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code < 500 or not wait:
                raise
            time.sleep(wait)


def _get(url: str, timeout: float = 20) -> bytes:
    with _open(url, timeout) as r:
        return r.read(5_000_000)


# ---------------------------------------------------------------- the signature
RELEASE = "catalog/release.json"                 # {"kit", "serial", "version", "files": {path: [mode, size, sha256]}}
SIGNATURE = RELEASE + ".sig"
KEY = "catalog/release-key.pub"                  # the maker's public key (an OpenSSH "allowed signers" line)
WHO, PURPOSE = "ai-kit", "ai-kit-release"
NEVER = ("home", "models", "outputs", "envs", "engines", "apps", "bin", ".git", "runtime", "runtime.new", "runtime.old")      # not the kit's code: no update writes there
BAD = "It may have been tampered with, so nothing was changed."


def signed_by_maker(data: bytes, sig: bytes, key: Path | None = None) -> bool:
    more = [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "OpenSSH"), os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Git", "usr", "bin")]
    tool = shutil.which("ssh-keygen", path=os.pathsep.join(more)) if WINDOWS else shutil.which("ssh-keygen", path=os.environ.get("PATH", "") + ":/usr/bin:/bin")
    if not tool and WINDOWS:
        raise UpdateError("Updates are checked with OpenSSH's ssh-keygen, which is part of Windows but was taken out here. Put it back in Settings → System → "
                          "Optional features → OpenSSH Client.")
    if not tool:
        raise UpdateError("Updates are checked with ssh-keygen, which is not installed. Install OpenSSH's client (Ubuntu, Debian, Mint: "
                          "openssh-client), or run  bash setup.sh  again.")
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "sig"
        f.write_bytes(sig)
        r = subprocess.run([tool, "-Y", "verify", "-f", str(key or KIT / KEY), "-I", WHO, "-n", PURPOSE, "-s", str(f)], input=data,
                           capture_output=True, timeout=30)
    return r.returncode == 0


def read_release(data: bytes, sig: bytes) -> dict:
    """The signed list of a version. UpdateError unless the maker signed exactly this."""
    if not signed_by_maker(data, sig):
        raise UpdateError(f"The new version on GitHub is not signed by the kit's maker. {BAD}")
    try:
        j = json.loads(data)
        if j["kit"] != WHO or type(j["serial"]) is not int:
            raise ValueError
        for f, (mode, size, digest) in j["files"].items():
            p = Path(f)
            if (p.is_absolute() or f.startswith("/") or ":" in f or "\\" in f or ".." in p.parts or p.as_posix() != f or p.parts[0] in NEVER or mode not in ("644", "755") or
                    type(size) is not int or not re.fullmatch(r"[0-9a-f]{64}", digest)):
                raise ValueError
        return j
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        raise UpdateError(f"The new version's list of files cannot be read. {BAD}")


def serial(root: Path = KIT) -> int:
    try:
        return int(json.loads((root / RELEASE).read_text())["serial"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def check() -> dict:
    """{"state": "new" | "same", "commit", "date", "notes", "version", …}; UpdateError says why it could not look."""
    p = project()
    try:        # the last commit that brought a signed version (later ones, not signed yet, do not count)
        found = json.loads(_get(f"{API}/repos/{p['repo']}/commits?path={SIGNATURE}&sha={p['branch']}&per_page=1"))
        if not found:
            return {"state": "same", "commit": "", "date": "", "notes": "", "version": version()}
        sha, date = found[0]["sha"], found[0]["commit"]["committer"]["date"]
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError
        data, sig = (_get(f"{RAW}/{p['repo']}/{sha}/{f}") for f in (RELEASE, SIGNATURE))
    except urllib.error.HTTPError as e:
        if e.code in (401, 404):
            raise UpdateError(f"The kit's page (github.com/{p['repo']}) cannot be seen from here. It may be private: "
                              "updates work while it is public.")
        if e.code in (403, 429):
            raise UpdateError("GitHub is asking to slow down. Try again in an hour.")
        raise UpdateError(f"GitHub answered with an error ({e.code}). Try again later.")
    except (OSError, ValueError, KeyError, TypeError):
        raise UpdateError("GitHub could not be reached. Is this computer online?")
    release = read_release(data, sig)
    if release["serial"] <= serial():            # the same, or older than this copy: never backwards
        return {"state": "same", "commit": sha, "date": date, "notes": "", "version": version()}
    notes = ""
    try:
        text = _get(f"{RAW}/{p['repo']}/{sha}/CHANGES.md")
        if hashlib.sha256(text).hexdigest() == release["files"]["CHANGES.md"][2]:       # (shown to the user: signed words only)
            notes = whats_new(text.decode(errors="replace"), (KIT / "CHANGES.md").read_text() if (KIT / "CHANGES.md").exists() else "")
    except (OSError, KeyError):
        pass
    return {"state": "new", "commit": sha, "date": date, "notes": notes, "version": str(release.get("version", ""))[:60],
            "release": release, "signed": (data, sig)}


GROUPS = ("New", "Better", "Fixed")
MOST = 15                                        # so many lines at most: a list to read, not to study


def _entries(text: str) -> list[tuple[str, str]]:
    """(group, change) for every bullet of a CHANGES.md; the group is its "### Fixed" heading, "" without one."""
    out, group, inside = [], "", False
    for ln in text.splitlines():
        if ln.startswith("#"):
            group, inside = (ln.strip("# ").strip() if ln.startswith("### ") else ""), False
        elif ln.startswith("- "):
            out.append((group, ln[2:].strip()))
            inside = True
        elif inside and ln.startswith("  "):
            out[-1] = (group, f"{out[-1][1]} {ln.strip()}")
        else:
            inside = False
    return out


def _short(change: str) -> str:
    """Its first sentence, and never more than about two lines."""
    s = re.split(r"(?<=[a-z0-9)”\"*]{2}[.!?]) +(?=[A-Z*“\"])", change, maxsplit=1)[0]
    if len(s) > 170:
        s = s[:170].rsplit(" ", 1)[0].rstrip(",;:. ") + " …"
        if s.count("**") % 2:
            s += "**"
    return s


def _plain(s: str) -> str:
    """Text from the page as text: no links, pictures or HTML."""
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)
    return s.replace("<", "&lt;").replace("![", "[")


def whats_new(theirs: str, mine: str) -> str:
    """What the new CHANGES.md says that this copy's does not, short: Markdown, sorted into New, Better and Fixed.
    Compared line by line, so it is right also when several versions, or none, lie between the two."""
    known = {" ".join(c.split()) for _g, c in _entries(mine)}
    found: dict[str, list[str]] = {}
    for g, c in _entries(theirs):
        if " ".join(c.split()) not in known:
            found.setdefault(g if g in GROUPS else "", []).append(_plain(_short(c)))
    return _bullets(found)


def _bullets(found: dict[str, list[str]]) -> str:
    left, out = MOST, []
    total = sum(map(len, found.values()))
    order = [g for g in ("", *GROUPS) if found.get(g)]
    for i, g in enumerate(order):
        take = found[g][:max(1, left - (len(order) - i - 1))]      # (every group gets at least one line)
        left -= len(take)
        out.append((f"**{g}**\n\n" if g else "") + "\n".join(f"- {c}" for c in take))
    if total > MOST:
        out.append(f"… and {total - (MOST - left)} more.")
    return "\n\n".join(out)


def _when(iso: str) -> float:
    from datetime import datetime
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


# ---------------------------------------------------------------- applying
def _download(url: str, dest: Path, say) -> None:
    n = 0
    with _open(url, 60) as r, dest.open("wb") as f:
        while chunk := r.read(1 << 18):
            n += len(chunk)
            if n > MAX_ARCHIVE:
                raise UpdateError("The download is far bigger than the kit's code should be: stopped.")
            f.write(chunk)
            say(f"Downloading… {n / 2**20:.1f} MB")


def _from_archive(archive: Path):
    """(path, mode, size, read) of everything in GitHub's archive."""
    with tarfile.open(archive, "r|gz") as t:
        for m in t:
            path = m.name.partition("/")[2]
            if m.isdir():
                continue
            if not m.isreg():
                raise UpdateError(f"The download has something in it that is not a file ({path[:80]}). {BAD}")
            yield path, "755" if m.mode & 0o100 else "644", m.size, lambda m=m: t.extractfile(m).read()


def _from_git(sha: str):
    """The same, from a commit that git has fetched (what git would write is checked, not a separate download of it)."""
    r = _git("ls-tree", "-r", "-z", "-l", sha)
    if r.returncode:
        raise UpdateError(f"git could not read the new version: {r.stderr.strip()[-200:]}")
    # one git for all files (one for each takes half a minute on Windows)
    p = subprocess.Popen(["git", "-C", str(KIT), "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def read(blob: str) -> bytes:
        p.stdin.write(blob.encode() + b"\n")
        p.stdin.flush()
        head = p.stdout.readline().split()
        if len(head) != 3 or head[1] != b"blob":
            raise OSError("git does not have one of its files")
        data = p.stdout.read(int(head[2]))
        p.stdout.read(1)
        return data
    try:
        for ln in r.stdout.split("\0"):
            if ln:
                head, path = ln.split("\t", 1)
                mode, kind, blob, size = head.split()
                if kind != "blob" or mode not in ("100644", "100755"):
                    raise UpdateError(f"The new version has something in it that is not a file ({path[:80]}). {BAD}")
                yield path, mode[-3:], int(size), lambda b=blob: read(b)
    finally:
        p.stdin.close()
        p.stdout.close()
        p.wait()


def _take(source, info: dict, to: Path) -> Path:
    """Write the new version to its own folder: exactly the files of the signed list, each compared with it first."""
    shutil.rmtree(to, ignore_errors=True)
    want = dict(info["release"]["files"])
    for f, data in zip((RELEASE, SIGNATURE), info["signed"]):
        want[f] = ["644", len(data), hashlib.sha256(data).hexdigest()]
    for path, mode, size, read in source:
        if want.get(path, [])[:2] != [mode, size]:
            raise UpdateError(f"The download is not the version its maker signed ({path[:80]}). {BAD}")
        data = read()
        if hashlib.sha256(data).hexdigest() != want.pop(path)[2]:
            raise UpdateError(f"The download is not the version its maker signed ({path[:80]}). {BAD}")
        (to / path).parent.mkdir(parents=True, exist_ok=True)
        (to / path).write_bytes(data)
        (to / path).chmod(int(mode, 8))
    if want:
        raise UpdateError(f"The download is not complete ({min(want)[:80]} is missing): nothing was changed.")
    return to


def _verify(new: Path) -> list[str]:
    """Its files, after checking that it is a whole kit whose programs can at least be read."""
    gone = [n for n in NEEDED if not (new / n).is_file()]
    if gone:
        raise UpdateError(f"The new version is not complete ({gone[0]} is missing): nothing was changed.")
    try:
        json.loads((new / "catalog/catalog.json").read_text())
        for f in new.rglob("*.py"):
            compile(f.read_text(), str(f), "exec")
        for f in new.rglob("*.sh") if not WINDOWS else []:
            if subprocess.run(["bash", "-n", str(f)], capture_output=True).returncode:
                raise SyntaxError(f.name)
    except (SyntaxError, ValueError) as e:
        raise UpdateError(f"The new version has a mistake in it ({str(e)[:120]}): nothing was changed.")
    return sorted(f.relative_to(new).as_posix() for f in new.rglob("*") if f.is_file() or f.is_symlink())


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
        out += [f.relative_to(KIT).as_posix() for f in (KIT / d).rglob("*") if f.is_file() and "__pycache__" not in f.parts]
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
        if (p.is_file() or p.is_symlink()) and not Path(f).parts[0] in NEVER:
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
        if is_clone():
            say("Downloading…")
            r = _git("fetch", "origin", p["branch"], timeout=600)
            if r.returncode:
                raise UpdateError(f"git could not get it: {r.stderr.strip()[-200:]}")
            source = _from_git(info["commit"])
        else:
            _download(f"{FILES}/{p['repo']}/tar.gz/{info['commit']}", archive, say)
            source = _from_archive(archive)
        new = _take(source, info, DIR / "new")
    except (OSError, EOFError, ValueError, tarfile.TarError, subprocess.SubprocessError) as e:
        raise UpdateError(f"The download did not work ({str(e)[:120]}): nothing was changed.")
    say("Checking the new version…")
    files = _verify(new)
    setup = any(not _same(KIT / f, new / f) for f in ("sandbox/apparmor-ai-kit.in", "sandbox/70-ai-kit-boards.rules")) or \
        _packages(KIT / "tools/system.sh") != _packages(new / "tools/system.sh")
    lists = [f for f in files if f.startswith("docs/env-versions-windows/" if WINDOWS else "docs/env-versions/")]
    parts = any(not _same(KIT / f, new / f) for f in (["tools/build_windows.py", "tools/windows-parts.json"] if WINDOWS else ["tools/build.sh"]) + lists)
    window = WINDOWS and (KIT / "runtime").is_dir() and not _same(KIT / WINDOW, new / WINDOW)        # (the Python the window itself runs with)
    say("Keeping the version you have…")
    _keep_previous(old)
    say("Installing…")
    if is_clone():
        r = _git("reset", "--hard", info["commit"])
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
        run_build(say, window)
    shutil.rmtree(DIR / "new", ignore_errors=True)
    archive.unlink(missing_ok=True)
    return {"setup": setup and not WINDOWS}


def _packages(f: Path) -> str:
    """The part of tools/system.sh that says which system packages the kit needs."""
    try:
        m = re.search(r"^missing\(\) \{(.*?)^\}", f.read_text(), re.S | re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


WINDOW = "docs/env-versions-windows/launcher.txt"       # (not inside docs/env-versions: 1.3.1 and older renew the Linux parts when anything in there changes)


def run_build(say, window: bool = False) -> None:
    if not WINDOWS:
        return _build(["bash", str(KIT / "tools" / "build.sh"), "--update"], say)
    mine = [str(Path(sys.executable).with_name("python.exe")), "-X", "utf8", "-u", str(KIT / "tools" / "build_windows.py"), "--data", str(DATA)]
    if window:
        fresh = KIT / "runtime.new"
        shutil.rmtree(fresh, ignore_errors=True)
        _build([*mine, "--runtime", str(fresh)], say)
        (fresh / ".ready").write_text("")
    _build([*mine, "--update"], say)


def _build(cmd: list[str], say) -> None:
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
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
    if WINDOWS:
        shutil.rmtree(KIT / "runtime.new", ignore_errors=True)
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
