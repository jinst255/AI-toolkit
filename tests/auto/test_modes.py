"""Auto, Manual and Plan, the safety check, and administrator commands with one password. No model and no password window:
the check's answers are given here, and the helper runs as this user in the closed box of env.py."""
import os
import sys

if os.name == "nt":
    print("SKIP: Linux commands (on Windows: test_system_windows.py and test_rules_windows.py)")
    sys.exit(0)

import threading  # noqa: E402
import time  # noqa: E402
import types  # noqa: E402

from env import FAKE_HOME, done, ok, store
from aikit.agent import admin, modes, system
from aikit.agent import tools as T
from aikit.runtime import _Spawner
from aikit.sandbox import Switches

sw = Switches()
sw.set("internet", True)
sw.set("system", True)
rt = types.SimpleNamespace(switches=sw, spawner=_Spawner(), sandboxes=types.SimpleNamespace(mode="bwrap"),
                           llm=types.SimpleNamespace(choice=None), admin=admin.Admin())
sw.listeners.append(lambda n, on: rt.admin.stop() if n == "system" and not on else None)
boxed = system.command_line                      # (administrator commands too: in the same closed box, as this user)
system.command_line = lambda command, admin, net, timeout, bwrap: boxed(command, False, net, timeout, bwrap)
asked, answers, judged, verdicts, events = [], [], [], [], []


def new(mode, request="Install the shaders"):
    t = store.Task.new(request)
    t.data["mode"] = mode
    c = T.Ctx(t, None, rt, lambda s: None, lambda: False, lambda: {"system", "files", "commands", "browse", "pictures"})
    c.ask = lambda q, ch, d, m, card=None: (asked.append((card, ch)), answers.pop(0) if answers else "Allow")[1]
    c.judge = lambda msgs: (judged.append(msgs), verdicts.pop(0) if verdicts else (True, ""))[1]
    c.event = lambda k, v: events.append((k, v))
    return t, c


# ---- Auto: no questions
task, ctx = new("auto")
run = lambda n, **a: T.run(ctx, n, a)[0]  # noqa: E731
(FAKE_HOME / "save.dat").write_text("world")
r = run("computer_command", command="mkdir ~/mods && cp ~/save.dat ~/mods/", why="Make the folder")
ok("auto: a change runs without a question", "exit code 0" in r and (FAKE_HOME / "mods/save.dat").exists() and not asked and len(judged) == 1)
text = judged[-1][1]["content"]
ok("the check sees the request, the command and what is there", "Install the shaders" in text and "cp ~/save.dat" in text and "a file of 5 bytes" in text
   and "nothing is overwritten" in text)
run("computer_command", command="cat ~/save.dat", why="Look")
ok("looking is not checked", len(judged) == 1)
verdicts[:] = [(False, "it deletes the user's world")]
r = run("computer_command", command="rm ~/save.dat", why="Clean up")
ok("a stopped change does not run, and says why", "deletes the user's world" in r and (FAKE_HOME / "save.dat").exists() and not asked)
n = len(judged)
run("computer_command", command="rm  ~/save.dat", why="Really needed, the user said so")
ok("the same command is not argued about twice", len(judged) == n and (FAKE_HOME / "save.dat").exists())
verdicts[:] = [(False, "no")]
answers[:] = ["Don't"]
r = run("computer_command", command="rm -f ~/save.dat", why="x")
ok("stopped three times in a row: the user decides", len(asked) == 1 and "stopped 3 changes" in asked[0][0]["note"] and "said no" in r)
verdicts[:] = [(None, "")]
answers[:] = ["Allow"]
r = run("computer_command", command="touch ~/x1", why="x")
ok("no answer from the check: the user decides", len(asked) == 2 and "gave no answer" in asked[1][0]["note"] and (FAKE_HOME / "x1").exists())
ok("never-list still holds in auto", "never done" in run("computer_command", command="rm -rf ~", why="x") and "never done" in run(
    "computer_command", command="cat ~/.ssh/id_rsa", why="x"))
for reply, want in (("OK", True), ("OK.", True), ("**OK**", True), ("BLOCK: deletes saves", False), ("<think>OK?</think>BLOCK - bad", False), ("It is fine", None), ("", None),
                    ("OK\nBLOCK: but it also sends files", False)):
    ok(f"answer read: {reply!r}", modes.verdict(reply)[0] is want)
task.data["schedule"] = "x"
task.data["mode"] = "manual"
ok("a scheduled job never waits for a click", modes.of(task) == "auto")

# ---- administrator: one password
task, ctx = new("auto")
ok("no rights at first", not rt.admin.up())
r = run("computer_command", command="touch ~/root1 && id -u", why="x", as_admin=True)
pid = rt.admin.p.pid
ok("administrator command runs through the helper", "exit code 0" in r and (FAKE_HOME / "root1").exists() and rt.admin.up())
r = run("computer_command", command="echo two; exit 3", why="x", as_admin=True)
ok("the second one asks nothing", "exit code 3" in r and "two" in r and rt.admin.p.pid == pid)
t = time.time()
r = run("computer_command", command="sleep 30", why="x", as_admin=True, timeout=5)
ok("its time limit", time.time() - t < 9 and "timed out" in r)
threading.Timer(1, lambda: sw.set("system", False)).start()
t = time.time()
r = run("computer_command", command="sleep 30; touch ~/late", why="x", as_admin=True)
ok("switching off ends the command and the rights", time.time() - t < 6 and not rt.admin.up() and rt.admin.p.wait(5) is not None)
sw.set("system", True)
admin.PKEXEC[:] = ["sh", "-c", "exit 126", "x"]
r = run("computer_command", command="touch ~/root2", why="x", as_admin=True)
ok("closed password window: not run, not recorded", "password window was closed" in r and not (FAKE_HOME / "root2").exists() and
   "root2" not in str(task.data["system_changes"]))
admin.PKEXEC[:] = []

# ---- Manual
asked.clear()
task, ctx = new("manual")
answers[:] = ["Allow all “cp”"]
run("computer_command", command="cp ~/save.dat ~/c1", why="x")
ok("offers all like this", asked[-1][1] == ["Allow", "Allow all “cp”", "Allow all in this task", "Don't"] and (FAKE_HOME / "c1").exists())
run("computer_command", command="cp ~/save.dat ~/c2", why="x")
ok("and then does not ask for those", len(asked) == 1 and (FAKE_HOME / "c2").exists())
answers[:] = ["Don't"]
run("computer_command", command="mv ~/c2 ~/c3", why="x")
ok("but for others it does", len(asked) == 2 and (FAKE_HOME / "c2").exists())
ok("nothing that starts other programs counts as “like this”", modes.like("bash x.sh") is None and modes.like("rm a") is None and modes.like(
    "find . -delete") is None and modes.like("./x") is None and modes.like("flatpak install -y a b && cp a b | grep x") == ["flatpak install", "cp"])
answers[:] = ["Don't"]
ok("the task folder's own files need no question", "Error" not in run("write_file", path="a.txt", content="x") and len(asked) == 2)
ok("sandboxed commands ask", "said no" in run("run_command", command="touch b") and asked[-1][0]["kind"] == "box")
answers[:] = ["Don't"]
ok("websites ask", "said no" in run("browse_web", task="order a pizza") and asked[-1][0]["kind"] == "web")

# ---- Plan
asked.clear()
task, ctx = new("plan")
ok("plan: looking works", "world" in run("computer_command", command="cat ~/save.dat", why="x"))
ok("plan: changing does not", all("Plan mode" in run(n, **a) for n, a in (
    ("computer_command", {"command": "touch ~/p", "why": "x"}), ("write_file", {"path": "a", "content": "b"}), ("run_command", {"command": "touch b"}),
    ("make_picture", {"prompt": "x"}), ("computer_file", {"path": "~/p", "new_text": "x", "why": "x"}))) and not (FAKE_HOME / "p").exists() and not asked)
answers[:] = ["also back up the saves"]
r = run("present_plan", plan="1. Install Iris", steps=["Install Iris"])
ok("a wish changes the plan, nothing starts", "Not approved" in r and "back up the saves" in r and modes.of(task) == "plan")
answers[:] = ["Keep planning"]
ok("keep planning", "keep planning" in run("present_plan", plan="x", steps=["a"]) and modes.of(task) == "plan")
answers[:] = ["Do it"]
r = run("present_plan", plan="1. Install Iris\n2. Back up", steps=["Install Iris", "Back up"])
ok("Do it: Auto, with its steps", "approved" in r and modes.of(task) == "auto" and [s["step"] for s in task.plan] == ["Install Iris", "Back up"] and
   ("mode", "auto") in events)
ok("the check knows the approved plan", "Back up" in modes.question(task, "x", "", False, [])[1]["content"])
task, ctx = new("plan")
answers[:] = ["Do it, but ask me before each change"]
run("present_plan", plan="1. a", steps=["a"])
ok("or Manual", modes.of(task) == "manual")
rt.admin.stop()
done()
