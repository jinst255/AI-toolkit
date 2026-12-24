"""Several graphics cards: who gets which, and pictures made at the same time (pretend cards and picture tools; nothing is loaded)."""
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent))
from env import KIT, done, ok  # noqa: E402

sys.path.insert(0, str(KIT / "tests"))
from fit_scenarios import PCS, pc  # noqa: E402
from aikit import PORTS, comfy, fit, hw  # noqa: E402
from aikit.agent import resources, tools  # noqa: E402
from aikit.downloads import load_catalog  # noqa: E402

llms = {m["id"]: m for m in load_catalog()["llms"]}
big, small = llms["qwen4-35b"], llms["gemma4-small"]
# ---- memory sizes: up to what each model was made for, and only where it fits
labels = lambda mid: [t for _n, t in fit.contexts(llms[mid])]    # noqa: E731
ok("Qwen4 up to 1M, Gemma 4 26B and Qwen3.8 to 256K, the small ones to 128K", labels("qwen4-35b")[-1] == "1M" and labels("gemma4-26b")[-1] == "256K"
   and labels("qwen3.8-27b")[-1] == "256K" and labels("gemma4-small")[-1] == "128K")
ok("a size chosen for one model becomes the most another can read", fit.context_for(small, 1048576) == 131072 and fit.context_for(big, 65536) == 65536)
tiny = {"id": "custom-x", "variants": [{"id": "x", "context_max": 8192}]}
ok("a model you added that reads only 8K", fit.contexts(tiny) == [(8192, "8K")] and fit.context_for(tiny, 32768) == 8192)
ok("an added model whose limit is not known: 128K", fit.contexts({"id": "custom-y", "variants": [{"id": "y"}]})[-1][0] == 131072)
rich = PCS["4x RTX 3090, 128 GB"]
strata = next(v for v in big["variants"] if "strata" in v["engines"])
ok("Strata to 256K, and says what to do for more", fit.llm_fit(big, strata, 262144, [0], rich, "strata").level != "no"
   and "GGUF" in fit.llm_fit(big, strata, 524288, [0], rich, "strata").detail)
small_card = PCS["RTX 2070, 32 GB"]
ok("256K on an 8 GB card: not with Strata, with llama.cpp", fit.llm_fit(big, strata, 262144, [0], small_card, "strata").level == "no"
   and (fit.recommend(big, 262144, [0], small_card, lambda v: True)[0] or [0, ""])[1] == "llama.cpp")
ok("512K on an 8 GB card fits, 1M does not (measured)", fit.recommend(big, 524288, [0], small_card, lambda v: True)[0] is not None
   and fit.recommend(big, 1048576, [0], small_card, lambda v: True)[0] is None)
from aikit.engines import LlmChoice, LlmServer  # noqa: E402
gguf = next(v for v in big["variants"] if v["id"] == "qwen4-iq3xxs")


def args(n, m=big, v=gguf):
    c = LlmServer()._llama_cmd(LlmChoice(m, v, n, [0], "llama.cpp"))[0]
    return c[c.index("-c") + 1], c[c.index("-ub") + 1], c[c.index("--fit-target") + 1]


real_gpus, hw.gpus = hw.gpus, lambda: small_card.gpus
from aikit import engines  # noqa: E402
engines.cuda_works, engines.llama_server_bin = lambda: True, lambda vulkan=False: Path("/llama-server")
ok("llama.cpp reads in smaller portions when the memory is very big", (args(32768)[1:], args(131072)[1:], args(262144)[1:], args(1048576)[1:]) ==
   (("4096", "768"), ("4096", "768"), ("2048", "1536"), ("512", "1536")))
ok("never more than the model was made for", args(1048576, small, small["variants"][0])[0] == "131072")
hw.gpus = real_gpus
b, _ = fit.recommend(big, 1048576, [g.index for g in rich.gpus], rich, lambda v: True)
ok("1M on a big PC: a llama.cpp version is recommended", b is not None and b[1] == "llama.cpp")
b, _ = fit.recommend(big, 1048576, [], PCS["no card, 16 GB"], lambda v: True)
ok("1M on a small PC: does not fit", b is None)
for name, m in PCS.items():
    llm, media = fit.share(big, 32768, m)
    every = {g.index for g in m.gpus}
    ok(f"{name}: only cards that exist, none forgotten for chat", set(llm) <= every and set(media) <= every and bool(llm) == bool(every))
    if len(every) > 1 and set(llm) != every:
        ok(f"{name}: the tools' cards are not the chat's", not set(llm) & set(media))
no = PCS["RTX 3060, 32 GB, no AVX2"]
b, _ = fit.recommend(big, 32768, [0], no, lambda v: True)
ok("no AVX2: llama.cpp instead of Strata", b and b[1] == "llama.cpp")
b, _ = fit.recommend(small, 32768, [], PCS["no card, 16 GB"], lambda v: True)
ok("16 GB and no card: a model runs", b and b[2].est_tps > 4)
llm, media = fit.share(big, 32768, PCS["4x RTX 3090, 128 GB"])
ok("four big cards: three stay free", len(llm) == 1 and len(media) == 3)


def world(machine, llm_cards, ram=100):
    hw.gpus = lambda: machine.gpus
    hw.machine = lambda: NS(ram_free_gb=ram)
    started = []

    def start(cards, offload, on_line, helper=0):
        started.append((helper, cards))
        return PORTS[f"comfy{helper + 1}" if helper else "comfy"]
    rt = NS(llm=NS(ready=lambda: True), keys={}, procs={}, running=lambda n: False, start_comfy=start, stop_helpers=lambda: None)
    r = resources.Resources(rt, NS(gpus=llm_cards), False, lambda s: None)
    r.need("comfy")
    rt.keys["comfy"] = (tuple(started[0][1]), "auto", "comfy")
    return r, started


r, started = world(PCS["4x RTX 3090, 128 GB"], [0])
ports = r.helpers(4)
ok("four pictures: three cards beside the chat's", len(ports) == 3 and sorted(c[0] for _, c in started) == [1, 2, 3])
r, started = world(PCS["4x RTX 3090, 128 GB"], [0])
ok("two pictures: two cards", len(r.helpers(2)) == 2)
r, started = world(PCS["4x RTX 3090, 128 GB"], [0], ram=10)
ok("little RAM: one after another", len(r.helpers(4)) == 1)
r, started = world(pc(["RTX 3090", "RX 580", "RTX 3060"], 64), [0])
ok("an AMD card is not asked to help", all(1 not in c for _, c in started) and len(r.helpers(4)) == 1)

used, now, most = [], [0], [0]
lock = threading.Lock()


def fake(ctx, job):
    with lock:
        now[0] += 1
        most[0] = max(most[0], now[0])
        used.append(comfy.port())
    time.sleep(0.15)
    with lock:
        now[0] -= 1
    if comfy.port() == PORTS["comfy3"]:
        raise RuntimeError("this card is broken")
    return Path(f"{job['n']}.png")


tools._comfy = fake
ctx = NS(res=NS(helpers=lambda n: [PORTS["comfy"], PORTS["comfy2"], PORTS["comfy3"]]), say=lambda s: None)
made = tools._comfy_many(ctx, [{"n": i} for i in range(4)])
ok("pictures come back in order", [p.name for p in made] == ["0.png", "1.png", "2.png", "3.png"])
ok("made at the same time", most[0] == 3)
ok("a broken helper's picture is made by another", PORTS["comfy3"] in used and None not in made)
ok("afterwards this thread talks to the main one", comfy.port() == PORTS["comfy"])
done()
