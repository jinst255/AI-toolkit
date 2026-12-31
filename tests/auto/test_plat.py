"""launcher/aikit/plat: linux.py and windows.py offer the same functions with the same parameters, the rest of the kit does not go round them,
and this system's one works. Runs on Linux and on Windows."""
import ast
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT / "launcher"))
from aikit import DATA, OUTPUTS, REAL_HOME, plat  # noqa: E402

failed = []


def ok(name, cond, more=""):
    print(("PASS " if cond else "FAIL ") + name + (f"   {more}" if not cond and more else ""), flush=True)
    if not cond:
        failed.append(name)


def public(f: Path) -> dict:
    """name -> parameter names (None for constants)."""
    out = {}
    for n in ast.parse(f.read_text(encoding="utf-8")).body:
        if isinstance(n, ast.FunctionDef):
            out[n.name] = [a.arg for a in n.args.args]
        elif isinstance(n, ast.ClassDef):
            out[n.name] = None
        elif isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id.isupper():
            out[n.targets[0].id] = None
    return {k: v for k, v in out.items() if not k.startswith("_")}


src = KIT / "launcher" / "aikit"
lin, win = public(src / "plat/linux.py"), public(src / "plat/windows.py")
used, code = set(), {}
for f in src.rglob("*.py"):
    if "plat" not in f.parts:
        code[f] = f.read_text(encoding="utf-8")
        used |= set(re.findall(r"\bplat\.(?:here\.)?(\w+)", code[f]))
used -= {"here", "WINDOWS", "py", "appcontainer", "winjob", "winpipe"}
ok("everything the kit asks for is on both systems", used <= lin.keys() & win.keys(), used - (lin.keys() & win.keys()))
diff = [n for n in used if lin.get(n) != win.get(n)]
ok("with the same parameters", not diff, diff)
# system calls that only one of them has belong in plat/ (agent/system.py and admin.py are Linux's, each with a file for Windows beside it; sandbox.py builds bubblewrap's line)
ONLY = re.compile(r"\bfcntl\b|os\.killpg|os\.setsid|\bwinreg\b|\bmsvcrt\b|/sys/class/drm|xdg-open|notify-send|posix_fadvise|systemd-inhibit")
loose = sorted({f.name for f, t in code.items() if ONLY.search(t)} - {"system.py", "admin.py", "sandbox.py", "system_windows.py", "admin_windows.py"})
ok("no system calls outside of plat/", not loose, loose)

# ---- this system
ok("a Python for the sandbox", Path(plat.kit_python(DATA) or "").exists())
ok("processor", len(plat.cpu_name()) > 3 and isinstance(plat.has_avx2(), bool))
ok("system name", plat.system_name().startswith("Windows") if plat.WINDOWS else "Linux" in plat.system_name())
ok("results are in the data folder", OUTPUTS.parent == DATA)
ok("the user's own folder", REAL_HOME.is_dir() and REAL_HOME != Path(os.environ["HOME"]))
if plat.WINDOWS:
    ok("a copy of the code keeps its data elsewhere", KIT != DATA and KIT not in DATA.parents)
    with tempfile.TemporaryDirectory() as d:                   # an installed kit: one folder with everything in it, as on Linux
        d, was = Path(d), os.environ.pop("AIKIT_DATA", None)
        try:
            (d / "data-folder.txt").write_text(".\n", encoding="utf-8")
            here = plat.data_root(d)
            (d / "data-folder.txt").write_text(r"D:\\Big\\AI-Kit", encoding="utf-8")
            there = plat.data_root(d)
        finally:
            if was is not None:
                os.environ["AIKIT_DATA"] = was
        ok("an installed kit is one folder", here == d and str(here) == str(d), here)
        ok("or the folder its file names", there == Path(r"D:\\Big\\AI-Kit"), there)

sleeper = "import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); print(p.pid,flush=True); time.sleep(60)"
p = subprocess.Popen([sys.executable, "-c", sleeper], stdout=subprocess.PIPE, text=True, start_new_session=True)
child = int(p.stdout.readline())
ok("both run", plat.alive(p.pid) and plat.alive(child))
a = plat.busy(p.pid)
ok("busy gives a number or None", a is None or a >= 0)
plat.stop_group(p, hard=True)
p.wait(10)
for _ in range(50):
    if not plat.alive(child):
        break
    time.sleep(0.1)
ok("stopping a program also stops what it started", not plat.alive(child))
try:
    plat.stop_group(p)
    ok("stopping it again says it is gone", False)
except ProcessLookupError:
    ok("stopping it again says it is gone", True)

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    one = open(d / "lock", "w")
    plat.lock_file(one)
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", "import sys; sys.path.insert(0, sys.argv[1])\nfrom aikit import plat\nf = open(sys.argv[2], 'w')\n"
                        "try:\n plat.lock_file(f); print('got it')\nexcept OSError: print('held')", str(KIT / "launcher"), str(d / "lock")],
                       capture_output=True, text=True)
    ok("a lock holds against another program", r.stdout.strip() == "held", r.stdout + r.stderr[-300:])
    one.close()
    (d / "a").write_text("words")
    plat.alias("a", d / "b")
    ok("a second name for a file", (d / "b").read_text() == "words" and (d / "b").samefile(d / "a"))
    big = d / "big"
    big.write_bytes(os.urandom(1 << 20))
    try:
        import mmap
        raw, buf = plat.RawFile(big), mmap.mmap(-1, 1 << 20)
        n = raw.read_into(buf, 0)
        raw.close()
        ok("reading past the memory cache", n == 1 << 20 and buf[:] == big.read_bytes())
    except OSError as e:
        print("SKIP reading past the memory cache:", e)
    plat.forget_file(big)
    ok("kind of drive", plat.drive_kind(big) in ("USB drive", "hard disk", "NVMe SSD", "SSD", "drive"))
end = plat.keep_awake()
ok("keep awake can be ended", end is None or callable(end))
end and end()

text = "Put it in ~/Documents/report and in {} please".format(r"D:\work\site" if plat.WINDOWS else "/media/me/stick/site")
found = plat.FOLDER_RE.findall(text)
ok("folders in a message are found", len(found) == 2, found)
if plat.WINDOWS:
    ok("slashes both ways, and no web addresses", plat.FOLDER_RE.findall(r"C:\Users\me\x, C:/Users/me/y but not https://a.b/c") == [r"C:\Users\me\x", "C:/Users/me/y"],
       plat.FOLDER_RE.findall(r"C:\Users\me\x, C:/Users/me/y but not https://a.b/c"))
# tools/build_windows.py: a site that refuses is replaced by the second address, and the checksum still decides
import hashlib  # noqa: E402
import http.server  # noqa: E402
import threading  # noqa: E402

sys.path.insert(0, str(KIT / "tools"))
import build_windows as BW  # noqa: E402


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(403 if "refused" in self.path else 200)
        self.send_header("Content-Length", "4")
        self.end_headers()
        self.wfile.write(b"evil" if "other" in self.path else b"good")


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
at, good = f"http://127.0.0.1:{srv.server_address[1]}", hashlib.sha256(b"good").hexdigest()
BW.FILES = {"a": {"url": at + "/refused.exe", "also": at + "/a.exe", "sha256": good}, "b": {"url": at + "/refused.exe", "also": at + "/other.exe", "sha256": good},
            "c": {"url": at + "/refused.exe", "sha256": good}}


def fetched(name: str) -> str:
    try:
        return BW.fetch(name, Path(d)).read_text()
    except BW.BuildError as e:
        return str(e)


with tempfile.TemporaryDirectory() as d:
    got = [fetched(n) for n in "abc"]
ok("a refused download comes from its second address", got[0] == "good", got)
ok("but only the same file", "checksum mismatch" in got[1] and "could not be downloaded" in got[2], got)
# Kits up to 1.3.1 run tools/build.sh --update when anything in docs/env-versions changes: the Windows lists have to stay out of there
strays = [str(f.relative_to(KIT)) for f in (KIT / "docs" / "env-versions").rglob("*") if f.is_file() and "windows" in str(f.relative_to(KIT)).lower()]
ok("an update on Linux does not renew its parts because of Windows' lists", not strays and (KIT / "docs" / "env-versions-windows" / "launcher.txt").is_file(), strays)
print("all good" if not failed else f"{len(failed)} FAILED: " + "; ".join(failed), flush=True)
sys.exit(bool(failed))
