"""Several chats at once: switching while the Agent works, messages that wait, and closing without a freeze."""

import json
import random
import threading
import time

from env import done, ok
from window import A, C, pump, qa, window
from PySide6.QtCore import QTimer

from aikit.agent import store

for n in range(5):
    (C.PAST / f"chat-20261220-22115{n}.json").write_text(
        json.dumps(
            {
                "title": f"Old chat {n}",
                "time": time.time() - 9999 - n,
                "history": [
                    {"role": "user", "content": f"Old question {n}"},
                    {"role": "assistant", "content": f"Old answer {n}"},
                ],
            }
        )
    )
old_chat = C.PAST / "chat-20261220-221152.json"
w = window()
ch = w.panels["chat"]
# fake model: loaded, and an agent that logs until told to stop
w.model_ready = lambda: True
w.runtime.llm.choice = type(
    "X", (), dict(context=32768, thinking=False, port=1, model={"title": "m"}, variant={"title": "v"}, engine="llama.cpp")
)()
w.ensure_running = lambda mid, act: True


class FakeAgent:
    release = threading.Event()
    seen = []
    ask = None

    def __init__(s, task, rt, choice, keep, emit, stopped, think, instr, groups=None, inbox=None, wants_compact=None):
        s.t, s.emit, s.stopped, s.inbox = task, emit, stopped, inbox

    def run(s):
        i = 0
        while not s.release.is_set() and not s.stopped():
            e = s.t.log("tool", f"📝 Wrote f{i}.md", name="write_file", ok=True, result="", files=[], seconds=0.0)
            s.emit("say", f"step {i}")
            s.emit("log", e)
            s.emit("usage", {"total": 5000 + i})
            FakeAgent.seen += [(s.t.id, n) for n in s.inbox()]
            if FakeAgent.ask:
                FakeAgent.ask = None
                s.emit("question", {"question": "Blue or red?", "choices": ["Blue", "Red"], "default": "Blue", "minutes": 0})
            i += 1
            time.sleep(0.03)
        if s.stopped():
            s.t.status = "stopped"
        else:
            s.t.status = "done"
            s.t.data["summary"] = f"Did: {s.t.data['request']}"
        s.emit("done", "")


C.Agent = FakeAgent


def send(t):
    ch.input.setPlainText(t)
    ch.ask()
    pump(0.15)


ch.bar.ask_first.setChecked(False)
ch.reset()
pump()
send("Job A")
a = ch.shown
ok("A runs here", ch.task_here())
ch.open_past(old_chat)
pump(0.3)
b = ch.shown
ok("switched to an old chat", b is not a and len(b.history) > 0 and "Job A" not in ch.view.toPlainText())
ok("A still running", ch.task_running() and not ch.task_here())
ok("bar shows A", ch.away.isVisible() and "Job A" in ch.away.text())
ok("no Pause button in B, Send is Send", not ch.stopb.isVisible() and ch.send.text() == "Send" and ch.send.isEnabled())
n = len(b.history)
send("Message for B while A works")
ok("B's message waits", ch.queued is not None and ch.queued.get("queued") and not FakeAgent.seen)
ok("bubble says so", "goes out by itself" in ch.view.toPlainText())
ch.cancel()
pump()
ok(
    "Stop takes it back, A goes on",
    ch.input.toPlainText() == "Message for B while A works" and len(b.history) == n and ch.task_running(),
)
FakeAgent.ask = 1
pump(0.3)
ok("question shows in bar", "asks you" in ch.away.text())
ch.away_link("open")
pump(0.2)
ok(
    "back in A, live",
    ch.shown is a and ch.task_here() and "Working on it" in ch.view.toPlainText() and "Blue or red" in ch.view.toPlainText(),
)
m = next(m for m in a.history if m.get("ask"))
ch.answer_choice(f"answer:0:{id(m)}")
pump(0.2)
ok("answer reached A's agent", any(x[1] == "Blue" for x in FakeAgent.seen))
send("use green too")
ok("note reached the agent", any("green" in x[1] for x in FakeAgent.seen))
ch.reset()
pump(0.1)
c = ch.shown
ok("New chat leaves A running, no question", c is not a and ch.task_running())
send("Job C")
ok("C waits", ch.queued is not None)
ch.fill_past()
FakeAgent.release.set()
pump(0.2)
FakeAgent.release.clear()
ok(
    "A done in its own history",
    any(m.get("content") == "Did: Job A" for m in a.history) and not any("Job A" in str(m) for m in c.history),
)
pump(1.6)
ok("C went out by itself", ch.task_here() and ch.task.data["request"] == "Job C" and ch.queued is None)
f = a.file
j = json.loads(f.read_text())
ok("A's file has the result", any(m.get("content") == "Did: Job A" for m in j["history"]))
ch.open_past(f)
pump(0.2)
ok("open A from History", "Did: Job A" in ch.view.toPlainText() and not ch.away.text().startswith("✅"))
ch.fill_past()
FakeAgent.release.set()
pump(0.2)
FakeAgent.release.clear()
ok("bar: C done", "is done" in ch.away.text())
ch.away_link("open")
pump(0.1)
ok("C opened", any(m.get("content") == "Did: Job C" for m in ch.history) and not ch.away.isVisible())
names = [x.name for x in C.PAST.glob("*.json")]
titles = [json.loads(x.read_text())["title"] for x in C.PAST.glob("*.json")]
ok("no doubles in History", titles.count("Job A") == 1 and titles.count("Job C") <= 1)
# rapid switching during a run
send("Job D")
d = ch.shown
fl = sorted(C.PAST.glob("*.json"))
for i in range(40):
    ch.open_past(random.choice(fl))
    pump(0.01)
ok("40 fast switches, D still runs", ch.task_running() and ch.worker.conv is d)
ch.stop_task()
pump(0.2)
ok("pause from elsewhere (task_guard)", not ch.task_running())
ch.wait_for_model(ch.task_conv[0])
ok("carries on in D", ch.carry_conv is d)
ch.on_started()
pump(0.3)
ok("resumed in D", ch.task_running() and ch.worker.conv is d)


# ---- closing while a task runs and the model is slow to unload
def slow():
    time.sleep(3)


w.runtime.llm.stop = slow
w.runtime.llm.choice = None
quit_at = []
qa.aboutToQuit.connect(lambda: quit_at.append(time.time()))
CL = A.CLOSING
t0 = time.time()
w.close()
dt = time.time() - t0
ok(f"close returned in {dt * 1000:.0f} ms, window hidden", dt < 0.3 and not w.isVisible())
ok("marker written", CL.exists())
worst = 0
t = time.time()
beat = [time.time()]


def b_():
    global worst
    worst = max(worst, time.time() - beat[0])
    beat[0] = time.time()


tm = QTimer(interval=20, timeout=b_)
tm.start()
qa.exec()
ok(f"ended {time.time() - t0:.1f} s later; longest freeze {worst * 1000:.0f} ms", worst < 0.3)
st = json.loads((store.TASKS / f"{ch.task_conv[0]}.json").read_text())["status"]
ok(f"task paused for next time ({st})", st == "interrupted")
ok("marker gone", not CL.exists())
done()
