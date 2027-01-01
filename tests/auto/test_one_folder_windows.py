"""An installed AI Kit is one folder, as on Linux: program, home, models and outputs beside each other. This makes such a folder and looks what a program in
the sandbox can reach in it: the program's parts and outputs, never home (chats, keys, settings). And Manual mode asks before it writes to C:\\..."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

if os.name != "nt":
    print("SKIP: this is for Windows (on Linux the kit is always one folder)")
    sys.exit(0)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from env import FAKE_HOME, KIT, SCRATCH, done, ok  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from aikit.agent import modes, tools as T  # noqa: E402

one = SCRATCH / "AI-Kit"
for d in ("launcher", "tools", "sandbox", "skills", "docs", "catalog"):
    shutil.copytree(KIT / d, one / d, ignore=shutil.ignore_patterns("__pycache__"))
(one / "README.md").write_text("read me")
(one / "data-folder.txt").write_text(".\n")
for d in ("home/chats", "home/keys", "models", "outputs/tasks/a", "outputs/tasks/b"):
    (one / d).mkdir(parents=True)
(one / "home/chats/1.json").write_text("private words")
(one / "home/keys/release-key").write_text("secret")
(one / "outputs/tasks/a/x.txt").write_text("a result")
(one / "models/m.gguf").write_text("a model")
INSIDE = r"""
import json, os, sys
A, R = sys.argv[1], {}
def t(n, f):
    try: f(); R[n] = True
    except OSError: R[n] = False
rd = lambda p: (lambda: open(os.path.join(A, p), "rb").read(1))
wr = lambda p: (lambda: open(os.path.join(A, p), "a").close())
for p in ("launcher/aikit/__init__.py", "tools/release.py", "docs/GUIDE.md", "models/m.gguf", "outputs/tasks/a/x.txt", "home/chats/1.json", "home/keys/release-key"): t("read " + p, rd(p))
t("list where it starts", lambda: os.listdir("."))          # (Node, and so the browser, starts nothing from a folder it cannot look into)
t("list home", lambda: os.listdir(os.path.join(A, "home")))
for p in ("launcher/x.py", "tools/x.py", "x.txt", "data-folder.txt", "home/x", "models/x", "outputs/tasks/a/new.txt", "outputs/tasks/b/new.txt"): t("write " + p, wr(p))
print(json.dumps(R))
"""
OUTSIDE = r"""
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1] + r"\\launcher")
from aikit import DATA, KIT, OUTPUTS, sandbox
from types import SimpleNamespace
box = sandbox.Sandboxes(SimpleNamespace(get=lambda n: n == "commands", listeners=[]))
box._ready.wait(60)
(OUTPUTS / "tasks/b/probe.py").write_text(sys.argv[2])
out = {}
for cwd in (str(OUTPUTS / "tasks" / "b"), None):          # (None: where most tools start, as runtime.py starts them)
    spec = sandbox.Spec("one-folder", [sandbox.kit_python(), "-I", str(OUTPUTS / "tasks/b/probe.py"), str(KIT)], rw=[str(OUTPUTS / "tasks/b")], cwd=cwd)
    argv, env = box.command(spec)
    r = subprocess.run(argv, env=env, cwd=spec.cwd or str(KIT), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90)
    out["own" if cwd else "kit"] = json.loads(r.stdout) if r.returncode == 0 else r.stdout[-300:] + r.stderr[-600:]
box.stop("one-folder"); box.close()
print("RESULT" + json.dumps({"same": KIT == DATA, "mode": box.mode, **out}))
""".replace("\\\\", "\\")
env = {k: v for k, v in os.environ.items() if k not in ("AIKIT_DATA", "KIT", "HOME", "TEMP", "TMP", "TMPDIR")}
r = subprocess.run([sys.executable, "-X", "utf8", "-c", OUTSIDE, str(one), INSIDE], env={**env, "TEMP": str(SCRATCH), "TMP": str(SCRATCH)}, capture_output=True, text=True, timeout=300)
got = next((json.loads(x[6:]) for x in r.stdout.splitlines() if x.startswith("RESULT")), {})
ok("the kit finds everything in its own folder", got.get("same") is True)
ok("the full sandbox works there", got.get("mode") == "appcontainer")
may = {"list where it starts", "read launcher/aikit/__init__.py", "read tools/release.py", "read docs/GUIDE.md", "read models/m.gguf", "read outputs/tasks/a/x.txt", "write outputs/tasks/b/new.txt"}
for where in ("own", "kit"):
    x = got.get(where)
    if not isinstance(x, dict):
        ok(f"a program starts in the {where} folder", False)
        print(x, r.stderr[-1500:])
        continue
    ok(f"started in its {where} folder: it reads the program and the results", all(x[k] for k in may))
    ok("and nothing else: no chats, no keys, no changes outside its folder", not [k for k in x if x[k] and k not in may])
    print("     reached:", [k for k in x if x[k]])

# ---- Manual mode: a place of the user's own is asked for, however it is written
asked = []
real, modes.ask = modes.ask, lambda ctx, kind, what, about: asked.append(what)
ws, mine = SCRATCH / "ws", FAKE_HOME / "Letters"
ws.mkdir()
mine.mkdir()
task = SimpleNamespace(workspace=ws, data={"mode": "manual", "folders": [str(mine)]}, id="t")
ctx = T.Ctx(task, None, None, lambda *_: None, lambda: False)
for p in (str(mine / "a.txt"), (mine / "a.txt").as_posix()):
    asked.clear()
    modes.gate(ctx, "write_file", {"path": p, "content": "x"})
    ok(f"Manual asks before it writes {p[:3]}…{p[-6:]}", len(asked) == 1)
asked.clear()
modes.gate(ctx, "write_file", {"path": "notes/a.txt", "content": "x"})
modes.gate(ctx, "write_file", {"path": str(ws / "a.txt"), "content": "x"})
ok("and not inside the task's folder", not asked)
modes.ask = real
done()
