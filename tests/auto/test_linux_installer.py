"""The one file that installs AI Kit on Linux (installer/linux-setup.sh, tools/make_linux_installer.py): made from a small pretend kit, whose setup.sh
and build.sh only write down that they ran. Nothing is downloaded, and nothing outside a scratch folder is touched."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
if os.name == "nt":
    print("SKIP the Linux setup file (this is Windows)")
    sys.exit()
bad = []


def ok(name, cond):
    print(("PASS " if cond else "FAIL ") + name, flush=True)
    bad.extend([] if cond else [name])
    return cond


T = Path(tempfile.mkdtemp(prefix="aikit-"))
ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(T / "me"), "LANG": "C.UTF-8", "LOG": str(T / "log")}
(T / "me").mkdir()


def run(f, *a, typed=None, **env):
    """The file as somebody starts it with  bash FILE ; what it says, its exit code, and which of the kit's scripts ran."""
    (T / "log").write_text("")
    r = subprocess.run(["bash", str(f), *map(str, a)], input=typed or "", capture_output=True, text=True, env={**ENV, **env}, timeout=60, cwd=T)
    return r.stdout + r.stderr, r.returncode, (T / "log").read_text().split()


def write(root, name, text, mode=0o644):
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)
    (root / name).chmod(mode)


try:
    # a pretend kit
    k = T / "kit"
    for f in ("installer/linux-setup.sh", "launcher/aikit/update.py", "catalog/project.json", "catalog/release-key.pub"):
        (k / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(KIT / f, k / f)
    write(k, "tools/make_linux_installer.py", (KIT / "tools/make_linux_installer.py").read_text().replace("NEED = 35 ", "NEED = 0 "))
    write(k, "CHANGES.md", "# What's new\n\n## 9.1 (5 Jan 2030)\n- All of it\n")
    write(k, "launcher/aikit/app.py", "")
    write(k, "a folder/über.txt", "x")
    write(k, "setup.sh", 'cd "$(dirname "$0")"; echo setup >>"$LOG"; [ -d envs/launcher ] || { mkdir -p envs/launcher; echo begun >>"$LOG"; [ -z "$BREAK" ] || exit 1; echo built >>"$LOG"; }\n', 0o755)
    write(k, "tools/build.sh", 'echo build >>"$LOG"; [ -z "$BREAK" ]\n', 0o755)
    g = lambda *a: subprocess.run(["git", "-C", str(k), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, text=True).stdout  # noqa: E731
    g("init", "-q"); g("add", "-A"); g("commit", "-qm", "x")
    make = lambda *a: subprocess.run([sys.executable, str(k / "tools/make_linux_installer.py"), *map(str, a)], capture_output=True, text=True)  # noqa: E731
    r = make("--out", T / "no")
    ok("what the maker did not sign is not packed", r.returncode != 0 and not list((T / "no").glob("*")))
    make("--unsigned", "--out", T / "out"); make("--unsigned", "--out", T / "out2")
    f = T / "out/AI-Kit-Setup-9.1-Linux.run"
    ok("one file, named after the version", f.is_file() and os.access(f, os.X_OK))
    ok("the same bytes each time", f.read_bytes() == (T / "out2" / f.name).read_bytes())
    ok("its checksum is beside it", subprocess.run(["sha256sum", "-c", f"{f.name}.sha256"], cwd=T / "out", capture_output=True).returncode == 0)
    ok("--help says what it does", "bash AI-Kit-Setup-9.1-Linux.run" in run(f, "--help")[0])

    # the usual way: Enter at the question
    out, code, ran = run(f, typed="\n")
    d = T / "me/ai-kit"
    ok("Enter takes the suggested folder, and setup runs there", code == 0 and ran == ["setup", "begun", "built"])
    want = {x: (k / x).read_bytes() for x in g("-c", "core.quotepath=off", "ls-files").splitlines()}
    ok("every file is there as it is in the kit", all((d / x).read_bytes() == b for x, b in want.items()) and os.access(d / "setup.sh", os.X_OK))
    ok("nothing is left over", not (d / ".building").exists() and not (d / ".unpacking").exists())
    v = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, 'launcher/aikit'); import update as U; print(U.installed()['commit'], len(U._tracked()), U.version())"],
                       cwd=d, capture_output=True, text=True, env=ENV).stdout.split(None, 2)
    ok("the updater knows which version this is", v[:2] == [g("rev-parse", "HEAD").strip(), str(len(want))] and v[2].strip() == "9.1 (5 Jan 2030)")
    (d / "launcher/aikit/app.py").write_text("newer")
    out, code, ran = run(f, typed="\n")
    ok("a second time: the kit that is there stays as it is", code == 0 and ran == ["setup"] and (d / "launcher/aikit/app.py").read_text() == "newer")

    # stopped halfway
    e = T / "me/broken"
    out, code, ran = run(f, "--yes", e, BREAK="1")
    ok("a setup that stops says: run it again", code != 0 and "run this file again" in out and (e / ".building").exists())
    out, code, ran = run(f, "--yes", e, BREAK="1")
    ok("stops again: still not taken for finished", code != 0 and ran == ["build"] and (e / ".building").exists())
    out, code, ran = run(f, "--yes", e)
    ok("the next time the parts are finished first", code == 0 and ran == ["build", "setup"] and not (e / ".building").exists())
    h = T / "me/half"
    write(h, ".unpacking/launcher/x", "half"); write(h, "launcher/aikit/app.py", "half")
    out, code, ran = run(f, "--yes", h)
    ok("switched off while unpacking: it unpacks anew", code == 0 and (h / "launcher/aikit/app.py").read_text() == "" and (h / "CHANGES.md").exists())

    # what it will not do
    full = T / "me/mine"; write(full, "letter.txt", "dear")
    out, code, ran = run(f, "--yes", full)
    ok("a folder with other things in it is left alone", code != 0 and not ran and [x.name for x in full.iterdir()] == ["letter.txt"])
    ok("the home folder itself is not the kit's", run(f, "--yes", T / "me")[1] != 0)
    ok("a name that parts cannot handle is refused first", "without spaces" in run(f, "--yes", T / "me/my kit")[0] and not (T / "me/my kit").exists())
    cut = T / "cut.run"; cut.write_bytes(f.read_bytes()[:-50])
    out, code, ran = run(cut, "--yes", T / "me/c")
    ok("half a download is noticed", code != 0 and "Download it again" in out and not (T / "me/c").exists())
    out, code, ran = run(f, "--yes", T / "me/s", SUDO_USER="sam") if os.geteuid() == 0 else ("without sudo", 1, [])
    ok("not with sudo", code != 0 and "without sudo" in out)
    out, code, ran = run(f)
    ok("nobody there to answer: it does nothing", code != 0 and not ran)
    out, code, ran = run(f, "--unpack", T / "me/look")
    ok("--unpack only unpacks", code == 0 and not ran and (T / "me/look/setup.sh").exists())
    r = subprocess.run(["sh", str(f), "--unpack", str(T / "me/sh")], capture_output=True, text=True, env=ENV)
    ok("started with sh instead of bash", r.returncode == 0 and (T / "me/sh/setup.sh").exists())

    # a double click: no terminal, so it opens one
    (T / "bin").mkdir()
    write(T / "bin", "konsole", '#!/bin/bash\nprintf "%s\\n" "$@" >"$LOG"\n', 0o755)
    for x in ("bash", "readlink", "sed", "dirname"):
        (T / "bin" / x).symlink_to(shutil.which(x))
    out, code, ran = run(f, DISPLAY=":9", PATH=str(T / "bin"))
    ok("a double click opens a terminal with it", ran == ["-e", "bash", str(f), "--window"])

    # the kit's real setup.sh: what counts as finished
    s = (KIT / "setup.sh").read_text()
    ok("setup.sh takes a half-built kit for what it is", '! -e "$SRC/.building"' in s and s.index('touch "$DEST/.building"') < s.index('bash "$DEST/tools/build.sh"\n') < s.index('rm -f "$DEST/.building"'))
finally:
    shutil.rmtree(T, ignore_errors=True)
print("all good" if not bad else f"{len(bad)} FAILED: " + "; ".join(bad))
sys.exit(bool(bad))
