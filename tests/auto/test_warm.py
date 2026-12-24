"""The start of every request is word for word the same, and its state is kept in a file (agent/warm.py). A small pretend model server, no model."""
import json
import threading
import types
from http.server import BaseHTTPRequestHandler, HTTPServer

from env import SCRATCH, done, ok, store
from aikit.agent import loop, warm
from aikit.agent import tools as T
from aikit.sandbox import Switches

calls: list[str] = []


class Fake(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        calls.append(self.path)
        if self.path == "/apply-template":
            out = {"prompt": "".join(m["content"] + "|" for m in b["messages"][:1]) + json.dumps(b["tools"]) + "<user>" + b["messages"][1]["content"]}
        elif self.path == "/tokenize":
            out = {"tokens": [ord(c) for c in b["content"]]}
        else:
            calls.append(len(b["prompt"]))
            out = {}
        d = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)

    def log_message(self, *a) -> None:
        pass


srv = HTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
slots = SCRATCH / "slots"
slots.mkdir()
warm.slot_dir = lambda: slots
held = {"ok": True}


def slot(action: str, name: str) -> bool:
    calls.append(action)
    if action == "save":
        (slots / name).write_text("x")
    return held["ok"]


sw = Switches()
choice = types.SimpleNamespace(engine="llama.cpp", port=srv.server_port, context=10 ** 6, gpus=[], variant={"id": "m", "gguf": "m.gguf"}, key=lambda: "m", vision=False, model={})
rt = types.SimpleNamespace(switches=sw, llm=types.SimpleNamespace(choice=choice, slot=slot), sandboxes=types.SimpleNamespace(mode="bwrap"))


def agent(request: str) -> loop.Agent:
    t = store.Task.new(request)
    t.data["skills_block"] = "Skills: none"
    t.messages.append({"role": "user", "content": request})
    return loop.Agent(t, rt, choice, True, lambda *a: None, lambda: False, False, "Answer in Dutch.")


a, b = agent("Make a game"), agent("Write a letter")
ra, rb = a._request(), b._request()
ok("two jobs start with the same words", ra[0] == rb[0] and a._tools() == b._tools() and "Answer in Dutch" in ra[0]["content"])
ok("what differs stands in the first message", str(a.task.workspace) in ra[1]["content"] and str(a.task.workspace) not in ra[0]["content"] and "Today is" in ra[1]["content"]
   and "MODE" in ra[1]["content"].upper() and ra[1]["content"].endswith("[The user's message]\nMake a game"))
ok("the conversation itself stays as it was", a.task.messages == [{"role": "user", "content": "Make a game"}])
a.task.messages[0]["content"] = [{"type": "text", "text": "Look"}, {"type": "image_url", "image_url": {}}]
r = a._request()[1]["content"]
ok("also with a picture in the message", isinstance(r, list) and "Today is" in r[0]["text"] and r[2]["type"] == "image_url")
ok("the window prepares exactly those words", loop.fixed_text(rt, a.groups(), "Answer in Dutch.", "Skills: none") == ra[0]["content"])

said: list[str] = []
sys_, tools = ra[0]["content"], a._tools()
ok("the first time it is read and kept", warm.use(rt, sys_, tools, said.append) and calls[-1] == "save" and "/completion" in calls and len(list(slots.iterdir())) == 1)
n = next(c for c in calls if isinstance(c, int))
ok("up to the user's message, not into it", n == len(sys_) + 1 + len(json.dumps(tools)) + len("<user>") - 2)
ok("without a card it says why it takes long", len(said) == 1 and "kept for next time" in said[0])
calls.clear()
ok("the next time it comes from the file", warm.use(rt, sys_, tools, said.append) and "restore" in calls and "/completion" not in calls and len(said) == 1)
calls.clear()
ok("other tools: read again", warm.use(rt, sys_, T.specs({"files", "research"})) and "/completion" in calls)
held["ok"] = False
calls.clear()
ok("a file the engine refuses is dropped", warm.use(rt, sys_, tools) and "/completion" in calls)
choice.engine = "strata"
ok("not for the other engine", not warm.use(rt, sys_, tools))
done()
