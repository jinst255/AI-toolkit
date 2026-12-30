"""Dead links, follow-up questions, removed listings, documents and PDFs: with a small web server of its own and a stand-in model
(no internet)."""
import base64
import json
import os
import re
import socket
import subprocess
import threading
import time
import types
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from env import KIT, PW, PY, SCRATCH, WINDOWS, done, ok, plat, store
from aikit import accounts, research, sandbox
from aikit.agent import loop, office, system
from aikit.agent import tools as T
from aikit.sandbox import Switches

LD = '<script type="application/ld+json">{"@type":"Product","name":"RX 480","offers":{"price":"50","priceCurrency":"USD","availability":"https://schema.org/InStock"}}</script>'
PAGES = {
    "/item/1": (200, f"<title>RX 480 card</title>{LD}<main><h1>RX 480 8 GB</h1><p>Works well. Pick up in town.</p></main>"),
    "/item/2": (200, f"<title>RX 480 card</title>{LD}<main><h1>RX 480 8 GB</h1><p>This listing is no longer available.</p><p>Works well.</p></main>"),
    "/job/77": (200, "<title>Intern</title><main><h1>Intern</h1><p>We are no longer accepting applications for this job.</p></main>"),
    "/shoes": (200, "<title>Shoes</title><main><p>" + "Good shoes for every day. " * 90 + "Other pages: this item is no longer available.</p></main>"),
    "/sold": (200, f"<title>Card</title>{LD.replace('InStock', 'OutOfStock')}<main>A card that many people want to have.</main>"),
    "/wall": (200, "<title>Just a moment...</title><body>Verify you are human. Security check</body>"),
    "/jobs": (200, "<title>All jobs</title><main>" + "Many jobs are listed here. " * 10 + "</main>"),
}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/jobs/123":
            self.send_response(302)
            self.send_header("Location", "/jobs")
            self.end_headers()
            return
        code, body = PAGES.get(self.path, (404, "<title>Oops</title>nothing"))
        self.send_response(code)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body.encode())


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
W = f"http://127.0.0.1:{srv.server_address[1]}"
research.opener = lambda: urllib.request.build_opener()

# ---- links
got = {u: r for u, r in zip(PAGES, research.check_links([W + u for u in PAGES]))}
ok("a live listing works, with its price", got["/item/1"]["state"] == "ok" and got["/item/1"]["price"].startswith("50"))
ok("a removed listing is gone, though its data says InStock", got["/item/2"]["state"] == "gone" and "no longer available" in got["/item/2"]["note"])
ok("a closed job is gone", got["/job/77"]["state"] == "gone")
ok("words about other items far down do not count", got["/shoes"]["state"] == "ok")
ok("sold out; robot check", got["/sold"]["state"] == "sold out" and got["/wall"]["state"] == "blocked")
ok("missing page; an address that leads to the list page", research.check_link(W + "/nope")["state"] == "gone" and research.check_link(W + "/jobs/123")["state"] == "gone")
t = research.fetch(W + "/item/2")
ok("the reader is told that a listing is gone", t.splitlines()[1].startswith("⚠ NOT AVAILABLE") and "InStock" not in t)
ok("a live one keeps its stock", "InStock" in research.fetch(W + "/item/1"))
ok("a video page: title and description", "Description: line one\nline two" in research.video_text(
    '{"videoDetails":{"videoId":"x","title":"A \\"test\\"","shortDescription":"line one\\nline two"}}') and "not the video itself" in research.video_text(
    '"videoDetails":{"title":"T","shortDescription":"d"}'))
for words, want in (("Page not found", True), ("This job posting has expired", True), ("The position has been filled", True), ("This auction has ended", True),
                    ("The item you are looking for is no longer available", True), ("Sorry, this role is closed", True), ("Applications are now closed", True),
                    ("This product is not tested on animals", False), ("The page is available in French", False), ("Our jobs page has moved to a new design", False),
                    ("The listing is available until May", False), ("Items closed with a zipper", False)):
    ok(f"gone? {words!r}", bool(research.gone("", words)) is want)

# ---- a follow-up question
asked, loaded = [], []


def chat(url, messages, max_tokens, think, json_mode=False):
    p = messages[-1]["content"]
    asked.append(p)
    if "The user now asks" in p:
        return json.dumps({"question": "Which of the RX 480 and GTX 970 is quieter?", "answered": "cheap" in p})
    if "Plan the web searches" in p:
        return '{"parts": ["cards"], "queries": ["cards noise"]}'
    if "Do the notes answer" in p:
        return '{"answered": true}'
    if "<page>" in p:
        return json.dumps({"relevant": True, "suspicious": False, "facts": ["The RX 480 is quiet" if "quieter" in p else "The RX 480 has 8 GB"]})
    return "It has 8 GB [1]."


research.chat = chat
research.search = lambda q: [{"url": W + "/item/1", "title": "RX 480 card", "content": "cards noise RX 480"}]
real_load = research.load
research.load = lambda u, p: (loaded.append(u), real_load(u, p))[1] + " " * 400
worker, mem, out = types.SimpleNamespace(cancelled=False), {}, []
emit = lambda k, v=None: out.append((k, v))  # noqa: E731
research.run("cards?", "quick", False, emit, worker, None, mem)
ok("the first answer is remembered", mem["talk"] == [("cards?", "It has 8 GB [1].")] and len(mem["sources"]) == 1)
research.run("and which is quieter?", "quick", False, emit, worker, None, mem)
ok("a follow-up is asked in full", "GTX 970 is quieter" in asked[-1])
ok("the page is not loaded twice; its note grows", len(loaded) == 1 and len(mem["sources"]) == 1 and "8 GB" in mem["notes"][0] and "quiet" in mem["notes"][0])
n = len(asked)
research.run("is it cheap?", "quick", False, emit, worker, None, mem)
ok("known already: no search, straight to the answer", len(asked) == n + 2 and "**Sources**" in out[-2][1])

# ---- the Agent: links are looked at once more before it finishes
sw = Switches()
sw.set("internet", True)
rt = types.SimpleNamespace(switches=sw, page_reader=lambda: None, sandboxes=types.SimpleNamespace(mode="bwrap"), llm=types.SimpleNamespace(choice=None))
T.HERE = re.compile("nothing")                   # (this test's web server is on this computer)
task = store.Task.new("find cards")
task.workspace.mkdir(parents=True, exist_ok=True)
(task.workspace / "cards.md").write_text(f"[one]({W}/item/1) and [two]({W}/item/2).")
task.data.update(files=["cards.md"], sources=[W + "/item/1"])
a = types.SimpleNamespace(task=task, st={}, ctx=T.Ctx(task, None, rt, lambda s: None, lambda: False), rt=rt, say=lambda s: None, log=lambda *x: None,
                          groups=lambda: {"research", "files"})
r = loop.Agent.dead_links(a, {"summary": f"See {W}/job/77."})
ok("dead links are sent back once", "/item/2 (in cards.md): gone" in r and "/job/77 (in the summary)" in r and "/item/1" not in r)
ok("the second time they are named to the user instead", loop.Agent.dead_links(a, {"summary": ""}) == "" and a.st["dead"] == [W + "/item/2"])
r = T.run(a.ctx, "check_links", {"file": "cards.md"})[0]
ok("check_links", "✓ works: " + W + "/item/1 | RX 480 card | price 50" in r and "1 of 2 are no good" in r)
ok("links of a web page, not its code", T.links_in('<script src="https://x.org/a.js"></script><a class=b href="https://a.org/?x=1&amp;y=2">', True) == ["https://a.org/?x=1&y=2"])

# ---- sums
from aikit import sums  # noqa: E402
for text, right in (("($120 + $16) × 12 + $140 = $1,868", "1,772"), ("(3 × $96) + (9 × $132) = $288 + $1,188 = $1,476", ""), ("10 / 3 = 3.33", ""), ("$30 per line × 4 = $120 a month", ""),
                    ("GPA: (3.7*3 + 4.0*4) / 7 = 3.61", "3.87"), ("22 / 7 ≈ 3.1", ""), ("a = 5 + 5", ""), ("50% of 80 = 41", ""), ("**2 × $19.99 = $39.98**", ""),
                    ("$30 × 4 × 12 = $1,440, plus $35 per line × 4 = $140 activation, plus about $4 a line = $192 → $1,748.", "1,772"),
                    ("$96 × 3 = $288, plus $132 × 9 = $1,188, plus $60 comes to $1,536", ""), ("$1,440, plus $35 per line → $1,580", ""),
                    ("$10 = $10, plus $5 = $15 → $15", "")):
    ok(f"sum: {text}", [b for _, b in sums.wrong(text)] == ([right] if right else []))
ok("an answer that corrects itself is noticed", all(sums.wavers(x) for x in (
    "All four have.\n\n**Correction:** April is 8 months ago", "### One correction to flag\nMy first pass", "Wait, that is off")))
ok("... and other corrections are not", not any(sums.wavers(x) for x in ("Error correction: ECC memory", "a correction of 5% is applied", "await, x")))
t = "Bluebird $28 × 4 lines = $112/mo, $1,344 a year. Northwind ($30 + $4) × 4 = $136/mo, with $140 activation $1,772. $428 apart. Another costs $777.77 or $351."
ok("amounts that follow from what was read are no made-up ones", sums.follows({"112", "1344", "136", "140", "1772", "428", "777.77", "351"}, t, {"28", "30", "35"} | {"140"}) ==
   {"112", "1344", "136", "1772", "428", "140"} - set())
ok("the calculator", T.run(a.ctx, "calculate", {"expression": "(120+16)*12 + 140"})[0].endswith("= 1,772") and "not a sum" in T.run(a.ctx, "calculate", {"expression": "open('x')"})[0])
ok("a wrong sum in the summary is sent back", "should be 4" in loop.Agent.sums(a, {"summary": "In all 2 + 2 = 5 cards."}) and loop.Agent.sums(a, {"summary": "2 + 2 = 4"}) == "")

# ---- documents
import openpyxl  # noqa: E402
wb = openpyxl.Workbook()
wb.active.title = "Bikes"
for row in (["day", "count"], ["Mon", 12], ["Tue", 30], ["sum", "=SUM(B2:B3)"]):
    wb.active.append(row)
wb.save(task.workspace / "b.xlsx")
r = T.run(a.ctx, "read_file", {"path": "b.xlsx"})[0]
ok("a spreadsheet with its formulas", "# Sheet: Bikes" in r and "2\tMon\t12" in r and "B4: =SUM(B2:B3)" in r)
P = "http://schemas.openxmlformats.org/drawingml/2006/main"
with zipfile.ZipFile(task.workspace / "s.pptx", "w") as z:
    for i in (1, 2, 10):
        z.writestr(f"ppt/slides/slide{i}.xml", f'<p xmlns:a="{P}"><a:p><a:r><a:t>Slide </a:t></a:r><a:r><a:t>text {i}</a:t></a:r></a:p></p>')
r = T.run(a.ctx, "read_file", {"path": "s.pptx"})[0]
ok("slides in order", re.findall(r"text \d+", r) == ["text 1", "text 2", "text 10"])
png = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
(task.workspace / "n.ipynb").write_text(json.dumps({"cells": [
    {"cell_type": "markdown", "source": ["# Bikes\n", "Some **bold** words\n\n- one\n- two\n"]},
    {"cell_type": "code", "execution_count": 3, "source": "print(1 < 2)", "outputs": [{"output_type": "stream", "text": ["True\n"]},
     {"data": {"image/png": png, "text/plain": "<Figure>"}}, {"data": {"text/html": "<table onclick=x()><tr><td>7</td></tr></table><script>bad()</script>"}}]}]}))
r = T.run(a.ctx, "read_file", {"path": "n.ipynb"})[0]
ok("a notebook: cells and results", "# %% (cell 2, run 3)" in r and "-> True" in r and "[a picture]" in r)
h = office.html_of(task.workspace / "n.ipynb")
ok("a notebook as a page", "<h1>Bikes</h1>" in h and "<b>bold</b>" in h and "<ul>" in h and "print(1 &lt; 2)" in h and "data:image/png" in h and
   "<td>7</td>" in h and "onclick" not in h and "bad()" not in h)
r, files = T.run(a.ctx, "make_document", {"file": "n.ipynb", "to": "pdf"})
ok("a notebook as a PDF", files == ["n.pdf"] and (task.workspace / "n.pdf").read_bytes()[:5] == b"%PDF-" and "1 page(s)" in r)
m = office.markdown("| a | b |\n|---|---|\n| 1 | `x|y` 2*3*4 |\n\n1. one\n   - deep\n2. two\n\n[ok](https://a.org/x_y_z) [no](javascript:alert(1)) <script>x</script>\n\n```\n<b>\n```")
ok("Markdown", "<th>a</th>" in m and "<ol><li>one<ul><li>deep</li></ul></li><li>two</li></ol>" in m.replace("\n", "") and "href='https://a.org/x_y_z'" in m and
   "javascript" not in m and "<script>" not in m and "&lt;b&gt;" in m and "2*3*4" in m)

(task.workspace / "l.md").write_text("# Letter\n\nDear **Dr. Ruiz**, see [my page](https://a.org/me).\n\n1. one\n2. two\n\ntext\n\n1. again\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n- x\n  - y\n")
r, files = T.run(a.ctx, "make_document", {"file": "l.md", "to": "letter.docx"})
import docx  # noqa: E402
d = docx.Document(str(task.workspace / "letter.docx"))
xml = d.element.xml
ok("Markdown as a Word file", files == ["letter.docx"] and [q.style.name for q in d.paragraphs][:2] == ["Heading 1", "Normal"] and "w:hyperlink" in xml and
   d.tables[0].cell(1, 1).text == "2" and "Dr. Ruiz" in [x.text for q in d.paragraphs for x in q.runs if x.bold] and "List Bullet 2" in [q.style.name for q in d.paragraphs])
par = d.add_paragraph("I led a te")
par.add_run("am of 3").bold = True
par.add_run(" people. Led it well.")
d.save(str(task.workspace / "letter.docx"))
r = T.run(a.ctx, "edit_file", {"path": "letter.docx", "old": "led a team of 3 people", "new": "trained 2 people"})[0]
d = docx.Document(str(task.workspace / "letter.docx"))
ok("words changed in a Word file, the rest as it was", "1 place(s)" in r and d.paragraphs[-1].text == "I trained 2 people. Led it well." and
   "Error" in T.run(a.ctx, "edit_file", {"path": "letter.docx", "old": "not there", "new": "x"})[0])
(task.workspace / "p.csv").write_text("id,score,kind\n" + "\n".join(f"{i},{i / 384:.3f},{'ab'[i % 2]}" for i in range(384)) + "\n")
r = T.run(a.ctx, "read_file", {"path": "p.csv", "max_lines": 5})[0]
ok("a table file is summed up", r.startswith("[384 rows below the first line, 3 columns]") and "- id: numbers 0 to 383, 384 different" in r and "2 different (a, b)" in r)
(task.workspace / "g.csv").write_text('course,credits,grade\nMath,3,3.7\nArt,007,=1+1\nTotal,=SUM(B2:B3),"=HYPERLINK(""http://x"",""y"")"\n')
T.run(a.ctx, "make_document", {"file": "g.csv", "to": "xlsx"})
sh = openpyxl.load_workbook(task.workspace / "g.xlsx").active
ok("a CSV as an Excel file: numbers, plain formulas, nothing that calls out", sh["B2"].value == 3 and sh["B3"].value == "007" and sh["B4"].data_type == "f" and
   sh["C4"].data_type == "s" and sh["A1"].font.bold)

# ---- the signed-in browser's folder
for typed, want in (("https://www.Example.org/login?x=1", "example.org"), ("jobs.example.co.uk", "jobs.example.co.uk"), ("hello", ""), ("a b.com", ""), ("", ""),
                    ("http://user@evil.com:80/", "evil.com")):
    ok(f"site of {typed!r}", accounts.site(typed) == want)
accounts.set_sites(["example.org", "https://example.org/x", "nonsense"])
ok("list of sites, private folder", accounts.sites() == ["example.org"] and (WINDOWS or accounts.ROOT.stat().st_mode & 0o777 == 0o700))
(accounts.ROOT / "cookie").write_text("secret")
box = sandbox.Sandboxes(sw)
if sandbox.full(box):
    LS = [sandbox.kit_python(), "-c", "import os, sys\ntry: print(*os.listdir(sys.argv[1]))\nexcept PermissionError: pass"] if WINDOWS else ["/bin/ls", "-A"]
    argv, env = box.command(sandbox.Spec("peek", LS + [str(accounts.ROOT)], ro=[] if WINDOWS else [str(SCRATCH)]))
    r = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=30)
    ok("other tools do not see the sign-ins", r.returncode == 0 and r.stdout.strip() == "")
    argv, env = box.command(sandbox.Spec("peek", LS + [str(accounts.ROOT)], rw=[str(accounts.ROOT)]))
    ok("its own browser does", "cookie" in subprocess.run(argv, env=env, capture_output=True, text=True, timeout=30).stdout)
    box.stop("peek")
ok("a command that reads them is refused", system.refused(f"cat {KIT}/home/browser-accounts/profile/Default/History"))
a.ctx.ask = lambda q, ch, d, m, card=None: "Don't"
task.messages.extend([{"role": "tool", "content": "| Acme | Data intern | https://www.jobs.example/view/data-intern-55?ref=1 |"}])
asked = lambda *u: T.never_seen(a.ctx, list(u))  # noqa: E731
ok("addresses it read are fine, also by name, with or without www", not asked("https://jobs.example/view/data-intern-55", "Acme, Data intern", "https://jobs.example/"))
r = T.run(a.ctx, "browse_web", {"task": "read it", "items": ["https://jobs.example/view/data-intern/12345/"]})[0]
no, yes = "https://shut.example/job/abc123def/", "https://jobs.example/view/data-intern-55"
a.ctx.__dict__["links"].update({u: {"url": u, "state": "blocked", "title": "", "price": "", "note": "refuses"} for u in (no, yes)})
(task.workspace / "cards.md").write_text(f"[one]({W}/item/1) [two]({no}) [three]({yes})")
a.st.clear()
r2 = loop.Agent.dead_links(a, {"summary": ""})
ok("a link that cannot be checked and was on no page read is sent back", no in r2 and "made up" in r2 and yes not in r2)
ok("a made-up address is refused", "Never make up an address" in r)
task.messages.extend([{"role": "tool", "content": r}])
ok("... also the second time", asked("https://jobs.example/view/data-intern/12345/"))
r = T.run(a.ctx, "browse_web", {"task": "read my grades", "signed_in": True})[0]
ok("the agent asks before it uses them", "said no to the signed-in browser" in r)
accounts.forget()
ok("no sites: the agent is told how the user signs in", "Sign in to a site" in T.run(a.ctx, "browse_web", {"task": "x", "signed_in": True})[0])
(task.workspace / "cv.md").write_text("# Sam\nTwo years at a bike shop.")
office.to_docx(task.workspace / "cv.md", task.workspace / "cv.docx")
task.messages.extend([{"role": "assistant", "tool_calls": [{"id": "r1", "function": {"name": "read_file", "arguments": json.dumps({"path": "cv.docx"})}}]}])
a._words = loop.Agent._words
seen = loop.Agent._read_from_user(a)
ok("the reviewer sees the words of the resume a letter is based on", "bike shop" in seen and "PK" not in seen)
task.data["files"].append("cv.docx")
ok("... and not twice when it was changed", "bike shop" not in loop.Agent._read_from_user(a) and "bike shop" in loop.Agent._words(task.workspace / "cv.docx"))


# a robot check during an Agent job: the user is asked once, for two minutes; nobody there: on with other sites
class Robot(BaseHTTPRequestHandler):
    log, told, sent = [], [], []

    def log_message(self, *x):
        pass

    def reply(self, d):
        d = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)

    def do_GET(self):
        since = int(self.path.split("since=")[1])
        self.reply({"events": Robot.log[since:], "busy": len(Robot.log) < 2, "waiting": len(Robot.log) == 1})

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/send":
            Robot.sent.append(b)
            Robot.log[:] = [{"kind": "question", "text": "shop.example wants to check that you are a person.", "choices": ["Continue", "Use another site"]}]
        elif self.path == "/api/answer":
            Robot.told.append(b["text"])
            Robot.log.append({"kind": "answer", "text": "done"})
        self.reply({"ok": True})


fake = ThreadingHTTPServer(("127.0.0.1", 0), Robot)
threading.Thread(target=fake.serve_forever, daemon=True).start()
old, T.PORTS["browser"] = T.PORTS["browser"], fake.server_address[1]
asked = []
a.ctx.ask = lambda q, ch, d, m, card=None: asked.append((d, m)) or None
Robot.log.clear()
got = T._browse_one(a.ctx, {"text": "x", "max_minutes": 1, "checks": True}, 9e12, False, "")
ok("robot check while nobody is there: two minutes, then another site", got[0] == "done" and asked == [("Use another site", 2)] and Robot.told == ["Use another site"])
ok("... and it is not asked again in this task", a.ctx.__dict__.get("no_checks") is True)
(a.ctx.ws / "jobs.csv").write_text("title,asks\nIntern,a degree in computing\n")
got = T._unfinished_tables(a.ctx, "The browser agent failed: x", ["jobs.csv"])
ok("a browser job that broke off: the rows it saved are shown", "a degree in computing" in got and not T._unfinished_tables(a.ctx, "All found.", ["jobs.csv"]))
T.PORTS["browser"] = old
asked = []
a.ctx.res = types.SimpleNamespace(need=lambda *x, **k: None)
T.research.run = lambda q, depth, *x: (asked.append(depth), x[1]("answer", "ok"))
for _ in range(2):
    T.research_tool(a.ctx, "hymn 95", True)
task.data["request"] = "write a thorough report about cards"
for _ in range(3):
    T.research_tool(a.ctx, "cards", True)
ok("deep research only when depth is asked for, and twice at most", asked == ["standard", "standard", "deep", "deep", "standard"])
T.research_tool(a.ctx, "the number of one hymn", quick=True)
ok("one fact: a quick search", asked[-1] == "quick")
asked.clear()
task.data["request"] = "pick seven hymns about thanks"
for _ in range(4):
    T.research_tool(a.ctx, "hymn numbers")
ok("a plain request: two full searches, then quick ones", asked == ["standard", "standard", "quick", "quick"])
ok("then it is told to write the result", "write the result now" in T.research_tool(a.ctx, "hymn 95")[0])
T.research_tool(a.ctx, "hymn 96")
try:
    T.research_tool(a.ctx, "hymn 97")
    ok("a seventh search is refused", False)
except T.ToolError as e:
    ok("a seventh search is refused", "Finish now" in str(e))
asked.clear()
task.messages.append({"role": "user", "content": "and three about hope"})
T.research_tool(a.ctx, "hymns about hope")
ok("a new message counts anew", asked == ["standard"])
task.messages.pop()

# a PDF whose lines run off the paper is noticed; the kit's own PDF maker is offered before another one is installed
def pdf(name, x):
    text = b"BT /F1 12 Tf %d 700 Td (Takings by month and by kind) Tj ET" % x
    (task.workspace / name).write_bytes(
        b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>endobj\n"
        + b"4 0 obj<</Length %d>>stream\n" % len(text) + text + b"\nendstream endobj\n5 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj\n"
        b"trailer<</Root 1 0 R>>\n")
    task.data["files"] = [name]
    return loop.Agent.cut_pages(types.SimpleNamespace(task=task))


task.workspace.mkdir(parents=True, exist_ok=True)
ok("a PDF that fits is fine", pdf("fits.pdf", 72) == "")
ok("a PDF cut off at the edge is sent back", "wide.pdf" in (c := pdf("wide.pdf", 540)) and "page 1" in c)
task.data["files"] = []
a.ctx.rt.switches = {"commands": True, "internet": True}
try:
    T.run_command(a.ctx, "pip install weasyprint && jupyter nbconvert --to html a.ipynb")
    ok("another PDF maker: ours is offered first", False)
except T.ToolError as e:
    ok("another PDF maker: ours is offered first", "make_document" in str(e))
ok("an ordinary command is not held up", not T.OWN_PDF.search("jupyter nbconvert --to notebook --execute a.ipynb; ls *.pdf"))

task.messages[:] = [{"role": "assistant", "tool_calls": [{"id": "s1", "function": {"name": "research", "arguments": "{}"}},
                                                         {"id": "s2", "function": {"name": "read_file", "arguments": "{}"}}]},
                    {"role": "tool", "tool_call_id": "s1", "content": T.UNTRUSTED + "Hymn 93 is Prayer of Thanksgiving [1]"},
                    {"role": "tool", "tool_call_id": "s2", "content": "private notes"}]
f = loop.Agent._found_online(types.SimpleNamespace(task=task), 5000)
ok("the reviewer sees what the searches found, and only that", f == "Hymn 93 is Prayer of Thanksgiving [1]")

png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
(nb := task.workspace / "n.ipynb").write_text(json.dumps({"cells": [{"cell_type": "code", "source": "x", "outputs": [
    {"output_type": "display_data", "data": {"text/markdown": "**July** brought in 4,131.20", "text/plain": "<Markdown object>"}},
    {"output_type": "display_data", "data": {"image/png": base64.b64encode(png).decode(), "text/plain": "<Figure>"}}]}]}))
ok("a sentence written by code is text in the PDF and for the model", "<strong>July</strong>" in office.html_of(nb).replace("<b>", "<strong>").replace("</b>", "</strong>")
   and "4,131.20" in loop.Agent._words(nb))
c = types.SimpleNamespace(rel=lambda p: p.name)
ok("the charts of a notebook can be looked at", [x for x, _ in T._pages_of(c, nb, 4)] == ["n.ipynb, chart 1 of 1:"])
ok("the pages of a PDF can be looked at", [x for x, _ in T._pages_of(c, task.workspace / "wide.pdf", 4)] == ["wide.pdf, page 1 of 1:"])

# a notebook written and edited as plain text
c = types.SimpleNamespace(rel=lambda p: p.name, path=lambda x, write=False: task.workspace / x, task=task)
T.write_file(c, "b.ipynb", "# %% [markdown]\n# Takings\nBy month.\n\n# %%\nx = 1\nprint(f\"{x}\")\n\n# %% [markdown]\n# # Two\n# more words\n\n# %%\ny = 2\n")
b = json.loads((task.workspace / "b.ipynb").read_text())
ok("plain text becomes a notebook", [(x["cell_type"], "".join(x["source"])) for x in b["cells"]] ==
   [("markdown", "# Takings\nBy month."), ("code", 'x = 1\nprint(f"{x}")'), ("markdown", "# Two\nmore words"), ("code", "y = 2")])
for i, x in enumerate(b["cells"][1::2], 1):
    x.update(outputs=[{"output_type": "stream", "name": "stdout", "text": [f"out {i}"]}], execution_count=i)
(task.workspace / "b.ipynb").write_text(json.dumps(b))
T.edit_file(c, "b.ipynb", "By month.", "By month and kind.")
b = json.loads((task.workspace / "b.ipynb").read_text())
ok("a text edit keeps the results", b["cells"][0]["source"][1] == "By month and kind." and [len(x["outputs"]) for x in b["cells"][1::2]] == [1, 1])
T.edit_file(c, "b.ipynb", "y = 2", "y = 3")
b = json.loads((task.workspace / "b.ipynb").read_text())
ok("changed code loses its old result, code before it does not", [len(x["outputs"]) for x in b["cells"][1::2]] == [1, 0])
T.edit_file(c, "b.ipynb", 'x = 1\nprint(f"{x}")', 'x = 5\nprint(x)')
ok("an edit over two lines", "x = 5\nprint(x)" in office.cells_text(task.workspace / "b.ipynb"))
T.write_file(c, "b.ipynb", "# %%\nz = 9\n", append=True)
ok("cells can be added", office.cells_text(task.workspace / "b.ipynb").endswith("# %%\nz = 9"))
try:
    T.write_file(c, "c.ipynb", '{"cells": [{"source": "a" "b"}]}')
    ok("broken JSON is not written", False)
except T.ToolError as e:
    ok("broken JSON is not written", "# %% [markdown]" in str(e) and not (task.workspace / "c.ipynb").exists())

(task.workspace / "shop.csv").write_text("date,kind,amount\n" + "".join(f"2026-01-{i:02},repair,{i}.50\n" for i in range(1, 29)) +
                                         "2026-02-01,Repair,9\n2026-02-02,sale,300\n2026-02-02,sale,300\n2026-02-03,rental,-45\n2026-02-04,rental,\n")
f = office.csv_facts(task.workspace / "shop.csv")
ok("a table's faults are said when it is read", all(x in f for x in ("1 rows repeat", "repair (28) / Repair (1)", "1 below 0", "1 empty", "does not say in which currency")))
(task.workspace / "fine.csv").write_text("name,price $\nA,1\nB,2\n")
ok("a table without faults: nothing invented", not re.search("repeat|differently|below 0|currency", office.csv_facts(task.workspace / "fine.csv")))

# a long time on the web with nothing saved: told to write, then stopped until it does
w = types.SimpleNamespace(st={}, task=types.SimpleNamespace(data={"request": "find 5 internships"}))
w._save_now = lambda: loop.Agent._save_now(w)
web = lambda name, minutes, files=(): loop.Agent._web_time(w, name, minutes * 60, list(files))  # noqa: E731
ok("ten minutes on the web: nothing said", web("browse_web", 10) == "")
ok("then it is told to save what it has", "nothing is saved yet" in web("research", 5) and "write the result file" in web("browse_web", 1) and w.st["told_save"] == 2)
ok("saved: it may look further", web("write_file", 0, ["a.md"]) == "" and w.st["told_save"] == 0 and web("browse_web", 5) == "")
ok("and is told to finish later", "finish" in web("browse_web", 9) and "since the last save" in web("browse_web", 1))
w.st, w.task.data["request"] = {}, "a thorough report about cards"
ok("asked for depth: twice as long", web("research", 20) == "" and web("research", 5) != "")

# four requests at once, with no hidden browser open yet: one browser serves them all (each used to open its own, and three stayed)
with socket.socket() as k:
    k.bind(("127.0.0.1", 0))
    at = k.getsockname()[1]
P = subprocess.Popen([PY["browser"], str(KIT / "tools/research/page_reader.py"), "--port", str(at)], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": PW}, start_new_session=True)
for _ in range(100):                                        # until it answers
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{at}/", timeout=5).read()
        break
    except OSError:
        time.sleep(0.1)
got = []


def ask(i):
    q = urllib.request.Request(f"http://127.0.0.1:{at}/read", json.dumps({"urls": [f"{W}/job/{i}"]}).encode())
    got.append(json.load(urllib.request.urlopen(q, timeout=90))["pages"])


ts = [threading.Thread(target=ask, args=(i,)) for i in range(4)]
[t.start() for t in ts]
[t.join() for t in ts]
import psutil  # noqa: E402

tree = [q.info["cmdline"] or [] for q in psutil.process_iter(["cmdline", "ppid"]) if q.pid in {c.pid for c in psutil.Process(P.pid).children(recursive=True)}]
mine = [x for x in tree if any(a.startswith("--headless") for a in x) and not any(a.startswith("--type=") for a in x)]
plat.stop_group(P)
ok("four requests at once share one hidden browser", len(got) == 4 and all("html" in v for g in got for v in g.values()) and len(mine) == 1)
done()
