"""Updating: a pretend GitHub on this computer, and a small copy of the kit (code only) that updates itself from it."""
import functools
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import tarfile
import threading

from env import KIT, SCRATCH, done, ok

REPO = json.loads((KIT / "catalog/project.json").read_text())["repo"]
site, copy = SCRATCH / "site", SCRATCH / "kit"
files = subprocess.run(["git", "-C", str(KIT), "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True).stdout.split("\n")
files = [f for f in files if f and (KIT / f).is_file()]


def tree(to, change=None):
    for f in files:
        (to / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(KIT / f, to / f)
    if change:
        change(to)


def publish(name, change, date="2027-01-05T10:00:00Z"):
    """A new "commit" on the pretend GitHub."""
    sha = hashlib.sha1(name.encode()).hexdigest()
    src = SCRATCH / f"src-{name}" / f"AI-toolkit-{sha}"
    tree(src, change)
    for d in (f"repos/{REPO}/commits", f"{REPO}/tar.gz", f"{REPO}/{sha}"):
        (site / d).mkdir(parents=True, exist_ok=True)
    (site / f"repos/{REPO}/commits/main").write_text(json.dumps({"sha": sha, "commit": {"committer": {"date": date}}}))
    with tarfile.open(site / f"{REPO}/tar.gz/{sha}", "w:gz") as t:
        t.add(src, src.name)
    shutil.copy(src / "CHANGES.md", site / f"{REPO}/{sha}/CHANGES.md")
    return sha


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(site)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
ENV = {**{k: v for k, v in os.environ.items() if k not in ("KIT", "HOME")}, "HOME": str(SCRATCH), "AIKIT_SCOPED": "1",
       "AIKIT_UPDATE_API": base, "AIKIT_UPDATE_FILES": base, "AIKIT_UPDATE_RAW": base}


def upd(what):
    r = subprocess.run(["python3", str(copy / "launcher/aikit/update.py"), what], capture_output=True, text=True, env=ENV)
    return r.stdout + r.stderr


site.mkdir()
tree(copy)
(copy / "outputs").mkdir()
(copy / "outputs/mine.txt").write_text("keep")
(copy / "launcher/my-own-file.txt").write_text("keep")
(copy / ".version.json").write_text(json.dumps({"commit": "0" * 40, "date": "2026-12-22T00:00:00Z", "files": files}))
ok("private or missing page: says so", "may still be private" in upd("check"))


def v2(d):
    (d / "CHANGES.md").write_text("# What's new\n\n## 1.1 (5 Jan 2027)\n- Better\n\n" + (KIT / "CHANGES.md").read_text().split("\n", 2)[2])
    (d / "launcher/aikit/new_part.py").write_text("X = 1\n")
    (d / "launcher/aikit/tips.py").unlink()


publish("old", v2, "2026-12-01T00:00:00Z")
ok("an older published version is not an update", "up to date" in upd("check"))
sha2 = publish("two", v2)
ok("sees the new version", "on GitHub: 1.1 (5 Jan 2027)" in upd("check"))
r = upd("apply")
ok("installs it", "Updated." in r and (copy / "launcher/aikit/new_part.py").exists() and not (copy / "launcher/aikit/tips.py").exists())
ok("your files stay", (copy / "outputs/mine.txt").read_text() == "keep" and (copy / "launcher/my-own-file.txt").exists())
ok("programs stay runnable", os.access(copy / "start.sh", os.X_OK) == os.access(KIT / "start.sh", os.X_OK))
ok("then it is up to date", "up to date" in upd("check"))
# the new version never opens its window: the second start puts the old one back
start = lambda: subprocess.run(["bash", str(copy / "start.sh")], capture_output=True, text=True, env=ENV)   # noqa: E731
start()
ok("first start: a chance", (copy / "home/update/tried").exists() and (copy / "launcher/aikit/new_part.py").exists())
r = start()
ok("second start: the old version is back", (copy / "launcher/aikit/tips.py").exists() and not (copy / "launcher/aikit/new_part.py").exists()
   and not (copy / "home/update/pending").exists() and "before is back" in r.stdout)
ok("and it is offered again later", "there is a new version" in upd("check"))
publish("three", lambda d: (d / "launcher/aikit/app.py").write_text("def broken(:\n"))
ok("a version with a mistake is refused", "has a mistake" in upd("apply") and "class Main" in (copy / "launcher/aikit/app.py").read_text())
publish("four", lambda d: (d / "launcher/aikit/app.py").unlink())
ok("an incomplete one too", "not complete" in upd("apply"))
site.joinpath(f"repos/{REPO}/commits/main").write_text("<html>")
ok("nonsense from the server", "could not be reached" in upd("check"))
# a working copy of a developer is left alone
sha = publish("five", v2)
git = lambda *a: subprocess.run(["git", "-C", str(copy), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], capture_output=True)  # noqa: E731
git("init", "-q"), git("add", "start.sh"), git("commit", "-qm", "x")
ok("a developer's copy is left alone", "with changes of its own" in upd("apply"))
done()
