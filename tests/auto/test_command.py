"""The command runner: a build whose reader leaves early still ends; a command that waits for nothing is stopped; quiet work is not. (About a minute.)"""
import time
import types

from env import WINDOWS, done, ok, store
from aikit.agent import tools as T
from aikit.runtime import _Spawner
from aikit.sandbox import Sandboxes, Switches

sw = Switches()
sw.set("commands", True)
rt = types.SimpleNamespace(switches=sw, spawner=_Spawner(), sandboxes=Sandboxes(sw))
task = store.Task.new("Build it")
task.data["mode"] = "auto"
ctx = T.Ctx(task, None, rt, lambda s: None, lambda: False, lambda: {"files", "commands"})


def run(command: str, **k) -> tuple[str, float]:
    t0 = time.time()
    return T.run_command(ctx, command, **k)[0], time.time() - t0


# a program like PlatformIO: Python (which ignores a broken pipe), a child that writes, a thread that reads it
(ctx.ws / "pio").write_text("""#!/usr/bin/env python3
import subprocess, sys, threading
p = subprocess.Popen(['seq', '1', '200000'], stdout=subprocess.PIPE, text=True)
def read():
    for line in p.stdout:
        print(line, end='', flush=True)
t = threading.Thread(target=read, daemon=True); t.start()
p.wait(); t.join(2); sys.stdout = None
import os; os._exit(0)
""")
(ctx.ws / "pio").chmod(0o755)
LONG = 130 if WINDOWS else 40             # (Windows needs 12 seconds on a quick PC for what Linux does at once; without the runner's help it would never end)
r, s = run("export PATH=$PWD:$PATH; pio run 2>&1 | grep 1 | head -2", timeout=LONG)
ok("a build into grep and head ends", r.split("\n")[1:] == ["1", "10"] and s < LONG - 10) or print("   ", round(s), "s", r[-300:])
r, s = run("export PATH=$PWD:$PATH; pio run | grep -q 77 && echo yes; pio run | head -1 || true; echo a > f; head -1 f", timeout=LONG)
ok("and into grep -q", r.split("\n")[1:] == ["yes", "1", "a"] and s < LONG - 10) or print("   ", round(s), "s", r[-300:])
r, s = run("yes | head -1", timeout=20)
ok("an endless program ends when its reader leaves", r == "exit code 0\ny" and s < 10)

nulls = "ls no-such-file 2>/dev/null; echo hidden >/dev/null 2>&1; bash -c 'echo hidden >/dev/null'; cat </dev/null; echo end"
r, s = run(nulls)
ok("/dev/null can be written and read", r == "exit code 0\nend") or print("   ", r)
if WINDOWS:
    print("    the null device in the sandbox:", "open" if rt.sandboxes.null else "closed on this Windows, files take its place")
    was, rt.sandboxes.null = rt.sandboxes.null, False
    r, s = run(nulls)
    run("cat > own.sh 2>/dev/null <<'E'\necho x >/dev/null\nE")
    rt.sandboxes.null = was
    ok("a script it writes stays as it was written", (ctx.ws / "own.sh").read_text() == "echo x >/dev/null\n")
    ok("and where Windows does not let the sandbox have it", r == "exit code 0\nend") or print("   ", r)

T.SILENT = 12
r, s = run("cat < <(tail -f /dev/null)" if not WINDOWS else "python3 -c 'import threading; threading.Event().wait()'", timeout=60)
ok("a command that waits for nothing is stopped, and the model is told why", "did nothing at all" in r and s < 40)
r, s = run("python3 -c \"import time\nt=time.time()\nwhile time.time()-t<20: pass\"", timeout=60)
ok("one that computes without a word is left alone", r.startswith("exit code 0") and s >= 20)
r, s = run("sleep 18; echo ok", timeout=60)
ok("so is one that waits on purpose", r.endswith("ok"))

from aikit import runtime  # noqa: E402

import os  # noqa: E402
runtime.DATA = ctx.ws
for n, age in (("playwright-artifacts-a", 3), ("org.chromium.Chromium.b", 0), ("distros", 9)):
    d = ctx.ws / "home/tmp" / n
    (d / "x").mkdir(parents=True)
    os.utime(d, (time.time() - age * 86400,) * 2)
(ctx.ws / "home/slots").mkdir()
for n in (f"kept-{os.getpid()}-1.bin", "task-99999999-1.bin", "start-ab.bin"):
    (ctx.ws / "home/slots" / n).write_text("x")
ok("old folders of closed browsers are cleared, others stay", runtime.sweep_tmp() == 2 and len(list((ctx.ws / 'home/slots').iterdir())) == 2 and sorted(p.name for p in (ctx.ws / "home/tmp").iterdir()) == ["distros", "org.chromium.Chromium.b"])
done()
