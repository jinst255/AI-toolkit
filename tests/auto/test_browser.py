"""The browser agent with a stand-in model and a little local shop (no internet)."""

import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from env import KIT, SCRATCH, done, ok as check

PORT = 29100 + 2 * (os.getpid() % 400)
KIT = str(KIT)
PG = {
    "/": "<title>Home</title><nav>"
    + "".join(f"<a href=/m{i}>Menu {i}</a> " for i in range(60))
    + "</nav><main><h1>Shop</h1><a href=/list>All the products</a><form><input name=a placeholder='First'><input name=b placeholder='Second'><button type=button onclick=\"document.title=a.value+'+'+b.value\">Go now</button></form></main><script>const a=document.querySelector('[name=a]'),b=document.querySelector('[name=b]')</script>",
    "/stars": "<title>Stars</title><div><h1>Red kettle</h1><p class='star-rating Two'><i></i></p><p>A kettle.</p></div><h2>More</h2>" + "".join(
        f"<article><p class='star-rating {w}'><i></i></p><h3><a href='/k{i}'>Kettle number {i} in steel</a></h3><p>${i}9.99</p></article>" for i, w in enumerate(("One", "Four", "Five", "Three"), 1)),
    "/shelf": "<title>Shelf</title><div><h1>All kettles</h1>" + "".join(f"<p class='star-rating {w}'>x</p>" for w in ("One", "Four")) + "</div>",
    "/list": "<title>List</title><main>"
    + "".join(
        f"<div class=c><a href='/p{i}?utm_source=x'><h3>Product number {i} long name</h3></a><div>In stock</div><b>$</b><span><strong>{100 - i}</strong><sup>.99</sup></span></div>"
        for i in range(1, 9)
    )
    + "<div id=ck style='position:fixed;bottom:0'>We use cookies <button onclick=\"this.parentNode.remove();window.no=1\">Reject all</button><button>Accept all</button></div></main>",
    "/big": "<title>Big</title><main>"
    + "".join(
        f"<div style='height:60px'><a href='/t{i}'>Thing number {i} is here</a> <b>${100 - i}</b></div>" for i in range(1, 91)
    )
    + "</main>",
    "/spec": "<title>Spec</title><main><table><tr><th rowspan=2>Model</th><th colspan=2>Clock</th><th rowspan=2>TDP[i]</th></tr><tr><th>Base</th><th>Boost</th></tr><tr><td>GTX 1070</td><td>1607</td><td>1733</td><td rowspan=2>180</td></tr><tr><td>GTX 1070</td><td>1506</td><td>1683</td></tr></table></main>",
    "/wall": "<title>Hold on</title><body>Verify you are human. Security check</body>",
    "/popup": "<title>Popup</title><main><a href=/p1>The first product</a></main><div id=m style='position:fixed;inset:0;"
    "background:#0008'><div role=dialog style='background:#fff;margin:9em'>Join to see more <button>Join now</button><button "
    "aria-label='Dismiss' onclick='m.remove()'>x</button></div></div>",
    "/links": "<title>Links</title><main><a href='/p2?trackingId=abc&refId=9&position=3'>A followed link</a><a href='/p3?key=" + "k" * 300
    + "'>A very long link</a></main>",
    "/stuck": "<title>Stuck</title><main><a href=/p1>The first product</a></main><div style='position:fixed;inset:0'>Members only</div>",
    "/buy": "<title>Buy</title><button onclick=\"document.title='BOUGHT'\">Place order</button><input type=password>",
}


class H(BaseHTTPRequestHandler):
    def log_message(s, *a):
        pass

    def do_GET(s):
        b = PG.get(s.path.split("?")[0], "<title>x</title>plain page text").encode()
        s.send_response(403 if s.path.startswith("/shut") else 200)
        s.send_header("Content-Type", "text/html")
        s.end_headers()
        s.wfile.write(b)

    def do_POST(s):
        body = json.loads(s.rfile.read(int(s.headers["Content-Length"])))
        SEEN.append(body["messages"])
        turn = SCRIPT.pop(0) if SCRIPT else [("done", {"answer": "end"})]
        turn = turn(str(body["messages"][-1]["content"])) if callable(turn) else turn
        out = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
                                for i, (n, a) in enumerate(turn)
                            ],
                        }
                    }
                ]
            }
        ).encode()
        s.send_response(200)
        s.send_header("Content-Length", str(len(out)))
        s.end_headers()
        s.wfile.write(out)


SEEN = []
SCRIPT = []
site = ThreadingHTTPServer(("127.0.0.1", PORT), H)
threading.Thread(target=site.serve_forever, daemon=True).start()
W = f"http://127.0.0.1:{PORT}"
B = f"http://127.0.0.1:{PORT + 1}"
prof = str(SCRATCH / "prof")
os.mkdir(prof)
p = subprocess.Popen(
    [
        KIT + "/envs/browser/bin/python",
        KIT + "/tools/browser/kit_browser.py",
        "--port",
        str(PORT + 1),
        "--profile",
        prof,
        "--llm",
        W + "/v1",
        "--downloads",
        prof + "/dl",
        "--fake-window",
    ],
    env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": KIT + "/envs/ms-playwright"},
)


def post(x, b={}):
    return urllib.request.urlopen(urllib.request.Request(B + x, json.dumps(b).encode()), timeout=20).read()


def ev():
    return json.load(urllib.request.urlopen(B + "/api/events?since=0", timeout=20))


def job(script, attended=True, answers=(), text="do it"):
    SCRIPT[:] = script
    SEEN.clear()
    post("/api/new")
    post("/api/send", {"text": text, "mode": "act", "attended": attended})
    answers = list(answers)
    t = time.time()
    while time.time() - t < 40:
        time.sleep(0.2)
        e = ev()
        if e["waiting"] and answers:
            post("/api/answer", {"text": answers.pop(0)})
            time.sleep(0.5)
        if not e["busy"]:
            return e["events"]
    return ev()["events"]


def ok(n, c, x=""):
    if not check(n, c):
        print(x)


def last():
    return str(SEEN[-1][-1]["content"])


try:
    for _ in range(80):
        try:
            ev()
            break
        except Exception:
            time.sleep(0.25)
    time.sleep(2)
    job([[("open_url", {"url": W + "/"})]])
    v = last()
    ok(
        "main part first, menus few and last",
        '[1] link "All the products"' in v and v.count('"Menu') <= 14 and v.index("Menus:") > v.index("All the products"),
        v[:900],
    )
    job(
        [
            [("open_url", {"url": W + "/"})],
            [
                ("type_text", {"element": 2, "text": "one"}),
                ("type_text", {"element": 3, "text": "two"}),
                ("click", {"element": 4, "found": "filled both"}),
            ],
        ]
    )
    v = last()
    ok("three actions in one turn", "Title: one+two" in v, v[:500])
    ok("note is kept and shown", "- filled both" in v)
    job(
        [
            [("open_url", {"url": W + "/list", "found": "start"})],
            [("open_url", {"url": W + "/p1", "found": "P8 is $92.99 at " + W + "/p8"})],
            [("scroll", {"direction": "down"})],
        ]
    )
    lst = next(str(m["content"]) for m in SEEN[1][::-1] if m["role"] == "tool")
    v = last()
    ok(
        "items: split price, clean address",
        "Product number 8 long name | 92 .99" in lst.replace("$", "") or "$92.99" in lst or "92.99" in lst,
        lst[:900],
    )
    ok("tracking removed", "/p1" in lst and "utm_source" not in lst)
    ok("cookie pop-up rejected", "We use cookies" not in lst)
    ok(
        "note survives leaving the page",
        "P8 is $92.99" in str(SEEN[-1]),
    )
    e = job([[("open_url", {"url": W + "/wall"})]], attended=False)
    ok(
        "robot check, nobody there: told to leave",
        "ROBOT CHECK" in last() and "Could not read (robot check): 127.0.0.1" in e[-1]["text"],
        last()[:300],
    )
    ok("... and no question", not any(x["kind"] == "question" for x in e))
    e = job([[("open_url", {"url": W + "/wall"})]], attended=True, answers=["Use another site"])
    ok("robot check, somebody there: asks", any(x["kind"] == "question" and "person" in x["text"] for x in e))
    codes = []
    for head in ({"Origin": "https://evil.example"}, {"Host": "evil.example"}, {"Sec-Fetch-Site": "cross-site"}, {}):
        try:
            codes.append(urllib.request.urlopen(urllib.request.Request(B + "/api/new", b"{}", head), timeout=10).status)
        except urllib.error.HTTPError as x:
            codes.append(x.code)
    ok("web pages cannot give it orders", codes == [403, 403, 403, 200], codes)
    e = job([[("open_url", {"url": W + "/buy"})], [("click", {"element": 1})]], answers=["Don't"])
    ok("buying asks first, Don't stops it", "BOUGHT" not in last() and any(x["kind"] == "question" for x in e))
    e = job(
        [[("open_url", {"url": W + "/buy"})], [("type_text", {"element": 2, "text": "x"}), ("click", {"element": 1})]],
        attended=False,
        answers=["Don't"],
    )
    ok("password box refused, rest of the turn skipped", "Skipped" in last() and "BOUGHT" not in last(), last()[:300])
    e = job([[("open_url", {"url": W + "/"})], [("click", {"element": 1}), ("click", {"element": 2})]])
    ok("page changed: old numbers not used", "Skipped: the page changed" in last(), last()[:300])
    e = job([[("open_url", {"url": W + "/p1"}), ("open_url", {"url": W + "/spec"}), ("open_url", {"url": W + "/list"})]])
    seen = [str(m["content"]) for m in SEEN[-1] if m["role"] == "tool"]
    ok("three pages opened in one turn: all three are shown", len(seen) == 3 and "plain page text" in seen[0] and "GTX 1070" in seen[1] and "Product number 8" in seen[2], seen)
    e = job([[("find_text", {"text": "zz"})]] * 3)
    ok("told off for repeating", "exactly this 3 times" in last(), last()[:300])
    e = job([[("open_url", {"url": W + "/p1"}), ("done", {"answer": "early"})]])
    ok("done before seeing the page: shown it first", "Not done yet" in last() and "plain page text" in last(), last()[:300])
    e = job([[("open_url", {"url": W + "/p1"})], [("find_text", {"text": "plain"}), ("done", {"answer": "fin"})]])
    ok("done after an action in one turn", any(x["kind"] == "answer" and "fin" in x["text"] for x in e))
    e = job(
        [
            [("open_url", {"url": W + "/list", "found": ""})],
            [("open_url", {"url": W + "/p3", "found": ""})],
            [("done", {"answer": "Best: " + W + "/p8 $92.99, also " + W + "/made-up_1 for $3.21"})],
            [("done", {"answer": "Best: " + W + "/p8 $92.99"})],
        ]
    )
    v = last()
    ok(
        "made-up address and price sent back",
        "Not accepted yet" in v and "made-up_1" in v and "$3.21" in v and "/p8," not in v.split("Copy")[0],
        v[:400],
    )
    ok("corrected answer accepted, unmarked", "Best" in e[-1]["text"] and "Not checked" not in e[-1]["text"], e[-1]["text"])
    ok(
        "pages seen listed with lowest prices",
        "Pages you have seen" in v and "8 items, lowest prices: Product number 8 long name" in v,
        v[:900],
    )
    job([[("open_url", {"url": W + "/stars", "found": ""})], [("done", {"answer": "Two stars."})]])
    v = last()
    ok("stars that are only drawn are read: the page's own and each item's", "Red kettle: 2 of 5 stars" in v and "Kettle number 2 in steel | $29.99 | 4 of 5 stars" in v, v[:900])
    job([[("open_url", {"url": W + "/shelf", "found": ""})], [("done", {"answer": "Kettles."})]])
    ok("a page with the ratings of several things gets none itself", "All kettles" in last() and "of 5 stars" not in last(), last()[:500])
    e = job([[("open_url", {"url": W + "/list", "found": ""})], [("done", {"answer": "Both: $99.99 + $98.99 = $199.98"})],
             [("calculate", {"expression": "99.99 + 98.99"})], [("done", {"answer": "Both: $99.99 + $98.99 = $198.98, so $198.98"})]])
    ok("a wrong sum is sent back, the right one is no made-up price", any("should be 198.98" in str(m["content"]) for m in SEEN[-1]) and
       "Both: $99.99 + $98.99 = $198.98" in e[-1]["text"] and "Not checked" not in e[-1]["text"], e[-1]["text"])
    e = job(
        [
            [("open_url", {"url": W + "/list", "found": ""})],
            [("open_url", {"url": W + "/p3", "found": ""})],
            [("open_url", {"url": W + "/list", "found": ""})],
        ]
    )
    ok("opening a page again: told so", "exactly this 2 times" in last())
    e = job([[("open_url", {"url": W + "/big", "found": ""})], [("press_key", {"key": "End"})]])
    v = str([m["content"] for m in SEEN[1] if m["role"] == "tool"][-1])
    ok(
        "long list: lowest of all, and the rest after scrolling",
        "Lowest prices of all 90" in v
        and "Thing number 90 is here $10" in v
        and "50 more further down" in v
        and "Thing number 90 is here | $10" in last(),
        v[-900:],
    )
    job([[("open_url", {"url": W + "/spec"})], [("find_text", {"text": "GTX 1070"})]])
    ok(
        "table row with its column names",
        "Model: GTX 1070 | Clock / Base: 1506 | Clock / Boost: 1683 | TDP: 180" in last(),
        last()[:400],
    )
    job(
        [
            [("open_url", {"url": W + "/big"})],
            [("scroll", {"direction": "down"})],
            [("scroll", {"direction": "down", "found": "Need to look for more"})],
        ]
    )
    ok(
        "long list read in 3 views; highest shown",
        "Thing number 90 is here | $10" in last() and "highest: Thing number 1 is here $99" in last(),
        last()[:600],
    )
    ok("a plan is not a note", "Need to look" not in last())
    job([[("open_url", {"url": W + "/list"})], [("open_url", {"url": W + "/p1", "found": "List page: prices and details."})]])
    ok("a note that only names the page: asked for the facts", "only says what the page is about" in last(), last()[:300])
    job([[("open_url", {"url": W + "/list"})], [("open_url", {"url": W + "/p1", "found": "List page: P8 costs $92.99"})]])
    ok("... and a note with facts is not", "only says what" not in last() and "P8 costs" in last(), last()[:300])
    job([[("open_url", {"url": W + "/list"})], [("open_url", {"url": W + "/p1", "found": '{"query": "cheap products"}'})]])
    ok("a note that is only the search: not kept, asked for the facts", "only says what the page is about" in last() and '"query"' not in last(), last()[:300])
    job([[("open_url", {"url": W + "/list"})], [("open_url", {"url": W + "/p1", "found": {"name": "P8", "price": "$92.99", "query": "x"}})]])
    ok("a note written as data is kept as words", "name: P8; price: $92.99" in last(), last()[:300])
    e = job([[("open_url", {"url": W + "/wall"})], [("open_url", {"url": W + "/list"})]], attended=False)
    ok("robot check: no other way in", "Not opened" in last(), last()[:200])
    shut = [("open_url", {"url": W + "/shut?a=1"})]
    e = job([shut, [("find", {"text": "sorry"})], [("open_url", {"url": W + "/shut?a=2"})], [("open_url", {"url": W + "/list"})]], attended=False)
    ok("a site that only says forbidden: named, and left after the second time", "REFUSES THIS BROWSER, code 403" in str(SEEN[1][-1]) and
       "Not opened" in last() and "refused this browser 2 times" in last() and "(the site refuses this browser): 127.0.0.1" in e[-1]["text"], last()[:300])
    e = job([[("open_url", {"url": W + "/list"})]], attended=False)
    ok("... for that job only", "Not opened" not in last() and "refuses" not in e[-1]["text"])
    click = lambda v: [("click", {"element": int(next(x for x in v.splitlines() if "first product" in x)[1:].split("]")[0])})]  # noqa: E731
    long = lambda v: [("open_url", {"url": W + next(x for x in v.splitlines() if "very long" in x).split("-> ")[1]})]  # noqa: E731
    job([[("open_url", {"url": W + "/links"})], long])
    seen = str(SEEN[1][-1]["content"])
    ok("a link without its tracking parts", '"A followed link" -> /p2\n' in seen, seen[-700:])
    ok("a long address: shown as cut, and opened whole", "click it instead" in seen and "k" * 300 in last(), last()[:300])
    t0 = time.time()
    job([[("open_url", {"url": W + "/popup"})], click])
    ok("a pop-up over the link is closed with its own button", "A new page opened" in last() and time.time() - t0 < 25, last()[:300])
    job([[("open_url", {"url": W + "/stuck"})], click])
    ok("... and when it has none, the model hears what is in the way", "Members only" in last() and "covered" in last(), last()[:300])
    ids_ok = all(
        len([c for c in m.get("tool_calls", [])])
        == sum(1 for n in SEEN[-1][i + 1 : i + 1 + len(m["tool_calls"])] if n["role"] == "tool")
        for i, m in enumerate(SEEN[-1])
        if m.get("tool_calls")
    )
    ok("every call has its result", ids_ok)
    code = """import sys, json, argparse; sys.path.insert(0, sys.argv[1]); import kit_browser as k
k.ARGS = argparse.Namespace(memory=8000)
class B:
    def say_notes(self): return "Your notes: N"
call = lambda i: {"role": "assistant", "content": "", "tool_calls": [{"id": i}]}
view = lambda i: {"role": "tool", "tool_call_id": i, "content": f"Opened {i}.\\nPage: http://a/{i}\\n\\nElements:\\n" + "x" * 3000}
h = [{"role": "system", "content": "s"}, {"role": "user", "content": "the job"}]
out = []
for i in range(400):
    h += [call(i), view(i)]; k.shrink(h, B()); out.append((sum("xxxx" in m["content"] for m in h), sum(len(m["content"]) for m in h), h[-1]["content"][-30:]))
ids = [m["tool_calls"][0]["id"] for m in h if m["role"] == "assistant"]; res = [m["tool_call_id"] for m in h if m["role"] == "tool"]
print(json.dumps([out, h[1]["content"], ids == res]))"""
    r = subprocess.run([KIT + "/envs/browser/bin/python", "-c", code, KIT + "/tools/browser"], capture_output=True, text=True)
    out, first, paired = json.loads(r.stdout) if r.stdout else (print(r.stderr[-500:]), "", False)
    ok("earlier pages stay in sight while they fit", out[1][0] == 2 and min(o[0] for o in out) == 1 and max(o[0] for o in out) <= 3)
    ok("400 steps fit in a small memory", max(o[1] for o in out) < 8000 * 3.2 * 0.75 and paired)
    ok("... and the job, and the notes when something was dropped, are still there", first.startswith("the job") and "Earlier steps" in first and
       any("Your notes: N" in o[2] for o in out))
    code = """import sys, json, argparse, threading; sys.path.insert(0, sys.argv[1]); import kit_browser as k
from http.server import BaseHTTPRequestHandler, HTTPServer
sizes, ROOM = [], [int(sys.argv[2])]
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        n = len(json.dumps(json.loads(self.rfile.read(int(self.headers["Content-Length"])))["messages"])); sizes.append(n)
        fits = n < ROOM[0]
        d = json.dumps({"choices": [{"message": {"content": "hello"}}]} if fits else {"error": {"message": "request exceeds the context window"}}).encode()
        self.send_response(200 if fits else 400); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
s = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
k.ARGS = argparse.Namespace(memory=8000, llm=f"http://127.0.0.1:{s.server_address[1]}", vision=False, accounts=False, chrome="")
class B:
    attended, files, hands = True, [], False
    def say_notes(self): return "Your notes: N"
    def wait_for(self, f, t):
        import time
        while not f(): time.sleep(0.01)
rows = json.dumps({"table": "t", "rows": [{"a": "y" * 50}] * 30})
h = k.S.history = [{"role": "system", "content": "s"}, {"role": "user", "content": "the job"}]
for i in range(20):
    h += [{"role": "assistant", "content": "", "tool_calls": [{"id": i, "function": {"name": "save_rows", "arguments": rows}}]},
          {"role": "tool", "tool_call_id": i, "content": "saved " + "x" * 2000}]
try: got = k.next_turn(B())["content"]
except k.TooLong as e: got = "too long: " + str(e)
print(json.dumps([got, sizes, h[1]["content"][:7]]))"""
    run = lambda room: json.loads(subprocess.run([KIT + "/envs/browser/bin/python", "-c", code, KIT + "/tools/browser", str(room)],  # noqa: E731
                                                 capture_output=True, text=True).stdout or "[0, [], 0]")
    got = run(10 ** 9)
    ok("rows it saved count as part of the talk", got[0] == "hello" and len(got[1]) == 1 and got[1][0] < 8000 * 3.2 * 0.8, got)
    got = run(got[1][0] - 1000)
    ok("a talk the model refuses as too long is cut shorter and sent again", got[0] == "hello" and len(got[1]) >= 2 and got[2] == "the job", got)
    got = run(10)
    ok("... and when nothing helps, the reason is told", "context window" in str(got[0]) and len(got[1]) == 3, got)
finally:
    p.terminate()
    p.wait(10)
    subprocess.run(["pkill", "-9", "-f", f"user-data-dir={prof}"])       # Chromium, when it outlives its helper
    shutil.rmtree(prof, ignore_errors=True)
done()
