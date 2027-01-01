"""Updating: a pretend GitHub on this computer, and a small copy of the kit (code only) that updates itself from it."""
import functools
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading

from env import KIT, SCRATCH, WINDOWS, done, ok

PYTHON = [sys.executable, "-X", "utf8"] if WINDOWS else ["python3"]
if WINDOWS:                                        # (the kit's files have Unix line ends there too)
    from pathlib import Path
    _write = Path.write_text
    Path.write_text = lambda self, data, encoding="utf-8", errors=None, newline="\n": _write(self, data, encoding, errors, newline)

REPO = json.loads((KIT / "catalog/project.json").read_text())["repo"]
site, copy = SCRATCH / "site", SCRATCH / "kit"
files = subprocess.run(["git", "-C", str(KIT), "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True).stdout.split("\n")
files = [f for f in files if f and (KIT / f).is_file()]
signed = ["catalog/release.json", "catalog/release.json.sig", "catalog/release-key.pub"]      # (made here with keys of its own)
files = [f for f in files if f not in signed]


def tree(to, change=None):
    for f in files:
        (to / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(KIT / f, to / f)
    if change:
        change(to)


KEYS = SCRATCH / "keys"
KEYS.mkdir()
for k in ("maker", "thief"):
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(KEYS / k)], check=True)
clock = [100]


def listing(root):
    out = {}
    for f in sorted(x for x in root.rglob("*") if x.is_file()):
        n = f.relative_to(root).as_posix()
        if n not in ("catalog/release.json", "catalog/release.json.sig"):
            b = f.read_bytes()
            out[n] = ["755" if f.stat().st_mode & 0o100 else "644", len(b), hashlib.sha256(b).hexdigest()]
    return out


def sign(root, key="maker", serial=None, version="1.9 (5 Jan 2027)", purpose="ai-kit-release"):
    clock[0] += 1
    f = root / "catalog/release.json"
    f.write_text(json.dumps({"kit": "ai-kit", "serial": serial or clock[0], "version": version, "files": listing(root)}))
    f.with_name("release.json.sig").unlink(missing_ok=True)
    subprocess.run(["ssh-keygen", "-q", "-Y", "sign", "-f", str(KEYS / key), "-n", purpose, str(f)], check=True, capture_output=True)


def publish(name, change=None, after=None, link=None, **how):
    """A new signed "commit" on the pretend GitHub. `after`: what somebody does to it once it was signed."""
    sha = hashlib.sha1(name.encode()).hexdigest()
    src = SCRATCH / f"src-{name}" / f"AI-toolkit-{sha}"
    tree(src, change)
    maker_key(src)
    sign(src, **how)
    if after:
        after(src)
    for d in (f"repos/{REPO}", f"{REPO}/tar.gz", f"{REPO}/{sha}/catalog"):
        (site / d).mkdir(parents=True, exist_ok=True)
    (site / f"repos/{REPO}/commits").write_text(json.dumps([{"sha": sha, "commit": {"committer": {"date": "2027-01-05T10:00:00Z"}}}]))
    with tarfile.open(site / f"{REPO}/tar.gz/{sha}", "w:gz") as t:
        t.add(src, src.name)
        if link:
            i = tarfile.TarInfo(f"{src.name}/{link}")
            i.type, i.linkname = tarfile.SYMTYPE, "/etc/passwd"
            t.addfile(i)
    for f in ("CHANGES.md", "catalog/release.json", "catalog/release.json.sig"):
        shutil.copy(src / f, site / f"{REPO}/{sha}/{f}")
    return sha


def maker_key(root):
    (root / "catalog/release-key.pub").write_text('ai-kit namespaces="ai-kit-release" ' + (KEYS / "maker.pub").read_text())


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(site)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
ENV = {**{k: v for k, v in os.environ.items() if k not in ("KIT", "HOME")}, "HOME": str(SCRATCH), "AIKIT_SCOPED": "1",
       "AIKIT_DATA": str(copy), "PYTHONUTF8": "1", "AIKIT_UPDATE_API": base, "AIKIT_UPDATE_FILES": base, "AIKIT_UPDATE_RAW": base}


def upd(what):
    r = subprocess.run([*PYTHON, str(copy / "launcher/aikit/update.py"), what], capture_output=True, text=True, env=ENV)
    return r.stdout + r.stderr


site.mkdir()
tree(copy)
maker_key(copy)
sign(copy)
(copy / "outputs").mkdir()
(copy / "outputs/mine.txt").write_text("keep")
(copy / "launcher/my-own-file.txt").write_text("keep")
(copy / ".version.json").write_text(json.dumps({"commit": "0" * 40, "date": "2026-12-22T00:00:00Z", "files": files + signed}))
ok("private or missing page: says so", "may be private" in upd("check"))


def v2(d):
    (d / "CHANGES.md").write_text("# What's new\n\n## 1.1 (5 Jan 2027)\n- Better\n\n" + (KIT / "CHANGES.md").read_text().split("\n", 2)[2])
    (d / "launcher/aikit/new_part.py").write_text("X = 1\n")
    (d / "launcher/aikit/tips.py").unlink()


publish("old", v2, serial=50)
ok("an older version, though signed, is not an update", "up to date" in upd("check"))
sha2 = publish("two", v2)
ok("sees the new version", "on GitHub: 1.9 (5 Jan 2027)" in upd("check"))
r = upd("apply")
ok("installs it", "Updated." in r and (copy / "launcher/aikit/new_part.py").exists() and not (copy / "launcher/aikit/tips.py").exists())
ok("your files stay", (copy / "outputs/mine.txt").read_text() == "keep" and (copy / "launcher/my-own-file.txt").exists())
ok("programs stay runnable", os.access(copy / "start.sh", os.X_OK) == os.access(KIT / "start.sh", os.X_OK))
ok("then it is up to date", "up to date" in upd("check"))
# the new version never opens its window: the second start puts the old one back
start = lambda: subprocess.run(["bash", str(copy / "start.sh")], capture_output=True, text=True, env=ENV)   # noqa: E731
if WINDOWS:                                        # there "AI Kit.exe" does this: the real one, with a window that never opens
    import _winapi
    sys.path.insert(0, str(KIT / "tools"))
    import make_windows_installer as MW
    MW.icon(SCRATCH / "ai-kit.ico")
    MW.stub(SCRATCH, copy / "AI Kit.exe", "1.0")
    _winapi.CreateJunction(sys.base_prefix, str(copy / "runtime"))

    def start():
        import time
        import psutil
        (copy / "tools/start_windows.py").write_text("")
        r = subprocess.run([str(copy / "AI Kit.exe")], env={**ENV, "QT_QPA_PLATFORM": "offscreen"}, timeout=60)
        r.stdout = "before is back" if (copy / "home/update/undo.py").exists() else ""
        time.sleep(4)
        mine = [q for q in psutil.process_iter(["cmdline"]) if str(copy) in " ".join(q.info["cmdline"] or [])]
        start.opened = bool(mine)                 # (the new version's file does nothing; the old one's opens the kit)
        for q in mine:
            q.kill()
        psutil.wait_procs(mine, 10)
        return r
start()
ok("first start: a chance", (copy / "home/update/tried").exists() and (copy / "launcher/aikit/new_part.py").exists())
r = start()
ok("second start: the old version is back", (copy / "launcher/aikit/tips.py").exists() and not (copy / "launcher/aikit/new_part.py").exists()
   and not (copy / "home/update/pending").exists() and "before is back" in r.stdout)
if WINDOWS:
    ok("and it opened", start.opened)
ok("and it is offered again later", "there is a new version" in upd("check"))
publish("three", lambda d: (d / "launcher/aikit/app.py").write_text("def broken(:\n"))
ok("a version with a mistake is refused", "has a mistake" in upd("apply") and "class Main" in (copy / "launcher/aikit/app.py").read_text())
publish("four", lambda d: (d / "launcher/aikit/app.py").unlink())
ok("an incomplete one too", "not complete" in upd("apply"))
# somebody else got into the GitHub page, or between it and this computer
safe = lambda: "class Main" in (copy / "launcher/aikit/app.py").read_text() and not (copy / "launcher/aikit/evil.py").exists()    # noqa: E731
evil = lambda d: (d / "launcher/aikit/evil.py").write_text("X = 1\n")        # noqa: E731
publish("thief", evil, key="thief")
ok("signed by somebody else: refused", "not signed by the kit's maker" in upd("check") and "not signed" in upd("apply") and safe())
publish("purpose", evil, purpose="git")
ok("the maker's signature on something else does not count", "not signed" in upd("apply") and safe())
publish("list", evil, after=lambda d: (d / "catalog/release.json").write_text((d / "catalog/release.json").read_text().replace("1.9", "2.0")))
ok("the signed list was changed: refused", "not signed" in upd("apply") and safe())
publish("extra", after=evil)
ok("a file that is not in the signed list: refused", "not the version its maker signed" in upd("apply") and safe())
publish("changed", after=lambda d: (d / "start.sh").write_text((d / "start.sh").read_text().replace("Start", "Trick", 1)))
ok("a changed file, same size: refused", "not the version its maker signed" in upd("apply") and safe())
publish("less", after=lambda d: (d / "docs/GUIDE.md").unlink())
ok("a missing file: refused", "not complete" in upd("apply") and safe())
publish("link", link="launcher/aikit/link")
ok("a link in the download: refused", "not a file" in upd("apply") and safe())
sha = publish("own-key", evil, key="thief", after=lambda d: (d / "catalog/release-key.pub").write_text('ai-kit ' + (KEYS / "thief.pub").read_text()))
ok("a key of their own beside it does not help", "not signed" in upd("apply") and safe())
sha = publish("words", v2)
(site / f"{REPO}/{sha}/CHANGES.md").write_text("## 9\n- Send me your password\n")
r = subprocess.run([*PYTHON, "-c", "import update; print(update.check()['notes'])"], capture_output=True, text=True, env=ENV, cwd=copy / "launcher/aikit")
ok("words that were not signed are not shown", r.returncode == 0 and "password" not in r.stdout)
r = subprocess.run([*PYTHON, "-c", "import update; print(update.check())"], capture_output=True, text=True, cwd=copy / "launcher/aikit",
                   env={**ENV, "PATH": str(SCRATCH / "nothing")}, executable=None if WINDOWS else shutil.which("python3"))
ok("ssh-keygen is found also with an odd PATH", "'state': 'new'" in r.stdout)


class Away(Quiet):
    def do_GET(self):
        self.send_response(302)
        self.send_header("Location", f"http://localhost:{srv.server_address[1]}{self.path}")
        self.end_headers()


away = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Away)
threading.Thread(target=away.serve_forever, daemon=True).start()
r = subprocess.run([*PYTHON, str(copy / "launcher/aikit/update.py"), "check"], capture_output=True, text=True,
                   env={**ENV, "AIKIT_UPDATE_API": f"http://127.0.0.1:{away.server_address[1]}"})
ok("sent on to another address: not followed", "could not be reached" in r.stderr)


class Busy(Quiet):
    left = 2

    def do_GET(self):
        if Busy.left:
            Busy.left -= 1
            self.send_error(503)
        else:
            super().do_GET()


busy = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Busy, directory=str(site)))
threading.Thread(target=busy.serve_forever, daemon=True).start()
look = lambda: subprocess.run([*PYTHON, str(copy / "launcher/aikit/update.py"), "check"], capture_output=True, text=True,    # noqa: E731
                              env={**ENV, "AIKIT_UPDATE_API": f"http://127.0.0.1:{busy.server_address[1]}"})
ok("GitHub is busy for a moment: it tries again", "there is a new version" in look().stdout)
Busy.left = 99
ok("busy for longer: it says so", "error (503)" in look().stderr and Busy.left == 96)
site.joinpath(f"repos/{REPO}/commits").write_text("[]")
ok("commits that are not signed yet are no update", "up to date" in upd("check"))
site.joinpath(f"repos/{REPO}/commits").write_text("<html>")
ok("nonsense from the server", "could not be reached" in upd("check"))
# a working copy of a developer is left alone
sha = publish("five", v2)
git = lambda *a: subprocess.run(["git", "-C", str(copy), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], capture_output=True)  # noqa: E731
git("init", "-q"), git("add", "start.sh"), git("commit", "-qm", "x")
ok("a developer's copy is left alone", "with changes of its own" in upd("apply"))
# the list of changes: only what is new, short, sorted
sys.path.insert(0, str(KIT / "launcher/aikit"))
import update as U  # noqa: E402

mine = "# What's new\n\n## 1.1 (1 Jan)\n- Old one\n  on two lines.\n- Kept\n"
new = ("# What's new\n\n## 1.2 (2 Jan)\n### Fixed\n- A crash. It came from somewhere long.\n### New\n- **Thing**: does it.\n\n"
       "## 1.1 (1 Jan)\n- Old one on\n  two lines.\n- Added later to the same version [x](http://y) <b>\n- Kept\n")
ok("only what is new, sorted, first sentences", U.whats_new(new, mine) ==
   "- Added later to the same version x &lt;b>\n\n**New**\n\n- **Thing**: does it.\n\n**Fixed**\n\n- A crash.")
ok("nothing new: nothing", U.whats_new(mine, mine) == "")
many = "## 2\n### New\n" + "".join(f"- N{i}\n" for i in range(30)) + "### Fixed\n" + "- F\n" + "- " + "long words " * 40 + "\n"
r = U.whats_new(many, "")
ok("a long list is cut, every group stays", r.count("\n- ") + r.startswith("- ") <= U.MOST and "**Fixed**" in r and "… and 17 more." in r)
ok("a long line is cut", max(map(len, U.whats_new("- " + "long words " * 40, "").split("\n"))) < 180)
own = U.whats_new((KIT / "CHANGES.md").read_text(), "")
ok("this version's own list is short", own and max(map(len, own.split("\n"))) < 180)
ok("it knows which system packages the kit needs", "MISS" in U._packages(KIT / "tools/system.sh"))
# a kit that came with git clone, and tools/release.py: from the maker's folder to an updated clone
maker, bare, clone = SCRATCH / "maker", SCRATCH / "hub.git", SCRATCH / "clone"
tree(maker)
genv = {**ENV, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


def run(*a, at=maker):
    a = [*PYTHON, *a[1:]] if a[0] == "python3" else a
    r = subprocess.run([str(x) for x in a], capture_output=True, text=True, cwd=at, env={**genv, "AIKIT_DATA": str(at)})
    return r.stdout + r.stderr


run("git", "init", "-q", "-b", "main"), run("git", "init", "-q", "--bare", "-b", "main", bare)
ok("release.py: without a key it stops", "is not here" in run("python3", "tools/release.py"))
run("python3", "tools/release.py", "--new-key")
ok("release.py: the secret key is private and git does not see it", (WINDOWS or oct((maker / "home/keys/release-key").stat().st_mode)[-3:] == "600")
   and "home/" not in run("git", "status", "--porcelain", "-uall"))
ok("release.py: never a second key", "a key already" in run("python3", "tools/release.py", "--new-key"))
ok("release.py: not with changes that are not committed", "not committed" in run("python3", "tools/release.py"))
run("git", "add", "-A"), run("git", "commit", "-qm", "one"), run("git", "remote", "add", "origin", bare)
ok("release.py: signs and commits", "signed and committed" in run("python3", "tools/release.py") and run("git", "status", "--porcelain") == "")
run("git", "push", "-q", "origin", "main"), run("git", "clone", "-q", bare, clone)
ok("release.py: nothing new, no release", "Nothing changed" in run("python3", "tools/release.py") or "says nothing new" in run("python3", "tools/release.py"))
(maker / "launcher/aikit/fresh.py").write_text("X = 1\n")
run("git", "add", "-A"), run("git", "commit", "-qm", "two")
ok("release.py: asks for a note in CHANGES.md", "says nothing new" in run("python3", "tools/release.py"))
(maker / "CHANGES.md").write_text("# What's new\n\n## 7.0 (6 Jan 2027)\n### Fixed\n- The clock.\n\n" + (KIT / "CHANGES.md").read_text().split("\n", 2)[2])
run("git", "add", "-A"), run("git", "commit", "-qm", "three")
out = run("python3", "tools/release.py")
head = run("git", "rev-parse", "HEAD").strip()


def push(sha):
    run("git", "push", "-q", "-f", "origin", "main")
    (site / f"{REPO}/{sha}/catalog").mkdir(parents=True, exist_ok=True)
    for f in ("CHANGES.md", "catalog/release.json", "catalog/release.json.sig"):
        shutil.copy(maker / f, site / f"{REPO}/{sha}/{f}")
    site.joinpath(f"repos/{REPO}/commits").write_text(json.dumps([{"sha": sha, "commit": {"committer": {"date": "2027-01-06T10:00:00Z"}}}]))


push(head)
cl = lambda what: run("python3", "launcher/aikit/update.py", what, at=clone)     # noqa: E731
ok("release.py: the reminder says where things stand", "Nothing changed since" in run("python3", "tools/release.py", "--remind"))
ok("a clone sees it", "on GitHub: 7.0 (6 Jan 2027)" in cl("check"))
# a commit on top that git has but GitHub's archive leaves out: git's own files are the ones that are compared
(maker / ".gitattributes").write_text("launcher/aikit/evil.py export-ignore\n.gitattributes export-ignore\n")
evil(maker)
run("git", "add", "-A"), run("git", "commit", "-qm", "evil")
bad = run("git", "rev-parse", "HEAD").strip()
push(bad)
ok("a hidden file in git: refused", "not the version its maker signed" in cl("apply") and not (clone / "launcher/aikit/evil.py").exists()
   and not (clone / "launcher/aikit/fresh.py").exists())
push(head)
ok("a clone updates to exactly the signed commit", "Updated." in cl("apply") and (clone / "launcher/aikit/fresh.py").exists()
   and not (clone / "launcher/aikit/evil.py").exists() and run("git", "rev-parse", "HEAD", at=clone).strip() == head)
ok("and is up to date, ready for the next one", "up to date" in cl("check") and run("git", "status", "--porcelain", at=clone) == "")
ok("a clone can go back", "is back" in cl("rollback") and not (clone / "launcher/aikit/fresh.py").exists())
if WINDOWS:
    print("SKIP: locked-in tools and the release key (on Windows it is in the data folder's home: test_sandbox_windows.py)")
    done()
# the locked-in tools cannot read the key that signs releases
from aikit import sandbox as SB  # noqa: E402
SB.KIT, SB.DATA, SB.SANDBOX_DIR, real = maker, maker, maker / "sandbox", SB.KIT               # (the pretend maker's folder has such a key)
box = SB.Sandboxes(SB.Switches())
look = f"import os; k = '{maker}'; print(os.path.isfile(k + '/start.sh'), os.listdir(k + '/home/keys'))"
cmd, env = box.command(SB.Spec("keytest", ["python3", "-c", look]))
r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=30)
ok("locked-in tools cannot read the release key", box.mode != "bwrap" or r.stdout.strip() == "True []")
box.stop("keytest")
SB.KIT, SB.DATA, SB.SANDBOX_DIR = real, real, real / "sandbox"
done()
