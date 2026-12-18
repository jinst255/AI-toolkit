"""The benchmark's plan, advice and report on many kinds of computers (no models are loaded)."""
from env import SCRATCH, done, ok
import json

from aikit import bench, fit, hw, runtime
from aikit.downloads import load_catalog
from aikit.hw import Gpu, Machine

bench.RUNS, bench.REPORTS, fit.LOCAL = SCRATCH / "runs", SCRATCH / "reports", SCRATCH / "measured.json"
runtime.media_card_ok = lambda g, svc="comfy": svc == "comfy" or not g.is_amd
from aikit import vkmedia  # noqa: E402

vkmedia.why_not = lambda job: None
cat = load_catalog()


def card(i, name, gb, cc, bw, vendor="nvidia"):
    return Gpu(i, name, gb, gb - 0.4, 0.4, 0, cc, 40, bw, vendor)


A3060, B3060 = card(0, "NVIDIA GeForce RTX 3060 Ti", 8, (8, 6), 448), card(1, "NVIDIA GeForce RTX 3060 Ti", 8, (8, 6), 448)
G1080 = card(2, "NVIDIA GeForce GTX 1080", 8, (6, 1), 320)
PCS = {
    "three cards": Machine([A3060, B3060, G1080], 64, 60, "i7", 8, 0, 8.0),
    "GTX only": Machine([card(0, "NVIDIA GeForce GTX 1080", 8, (6, 1), 320)], 32, 28, "i5", 4, 0, 9.0),
    "AMD": Machine([card(0, "AMD Radeon RX 580", 8, (0, 0), 0, "amd")], 16, 13, "r5", 12, 0, 18.0),
    "no card 16 GB": Machine([], 16, 12, "i5", 4, 0, 12.0),
    "no card 8 GB": Machine([], 8, 5.5, "i3", 4, 0, 9.0),
    "four cards": Machine([card(i, "NVIDIA GeForce RTX 3090", 24, (8, 6), 900) for i in range(4)], 128, 120, "tr", 32, 0, 60.0),
}


class FakeSwitches:
    on = True

    def get(self, k):
        return self.on


class FakeRt:
    switches = FakeSwitches()

    class llm:
        choice = None

    def running(self, n):
        return False

    def stop_tool(self, **k):
        pass

    def pids(self):
        return set()


def make(m, full=True, have=lambda v: True, got=lambda d: True):
    hw.machine = lambda: m
    b = bench.Bench(FakeRt(), cat, full, have=have)
    b.got = got
    b.tests = b._plan()
    return b


for name, m in PCS.items():
    b, q = make(m), make(m, False)
    ids = [t.id for t in b.tests]
    runs = {t.id for t in b.tests if not t.skip}
    ok(f"{name}: a chat model is found ({b.found[0][1]['id']} on {b.found[0][3]})", b.found and "chat.write" in runs)
    ok(f"{name}: ids are unique and quick is shorter", len(ids) == len(set(ids)) and q.total_guess() < b.total_guess())
    if not m.gpus:
        ok(f"{name}: quick leaves pictures out and says why", any(t.id == "pictures.next" and "graphics card" in t.skip for t in q.tests))
        ok(f"{name}: nothing on a card", all(c[3] == [] for c in b.found))
    if m.ram_total_gb < 20:
        ok(f"{name}: no video, with the reason", any(t.id == "video.clip" and t.skip for t in b.tests) or m.gpus and m.gpus[0].is_amd)
    if name == "three cards":
        ok("three cards: other cards are tried by themselves", sum(i.startswith("models.pictures.") for i in ids) == 2)
        ok("three cards: the main model is also tried on single cards", any("RTX 3060 Ti (0)" in t.title for t in b.tests if t.group == "models"))
        ok("three cards: Strata is not planned on the GTX", all(not (c[2] == "strata" and 2 in c[3]) for c in b.found))
ok("nothing downloaded: every feature says so", all(t.skip for t in make(PCS["GTX only"], have=lambda v: False, got=lambda d: False).tests
                                                    if t.group in ("chat", "agent", "pictures", "music", "video", "listen")))
FakeSwitches.on = False
ok("Internet off: web tests are left out", all("Internet" in t.skip for t in make(PCS["GTX only"]).tests if t.group == "web"))

# ---- a run with made-up tests: one breaks, one is skipped
m = PCS["three cards"]
b = make(m, False)
v = next(v for x in cat["llms"] for v in x["variants"] if v["id"] == "qwen4-balanced")
nums = dict(tps=18.0, code_tps=22.0, first_s=1.0, vram_gb=12.0, ram_gb=11.0)


def boom():
    raise RuntimeError("CUDA out of memory. Tried to allocate")


def skip():
    raise bench.Skip("No picture.")


T = bench.Test
b.tests = [
    T("pc.speed", "pc", "Drive", lambda: dict(value="x", means="m", rating=2, numbers=dict(ram_gbps=8.0, drive_gbps=0.12, drive_kind="hard disk")), 1),
    T("chat.load", "chat", "Loading", lambda: dict(value="1", means="m", rating=3, numbers=dict(
        load_s=60, model="Qwen4", size="Balanced", variant="qwen4-balanced", engine="strata", gpus=[0, 1], context=65536)), 1),
    T("chat.write", "chat", "Writing", lambda: dict(value="18", means="m", rating=3, numbers=dict(nums)), 1),
    T("chat.answers", "chat", "Answers", lambda: dict(value="12", means="m", rating=4, numbers=dict(right=12, asked=12)), 1),
    T("pictures.next", "pictures", "Each next picture", boom, 1), T("pictures.bigger", "pictures", "Bigger", skip, 1),
    T("video.clip", "video", "Video", None, 1, "Not downloaded.")]
b.slot = {2: {"name": "x", "temp": 91, "load": 1, "used": 1, "slowed": True, "link": (3, 1)}}
events = []
rep = b.run(lambda k, v=None: events.append((k, v)))
by = {r["id"]: r for r in rep["results"]}
ok("a broken test does not stop the others", by["pictures.next"]["status"] == "failed" and by["pictures.bigger"]["status"] == "skipped")
ok("the reason is in plain words", "ran out of memory" in by["pictures.next"]["means"] and "CUDA" not in by["pictures.next"]["means"])
text = " ".join(a["text"] for a in rep["advice"])
ok("advice: heat, slot, slow drive, RAM", all(w in text for w in ("91 °C", "only 1 PCIe lane", "slow hard disk")))
ok("advice: use these settings on the two RTX cards", any((a["action"] or {}).get("kind") == "chat" and a["action"]["gpus"] == [0, 1]
                                                          for a in rep["advice"]))
ok("advice: the free card makes pictures", "GTX 1080 stays free" in text)
ok("problems come first", rep["advice"][0]["level"] == "warn")
md = bench.as_text(rep)
ok("the report names no person or folder", "/home/" not in md.replace(str(SCRATCH), "") and "Did not work" in md)
ok("saved for next time", bench.last_run(m)["stamp"] == rep["stamp"] and (b.dir / "report.md").is_file())
ok("scratch files are gone", not (b.dir / "work").exists())

# ---- the numbers become this PC's estimates, and only this PC's
fit._pc = bench.machine_key(m)
mo = next(x for x in cat["llms"] if x["id"] == "qwen4-35b")
f = fit.llm_fit(mo, v, 65536, [0, 1], m, "strata")
ok(f"the estimate is now the measured speed ({f.est_tps})", f.measured and abs(f.est_tps - 18) < 1)
fit._pc = "another PC"
ok("other hardware ignores them", fit.measured()["llm_runs"][0]["source"] != "Benchmark")

# ---- compared with last time
old = json.loads(json.dumps(rep))
new = json.loads(json.dumps(rep))
next(r for r in new["results"] if r["id"] == "chat.write")["numbers"]["tps"] = 12.0
ok("slower than last time is said", bench.compare(new, old) == ["Writing: 33% slower than last time"])
next(r for r in new["results"] if r["id"] == "chat.load")["numbers"]["variant"] = "other"
ok("another model is not compared", bench.compare(new, old) == [])
ok("right answers are recognised", bench.right("Desserts.", bench.QUESTIONS[3][1]) and not bench.right("Yes", bench.QUESTIONS[10][1]))
t, code = bench.long_text(2000, 3)
ok("the long text hides one fact", t.count(code) == 1 and 5000 < len(t) < 12000)
ok("times in words", [bench.seconds(x) for x in (3.21, 45, 185, 4000)] == ["3.2 s", "45 s", "3 min 5 s", "1 h 6 min"])
done()
