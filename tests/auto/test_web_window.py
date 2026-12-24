"""Research with follow-ups and Browse for me in the real window, with the real signed-in browser (hidden): no internet, no model."""
import json
import time
import urllib.request

import window as V
from env import SCRATCH, done, ok
from aikit import PORTS, accounts, research, runtime
from PySide6.QtWidgets import QInputDialog

runtime.HOME = SCRATCH / "khome"
runtime.OUTPUTS = SCRATCH / "out"

runtime.OUTPUTS.mkdir()
TP = V.A.BrowserPanel.__init__.__globals__ if hasattr(V.A, "BrowserPanel") else __import__("aikit.panels.tools", fromlist=["x"]).__dict__
TP["OUTPUTS"] = runtime.OUTPUTS
w = V.window()
w.runtime.switches.set("internet", True)

# ---- research: a talk with follow-ups
w.select_mode("research")
V.pump(0.3)
p = w.panels["research"]
memories = []


def fake(q, depth, think, emit, worker, pages=None, memory=None):
    memories.append(memory)
    memory["n"] = memory.get("n", 0) + 1
    if q == "broken":
        raise RuntimeError("no net")
    emit("source", {"title": f"Page {memory['n']}", "url": f"https://a.org/{memory['n']}", "state": "used"})
    emit("answer", f"Answer {memory['n']} to {q}\n\n" + "words\n\n" * 60)


research.run = fake
w.runtime.start_searxng = lambda on: None
p.ready = lambda action: True


def ask(text):
    p.q.setPlainText(text)
    p.run()
    return V.pump(8, lambda: p.worker is None)


ok("first question", p.go.text() == "Research" and not p.newb.isEnabled() and ask("which card?") and "Answer 1" in p.view.toPlainText())
ok("the box is free for a follow-up", p.q.toPlainText() == "" and p.go.text() == "Ask" and "follow-up" in p.q.placeholderText())
ok("the follow-up knows the first one", ask("and the quietest?") and memories[0] is memories[1] and memories[1]["n"] == 2)
t = p.view.toPlainText()
ok("both are shown, the new question on top", t.index("Answer 1") < t.index("and the quietest?") < t.index("Answer 2") and p.view.verticalScrollBar().value() > 0)
ok("pages of both", p.pages.count() == 2)
ask("broken")
ok("an error keeps the talk and the question", "Answer 2" in p.view.toPlainText() and "Researching" not in p.view.toPlainText() and p.q.toPlainText() == "broken")
p.newb.click()
ok("New starts over", p.view.toPlainText() == "" and p.go.text() == "Research" and p.pages.count() == 0 and ask("x") and memories[-1]["n"] == 1)

# ---- browse for me: files, sign-ins
w.select_mode("browser")
V.pump(0.3)
b = w.panels["browser"]
b.fill_accounts()
menu = {a.text(): a for a in b.accounts_b.menu().actions()}
ok("no sign-ins yet: the switch is off and says why", not menu["Use my sign-ins in this chat"].isEnabled() and "Sign in to a site first" in menu["Use my sign-ins in this chat"].toolTip())
QInputDialog.getText = staticmethod(lambda *a, **k: ("not a site", True))
b.sign_in()
ok("not an address: said so", "Sign in to a site" in V.dialogs and not accounts.sites())


def events():
    with urllib.request.urlopen(f"http://127.0.0.1:{PORTS['browser']}/api/events?since=0", timeout=10) as r:
        return json.load(r)


if w.runtime.sandboxes.mode == "bwrap":
    QInputDialog.getText = staticmethod(lambda *a, **k: ("https://www.example.org/login", True))
    b.sign_in()
    ok("the browser for signing in opens", V.pump(60, lambda: b.worker is None) and w.runtime.browser_is(True) and not w.runtime.browser_is(False))
    ok("said what to do; the button shows it is on", any("Sign in to example.org" in e["text"] for e in b.events) and "on" in b.accounts_b.text())
    prof = accounts.ROOT / "profile"
    ok("its profile is kept apart", V.pump(15, lambda: (prof / "Default").is_dir()) and not (runtime.HOME / "browser").exists())
    (prof / "mark").write_text("x")
    w.runtime.start_browser_ui("m", lambda s: None, signed_in=False)
    ok("the empty browser is another one", w.runtime.browser_is(False) and (runtime.HOME / "browser/profile").is_dir() and (prof / "mark").exists())
    w.runtime.start_browser_ui("m", lambda s: None, signed_in=True)
    time.sleep(1)
    ok("sign-ins are still there after a restart", (prof / "mark").exists() and events()["events"] == [])
    b.forget()
    ok("Forget deletes them and closes the browser", not accounts.ROOT.joinpath("profile").exists() and not w.runtime.running("browser") and not b.signed_in)
cv = SCRATCH / "resume.pdf"
cv.write_text("cv")
TP["pick"] = lambda *a, **k: str(cv)
b.add_file()
ok("files are counted on the button", b.files_b.text() == "Files (1)")
b.fill_files()
[a for a in b.files_b.menu().actions() if "resume" in a.text()][0].trigger()
ok("and can be taken out", b.files == [] and b.files_b.text() == "Files")
# ---- the browser's window: shown to start with; one switch for Browse and Agent, also while the browser runs
told, sw = [], w.runtime.switches
w.runtime.running = lambda name: name == "browser"
runtime.urllib.request.urlopen, real = lambda r, timeout=0: told.append((r.full_url, json.loads(r.data))) or open("/dev/null"), urllib.request.urlopen
box = w.panels["chat"].windowb
ok("the browser is shown, unless the user says otherwise", b.window_b.text() == "Window" and not box.hide_a.isChecked() and
   w.runtime.browser_window() == {"hidden": False, "no_checks": False})
b.window_b.hide_a.trigger()
ok("Hidden in Browse is hidden in Agent too", V.pump(3, lambda: b.window_b.text() == "Hidden" and box.hide_a.isChecked() and told))
ok("the running browser hears it at once", told[-1][0].endswith("/api/window") and told[-1][1]["hidden"] is True)
box.show_a.trigger()
ok("and back again from Agent", V.pump(3, lambda: b.window_b.text() == "Window" and told[-1][1]["hidden"] is False))
b.window_b.checks_a.trigger()
ok("robot checks: asking can be switched off", V.pump(3, lambda: told[-1][1]["no_checks"] is True) and not b.window_b.checks_a.isChecked())
b.window_b.checks_a.trigger()
urllib.request.urlopen = real
del w.runtime.running
w.runtime.stop_all()
done()
