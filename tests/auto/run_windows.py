"""All automatic tests on Windows (run.sh does this on Linux). They use other ports and scratch folders; the AI Kit may stay open.
    <data folder>\\envs\\launcher\\python.exe -X utf8 tests\\auto\\run_windows.py [test_modes.py ...]"""
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ALONE = {"test_sandbox_windows.py"}             # it measures times: not next to twenty others


def one(t: str) -> tuple[str, int, str, float]:
    t0 = time.time()
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as f:
        try:
            code = subprocess.run([sys.executable, "-X", "utf8", t], cwd=HERE, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=420,
                                  env={**os.environ, "PYTHONUTF8": "1"}).returncode
        except subprocess.TimeoutExpired:
            code = 124
        f.seek(0)
        return t, code, f.read(), time.time() - t0


names = sys.argv[1:] or sorted(p.name for p in HERE.glob("test_*.py"))
bad = 0
with ThreadPoolExecutor(min(6, max(2, (os.cpu_count() or 4) // 2))) as ex:       # (a small machine, like GitHub's: fewer at a time)
    results = list(ex.map(one, [n for n in names if n not in ALONE]))
results += [one(n) for n in names if n in ALONE]
for i, (t, code, out, _) in enumerate(results):       # (a check that waits only a moment can fail next to the others: once more, alone)
    if code:
        print(f"again   {t}: " + next((ln for ln in out.splitlines() if ln.startswith("FAIL")), f"code {code}"), flush=True)
        results[i] = one(t)
for t, code, out, secs in results:
    n, skipped = out.count("\nPASS ") + out.startswith("PASS "), [ln for ln in out.splitlines() if ln.startswith("SKIP")]
    if code == 0:
        print(f"ok      {t} ({n} checks, {secs:.0f} s)" + "".join(f"\n        {s}" for s in skipped))
    else:
        bad += 1
        print(f"FAILED  {t} (code {code}, {n} checks passed, {secs:.0f} s)")
        print("\n".join("        " + ln[:300] for ln in out.splitlines() if not ln.startswith("PASS"))[-int(os.environ.get("TAIL", "1800")):])
print(f"{len(results) - bad} of {len(results)} test files are fine")
sys.exit(bool(bad))
