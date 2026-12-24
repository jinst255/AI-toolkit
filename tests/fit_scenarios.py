"""What the launcher would recommend on different PCs (no hardware needed): the chat model, its cards, and who gets which card.
    python tests/fit_scenarios.py [--all]      (--all: every build, not only the best)"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
from aikit import fit  # noqa: E402
from aikit.downloads import load_catalog  # noqa: E402
from aikit.hw import Gpu, Machine  # noqa: E402

CARDS = {  # name: (GB, compute capability, memory GB/s, vendor)
    "GTX 970": (4, (5, 2), 196, "nvidia"), "GTX 1060": (6, (6, 1), 192, "nvidia"), "GTX 1070": (8, (6, 1), 256, "nvidia"), "GTX 1080 Ti": (11, (6, 1), 484, "nvidia"),
    "RTX 2070": (8, (7, 5), 448, "nvidia"), "RTX 3060": (12, (8, 6), 360, "nvidia"), "RTX 4060": (8, (8, 9), 272, "nvidia"), "RTX 3090": (24, (8, 6), 936, "nvidia"),
    "RTX 4090": (24, (8, 9), 1008, "nvidia"), "RX 580": (8, (0, 0), 256, "amd"), "RX 7900 XTX": (24, (0, 0), 960, "amd")}


def pc(cards: list[str], ram: float, used: float = 4, speed: float = 25, avx2: bool = True) -> Machine:
    return Machine([Gpu(i, n, CARDS[n][0], CARDS[n][0] - 0.3, 0.3, 0, CARDS[n][1], 0, CARDS[n][2], CARDS[n][3]) for i, n in enumerate(cards)],
                   ram, ram - used, ram_gbps=speed, avx2=avx2)


PCS = {
    "no card, 8 GB": pc([], 8, 2.5, 12), "no card, 16 GB": pc([], 16, 4, 20), "no card, 16 GB, old and slow": pc([], 16, 3, 9, False),
    "no card, 32 GB": pc([], 32), "no card, 64 GB fast": pc([], 64, 5, 60),
    "GTX 970, 16 GB": pc(["GTX 970"], 16, 4, 14), "GTX 1060, 16 GB": pc(["GTX 1060"], 16, 4, 14), "GTX 1080 Ti, 32 GB": pc(["GTX 1080 Ti"], 32),
    "RTX 2070, 16 GB": pc(["RTX 2070"], 16), "RTX 2070, 32 GB": pc(["RTX 2070"], 32, 3.5, 14), "RTX 3060, 32 GB": pc(["RTX 3060"], 32),
    "RTX 3060, 32 GB, no AVX2": pc(["RTX 3060"], 32, 4, 9, False), "RX 580, 16 GB": pc(["RX 580"], 16), "RX 7900 XTX, 64 GB": pc(["RX 7900 XTX"], 64),
    "RTX 4090, 64 GB": pc(["RTX 4090"], 64), "2x RTX 4060, 32 GB": pc(["RTX 4060"] * 2, 32), "RTX 3060 + GTX 1070, 32 GB": pc(["RTX 3060", "GTX 1070"], 32),
    "RTX 3090 + RX 580, 64 GB": pc(["RTX 3090", "RX 580"], 64), "2x RTX 4060 + GTX 1070, 64 GB slow": pc(["RTX 4060", "RTX 4060", "GTX 1070"], 64, 4, 9),
    "3x GTX 1070, 32 GB": pc(["GTX 1070"] * 3, 32, 4, 12), "4x GTX 1070, 32 GB, no AVX2": pc(["GTX 1070"] * 4, 32, 4, 9, False),
    "4x RTX 2070, 64 GB": pc(["RTX 2070"] * 4, 64), "4x RTX 3090, 128 GB": pc(["RTX 3090"] * 4, 128, 6, 60),
}

if __name__ == "__main__":
    cat = load_catalog()
    llms = {m["id"]: m for m in cat["llms"]}
    for name, m in PCS.items():
        llm, media = fit.share(llms["qwen4-35b"], 32768, m)
        line = lambda c: " + ".join(m.gpus[i].name for i in c) or "processor"  # noqa: E731
        print(f"\n{name}\n   chat on {line(llm)}; pictures, songs, video on {line(media)}")
        for mid in ("qwen4-35b", "gemma4-26b", "qwen3.8-27b", "gemma4-small"):
            best, _ = fit.recommend(llms[mid], 32768, llm, m, lambda v: True)
            print(f"   {llms[mid]['title']:<26} " + (f"{best[0]['title'][:34]:<34} {best[1]:<9} {best[2].est_tps:>5} tokens/s  {best[2].text}" if best else "does not fit"))
            for v, e, f in fit.ranked(llms[mid], 32768, llm, m) if "--all" in sys.argv else ():
                print(f"        {v['title']:<30} {e:<9} {f.level:<5} {f.est_tps!s:>5}  {f.detail}")
