"""Forms, quizzes, uploads, frames, long lists and the signed-in fence, on the practice pages in tests/pages, with a stand-in
model (no internet). It has seven parts, each with a browser of its own, that run side by side; an argument runs one."""

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from env import KIT, PW, PY, SCRATCH, SLOT, done, kill_by, ok, plat, wait_gone

PORT = 24200 + 3 * SLOT
W, B = f"http://127.0.0.1:{PORT}", f"http://127.0.0.1:{PORT + 1}"
SEEN, STEPS = [], []


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a):
        super().__init__(*a, directory=str(KIT / "tests/pages"))

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/login":                           # a site's sign-in: a cookie that lasts until the browser closes
            return self.words("Signed in.", "who=sam; Path=/; HttpOnly")
        if self.path == "/cards":
            return self.words(TABLE)
        if self.path == "/me":
            return self.words("Hello sam, here are your grades" if "who=sam" in (self.headers.get("Cookie") or "") else "Please sign in")
        if self.path == "/files/8812/download":             # (an address that does not say what the file is called)
            return self.words("%PDF-1.4 my essay", sends="attachment; filename*=UTF-8''my%20essay.pdf")
        super().do_GET()

    def words(self, text, cookie="", sends=""):
        body = f"<!doctype html><title>Site</title><main>{text}</main>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        if sends:
            self.send_header("Content-Disposition", sends)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append(body)
        turn = STEPS.pop(0) if STEPS else [("done", {"answer": "end"})]
        if callable(turn):                                  # picks its element numbers from what the page shows
            turn = turn(view())
        out = json.dumps({"choices": [{"message": {"content": "", "tool_calls": [
            {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
            for i, (n, a) in enumerate(turn)]}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def view():
    return str(SEEN[-1]["messages"][-1]["content"])


def n(v, words, after=""):
    """The number of the element whose line has these words (the first one after some other words)."""
    at = v.rindex("\n", 0, v.index(after)) if after else 0
    m = re.search(r"^\[(\d+)\] .*" + re.escape(words), v[at:], re.M)
    if not m:
        print(f"FAIL no element with {words!r} after {after!r} in:\n{v[:3000]}", flush=True)
        p.terminate()
        p.wait(10)
        os._exit(1)
    return int(m.group(1))


threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever, daemon=True).start()


def start(*extra):
    prof = SCRATCH / f"prof{len(extra)}"
    prof.mkdir(exist_ok=True)
    p = subprocess.Popen([PY["browser"], str(KIT / "tools/browser/kit_browser.py"), "--port", str(PORT + 1),
                          "--profile", str(prof), "--llm", W + "/v1", "--downloads", str(SCRATCH / "dl"), "--headless", "--vision",
                          "--debug-port", str(PORT + 2), *extra], stdout=subprocess.DEVNULL, start_new_session=True, env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": PW})
    for _ in range(80):
        try:
            events()
            break
        except OSError:
            time.sleep(0.25)
    time.sleep(1.5)
    return p, prof


def stop(p, prof):
    plat.ask_to_end(p, f"http://127.0.0.1:{PORT + 1}/api/quit")
    p.terminate()
    p.wait(10)
    kill_by(f"user-data-dir={prof}")
    shutil.rmtree(prof, ignore_errors=True)


def post(path, body):
    return urllib.request.urlopen(urllib.request.Request(B + path, json.dumps(body).encode()), timeout=20).read()


def events():
    return json.load(urllib.request.urlopen(B + "/api/events?since=0", timeout=20))


def job(steps, answers=(), fresh=True, **kw):
    STEPS[:] = steps
    SEEN.clear()
    if fresh:
        post("/api/new", {})
    post("/api/send", {"text": "do it", "mode": "act", "hands": False, **kw})
    answers, t = list(answers), time.time()
    while time.time() - t < 90:           # (a busy PC is slow)
        time.sleep(0.15)
        e = events()
        if e["waiting"] and answers:
            post("/api/answer", {"text": answers.pop(0)})
            time.sleep(0.4)
        if not e["busy"]:
            if not SEEN:                  # it ended before the model was asked anything
                print("    the browser said:", [x["text"][:300] for x in e["events"]][-4:], flush=True)
            return e["events"]
    raise SystemExit("FAIL a job hung: " + str([x["text"][:100] for x in events()["events"]][-4:]))


def in_page(js):
    """What the page itself says, over a second connection."""
    code = ("import sys,json\nfrom playwright.sync_api import sync_playwright as s\nwith s() as p:\n b=p.chromium.connect_over_cdp(sys.argv[1])\n"
            " g=[x for x in b.contexts[0].pages if x.url.startswith('http')][-1]\n print(json.dumps(g.evaluate(sys.argv[2])))")
    r = subprocess.run([PY["browser"], "-c", code, f"http://127.0.0.1:{PORT + 2}", js], capture_output=True, text=True, timeout=30)
    return json.loads(r.stdout) if r.stdout else r.stderr[-300:]


def opened(url):
    return [("open_url", {"url": W + url, "found": ""})]


def forms():
    cv = SCRATCH / "resume.pdf"
    cv.write_bytes(b"%PDF-1.4 test")
    first = []

    def fill(v):
        first.append(v)
        return [("type_text", {"element": n(v, '"First name'), "text": "Sam"}), ("type_text", {"element": n(v, '"Phone'), "text": "208-555-0100"}),
                ("choose", {"element": n(v, '"State"'), "option": "idaho"}), ("click", {"element": n(v, '"Yes"', "authorized to work"), "found": ""}),
                ("type_text", {"element": n(v, '"Name of a reference'), "text": "Dr. Lee"})]
    e = job([opened("/apply.html"), fill, lambda v: [("upload_file", {"element": n(v, "Attach resume"), "file": "resume.pdf"})],
             lambda v: [("click", {"element": n(v, "Submit application"), "found": ""})],
             [("done", {"answer": "Filled in.", "leave_open": True})]], answers=["Attach", "Don't"], files=[str(cv)])
    v, r = first[0], in_page("() => result()")
    ok("fields are called by their labels", '"First name *" (empty required)' in v and '"Phone" (empty)' in v and "q1" not in v and 'graduation" (empty, hint: MM/YYYY)' in v)
    ok("choices come with their question", "for: Are you legally authorized to work in the United States?" in v)
    ok("the drop-down shows what is chosen", "now: Choose…" in v and "32 in all" in v)
    ok("the form holds what was typed", isinstance(r, dict) and (r["q1"], r["q4"], r["q5"], r["q6"]) == ("Sam", "208-555-0100", "Ida", "1") and "q7" not in r)
    ok("a field inside a frame is filled", r["ref"] == "Dr. Lee")
    ok("the resume is attached, after asking", r["q9"] == "resume.pdf" and any("Attach your file" in x["text"] for x in e if x["kind"] == "question"))
    ok("Submit asks first; Don't leaves it", in_page("() => document.title").startswith("Apply") and
       any("Submit application" in x["text"] for x in e if x["kind"] == "question"))
    ok("the page is left open for the user", e[-1].get("leave_open") is True and "submit it yourself" in e[-1]["text"])
    e = job([lambda v: [("upload_file", {"element": n(v, "Attach resume"), "file": "/etc/passwd"})]], files=[str(cv)])
    ok("only the user's files can be attached", "no such file" in view())
    job([opened("/fair.html"), [("tabs", {})]])
    ok("the form stays open beside other work", "Apply: Software Intern" in view() and "Career fair" in view())
    e = job([[("find_text", {"text": "x"})]])
    ok("no files: no upload tool", not any(t["function"]["name"] == "upload_file" for t in SEEN[0]["tools"]))

    def page(k):
        rows = lambda v: [{"name": a, "url": f"/employer.html?id={b}"}  # noqa: E731 - (addresses as the list on the page shows them)
                          for a, b in re.findall(r'link "([^"]+)" -> /employer\.html\?id=(\d+)', v)]
        return [lambda v: [("save_rows", {"table": "employers", "rows": rows(v)})], opened(f"/fair.html?page={k + 1}")] if k < 4 else [
            lambda v: [("save_rows", {"table": "employers", "rows": rows(v) + [{"name": "=cmd()", "url": W + "/made/up"}]})]]
    out = SCRATCH / "dl" / "employers.csv"
    out.unlink(missing_ok=True)
    e = job([opened("/fair.html"), *page(1), *page(2), *page(3), *page(4), [("save_rows", {"table": "employers", "rows": [{"name": "Alpine Foods", "note": "met"}]})]])
    got = list(csv.DictReader(out.open()))
    ok("64 employers over 4 pages in one table", len([r for r in got if r["url"].startswith(W + "/employer.html")]) == 64)
    ok("a later detail joins its row", next(r for r in got if r["name"] == "Alpine Foods")["note"] == "met" and len(got) == 65)
    ok("made-up address left out, formula made harmless", got[64]["name"] == "'=cmd()" and got[64]["url"] == "")
    ok("new rows give more steps", "of 60)" in view() or "of 56)" in view())
    (SCRATCH / "dl" / "jobs.csv").unlink(missing_ok=True)
    u = W + "/employer.html?id="
    say = lambda *rows: [("save_rows", {"table": "jobs", "rows": list(rows)})]  # noqa: E731
    job([opened("/fair.html"), say({"company": "Alpine", "title": "Data intern", "url": u + "1"}, {"company": "Alpine", "title": "Web intern", "url": u + "2"}),
         say({"title": "Data intern", "url": W + "/made/up", "company": "Birch"}), say({"company": "Alpine", "url": u + "2", "title": "Web intern, summer", "pay": "$24"})])
    got = list(csv.DictReader((SCRATCH / "dl" / "jobs.csv").open()))
    ok("two jobs of one company stay two rows", [r["url"] for r in got] == [u + "1", u + "2", ""])
    ok("a row whose address was left out is kept", got[2]["company"] == "Birch")
    ok("a correction goes to its own row", got[1]["title"] == "Web intern, summer" and got[1]["pay"] == "$24" and got[0]["title"] == "Data intern")
    (SCRATCH / "dl" / "own.csv").unlink(missing_ok=True)
    rows = [{"name": a, "booth": b, "url": W + "/fair.html"} for a, b in (("Alpine Foods", "Booth 100"), ("Birch Foods", "Booth 101"), ("Nobody Inc", "Booth 900"))]
    job([opened("/fair.html"), [("save_rows", {"table": "own", "rows": rows}), ("save_rows", {"table": "own", "rows": [{"name": "Cedar Foods", "booth": "Booth 102"}]})]])
    got = [r["url"] for r in csv.DictReader((SCRATCH / "dl" / "own.csv").open())]
    ok("rows with the list's address get their own", got == [u + "1", u + "2", W + "/fair.html", u + "3"])
    e = job([opened("/fair.html"), *page(1)[:1]])
    e = job([[("find_text", {"text": "x"})]], fresh=False)
    ok("a follow-up still knows its table", "Table employers: 65 rows" in str(SEEN[-1]["messages"]))
    e = job([opened("/fair.html"), [("inspect", {"selector": "li a"})]])
    ok("a selector is counted", "16 element(s) match li a" in view())
    e = job([opened("/fair.html"), [("look", {})], [("click_at", {"x": 500, "y": 990})]])
    ok("a click by place", "Clicked there" in view())


def again(by_hand):
    """An earlier submission is fetched back and handed in again."""
    e = job([opened("/handin.html?a=draft"), lambda v: [("download", {"element": n(v, "essay_draft"), "url": "", "name": ""})],
             opened("/handin.html?a=final"), lambda v: [("upload_file", {"element": n(v, "File upload"), "file": "my essay.pdf"})],
             lambda v: [("click", {"element": n(v, "Submit Assignment"), "found": ""})],
             [("done", {"answer": "Ready.", "leave_open": True})]], answers=["Attach", "Don't"], hands=by_hand)
    how = " (by hand)" if by_hand else ""
    ok("a downloaded file keeps its name and can be attached" + how, "Ready: my essay" in in_page("() => document.body.innerText"))
    ok("asked, saying where the file came from" + how, any(x["kind"] == "question" and "downloaded from 127.0.0.1" in x["text"] for x in e))
    ok("Submit is left to the user" + how, in_page("() => document.title") == "Assignments")
    job([[("done", {"answer": "ok"})]], fresh=False)
    ok("a follow-up may still attach it" + how, "my essay.pdf" in str(SEEN[0]["messages"][-1]))
    job([[("done", {"answer": "ok"})]])
    ok("a new chat may not" + how, "you may attach" not in str(SEEN[0]["messages"][-1]))


TABLE = """<!doctype html><title>Jobs</title><nav><ul><li><a href=/>Home</a></li><li><a href=/x>About</a></li></ul></nav><main><h2>Boise</h2>
<div class="group"><div class="card new"><h3><a href="/j/1?utm_source=a">Data intern</a></h3><p class="co">Acme - Boise, ID</p><p class="pay">$22 an hour</p></div>
<div class="card"><h3><a href="/j/2">Web intern</a></h3><p class="co">Acme - Nampa, ID</p></div></div><h2>Remote</h2>
<div class="group"><div class="card"><h3><a href="/j/3">QA intern</a></h3><p class="co">Birch - Remote</p><p class="pay">$25 an hour</p></div></div>
<table><tr><th>City<th>Rent<th>Beds</tr>%s</table></main>""" % "".join(f"<tr><td>City {i}<td>${900 + i}<td>{i % 3 + 1}</tr>" for i in range(30))


def lists():
    """A long list from its first two entries."""
    def table(name):
        return list(csv.DictReader((SCRATCH / f"dl/{name}.csv").open()))
    save = lambda t, rows, **k: [("save_rows", {"table": t, "rows": rows, "rest": True, **k})]  # noqa: E731
    e1 = {"name": "Alpine Foods", "booth": "100", "kind": "Full time only", "url": W + "/employer.html?id=1"}
    e2 = {"name": "Birch Foods", "booth": "101", "kind": "Internships", "url": "/employer.html?id=2"}
    job([opened("/fair.html"), save("fair", [e1, e2]), opened("/fair.html?page=2"), save("fair", [{**e1, "name": "Alpine Health", "booth": "116", "url": ""}, {**e2, "name": "Birch Health", "booth": "117", "url": ""}])])
    got = table("fair")
    ok("two entries give the whole page, page after page", [r["booth"] for r in got] == [str(100 + i) for i in range(32)] and got[7]["kind"] == "Internships")
    ok("each with its own address", [r["url"] for r in got] == [f"{W}/employer.html?id={i + 1}" for i in range(32)])
    job([opened("/fair.html"), save("some", [e1, e2], only={"kind": "internship"})])
    job([opened("/fair.html"), save("some2", [{k: v for k, v in e.items() if k != "kind"} for e in (e1, e2)], only="Internships"),
         [("save_rows", {"table": "few", "rows": [e1]})], [("save_rows", {"table": "few", "rows": [e2]})]])
    ok("... by words that are in no column", len(table("some2")) == 10 and table("some2")[0]["name"] == "Birch Foods" and "kind" not in table("some2")[0])
    ok("few rows at a time: told of the quick way", "rest=true" in view())
    job([opened("/fair.html"), save("some", [e1, e2], only={"kind": "internship"})])
    ok("only the entries asked for", len(table("some")) == 10 and all(r["kind"] == "Internships" for r in table("some")))
    ok("the model is told what was read", "16 entries" in view() and "The first and the last" in view())
    job([opened("/cards"), save("cards", [{"title": "Data intern", "company": "Acme", "place": "Boise, ID", "pay": "$22", "link": W + "/j/1", "met": "yes"},
                                          {"title": "Web intern", "company": "Acme", "place": "Nampa, ID", "link": W + "/j/2"}]),
         save("rents", [{"city": "City 0", "rent": "$900", "beds": 1}, {"city": "City 1", "rent": "$901", "beds": 2}])])
    ok("cards in two groups, a missing pay stays empty", [(r["title"], r["company"], r["place"], r["pay"], r["link"]) for r in table("cards")] ==
       [("Data intern", "Acme", "Boise, ID", "$22", W + "/j/1"), ("Web intern", "Acme", "Nampa, ID", "", W + "/j/2"), ("QA intern", "Birch", "Remote", "$25", W + "/j/3")])
    ok("a table on the page", len(table("rents")) == 30 and table("rents")[29] == {"city": "City 29", "rent": "$929", "beds": "3"})
    job([opened("/fair.html"), save("wrong", [e1, {**e2, "booth": "999"}])])
    ok("a second entry that does not fit: refused", "could not be read by itself" in view() and "999" in view() and not (SCRATCH / "dl/wrong.csv").exists())


def hands():
    views = []

    def answer(v):
        views.append(v)
        return [("click", {"element": n(v, 'radio "3"', "slope of the line"), "found": ""}),
                ("click", {"element": n(v, 'radio "[[1, 2], [2, 4]]"', "no inverse"), "found": ""}),
                ("type_text", {"element": n(v, 'textbox "x ='), "text": "3"}), ("type_text", {"element": n(v, 'textbox "y ='), "text": "2"}),
                ("type_text", {"element": n(v, 'textbox "p ='), "text": "3/13"})]
    e = job([opened("/quiz.html?attempt=1"), lambda v: views.append(v) or opened("/quiz.html?seed=11"), answer,
             lambda v: views.append(v) or [("click", {"element": n(v, "Submit Quiz"), "found": ""})]], answers=["Don't"], hands=True)
    old, new, after, r = views[0], views[1], views[2], in_page("() => result()")
    ok("an old attempt shows points and the chosen answer", 'radio "[[1, 2], [2, 4]]" (chosen)' in old and "1 / 1 pts" in old and "0 / 1 pts" in old, )
    ok("the new attempt: questions with their options", "slope of the line" in new and '"3/13"' not in new and "(empty)" in new)
    ok("every answer is in the right place", r == {"a": "3", "b": "3,2", "c": "[[1, 2], [2, 4]]", "d": "3/13", "e": ""})
    ok("the list shows the answers again", 'radio "3" (chosen)' in after and 'textbox "p =" = "3/13"' in after)
    ok("real mouse and keys only", in_page("() => untrusted") == 0 and in_page("() => touched()") == 0)
    ok("Submit Quiz asks first; not submitted", in_page("() => document.title") != "SUBMITTED" and any("Submit Quiz" in x["text"] for x in e if x["kind"] == "question"))
    names = {t["function"]["name"] for t in SEEN[0]["tools"]}
    ok("tools that need page code are not offered", "inspect" not in names and "click_at" in names)
    first = []
    job([opened("/apply.html"), lambda v: first.append(v) or [("type_text", {"element": n(v, 'textbox "Last name'), "text": "Lee"}),
        ("choose", {"element": n(v, "combobox"), "option": "Utah"}), ("click", {"element": n(v, "checkbox"), "found": ""})]], hands=True)
    r = in_page("() => result()")
    ok("a form by hand: text, drop-down, tick box", isinstance(r, dict) and (r["q2"], r["q5"], r.get("q11")) == ("Lee", "Uta", "on"))


def fence():
    job([opened("/fair.html"), [("open_url", {"url": f"http://localhost:{PORT}/apply.html", "found": ""})],
             lambda v: [("click", {"element": n(v, "Next page"), "found": ""})]])
    ok("listed site opens and links work", "Page 2 of 4" in view())
    ok("another site is refused", any("Not opened: the user has not allowed this site here. Only these can be opened" in str(m["content"]) for m in SEEN[-1]["messages"]))
    ok("no web search there", not any(t["function"]["name"] == "search" for t in SEEN[0]["tools"]))
    in_page(f"() => {{ const a = document.createElement('a'); a.href = 'http://localhost:{PORT}/quiz.html'; a.textContent = 'Leave this site now'; document.querySelector('main').prepend(a); }}")
    job([lambda v: [("click", {"element": n(v, "Leave this site"), "found": ""})]], fresh=False)
    ok("a link out is stopped by the browser", "This page did not open" in view() and "Unit 2 practice" not in view())


if len(sys.argv) < 2:
    def part(x):
        return subprocess.run([sys.executable, __file__, x], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    with ThreadPoolExecutor(7 if (os.cpu_count() or 4) >= 8 else 3) as pool:            # (a browser each)
        runs = list(pool.map(part, ("lists", "forms", "hands", "again", "again_by_hand", "fence", "stays")))
    outs = [r.stdout for r in runs]
    print("".join(outs))
    sys.exit(any(r.returncode for r in runs))
def stays():
    """Signed in once: still signed in when the browser was closed and opened again."""
    global p
    post("/api/open", {"url": W + "/login"})
    time.sleep(3)
    job([opened("/me")])
    ok("signed in", "Hello sam" in view())
    plat.ask_to_end(p, f"http://127.0.0.1:{PORT + 1}/api/quit")
    if p.poll() is None:
        plat.stop_group(p)                                # (as the launcher closes it)
    p.wait(20)
    ok("the browser has closed", wait_gone(f"user-data-dir={prof}"))
    p, _ = start("--accounts", "--sites", "127.0.0.1")
    job([opened("/me"), [("tabs", {})]])
    if not ok("still signed in after the browser was closed", "Hello sam" in str(SEEN[-1]["messages"])):
        print(str(SEEN[-1]["messages"])[-1500:])
    ok("without last time's tabs", view().count("] Site") + view().count("*") <= 2 and "[2]" not in view())


which = sys.argv[1]
p, prof = start(*(["--accounts", "--sites", "127.0.0.1"] if which in ("fence", "stays") else []))
try:
    {"lists": lists, "forms": forms, "hands": hands, "again": lambda: again(False), "again_by_hand": lambda: again(True), "fence": fence, "stays": stays}[which]()
finally:
    stop(p, prof)
done()
