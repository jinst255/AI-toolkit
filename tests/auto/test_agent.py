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
done()
