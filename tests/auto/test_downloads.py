"""Downloads: several at the same time, shared parts once, broken connections, wrong files, pause, delete, going on after a restart.
A small server of its own on this PC; nothing is fetched from the internet and no real model is touched."""
from window import SCRATCH, answer, dialogs, pump, window  # first: scratch state
import hashlib
import http.server
import threading
import time

from env import done, ok

from aikit import downloads as D, downloads_ui as U

DATA = {n: hashlib.sha256(n.encode()).digest() * k for n, k in (("a", 40000), ("b", 60000), ("c", 30000), ("part", 50000), ("bad", 9000), ("cut", 50000), ("big", 90000))}
SEEN: list[tuple[str, str]] = []
now, most = [0], [0]
lock = threading.Lock()


class Server(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_a) -> None:
        pass

    def do_GET(self) -> None:
        n = self.path.strip("/")
        SEEN.append((n, self.headers.get("Range", "")))
        if n not in DATA:
            self.send_error(404)
            return
        start = int((self.headers.get("Range") or "bytes=0-")[6:].split("-")[0])
        body = DATA[n][start:]
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        try:
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            for i in range(0, len(body), 1 << 15):
                time.sleep(0.02)
                if i + (1 << 15) >= len(body):                   # (the last piece: for the other side it is over with this)
                    with lock:
                        now[0] -= 1
                self.wfile.write(body[i:i + (1 << 15)])
                if n == "cut" and start + i > 600_000 and sum(x == "cut" for x, _ in SEEN) < 3:
                    with lock:                                    # the connection breaks, twice
                        now[0] -= 1
                    self.connection.close()
                    return
            return
        except OSError:
            pass
        with lock:                                               # (it hung up: paused)
            now[0] -= 1


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=srv.serve_forever, daemon=True).start()
D.CHUNK = 1 << 16
M = SCRATCH / "models"


def item(i: str, kind: str = "llm", files=None, sha: str = "", **more) -> dict:
    return {"id": i, "kind": kind, "title": f"Model {i}", **more, "files": [
        {"url": f"http://127.0.0.1:{srv.server_address[1]}/{f}", "dest": str(M / f), "size": len(DATA.get(f, b"x" * 500)),
         "sha256": sha or hashlib.sha256(DATA.get(f, b"")).hexdigest()} for f in files or [i]]}


ITEMS = [item("a", needs=["part"]), item("b", needs=["part"]), item("c", "image"), item("part", "llm-part"), item("bad", "music", sha="0" * 64), item("cut", "video"),
         item("gone", "ocr"), item("big", "tts")]
by = {i["id"]: i for i in ITEMS}
ends: list[tuple[str, str]] = []


def wait(m, s: float = 20) -> None:
    t = time.time()
    while m.jobs and time.time() - t < s:
        time.sleep(0.02)
    time.sleep(0.1)


# ---- the engine
m = D.Manager(by, lambda i, e: ends.append((i, e)), 3)
rest, D._rest = D._rest, lambda s, stop: rest(0.05, stop)
for i in ("a", "b", "c", "cut"):
    m.start(i)
t = time.time()
while not ((s := m.state("a"))["have"] and s["speed"]) and m.jobs and time.time() - t < 5:       # (as soon as there is something to tell)
    time.sleep(0.01)
ok("it says how far it is and how fast", 0 < s["have"] < s["size"] and s["speed"] > 0 and s["left"] and s["what"] == "loading") or print("   ", s)
wait(m)
ok("all four are here, checked", sorted(ends) == [(i, "") for i in ("a", "b", "c", "cut")] and all(f.done() for i in ("a", "b", "c", "cut") for f in D.files_for(by[i])))
ok("several at the same time, and never more than asked for", most[0] == 3)
ok("a part two models share is fetched once", sum(n == "part" for n, _ in SEEN) == 1)
ok("a broken connection goes on where it stopped", [r for n, r in SEEN if n == "cut"][1].startswith("bytes=") and (M / "cut").read_bytes() == DATA["cut"])
ends.clear()
m.start("bad")
m.start("gone")
wait(m)
ok("a file with other contents is thrown away and said so", "checksum" in dict(ends)["bad"] and not (M / "bad").exists() and not (M / "bad.part").exists())
ok("a file that is gone from the server: said at once, not tried for minutes", "404" in dict(ends)["gone"] and sum(n == "gone" for n, _ in SEEN) == 1)
ends.clear()
m.start("big")
time.sleep(0.35)
m.pause("big")
time.sleep(0.3)
have = (M / "big.part").stat().st_size
ok("pause keeps what is here", ends == [("big", "paused")] and 0 < have < len(DATA["big"]))
m.start("big")
wait(m)
ok("and goes on from there", SEEN[-1] == ("big", f"bytes={have}-") and (M / "big").read_bytes() == DATA["big"])
m.set_parallel(1)
most[0] = 0
for i in ("a", "b", "c"):
    for f in D.files_for(by[i]):
        f.dest.unlink()
    m.start(i)
wait(m)
ok("one at a time when asked", most[0] == 1)

# ---- the window
real = D.load_catalog()
for f in M.iterdir():
    f.unlink()
U.load_catalog = lambda: {**real, "downloads": ITEMS}
w = window()
w.open_downloads()
d = w.downloads
pump(0.3)
ok("a card for each, nothing running", set(d.cards) == set(by) and not d.jobs and d.all_b.isHidden())
d.action("a")
d.action("b")
pump(0.5)
ok("running ones stand on top, with a bar and the speed", len(d.jobs) == 2 and d.lay.itemAt(1).widget() is d.cards["a"] and not d.cards["a"].bar.isHidden() and "MB" in d.cards["a"].live.text())
d.chips.button(3).click()
ok("also under another filter", not d.cards["a"].isHidden() and not d.cards["c"].isHidden())
d.chips.button(0).click()
ok("the app's button counts them", "2 running" in w.dl_btn.text())
w.save_state()
d.pause_all(keep=True)
pump(0.2)
ok("closing the kit keeps the list", U.pending() == ["a", "b"] and not d.jobs)
d.close()
w.downloads = None
w.go_on_downloading()
d = w.downloads
ok("the next start goes on with them, without opening the window", set(d.jobs) == {"a", "b"} and not d.isVisible())
pump(15, lambda: not d.jobs)
ok("both ready, nothing left on the list", all(D.item_status(by[i])[0] == D.item_status(by[i])[1] for i in ("a", "b", "part")) and U.pending() == [])
w.open_downloads()
d.chips.button(1).click()
ok("On this PC shows only what is here", not d.cards["a"].isHidden() and d.cards["c"].isHidden())
d.chips.button(0).click()
d.search.setText("model c pictures")
ok("search", not d.cards["c"].isHidden() and d.cards["a"].isHidden())
d.search.clear()
dialogs.clear()
d.action("part")
ok("a part in use is not deleted", (M / "part").exists() and dialogs == ["In use"])
d.action("a")
ok("Delete leaves the part the other one needs", not (M / "a").exists() and (M / "part").exists())
d.action("b")
ok("and takes it along with the last one", not (M / "b").exists() and not (M / "part").exists() and not list(M.glob("*.ok")))
U.shutil.disk_usage, keep = lambda p: type("U", (), {"free": 2.0e9, "total": 9e9})(), U.shutil.disk_usage
dialogs.clear()
d.action("c")
ok("no room: said before it starts", dialogs == ["Not enough space"] and not d.jobs)
U.shutil.disk_usage = keep
answer["yes"] = True
d.action("gone")
pump(6, lambda: not d.jobs)
pump(0.2)
ok("a problem stands on its card, with Try again", "404" in d.cards["gone"].live.text() and d.cards["gone"].btn.text().strip() == "Try again")
done()
