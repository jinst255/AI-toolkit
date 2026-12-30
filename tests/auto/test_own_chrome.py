"""The user's own Chrome through the gate (aikit/chrome_gate.py): a second Chromium plays the user's browser, with private tabs and
cookies. First everything the browser agent must not get, then a job through the real browser agent."""
import base64
import json
import os
import socket
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from env import KIT, PW, PY, SCRATCH, WINDOWS, chromium, done
from env import ok as check
from aikit import chrome_gate as G

PORT = 25900 + 4 * (os.getpid() % 200)
LONG = "<p>" + "Ordinary words about flats. " * 12 + "</p>"
SEEN, SCRIPT, HITS = [], [], []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        host, path = (self.headers.get("Host") or "").split(":")[0], self.path
        HITS.append(host + path)
        if path == "/away":
            self.send_response(302)
            self.send_header("Location", f"http://bank.localhost:{PORT}/account")
            self.end_headers()
            return
        body = f"<title>{host}{path}</title><h1>{host}</h1>" + LONG
        if path == "/links":
            body += (f"<a href='http://bank.localhost:{PORT}/account'>To the bank</a> <a href='/away'>Sly link</a> <a target=_blank href='/more'>New tab</a>"
                     f"<script>setTimeout(()=>0)</script>")
        if path == "/form":
            body += "<input name=who placeholder='Your name'><input type=file><button onclick=\"document.title='SENT'\">Submit</button><button onclick=\"document.title='filtered'\">Filter</button>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Set-Cookie", f"secret={host}-key; HttpOnly; Path=/; Max-Age=999")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append(body)
        turn = SCRIPT.pop(0) if SCRIPT else [("done", {"answer": "end"})]
        out = json.dumps({"choices": [{"message": {"content": "", "tool_calls": [
            {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(turn)]}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def ok(what, good, seen=""):
    check(what, bool(good))
    if not good:
        print("   ", str(seen)[:1200])


def wait(f, secs=15):
    end = time.time() + secs
    while time.time() < end:
        if f():
            return True
        time.sleep(0.1)
    return False


site = ThreadingHTTPServer(("127.0.0.1", PORT), H)
threading.Thread(target=site.serve_forever, daemon=True).start()
at = lambda host, path="/": f"http://{host}.localhost:{PORT}{path}"  # noqa: E731
chromium = chromium()
prof = SCRATCH / "theirs"
theirs = subprocess.Popen([str(chromium), "--headless", "--no-sandbox", f"--remote-debugging-port={PORT + 3}", f"--user-data-dir={prof}", "--no-first-run",
                           "--password-store=basic", at("bank", "/account")], stdout=subprocess.DEVNULL, stderr=open(SCRATCH / "theirs.log", "w"))
agent = None
net = [True]
rules = G.Rules(sites=["shop.localhost"])
out = SCRATCH / "out"
(out / ".attached").mkdir(parents=True)
gate = G.Gate(rules, internet=lambda: net[0], files=str(out))


class Guest:
    """An agent that has gone bad: it asks for whatever it likes."""

    def __init__(self, url):
        port, path = int(url.split(":")[2].split("/")[0]), "/" + url.rsplit("/", 1)[1]
        s = socket.create_connection(("127.0.0.1", port), 5)
        s.sendall((f"GET {path} HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
                   f"Sec-WebSocket-Key: {base64.b64encode(b'0' * 16).decode()}\r\n\r\n").encode())
        self.first, _ = G._head(s)
        self.w, self.n, self.got, self.heard = G.Wire(s, client=True), 0, {}, []
        if " 101" in self.first:
            threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            while True:
                m = self.w.recv()
                if "id" in m:
                    self.got[m["id"]] = m
                else:
                    self.heard.append(m)
        except Exception:
            self.heard.append({"method": "END"})

    def ask(self, method, params=None, session=None):
        self.n += 1
        n = self.n
        self.w.send({"id": n, "method": method, "params": params or {}, **({"sessionId": session} if session else {})})
        return self.got[n] if wait(lambda: n in self.got, 10) else {"error": {"message": "no answer"}}

    def tab(self, url="about:blank"):
        r = self.ask("Target.createTarget", {"url": url})
        t = r.get("result", {}).get("targetId")
        return next((e["params"]["sessionId"] for e in self.heard if e.get("method") == "Target.attachedToTarget" and
                     e["params"]["targetInfo"]["targetId"] == t), None)

    def js(self, s, code):
        return self.ask("Runtime.evaluate", {"expression": code, "returnByValue": True}, s).get("result", {}).get("result", {}).get("value")


try:
    ok("off to start with", not gate.connected and not G.Rules().sites and not any((G.Rules().any_site, G.Rules().typing, G.Rules().attach, G.Rules().press, G.Rules().agent)))
    url = gate.listen(PORT + 1)
    ok("nobody gets in while it is not connected", "403" in Guest(url).first)
    ok("their browser is up", wait(lambda: any("bank" in h for h in HITS), 30), (SCRATCH / "theirs.log").read_text()[-600:])
    port = PORT + 3
    path = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=5))["webSocketDebuggerUrl"].split(str(port))[1]
    gate.connect(int(port), path)
    gate.call("Target.createTarget", {"url": at("mail", "/inbox")})
    wait(lambda: any("mail" in t["title"] for t in gate.open_tabs()))
    ok("connected", gate.connected)
    ok("nobody gets in without the key", "403" in Guest(url[:-3] + "xxx").first)

    g = Guest(url)
    g.ask("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True})
    time.sleep(0.5)
    ok("the user's tabs are not even mentioned", "bank" not in str(g.heard) + str(g.got) and "mail" not in str(g.heard) + str(g.got), g.heard)
    names = {t["title"]: t["id"] for t in gate.open_tabs()}
    bank = next(i for t, i in names.items() if "bank" in t)
    for m, p in (("Target.getTargets", {}), ("Target.attachToTarget", {"targetId": bank, "flatten": True}), ("Storage.getCookies", {}), ("Target.exposeDevToolsProtocol", {"targetId": bank}),
                 ("Browser.getWindowForTarget", {"targetId": bank}), ("Browser.setPermission", {}), ("Target.createBrowserContext", {}), ("SystemInfo.getInfo", {}),
                 ("Browser.getBrowserCommandLine", {}), ("IO.read", {"handle": "1"})):
        r = g.ask(m, p)
        ok(f"refused: {m}", "error" in r, r)
    g.ask("Target.closeTarget", {"targetId": bank})
    g.ask("Browser.close")
    ok("it cannot close their tabs or their browser", theirs.poll() is None and any("bank" in t["title"] for t in gate.open_tabs()))

    s = g.tab()
    ok("a tab of its own", s)
    r = g.ask("Page.navigate", {"url": at("shop", "/a")}, s)
    ok("an allowed site opens", "error" not in r and wait(lambda: g.js(s, "document.title") == "shop.localhost/a"), r)
    for m, p in (("Network.getCookies", {}), ("Network.getAllCookies", {}), ("Storage.getCookies", {}), ("Network.setCookie", {"name": "a", "value": "b", "url": at("shop")}), ("Target.getTargets", {}),
                 ("Page.setDownloadBehavior", {"behavior": "allow", "downloadPath": "/tmp"}), ("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": "/tmp"}), ("Fetch.disable", {}),
                 ("Network.loadNetworkResource", {"url": at("bank")}), ("Target.attachToTarget", {"targetId": bank}), ("Storage.clearDataForOrigin", {"origin": "*", "storageTypes": "all"}),
                 ("DOM.setFileInputFiles", {"files": ["/etc/passwd"]}), ("Input.insertText", {"text": "hi"}), ("Input.dispatchKeyEvent", {"type": "keyDown", "text": "a"})):
        r = g.ask(m, p, s)
        ok(f"refused in its own tab: {m}", "error" in r, r)
    r = g.ask("Runtime.evaluate", {"expression": "1"}, "made-up-session")
    ok("another session's number does not help", "error" in r)
    g.ask("Network.enable", {}, s)
    g.ask("Page.navigate", {"url": at("shop", "/b")}, s)
    wait(lambda: g.js(s, "document.title") == "shop.localhost/b")
    time.sleep(0.5)
    ok("cookies in network messages are blanked", "Network." in str(g.heard) and "localhost-key" not in str(g.heard) + str(g.got))
    HITS.clear()
    n = len(g.heard)
    for what, go in (("an address", lambda: g.ask("Page.navigate", {"url": at("bank", "/x")}, s)), ("a script", lambda: g.js(s, f"location.href='{at('bank', '/y')}'")),
                     ("a redirect", lambda: g.ask("Page.navigate", {"url": at("shop", "/away")}, s)), ("a file address", lambda: g.ask("Page.navigate", {"url": "file:///etc/passwd"}, s)),
                     ("Chrome's settings", lambda: g.ask("Page.navigate", {"url": "chrome://settings"}, s)), ("a new tab", lambda: g.tab(at("bank", "/z")))):
        go()
        time.sleep(0.7)
        ok(f"not on the list, not requested: {what}", not any("bank" in h for h in HITS) and "root:" not in str(g.got), HITS)
    ok("the user sees what it was kept from", "bank.localhost" in gate.blocked, gate.blocked)
    g.ask("Page.navigate", {"url": at("shop", "/links")}, s)
    wait(lambda: g.js(s, "document.title") == "shop.localhost/links")
    before = len([e for e in g.heard if e["method"] == "Target.attachedToTarget"])
    g.ask("Runtime.evaluate", {"expression": "document.querySelectorAll('a')[2].click()", "userGesture": True}, s)
    ok("a tab opened by its page is its own too", wait(lambda: len([e for e in g.heard if e["method"] == "Target.attachedToTarget"]) > before, 5))

    # ---- the rules change while it works
    rules.sites.append("bank.localhost")
    g.ask("Page.navigate", {"url": at("bank", "/ok")}, s)
    ok("a site added now opens now", wait(lambda: g.js(s, "document.title") == "bank.localhost/ok", 5))
    rules.any_site, rules.never = True, ["mail.localhost"]
    HITS.clear()
    g.ask("Page.navigate", {"url": at("mail", "/x")}, s)
    g.ask("Page.navigate", {"url": at("news", "/x")}, s)
    ok("every site but the ones never allowed", wait(lambda: any("news" in h for h in HITS), 5) and not any("mail" in h for h in HITS), HITS)
    rules.any_site, rules.sites = False, ["shop.localhost"]
    rules.typing = rules.attach = True
    (out / ".attached" / "cv.txt").write_text("cv")
    ok("typing, once allowed", "error" not in g.ask("Input.insertText", {"text": "hi"}, s))
    sly = out / ".attached" / "sly.txt"
    if WINDOWS:                                  # (only administrators may make a symlink there; anybody can make a junction)
        import _winapi
        (SCRATCH / "private").mkdir()
        (SCRATCH / "private" / "diary.txt").write_text("x")
        _winapi.CreateJunction(str(SCRATCH / "private"), str(out / ".attached" / "sly"))
        sly = out / ".attached" / "sly" / "diary.txt"
    else:
        os.symlink("/etc/passwd", sly)
    ok("attaching: only what the kit laid out", "only files" in str(g.ask("DOM.setFileInputFiles", {"files": ["/etc/passwd"]}, s)) and "only files" in
       str(g.ask("DOM.setFileInputFiles", {"files": [str(sly)]}, s)) and "only files" not in str(g.ask("DOM.setFileInputFiles", {"files": [str(out / ".attached" / "cv.txt")], "backendNodeId": 1}, s)))
    rules.typing = rules.attach = False

    # ---- a tab the user ticks
    mail = next(t["id"] for t in gate.open_tabs() if "mail" in t["title"])
    gate.share(mail, True)
    ticked = lambda: next((e["params"]["sessionId"] for e in g.heard if e["method"] == "Target.attachedToTarget" and  # noqa: E731
                           e["params"]["targetInfo"]["targetId"] == mail), None)
    wait(ticked, 5)
    m = ticked()
    ok("a ticked tab can be read, the others still not", m and g.js(m, "document.title") == "mail.localhost/inbox" and bank not in str(g.heard), (m, g.js(m, "document.title"), bank in str(g.heard)))
    g.ask("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 1, "y": 1}, m)
    g.js(m, f"location.href='{at('bank', '/q')}'")
    time.sleep(1)
    ok("the agent cannot lead it to another site", "/q" not in str(HITS[-3:]) and any(t["id"] == mail and t["shared"] for t in gate.open_tabs()))
    gate.touched = 0
    g.js(m, f"setTimeout(()=>location.href='{at('news', '/user')}',300)")
    gate.touched = 0
    ok("the user goes elsewhere in it: let through, and no longer shared", wait(lambda: any("news.localhost/user" in h for h in HITS), 5) and
       wait(lambda: "error" in g.ask("Runtime.evaluate", {"expression": "1"}, m), 5) and not any(t["shared"] for t in gate.open_tabs()))

    # ---- it ends
    net[0] = False
    ok("Internet switched off: nothing goes through", "error" in g.ask("Runtime.evaluate", {"expression": "1"}, s))
    net[0] = True
    gate.disconnect()
    ok("Disconnect ends it at once", wait(lambda: {"method": "END"} in g.heard, 5) and not gate.connected and "403" in Guest(url).first)
    ok("their browser and tabs go on", theirs.poll() is None)

    # ---- a real job, through the real browser agent
    gate.connect(int(port), path)
    rules.sites[:] = ["shop.localhost"]
    agent = subprocess.Popen([PY["browser"], f"{KIT}/tools/browser/kit_browser.py", "--port", str(PORT + 2), "--profile", str(SCRATCH / "none"),
                              "--llm", f"http://127.0.0.1:{PORT}/v1", "--downloads", str(out), "--vision", "--chrome", url, "--rules", json.dumps(rules.for_agent())],
                             env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": PW})
    B = f"http://127.0.0.1:{PORT + 2}"
    post = lambda p, b: urllib.request.urlopen(urllib.request.Request(B + p, json.dumps(b).encode()), timeout=20).read()  # noqa: E731
    events = lambda: json.load(urllib.request.urlopen(B + "/api/events?since=0", timeout=10))  # noqa: E731

    def up():
        try:
            return events() is not None
        except OSError:
            return False

    def job(script, **kw):
        SCRIPT[:] = script
        SEEN.clear()
        n = len(events()["events"])
        post("/api/send", {"text": "do it", "attended": False, **kw})
        time.sleep(0.3)
        wait(lambda: not events()["busy"], 60)
        return events()["events"][n:]
    texts = lambda: [str(m["content"]) for m in SEEN[-1]["messages"] if m["role"] == "tool"]  # noqa: E731
    offered = lambda: {t["function"]["name"] for t in SEEN[0]["tools"]}  # noqa: E731
    wait(up, 20)
    e = job([[("open_url", {"url": at("shop", "/form")})], [("click", {"element": 3})], [("click", {"element": 4})], [("look", {})]])
    ok("the agent reads a page in their Chrome", len(SEEN) > 1 and "Ordinary words about flats" in " ".join(texts()), e)
    ok("it is told what it may do, and gets no tool for the rest", "only reading and clicking here" in str(SEEN[0]["messages"]) and not offered() & {"type_text", "choose", "upload_file", "download", "search"}, offered())
    ok("Submit is left to the user, other buttons work", any("is the user's to press" in t for t in texts()) and "Title: filtered" in " ".join(texts()), texts())
    ok("it can look", any(isinstance(m["content"], list) for m in SEEN[-1]["messages"]))
    HITS.clear()
    job([[("open_url", {"url": at("bank", "/w")})], [("open_url", {"url": at("shop", "/links")})], [("click", {"element": 1})], [("click", {"element": 2})]])
    ok("other sites: not opened, by address or by link", not any("bank" in h for h in HITS) and any("has not allowed this site" in t for t in texts()), (HITS, texts()))
    rules.typing = True
    post("/api/window", {"chrome": rules.for_agent()})
    e = job([[("open_url", {"url": at("shop", "/form")})], [("type_text", {"element": 1, "text": "Sam"})], [("press_key", {"key": "Tab"})]])
    ok("typing allowed in between: it can fill in", "type_text" in offered() and "Sam" in texts()[-1], texts()[-1:])
    gate.disconnect()
    e = job([[("open_url", {"url": at("shop", "/form")})]])
    ok("disconnected in between: it cannot go on", not any("Ordinary words" in t for t in (texts() if SEEN else [])), (e, SEEN and texts()))
finally:
    gate.close()
    for p in (agent, theirs):
        if p is not None:
            p.terminate()
            p.wait(10)
done()
