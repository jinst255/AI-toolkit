"""My own Chrome in the real launcher window: connecting, the permissions, and a job in the real sandbox. A second Chromium plays the
user's Chrome; no internet, no model."""
import json
import os
import subprocess
import threading
import time
import urllib.request
from types import SimpleNamespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import window as V
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton
from env import KIT, SCRATCH, done
from env import ok as check
from aikit import PORTS, own_chrome, runtime

runtime.HOME = SCRATCH / "khome"
runtime.OUTPUTS = own_chrome.OUTPUTS = SCRATCH / "out"
runtime.OUTPUTS.mkdir()
TP = __import__("aikit.panels.tools", fromlist=["x"]).__dict__
TP["OUTPUTS"] = runtime.OUTPUTS
SCRIPT, SEEN, HITS = [], [], []


def ok(what, good, seen=""):
    check(what, bool(good))
    if not good:
        print("   ", str(seen)[:900])


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        HITS.append(self.headers.get("Host", "") + self.path)
        b = f"<title>{self.headers.get('Host')}{self.path}</title><h1>Flats</h1>".encode() + b"<p>Two rooms, 900 a month, near the park.</p>" * 9
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        turn = SCRIPT.pop(0) if SCRIPT else [("done", {"answer": "Two rooms for 900."})]
        d = json.dumps({"choices": [{"message": {"content": "", "tool_calls": [
            {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(turn)]}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)


site = ThreadingHTTPServer(("127.0.0.1", 0), H)
model = ThreadingHTTPServer(("127.0.0.1", PORTS["llm"]), H)
for s in (site, model):
    threading.Thread(target=s.serve_forever, daemon=True).start()
P = site.server_address[1]
chromium = sorted((KIT / "envs/ms-playwright").glob("chromium-*/chrome-linux*/chrome"))[-1]
prof, door = SCRATCH / "theirs", 24300 + os.getpid() % 600
theirs = subprocess.Popen([str(chromium), "--headless", "--no-sandbox", f"--remote-debugging-port={door}", f"--user-data-dir={prof}", "--password-store=basic",
                           f"http://bank.localhost:{P}/account"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
own_chrome.browsers = lambda: [("Google Chrome", prof)]
w = V.window()
rt = w.runtime
own = rt.own
own.file = SCRATCH / "own.json"
own.reset()
try:
    w.select_mode("browser")
    V.pump(0.3)
    b = w.panels["browser"]
    ok("off to start with, on both pages", "off" in b.chrome_b.text() and "off" in w.panels["chat"].chromeb.text() and not own.connected)
    b.chrome_b.click()
    d = b.chrome_b.dialog
    V.pump(0.3)
    ok("every permission starts off", not any(getattr(d, k).isChecked() for k in ("typing", "attach", "press", "agent")) and d.some.isChecked() and d.sites.toPlainText() == "" and
       d.how.isVisible() and not d.tabs_box.isVisible())
    if not own.possible:
        ok("without the full sandbox: not offered, and said why", not d.go.isEnabled() and "sandbox" in d.state.text())
        done()
        raise SystemExit
    d.go.click()
    ok("Internet blocked: said so", V.pump(5, lambda: d.worker is None) and "Internet permission" in d.state.text(), d.state.text())
    rt.switches.set("internet", True)
    d.go.click()
    ok("Chrome's switch off: told what to do", V.pump(5, lambda: d.worker is None) and "tick" in d.state.text(), d.state.text())
    path = None
    for _ in range(80):
        try:
            path = json.load(urllib.request.urlopen(f"http://127.0.0.1:{door}/json/version", timeout=2))["webSocketDebuggerUrl"].split(str(door))[1]
            break
        except OSError:
            time.sleep(0.2)
    (prof / "DevToolsActivePort").write_text(f"{door}\n{path}")
    d.go.click()
    ok("connected; the steps make room for the tabs", V.pump(10, lambda: own.connected and d.worker is None) and d.go.text() == "Disconnect" and not d.how.isVisible() and
       V.pump(5, lambda: d.tabs.count() == 1) and "bank" in d.tabs.item(0).text() and d.tabs.item(0).checkState() == Qt.Unchecked, d.state.text())
    ok("nothing allowed yet: said so", "cannot open anything yet" in d.state.text(), d.state.text())
    d.sites.setPlainText("https://www.flats.localhost/x\n")
    ok("a site counts as soon as it is typed", V.pump(2, lambda: own.rules.sites == ["flats.localhost"]) and "on · 1 site · read only" in b.chrome_b.text() and
       b.chrome_b.text() == w.panels["chat"].chromeb.text(), (own.rules, b.chrome_b.text()))
    d.typing.click()
    d.attach.click()
    ok("typing, then attaching", own.rules.typing and own.rules.attach)
    d.typing.click()
    V.pump(0.2)
    ok("without typing no attaching", not own.rules.attach and not d.attach.isChecked() and not d.attach.isEnabled())
    d.every.click()
    ok("every site but the ones named", own.rules.any_site and own.rules.may_open("https://a.org") and not own.rules.may_open("https://passwords.google.com"))
    d.some.click()

    # ---- a job, with the real sandbox around the browser agent
    b.ready = lambda action: True
    SCRIPT[:] = [[("open_url", {"url": f"http://flats.localhost:{P}/list"})], [("open_url", {"url": f"http://bank.localhost:{P}/x"})]]
    b.pending_text = "find a flat"
    b._go("find a flat")
    good = V.pump(75, lambda: b.worker is None)
    said = " | ".join(str(e["text"]) for e in b.events)
    ok("a Browse job uses the connected Chrome", good and "Using your own Chrome" in said and any("flats.localhost" in h and "/list" in h for h in HITS) and "Two rooms for 900" in said, said)
    ok("... in the real sandbox, within the list", "900 a month" in str(SEEN[-1]["messages"]) and not any("bank" in h and "/x" in h for h in HITS), HITS)
    cmd = " ".join(" ".join(open(f"/proc/{p}/cmdline").read().split("\0")) for p in [rt.procs["browser"].pid])
    ok("the key to the gate is in no command line", own.gate.token not in cmd)
    b.signed_in = False
    own.disconnect()
    ok("Disconnect: off everywhere, and the next job gets another browser", V.pump(5, lambda: "off" in b.chrome_b.text() and d.go.text() == "Connect") and not rt.browser_is(False, True) and
       not rt.browser_is(False))
    ok("their Chrome goes on", theirs.poll() is None)

    # ---- the Agent asks, once for each task
    T = __import__("aikit.agent.tools", fromlist=["x"])
    asked = []
    ctx = SimpleNamespace(rt=rt, task=SimpleNamespace(data={}), ask=lambda *a, **k: asked.append(a) or "Yes, for this task")

    def tried():
        try:
            T._my_chrome(ctx, "x")
            return ""
        except T.ToolError as e:
            return str(e)
    ok("the Agent, not connected: told that only the user can", "not connected" in tried() and not asked)
    own.connect()
    ok("the Agent asks once for a task, and says what it may open", tried() == "" and tried() == "" and len(asked) == 1 and "flats.localhost" in asked[0][0] and "only to read" in asked[0][0], asked)
    ctx.task.data["schedule"], ctx.chrome_yes = "daily", False
    ok("not for scheduled jobs", "scheduled" in tried())
    own.allow(agent=True)
    ok("... unless the user allowed it without asking", tried() == "" and len(asked) == 1)
    rt.switches.set("internet", False)
    ok("Internet switched off disconnects it", not own.connected)
    rt.switches.set("internet", True)
    own.connect()
    b.chrome_b.click()
    d = b.chrome_b.dialog
    own.allow(typing=True, press=True)
    [x for x in d.findChildren(QPushButton) if x.text() == "Everything off"][0].click()
    r = own.rules
    ok("Everything off is everything off", not own.connected and r.sites == [] and not (r.any_site or r.typing or r.attach or r.press or r.agent) and not d.typing.isChecked())
    own.allow(sites=["flats.localhost"], typing=True, agent=True)
    again = own_chrome.OwnChrome.__new__(own_chrome.OwnChrome)
    keep = own_chrome.KIT
    own_chrome.KIT = SCRATCH / "k"
    (SCRATCH / "k" / "home").mkdir(parents=True)
    (SCRATCH / "k" / "home" / "own-chrome.json").write_text(own.file.read_text())
    again.__init__(rt.switches, rt.sandboxes)
    own_chrome.KIT = keep
    ok("the next start: not connected, only the sites remembered", not again.connected and again.rules.sites == ["flats.localhost"] and not again.rules.typing and not again.rules.agent)
finally:
    rt.stop_all()
    theirs.terminate()
    theirs.wait(10)
done()
