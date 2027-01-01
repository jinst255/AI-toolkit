"""The very first start on different PCs, with only the stick's models there: a chat model that fits is chosen, its cards are ticked, and it loads by itself."""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from window import A, pump, window  # noqa: E402  (first: scratch state)
from env import KIT, SCRATCH, done, ok  # noqa: E402

from aikit import parts_ui, runtime, vkmedia  # noqa: E402

sys.path.insert(0, str(KIT / "tests"))
from fit_scenarios import PCS  # noqa: E402

STICK = {"qwen4-35b-ud-iq3-xxs", "gemma4-e4b"}
A.Main.have = lambda self, v: v["download"] in STICK
A.Main.show_tips = lambda self: None
# the parts these cards need count as installed, whatever is on the PC that runs the test
runtime.env_python = lambda n, real=runtime.env_python: SCRATCH if n == "comfy-gtx" else real(n)
vkmedia.sd_ok = lambda: True
parts_ui.missing_core = lambda: False
started = []
A.Main.start_or_stop = lambda self, auto=False: started.append((auto, self.current_settings()))
Q = "qwen4-35b-ud-iq3-xxs"
WANT = {  # PC: the model that must load, tools' cards
    "no card, 16 GB": ("gemma4-e4b", []), "no card, 16 GB, old and slow": ("gemma4-e4b", []), "no card, 32 GB": (Q, []), "GTX 1060, 16 GB": ("gemma4-e4b", [0]),
    "RTX 2070, 32 GB": (Q, [0]), "RX 580, 16 GB": (Q, [0]), "RTX 3060, 32 GB, no AVX2": (Q, [0]), "RTX 3060 + GTX 1070, 32 GB": (Q, [1]),
    "3x GTX 1070, 32 GB": (Q, None), "4x RTX 3090, 128 GB": (Q, [1, 2, 3])}
if len(sys.argv) < 2:              # one window per process
    def one(n):
        r = subprocess.run([sys.executable, __file__, n], capture_output=True, text=True, timeout=100)
        return n, r.returncode, r.stdout
    with ThreadPoolExecutor(2) as pool:
        for n, code, out in pool.map(one, WANT):
            ok(n, code == 0 and "PASS" in out)
            if code:
                print(out)
    done()
    sys.exit()

name = sys.argv[1]
model, media = WANT[name]
m = PCS[name]
A.hw.machine = lambda m=m: m
A.hw.gpus = lambda m=m: m.gpus
A.STATE.unlink(missing_ok=True)
started.clear()
w = window()
w.timer.stop()
w.first_start()
pump(0.1)
got = started[0][1]["variant"]["download"] if started else None
ok(f"{name}: loads {model} by itself", got == model)
if got != model:
    print("   ", got, w.model_cb.currentData(), w.size_cb.currentData(), w.badge.level, w.badge.text())
if media:
    w.select_mode("image")
    pump(0.1)
    ticked = w.chosen_gpus()
    ok(f"{name}: pictures on card {media}", ticked == media)
    w.select_mode("chat")
    ok(f"{name}: back in the chat, its own cards", set(w.chosen_gpus()) == set(started[0][1]["gpus"]) if started else False)
w.hide()
w.runtime.stop_all()
done()
