"""The browser's window (hidden or shown, changed at any time), robot checks that wait for the user, and games: a stand-in
model and local pages, nothing on the screen."""
import json
import os
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from env import KIT, PW, PY, SCRATCH, SLOT, done, kill_by
from env import ok as check

PORT = 24100 + 2 * SLOT
LONG = "<p>" + "Plenty of ordinary words about flats and prices. " * 12 + "</p>"
GAME = """<title>g</title><canvas id=c width=600 height=300></canvas><p>Arrow keys move.</p><script>
let x=100, sim=0, jump=0, ticks=0, keys={}, last=performance.now(), day=Date.now();
onkeydown=e=>keys[e.code]=1; onkeyup=e=>keys[e.code]=0; onmousedown=e=>x=500;
function f(t){const dt=t-last; last=t; sim+=dt; jump=Math.max(jump,dt); if(keys.ArrowRight) x+=dt*0.1; if(keys.ArrowLeft) x-=dt*0.1;
 const g=c.getContext('2d'); g.fillStyle='#fff'; g.fillRect(0,0,600,300); g.fillStyle='red'; g.fillRect(x,150,20,20);
 document.title=JSON.stringify({x:Math.round(x),sim:Math.round(sim),jump:Math.round(jump),ticks,day:Date.now()-day}); requestAnimationFrame(f)}
requestAnimationFrame(f); setInterval(()=>ticks++,100);</script>"""
STATE = {"passed": False, "shut": 0, "soon": 0, "cookie": []}
SEEN, SCRIPT, AIMED = [], [], []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path, code, body = self.path.split("?")[0], 200, "<title>x</title>" + LONG
        STATE["cookie"].append((path, self.headers.get("Cookie") or ""))
        if path == "/wall":                       # passed when the user did it (the page itself looks every half second)
            body = "<title>Flats</title><h1>Flats for rent</h1>" + LONG if STATE["passed"] else \
                "<title>Hold on</title>Press & Hold to confirm you are a human<script>setInterval(()=>fetch('/ok').then(r=>r.text()).then(" \
                "t=>t=='1'&&location.reload()),500)</script>"
        elif path == "/ok":
            body = "1" if STATE["passed"] else "0"
        elif path == "/soon":                     # a check that lets the browser in by itself
            STATE["soon"] += 1
            body = "<title>Deals</title>Today's deals" + LONG if STATE["soon"] > 1 else \
                "<title>Just a moment...</title>Checking your browser<script>setTimeout(()=>location.reload(),1500)</script>"
        elif path == "/shut":                     # refuses the hidden browser, not the one after it
            STATE["shut"] += 1
            code, body = (403, "<title>Error</title>Something went wrong") if STATE["shut"] == 1 else (200, "<title>Cards</title>Card one" + LONG)
        elif path == "/game":
            body = GAME
        elif path == "/framed":
            body = "<title>f</title><input autofocus><p id=o></p><iframe src=/game?in width=700 height=400></iframe><script>setInterval(()=>" \
                "o.textContent='INNER '+frames[0].document.title,100)</script>" + LONG
        elif path == "/old":                      # driven by a timer that is set when the page opens
            body = GAME.replace("requestAnimationFrame(f)}\nrequestAnimationFrame(f);", "}\nsetInterval(()=>f(performance.now()),30);").replace(
                "g.fillRect(x,150,20,20);", "g.fillRect(x,150,20,20); g.fillRect((ticks*8)%600,20,20,20);")
        self.send_response(code)
        self.send_header("Content-Type", "text/html")
        if path == "/plain":
            self.send_header("Set-Cookie", "visit=yes")          # (ends with the browser)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if [t["function"]["name"] for t in body.get("tools") or []] == ["click_at"]:     # "where is it?", asked apart from the job
            AIMED.append(body["messages"])
            turn = [] if "unicorn" in str(body["messages"][0]["content"][0]) else [("click_at", {"x": "250, y=190"})]
            return self.answer(turn)
        SEEN.append(body)
        turn = SCRIPT.pop(0) if SCRIPT else [("done", {"answer": "end"})]
        self.answer(turn() if callable(turn) else turn)

    def answer(self, turn):
        out = json.dumps({"choices": [{"message": {"content": "", "tool_calls": [
            {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(turn)]}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


site = ThreadingHTTPServer(("127.0.0.1", PORT), H)
threading.Thread(target=site.serve_forever, daemon=True).start()
W, W2, B = f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT + 1}"
prof = SCRATCH / "prof"
prof.mkdir()
p = subprocess.Popen([PY["browser"], f"{KIT}/tools/browser/kit_browser.py", "--port", str(PORT + 1), "--profile", str(prof),
                      "--llm", W + "/v1", "--downloads", str(prof / "dl"), "--fake-window", "--vision"],
                     env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": PW})


def post(path, b):
    return urllib.request.urlopen(urllib.request.Request(B + path, json.dumps(b).encode()), timeout=20).read()


def ok(what, good, seen=""):
    check(what, good)
    if not good:
        print("   ", str(seen)[:900])


def events(since=0):
    return json.load(urllib.request.urlopen(f"{B}/api/events?since={since}", timeout=10))


def job(script, during=None, text="go", **kw):
    SCRIPT[:] = script
    n = len(events()["events"])
    post("/api/send", {"text": text, **kw})
    for _ in range(600):
        time.sleep(0.1)
        j = events(n)
        if during:
            during(j)
        if not j["busy"]:
            return j["events"]
    raise SystemExit("the job hangs")


def said(ev):
    return " | ".join(e["text"] for e in ev)


def tool_texts():
    return [str(m["content"]) for m in SEEN[-1]["messages"] if m["role"] == "tool"]


try:
    for _ in range(100):
        try:
            events()
            break
        except OSError:
            time.sleep(0.2)
    # ---- the window
    job([[("open_url", {"url": W + "/plain"})]], hidden=True)
    e = job([[("open_url", {"url": W + "/shut"})]], hidden=True)
    ok("a site that refuses a hidden browser gets a window, and opens", "carrying on in a window" in said(e) and "Card one" in tool_texts()[-1], said(e))
    ok("... with the cookies it had", any(c == "visit=yes" for path, c in STATE["cookie"] if path == "/shut"), STATE["cookie"][-4:])
    for _ in range(50):
        if "hidden now" in said(events()["events"][-1:]):
            break
        time.sleep(0.1)
    ok("... and is hidden again after the job", "hidden now" in said(events()["events"][-1:]), said(events()["events"][-2:]))

    def show():
        post("/api/window", {"hidden": False})
        return [("open_url", {"url": W + "/other"})]
    e = job([[("open_url", {"url": W + "/plain"})], show, [("read_page", {})]], hidden=True)
    ok("shown in the middle of a job, which goes on where it was", "shown now" in said(e) and "Plenty of ordinary" in tool_texts()[-1] and
       "/other" in tool_texts()[-2], said(e))
    # ---- robot checks
    e = job([[("open_url", {"url": W + "/soon"})]], hidden=False)
    ok("a check that lets the browser in by itself: just waited for", "Today's deals" in tool_texts()[-1] and "robot check" not in said(e), said(e))

    def user_passes():
        STATE["passed"] = True
        time.sleep(3)
        return [("open_url", {"url": W + "/b"})]
    e = job([[("open_url", {"url": W2 + "/wall"})], [("open_url", {"url": W + "/a"})], user_passes, [("switch_tab", {"tab": 1})]],
            hidden=False, attended=False, checks=False)
    msgs = [str(m["content"]) for m in SEEN[-1]["messages"]]
    ok("nobody there: the job goes on with other sites", any("Its tab stays open for the user" in m for m in msgs) and "/a" in " ".join(msgs))
    ok("the user passes it later: the model is told, and reads it", any("localhost is open now, in tab [" in m for m in msgs) and
       "Flats for rent" in " ".join(msgs), said(e))
    ok("... and it does not count as unread", "Could not read" not in e[-1]["text"], e[-1]["text"])
    STATE["passed"] = False
    e = job([[("open_url", {"url": W2 + "/wall"})]], hidden=False, attended=False, checks=False)
    ok("never passed: the answer says what waits", "Still open in the browser window for you: the robot check of localhost" in e[-1]["text"], e[-1]["text"])
    post("/api/new", {})
    e = job([[("open_url", {"url": f"http://b.localhost:{PORT}/wall"})]], hidden=False, attended=True, no_checks=True)
    ok("asking switched off: skipped", "skipping that site" in said(e) and not any(x["kind"] == "question" for x in e), said(e))
    STATE["passed"] = False

    def pass_it(j):
        if any(x["kind"] == "question" for x in j["events"]):
            STATE["passed"] = True
    t = time.time()
    e = job([[("open_url", {"url": f"http://c.localhost:{PORT}/wall"})]], during=pass_it, hidden=False, attended=True, no_checks=False)
    ok("passing it is enough, no button needed", "Flats for rent" in tool_texts()[-1] and time.time() - t < 25, said(e) + tool_texts()[-1])
    # ---- games
    title = lambda: json.loads(next(x for x in reversed(tool_texts()) if '"sim"' in x).split("Title: ")[1].split("\n")[0])  # noqa: E731

    def think(*turn):
        def f():
            time.sleep(2)                          # the model thinks; the game must not go on
            return list(turn)
        return f
    e = job([[("open_url", {"url": W + "/game"})], [("play", {"moves": [{"keys": ["right"], "seconds": 1}]})],
             think(("play", {"moves": [{"keys": ["ArrowRight"], "seconds": 0.5}, {"seconds": 0.3}], "repeat": 2})),
             think(("look", {})), [("scroll", {"direction": "down"})]], hidden=False)
    st = title()
    moved = st["x"] - 100
    ok("keys are held as long as asked", 170 < moved < 260, st)
    ok("the game stood still while the model thought", st["sim"] < 6500 and st["jump"] < 1800 and st["day"] < 6500, st)
    pics = [m for m in SEEN[-3]["messages"] if isinstance(m["content"], list)]
    ok("a picture after the moves, one at a time", len(pics) == 1 and pics[0]["content"][1]["type"] == "image_url")
    ok("the step says what was played", any("🎮 Play: Right 1 s" in x["text"] for x in e) and any("2 times" in x["text"] for x in e), said(e))
    ok("play is offered with pictures, not with mouse and keyboard only", any(t["function"]["name"] == "play" for t in SEEN[-1]["tools"]))
    post("/api/new", {})
    one = ("play", {"moves": [{"seconds": 0.5}]})
    job([[("new_tab", {"url": W + "/old"})], [one], [("open_url", {"url": W + "/old"})], [one], think(one), [("scroll", {"direction": "down"})]])
    st, told = title(), [m for m in tool_texts() if "The game stands still" in m]
    ok("an old game with a timer of its own: said so, and held after opening it again", "still moves by itself" in told[0] and
       "still moves" not in told[1] + told[2] and st["sim"] < 2600 and st["ticks"] < 26, (st, told))
    e = job([[("open_url", {"url": W + "/game"})], [("play", {"moves": [{"x": 300, "y": 300}]})], [("play", {"moves": []})], [("scroll", {"direction": "down"})]])
    ok("a click in a game; a call without moves is explained", title()["x"] == 500 and any("play needs moves" in m for m in tool_texts()), title())
    e = job([[("open_url", {"url": W + "/game"})], [("click_at", {"what": "the red square"})], [("scroll", {"direction": "down"})]])
    ok("click_at: named in words, looked up in a clean picture question", title()["x"] == 500 and "the red square" in str(AIMED[-1][0]["content"][0]) and
       len(AIMED[-1]) == 1 and "Click the red square" in said(e), (title(), said(e)))
    e = job([[("open_url", {"url": W + "/game"})], [("play", {"moves": [{"click": "the red square"}, {"keys": ["ArrowRight"], "seconds": 0.5}]})],
             [("play", {"moves": [{"click": "the unicorn"}]})], [("scroll", {"direction": "down"})]])
    ok("the same inside play; what is not in the picture is not clicked", 530 < title()["x"] < 580 and any("was not found in the picture" in m for m in tool_texts()),
       (title(), tool_texts()[-2:]))
    # a game in a frame, the keyboard elsewhere, and a model that thinks before its first move
    for _ in range(3):
        e = job([[("open_url", {"url": W + "/framed"})], think(("look", {})), think(("play", {"moves": [{"keys": ["ArrowRight"], "seconds": 0.5}]})),
                 [("scroll", {"direction": "down"})]], text="play the game at this address")
        st = json.loads(next(x for x in reversed(tool_texts()) if "INNER" in x).split("INNER ")[1].split("}")[0] + "}")
        if st["jump"] < 400:                       # (the PC itself stood still for as long as the key was down: that says nothing)
            break
    ok("a job about a game: held from the first turn, and the keys reach it", st["sim"] < 3500 and 130 < st["x"] < 190, st)
    AT = __import__("importlib.util", fromlist=["x"])
    spec = AT.spec_from_file_location("games", f"{KIT}/tools/browser/games.py")
    games = AT.module_from_spec(spec)
    spec.loader.exec_module(games)
    ok("places in every way a model writes them", [games.place(345, 586), games.place([345, 586]), games.place("345, y>586"), games.place([1, 2, 3, 4]),
                                                   games.place(345)] == [(345, 586), (345, 586), (345, 586), (2, 3), None])
    ok("a minute of play at most", sum(m[2] for m in games.tidy([{"keys": "left", "seconds": 9}] * 30, 10)) <= 60)
finally:
    p.terminate()
    p.wait(10)
    kill_by(f"user-data-dir={prof}")
done()
