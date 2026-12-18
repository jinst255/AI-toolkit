"""What the launcher would recommend on different PCs (no hardware needed). python tests/fit_scenarios.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
from aikit import fit
from aikit.downloads import load_catalog
from aikit.hw import Gpu, Machine

def card(i, name, gb, cc, bw):
    return Gpu(i, name, gb, gb - 0.3, 0.3, 0, cc, 0, bw)

R2070, T3060a, T3060b, G1080 = (card(0, "RTX 2070", 8, (7, 5), 448), card(0, "RTX 3060 Ti", 8, (8, 6), 448),
                                card(1, "RTX 3060 Ti", 8, (8, 6), 448), card(2, "GTX 1080", 8, (6, 1), 320))
PCS = {
    "this PC: RTX 2070 + 31 GB (28 free)":          (Machine([R2070], 31, 28, ram_gbps=13.8), [0]),
    "this PC with 12 GB in use (16 free)":         (Machine([R2070], 31, 16, ram_gbps=13.8), [0]),
    "Mixed PC: 2x 3060 Ti + 64 GB DDR3 (60 free)":     (Machine([T3060a, T3060b, G1080], 64, 60, ram_gbps=8.0), [0, 1]),
    "Mixed PC: 1x 3060 Ti + 32 GB DDR3":               (Machine([T3060a], 32, 29, ram_gbps=8.0), [0]),
    "Mixed PC: GTX 1080 only + 64 GB DDR3":            (Machine([G1080], 64, 60, ram_gbps=8.0), [2]),
    "Mixed PC: all three cards ticked":                (Machine([T3060a, T3060b, G1080], 64, 60, ram_gbps=8.0), [0, 1, 2]),
    "processor only, 64 GB DDR3":                  (Machine([], 64, 60, ram_gbps=8.0), []),
    "small PC: RTX 3060 Ti + 16 GB (12 free)":     (Machine([T3060a], 16, 12, ram_gbps=20), [0]),
    "small PC: 16 GB, no graphics card":           (Machine([], 16, 12, ram_gbps=20), []),
    "small PC: 8 GB, no graphics card":            (Machine([], 8, 5, ram_gbps=12), []),
    "small PC: 8 GB + GTX 1060 6 GB":              (Machine([card(0, "GTX 1060", 6, (6, 1), 192)], 8, 5, ram_gbps=12), [0]),
    "big card: RTX 4090 24 GB + 64 GB":            (Machine([card(0, "RTX 4090", 24, (8, 9), 1008)], 64, 60, ram_gbps=25), [0]),
}
cat = load_catalog()
for mid in ("qwen4-35b", "gemma4-26b", "qwen3.8-27b", "gemma4-small"):
    model = next(m for m in cat["llms"] if m["id"] == mid)
    print(f"\n######## {model['title']} (64K chat memory)")
    for name, (m, gpus) in PCS.items():
        best, _ = fit.recommend(model, 65536, gpus, m, lambda v: True)
        print(f"\n{name}\n  -> " + (f"{best[0]['title']} on {best[1]}, ~{best[2].est_tps} words/s" if best else "nothing fits well"))
        for v, e, f in fit.ranked(model, 65536, gpus, m):
            q = v.get("quality")
            print(f"     {v['title']:<22} {e:<9} {str(q or '?'):>5}%  {f.level:<5} {f.est_tps!s:>5} w/s  {f.detail}")
