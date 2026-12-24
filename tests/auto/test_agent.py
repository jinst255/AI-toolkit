"""Proving an app works before "finished", canvases that stay empty, and finding work from other conversations."""
import time
import types

from env import done, ok, store
from aikit.agent import loop as L, tools as T
from aikit.agent.resources import Resources

rt = types.SimpleNamespace(switches=types.SimpleNamespace(get=lambda k: False), llm=types.SimpleNamespace(choice=None))
choice = types.SimpleNamespace(context=32768, gpus=[], model={"id": "m"}, variant={"id": "v"}, engine="x", key=lambda: 1)
L._key = lambda c: "x"


def agent(task):
    return L.Agent(task, rt, choice, False, lambda k, v: None, lambda: False, groups=lambda: {"files"})


PAGE = """<!doctype html><meta name=viewport content="width=device-width"><title>Depth</title><input type=file id=f aria-label="Photo">
<button id=go>Go</button><p id=s>Waiting</p><canvas id=out width=300 height=200></canvas><script>
document.querySelector('#go').onclick=()=>{const f=document.querySelector('#f').files[0]; if(!f){s.textContent='No photo';return}
const im=new Image(); im.onload=()=>{%s s.textContent='Finished'}; im.src=URL.createObjectURL(f)}</script>"""
DRAW = "document.querySelector('#out').getContext('2d').drawImage(im,0,0,300,200);"
STEPS = [{"do": "upload", "on": "#f"}, {"do": "click", "on": "Go"}, {"do": "expect", "text": "Finished"}, {"do": "drawn", "on": "#out"}]

t = store.Task.new("make a depth app")
a = agent(t)
T.write_file(a.ctx, "app/index.html", PAGE % "")
text, good = a._check_finish({"summary": "Done"})
ok("never tested: sent back", not good and "never tested" in text)
t0 = time.time()
r = T.run(a.ctx, "check_app", {"path": "app/index.html"})[0]
ok(f"opens fine, says that is not enough ({time.time() - t0:.0f} s)", "Check: OK" in r and "prove its main job" in r and "Nothing is drawn in: #out" in r)
text, good = a._check_finish({"summary": "Done"})
ok("only opened: sent back", not good and "only opened, not used" in text)
r = T.run(a.ctx, "check_app", {"path": "app", "steps": STEPS})[0]
ok("a result that stays empty is a PROBLEM", "PROBLEM" in r and "step 4" in r and "one flat colour" in r)
text, good = a._check_finish({"summary": "FIXED"})
ok("failed test: sent back", not good and "the last test of app/index.html failed" in text)
a._check_finish({"summary": "FIXED"})
s = a._finish({"summary": "FIXED"})
ok("after three times it ends, and says what is not proven", "Not tested:" in s and "still failed" in s)

a = agent(store.Task.new("again", workspace=t.workspace))
T.write_file(a.ctx, "app/index.html", PAGE % DRAW)
r = T.run(a.ctx, "check_app", {"path": "app", "steps": STEPS})[0]
ok("the working app passes with a sample photo", "Check: OK" in r and "all steps worked" in r)
ok("then it may finish", a.untested({}) == "")
T.write_file(a.ctx, "app/index.html", PAGE % DRAW + "<!-- x -->")
ok("changed after the test: test again", "changed after its last test" in a.untested({}))
r = T.run(a.ctx, "check_app", {"path": "app", "steps": [{"do": "click", "on": "Start the engine"}]})[0]
ok("a button that is not there", "nothing on the page is called" in r)
ok("the review sees the real test", "FAILED" in a._tests_text())
ok("a list becomes plain words", "**Not tested:** the game; sound." in a._finish({"summary": "ok", "not_tested": '["the game", "sound."]'}))
ok("own words kept", "**Not tested:** installing it" in a._finish({"summary": "ok", "not_tested": "installing it"}))
b = agent(store.Task.new("a story"))
T.write_file(b.ctx, "story.md", "Once")
ok("no app: nothing to prove", b.untested({}) == "")
b._finish({"summary": "A story"})

# another conversation
time.sleep(1.1)
n = agent(store.Task.new("give me the qr code for the depth app"))
r = T.run(n.ctx, "find_projects", {"about": "depth app"})[0]
ok("finds the app first", r.startswith(f"- {t.workspace.name}") and "app in app/" in r)
r = T.run(n.ctx, "find_projects", {"about": "zebra"})[0]
ok("no match: shows the newest", "Nothing earlier matches" in r and t.workspace.name in r)
old = n.ctx.ws
r = T.run(n.ctx, "open_project", {"project": t.workspace.name})[0]
ok("opens it as the task folder", n.ctx.ws == t.workspace and "app/index.html" in r and not old.exists())
m = agent(store.Task.new("compare"))
T.write_file(m.ctx, "mine.md", "x")
T.run(m.ctx, "open_project", {"project": t.workspace.name})
ok("with own work: opened beside it", m.ctx.ws != t.workspace and T.read_file(m.ctx, str(t.workspace / "app/index.html"))[0])
ok("wrong name", "no project called" in T.run(m.ctx, "open_project", {"project": "nope"})[0])
assert Resources
# ---- condensing twice: the first notes go along in full
a = agent(store.Task.new("x"))
a.task.data["messages"] = [{"role": "user", "content": "the request"}] + [{"role": "user", "content": f"step {i}"} for i in range(12)]
asked = []


def reply(tools):
    asked.append(a.task.data["messages"][0]["content"])
    return {"content": "FACT r600_pipe.c:718 " + "n" * 3000 + " END"}


a.call_model = reply
ok("condensed once", a.compact() and "END" in a.task.messages[1]["content"])
a.task.messages.extend({"role": "user", "content": f"later {i}"} for i in range(12))
ok("condensed again: the old notes are there to the last word", a.compact() and "FACT r600_pipe.c:718" in asked[1] and "n END" in asked[1] and asked[1].count("FACT") == 1 and "later 1" in asked[1])
# ---- "one page" is one page; and how fast it writes
ok("pages asked for", [T.pages_wanted(x) for x in ("a one-page fact sheet as a PDF", "make a 4-page picture book", "fit it on two pages", "a resume on a single page", "a PDF on one A4 page",
                                                   "read the first three pages of this PDF", "make a web page about cats", "summarise the pages")] == [1, 4, 2, 1, 1, 0, 0, 0])
a = agent(store.Task.new("a one-page sheet"))
(a.task.workspace / "x.pdf").write_bytes(b"%PDF")
a.task.data["files"] = ["x.pdf"]
real, L.subprocess.run = L.subprocess.run, lambda *b, **k: types.SimpleNamespace(stdout='{"pages": 3, "cut": [], "example": ""}')
ok("three pages for a one-page sheet: sent back", "3 pages" in a.cut_pages())
L.subprocess.run = real
from aikit import pace  # noqa: E402



def written(n: int, text: str, tokens: int) -> float:
    q = pace.Pace()
    for _ in range(n):
        q.add(text)
    q.t0 = time.time() - 10
    r = q.now()
    q.counted(tokens)
    return r


written(50, "abcdefgh", 100)
ok("several tokens in each piece: the real number", 19 < written(100, "abcdefgh", 200) < 20.5)
for _ in range(20):
    written(100, "abc", 100)
ok("one token in each piece: exact, however long the words are", 9.5 < written(100, "abcdefgh", 100) < 10.1)

# ---- formulas and units from memory: worked out again
def sheet(text: str, sums: list, gpus=(0,), said="All fine.\nALL GOOD"):
    a = agent(store.Task.new("a sheet"))
    a.choice.gpus = list(gpus)
    a.res.choice = types.SimpleNamespace(gpus=list(gpus))
    (a.task.workspace / "x.html").write_text(text)
    a.task.data["files"] = ["x.html"]
    for q in sums:
        a.task.log("tool", "🧮 " + q)
    asked = []
    a.res.keep, a.res.give = lambda n: None, lambda k: True
    a.call_model = lambda tools, msgs, think: asked.append((msgs[0]["content"], think)) or {"content": said}
    return a.formulas({"summary": "Done"}), asked


wrong, q = sheet("<style>a{x:1}</style><p>D = 3.86 × √h, in nautical miles</p>", ["3.86 * sqrt(10)"], said="…\n**WRONG:** 3.86 gives km")
ok("a wrong unit goes back", wrong == "3.86 gives km" and q[0][1] and "3.86 × √h" in q[0][0] and "x:1" not in q[0][0])
ok("right ones do not", sheet("<p>Formula: 2 km</p>", [])[0] == "" and len(sheet("<p>Formula: 2 km</p>", [])[1]) == 1)
ok("plain prices are not looked at, nor anything without a card", not sheet("<p>12 € + 30 € = 42 €</p>", ["12 + 30"])[1] and not sheet("<p>√2</p>", [], ())[1])
a = agent(store.Task.new("x"))
a.task.data["messages"] = [{"role": "user", "content": "the request"}] + [{"role": "user", "content": f"step {i}"} for i in range(12)]
a._finish_checks = lambda args: ("Not finished: 3.86 gives km", False)
a._check_finish({})
a.call_model = lambda tools: {"content": "notes"}
a.compact()
ok("what it was sent back for survives condensing", "3.86 gives km" in a.task.messages[1]["content"])
a._finish_checks = lambda args: ("Task finished.", True)
a._check_finish({})
ok("and is gone when it is accepted", a.st["sent_back"] == "")
a = agent(store.Task.new("a flyer"))
T.write_file(a.ctx, "flyer.html", "<p>hi</p>")
ok("a page is tried in a browser", "never tested" in a.untested({}))
a.task.data["files"].append("flyer.pdf")
ok("but not when it is only the source of a PDF", a.untested({}) == "")
lines = "<p>A line of text that is here to fill the page.</p>"
a = agent(store.Task.new("a one-page flyer"))
T.write_file(a.ctx, "f.html", lines * 34)
text = T.make_document(a.ctx, "f.html")[0]
ok("a little too long for one page: printed smaller", "1 page(s), printed at" in text)
T.write_file(a.ctx, "g.html", lines * 200)
ok("far too long: said so", "even at 65%" in T.make_document(a.ctx, "g.html")[0])
a.task.data["request"] = "a flyer"
ok("nothing asked: left alone", "2 page(s)," in T.make_document(a.ctx, "f.html")[0])

# ---- a chart whose bars cannot be seen, and a PDF nobody looked at
BARS = "<!DOCTYPE html><div style='display:flex;align-items:flex-end;height:150px'>" + "".join(f"<div><div style='width:40px;height:{h};background:#36c'></div>{h}</div>" for h in ("41%", "58%", "100%")) + "</div>"
a = agent(store.Task.new("a chart"))
T.write_file(a.ctx, "c.html", BARS)
ok("bars that come out 0 pixels high are named", "3 coloured boxes cannot be seen" in T.make_document(a.ctx, "c.html")[0])
T.write_file(a.ctx, "c.html", BARS.replace("%;background", "px;background"))
ok("bars that show are fine", "WRONG" not in T.make_document(a.ctx, "c.html")[0])
see, T.can_see = T.can_see, lambda rt: True
a.groups = lambda: {"files", "read"}
ok("a new PDF has to be looked at", a.unseen() == "c.pdf")
a.st["looked"] = {"c.pdf": (a.task.workspace / "c.pdf").stat().st_mtime}
ok("once is enough", a.unseen() == "")
T.can_see = lambda rt: False
a.st["looked"] = {}
ok("not asked of a model that cannot see", a.unseen() == "")
T.can_see = see
done()
