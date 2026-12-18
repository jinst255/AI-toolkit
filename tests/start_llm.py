"""Start a catalog LLM the same way the launcher does (for tests). Usage:
    python tests/start_llm.py VARIANT_ID [--engine strata|llama.cpp] [--ctx 65536] [--gpus 0] [--cpu-moe N]"""
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
from aikit import KIT
from aikit.engines import LlmChoice, LlmServer

ap = argparse.ArgumentParser()
ap.add_argument("variant"); ap.add_argument("--engine", default="strata")
ap.add_argument("--ctx", type=int, default=65536); ap.add_argument("--gpus", default="0")
ap.add_argument("--cpu-moe", type=int, default=-1)  # -1 = llama.cpp --fit
a = ap.parse_args()
cat = json.loads((KIT / "catalog" / "catalog.json").read_text())
model, var = next((m, v) for m in cat["llms"] for v in m["variants"] if v["id"] == a.variant)
c = LlmChoice(model, var, a.ctx, [int(g) for g in a.gpus.split(",") if g != ""], a.engine, a.cpu_moe)
s = LlmServer(); t0 = time.time()
s.start(c, lambda l: print(l, flush=True))
while not s.ready():
    time.sleep(2)
print(f"READY {a.variant} {a.engine} in {time.time()-t0:.0f}s", flush=True)
