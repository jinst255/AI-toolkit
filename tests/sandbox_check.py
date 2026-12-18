"""Check the sandbox the launcher would use on this PC (bubblewrap, or Landlock as fallback).

    python tests/sandbox_check.py          # needs internet for the "switch on" part

Starts a probe inside the sandbox exactly as the launcher starts a tool, and flips the two
switches while it runs. Prints one line per check and exits 1 if any check fails.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
from aikit import KIT, PORTS  # noqa: E402
from aikit.runtime import HOME, Runtime  # noqa: E402
from aikit.sandbox import Spec, kit_python  # noqa: E402

work = HOME / "sbtest"
for f in work.glob("*"):
    f.unlink()
work.mkdir(parents=True, exist_ok=True)

rt = Runtime()
rt.switches.set("internet", False)
rt.switches.set("commands", False)
spec = Spec("sbtest", [kit_python(), "-I", str(KIT / "tests" / "sandbox_probe.py"), str(work), os.environ["REAL_HOME"]],
            out_ports=[PORTS["proxy"]], rw=[str(work)], gate_shells=True)
argv, env = rt.sandboxes.command(spec)
print(f"Sandbox mode: {rt.sandboxes.mode}")
log = open(work / "probe.log", "w")
p = subprocess.Popen(argv, env=env, cwd=str(work), stdout=log, stderr=subprocess.STDOUT, text=True)


def wait_for(name: str, timeout: float = 90) -> None:
    t = time.time()
    while not (work / name).exists():
        if p.poll() is not None or time.time() - t > timeout:
            p.kill()
            raise SystemExit(f"probe stopped before '{name}':\n{(work / 'probe.log').read_text()[-3000:]}")
        time.sleep(0.2)


wait_for("phase1-done")
rt.switches.set("internet", True)
rt.switches.set("commands", True)
(work / "go2").touch()
wait_for("streaming")
time.sleep(2)
rt.switches.set("internet", False)        # cut the download that is running
rt.switches.set("commands", False)
(work / "go3").touch()
p.wait(timeout=120)
out = (work / "probe.log").read_text()
rt.sandboxes.stop("sbtest")
rt.proxy.close()

results = json.loads((work / "results.json").read_text())
ok = True
for name, want, got in results:
    good = got.startswith(want)
    ok &= good
    print(f"{'PASS' if good else 'FAIL'}  {name}: {got}")
if not ok:
    print("--- probe output\n" + out[-3000:])
sys.exit(0 if ok else 1)
