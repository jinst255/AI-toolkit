"""The window's newer parts: the risky switch, the benchmark window, the Updates window."""
from env import done, ok
import json

from window import A, answer, bench, dialogs, pump, update, window
import time

w = window()
rt = w.runtime
from aikit import system_ui  # noqa: E402

# ---- Work on my computer: off at start, a warning first, Cancel leaves it off
ok("the switch starts off", not w.sw_sys.isChecked() and not rt.switches.get("system"))
shown = []


def fake_exec(accept):
    def run(self):
        shown.append((self.yes.isEnabled(), self.sure.isChecked()))
        self.sure.setChecked(True)
        shown.append(self.yes.isEnabled())
        return accept
    return run


system_ui.SystemDialog.exec = fake_exec(0)
w.sw_sys.click()
pump(0.3)
ok("Cancel leaves it off", not rt.switches.get("system") and not w.sw_sys.isChecked())
ok("the button needs the tick", shown[0] == (False, False) and shown[1] is True)
system_ui.SystemDialog.exec = fake_exec(1)
w.sw_sys.click()
pump(0.3)
ok("accepted: it is on, with a note", rt.switches.get("system") and w.sw_sys.isChecked() and w.sys_note.isVisible())
w.sw_sys.click()
pump(0.3)
ok("off again without a question", not rt.switches.get("system") and not w.sys_note.isVisible())

# ---- the password now, or when a job needs it
asked = []
rt.admin.start = lambda *x: asked.append(1) or ""
for tick in (True, False):
    def tick_exec(self, tick=tick):
        self.admin.setChecked(tick)
        return 1
    system_ui.SystemDialog.exec = tick_exec
    w.sw_sys.click()
    pump(0.3)
    ok(f"password {'now' if tick else 'later'}", len(asked) == 1 and w.state["system.admin"] is tick)
    w.sw_sys.click()
    pump(0.2)

# ---- Auto, Manual, Plan
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

chat = w.panels["chat"]
ok("starts in Auto", chat.modeb.text().endswith("Auto"))
seen = []
for _ in range(3):
    QTest.keyClick(chat.input, Qt.Key_Backtab, Qt.ShiftModifier)
    seen.append((chat.modeb.text().split()[-1], w.state["agent.mode"]))
ok("Shift+Tab goes round", seen == [("Manual", "manual"), ("Plan", "plan"), ("Auto", "auto")])
chat.modeb.acts["plan"].trigger()
ok("the menu too, for every button", {b.text().split()[-1] for b in w.agent_mode_buttons} == {"Plan"} and len(w.agent_mode_buttons) >= 1)


class Job:
    id, data = "t1", {"mode": "plan"}


chat.task = Job()
w.set_agent_mode("manual")
ok("a running job follows", Job.data["mode"] == "manual")
chat.task = None
w.set_agent_mode("auto")
q = {"role": "assistant", "content": "Here is the plan.", "note": True, "ask": {"card": {"plan": "1. **Look**\n2. <b>Copy</b>"}, "choices": ["Do it", "Keep planning"], "answered": False}}
html_ = chat.note_html(q)
ok("the plan card: plan and buttons, no raw HTML from the model", "Its plan" in html_ and html_.count("answer:") == 2 and "<b>Copy</b>" not in html_)
q["ask"] = {"card": {"why": "Copy the shader", "what": "cp a <b>", "admin": True, "kind": "system", "note": ""}, "choices": ["Allow", "Don't"], "answered": False}
html_ = chat.note_html(q)
ok("the command card: exact command, and that a password follows", "cp a &lt;b&gt;" in html_ and "password" in html_ and html_.count("answer:") == 2)
q["ask"]["answered"] = True
ok("no buttons once answered", "answer:" not in chat.note_html(q))

# ---- the benchmark window
w.show_benchmark()
pump(0.3)
from aikit.bench_ui import BenchmarkDialog  # noqa: E402

d = w.findChild(BenchmarkDialog)
ok("it opens with Quick chosen", d is not None and d.kinds[0][0].isChecked() and "about" in d.kinds[0][0].text())
b = d.kinds[0][1]
# (no model on this PC: any of the list that llama.cpp runs)
v = b.found[0] if b.found else next((m, x, "llama.cpp", []) for m in b.cat["llms"] for x in m["variants"] if x.get("gguf") and not x.get("strata_model"))
nums = dict(load_s=9, model="M", size="S", variant=v[1]["id"], engine=v[2], gpus=v[3], context=32768)
b.tests = [bench.Test("chat.load", "chat", "Loading", lambda: (time.sleep(.2), dict(value="9 s", means="Fine.", rating=4, numbers=nums))[1], 1),
           bench.Test("chat.write", "chat", "Writing", lambda: dict(value="20", means="Fast.", rating=4, numbers=dict(tps=20.0, code_tps=20)), 1),
           bench.Test("video.clip", "video", "Video", None, 1, "Not downloaded.")]
d.start()
ok("the rest of the window knows it is busy", w.benching and "benchmark" in w.busy_with().lower())
d.timer.timeout.emit()
ok("it ends with a report", pump(15, lambda: d.rep is not None and d.worker is None))
pump(0.2)
ok("headline and buttons", "15 words a second" in d.head.text() and d.files_b.isVisible() and d.copy_b.isVisible() and not w.benching)
act = next((a["action"] for a in d.rep["advice"] if (a["action"] or {}).get("kind") == "chat"), None)
if act:
    w.use_chat_settings(act)
    s = w.current_settings()
    ok("Use these settings sets model, size, engine and cards", (s["variant"]["id"], s["engine"], s["gpus"], s["context"]) ==
       (act["variant"], act["engine"], act["gpus"], act["context"]))
d.again()
pump(0.2)
ok("the last benchmark is offered", d.kinds[0][1].last is not None)
d.reject()
pump(0.2)

# ---- the Updates window
update.is_clone = lambda: False                 # (this folder may be a working copy, which is never offered an update)
update.check = lambda: {"state": "new", "commit": "a" * 40, "date": "2026-12-30T10:00:00Z", "notes": "## 1.1\n- Faster", "version": "1.1 (30 Dec 2026)"}
installed = []
update.apply = lambda info, say: (say("Downloading… 1 MB"), installed.append(info["commit"]), {"setup": False})[2]
w.show_updates()
pump(0.2)
from aikit.update_ui import UpdateDialog  # noqa: E402

u = w.findChild(UpdateDialog)
ok("it says which version this is", update.version()[:3] in u.text.text() and u.go_b.text() == "Look for updates")
u.go()
ok("a new version is found", pump(5, lambda: u.worker is None) and "1.1" in u.head.text() and w.update_btn.text() == "Update ready")
u.go()
ok("installed, then Restart", pump(5, lambda: u.worker is None) and installed == ["a" * 40] and u.go_b.text() == "Restart now")
u.reject()
pump(0.1)

# ---- by itself: at every start, unless switched off; it asks once for each version and installs nothing alone
calls = []
new = {"state": "new", "commit": "c" * 40, "date": "2027-01-05T10:00:00Z", "notes": "**Fixed**\n\n- A thing", "version": "9.9 (5 Jan 2027)"}
update.check = lambda: calls.append(1) or dict(new)
opened = lambda: [x for x in w.findChildren(UpdateDialog) if x.isVisible()]    # noqa: E731
idle = lambda: w.updates.worker is None                                          # noqa: E731


def start_again():
    w.updates.at_start()
    pump(2, idle)
    pump(0.2)


w.state.pop("update.news", None)
rt.switches.set("internet", False)
w.updates.tick()
ok("nothing is looked up before the start is over", not calls)
start_again()
ok("on from the beginning, also with the AI's Internet switch off", len(calls) == 1 and w.updates.on())
u = (opened() or [None])[0]
ok("a new version: its window opens with the list", u is not None and "9.9" in u.head.text() and "A thing" in u.notes.toPlainText())
ok("Install or Later; nothing installed by itself", u.go_b.text() == "Install" and u.close_b.text() == "Later" and installed == ["a" * 40])
u.reject()
pump(0.1)
start_again()
ok("after Later: only the blue button", not opened() and w.update_btn.text() == "Update ready" and len(calls) == 2)
w.updates.tick()
pump(0.2)
ok("while open: not again before a day", len(calls) == 2)
w.show_updates()
u = opened()[0]
u.auto.click()
u.reject()
pump(0.1)
start_again()
ok("switched off: it does not look, and that is kept", len(calls) == 2 and json.loads(A.STATE.read_text())["update.auto"] is False)
w.updates.switch(True)
w.state["update.news"] = {"commit": "c" * 40, "notes": new["notes"]}
real_installed, update.installed = update.installed, lambda: {"commit": "c" * 40, "date": ""}
start_again()
u = (opened() or [None])[0]
ok("after the restart: what it brought, once", u is not None and u.head.text().startswith("Updated to") and "A thing" in u.notes.toPlainText()
   and not u.go_b.isVisible() and "update.news" not in w.state)
u.reject()
pump(0.1)
update.installed = real_installed
(update.DIR).mkdir(exist_ok=True)
(update.DIR / "went-back-from").write_text("c" * 40)
w.state["update.news"] = {"commit": "c" * 40, "notes": ""}
w.state.pop("update.asked", None)
start_again()
ok("a version that did not open: said, and not offered again", "did not open" in w.status.text() and not opened() and w.update_btn.text() == "Updates")
(update.DIR / "went-back-from").unlink()


def bad():
    raise update.UpdateError("private")


update.check = bad
start_again()
ok("a page that cannot be reached is not bothered about", not opened() and not [x for x in dialogs if "update" in x.lower()]
   and w.updates.next < time.time() + 3600)
ok("a reader is offered for a model that has none", hasattr(w, "vision_get") and A is not None and answer["yes"])
# ---- Memory: up to what the model was made for; a version that cannot do it is changed, and comes back
if w.mode["id"] != "chat":
    w.select_mode("chat")
w.model_cb.setCurrentIndex(w.model_cb.findData("qwen4-35b"))
sys_path = __import__("sys").path
sys_path.insert(0, str(A.KIT / "tests"))
from fit_scenarios import PCS  # noqa: E402
w.have = lambda v: v.get("id") in ("qwen4-balanced", "qwen4-iq3xxs")
w.machine_without_us = lambda keep=frozenset(): PCS["RTX 2070, 32 GB"]
w.machine = PCS["RTX 2070, 32 GB"]
w.chosen_gpus = lambda: [0]
w.state["qwen4-35b.variant"], w.state["llm.context"] = "qwen4-balanced", 32768
w.fill_sizes()


def memory(n):
    w.ctx_cb.setCurrentIndex(w.ctx_cb.findData(n))
    w.memory_chosen()
    return w.size_cb.currentData()


ok("Qwen4: 256K, 512K and 1M are there", [w.ctx_cb.itemData(i) for i in range(w.ctx_cb.count())][-3:] == [262144, 524288, 1048576])
ok("too big for this PC is said in the list", "too big for this PC" in w.ctx_cb.itemText(5) and "too big" not in w.ctx_cb.itemText(3))
ok("128K: the version stays", memory(131072) == "qwen4-balanced")
ok("256K on an 8 GB card: takes the version that can", memory(262144) == "qwen4-iq3xxs" and "Version changed" in w.status.text())
ok("back to 64K: your usual version again", memory(65536) == "qwen4-balanced" and "qwen4-35b.usual" not in w.state)
w.state["llm.context"] = 1048576
w.model_cb.setCurrentIndex(w.model_cb.findData("gemma4-small"))
ok("another model: the most it can read", w.ctx_cb.currentData() == 131072)
# ---- the look: the start page, icons in both looks, rounded boxes
from PySide6.QtGui import QColor  # noqa: E402
from aikit import icons  # noqa: E402
from aikit.widgets import RoundedView  # noqa: E402

w.select_mode("chat")
c = w.panels["chat"]
c.reset()
pump(0.3)
ok("an empty chat shows the start page", c.start.isVisible() and not c.view.isVisible() and len(c.start.cards) == 6)
c.start.cards[1].click()
ok("an example goes into the box", "lo-fi" in c.input.toPlainText())
c.input.clear()
c.history.extend([{"role": "user", "content": "Hi", "show": "Hi"}, {"role": "assistant", "content": "`a`\n\n| A |\n|---|\n| 1 |\n\n```\nx\n```"}])
c.render()
pump(0.3)
kinds = {k for _r, _c, k, _l in c.view._draw}
ok("with a message: the conversation, in rounded boxes", c.view.isVisible() and not c.start.isVisible() and kinds == {1, 3, 4})
ok("nothing asks for a square box", "bgcolor=\"#0" not in c.view.toPlainText() and RoundedView.bubble("#abcdef", 2) == "#02abcdef")
before = c.attachb.icon().cacheKey()
w.dark_sw.setChecked(not w.dark_sw.isChecked())
pump(0.2)
ok("icons follow the look", c.attachb.icon().cacheKey() != before)
w.dark_sw.setChecked(not w.dark_sw.isChecked())
ok("every tool has an icon of its own colour", all(QColor(icons.tool_color(m)[1]).isValid() and not icons.tile(m).isNull() for m in w.modes))
c.reset()
# ---- Help: every section has its icon, an example goes into the Agent's box, a page opens
from aikit import help as H  # noqa: E402
ok("help: every section has an icon of its own", [t for t, _ in H.sections() if t not in H.ICON and t not in H.PAGE] == [])
ok("help: no icon for a section that is gone", set(H.ICON) | set(H.PAGE) <= {t for t, _ in H.sections()})
w.show_help("What it can do")
d = w.help_dlg
n = len(d.tries)
d.follow(H.QUrl("try:0"))
pump(0.2)
ok("help: an example goes into the Agent's box, not sent", n > 5 and w.panels["chat"].input.toPlainText() == d.tries[0] and w.mode["id"] == "chat" and not d.isVisible())
w.panels["chat"].input.clear()
w.show_help("Browse for me")
d.open_page()
pump(0.2)
ok("help: Open this page", w.mode["id"] == "browser")
w.show_help("Permissions")
ok("help: no such button where there is no page", d.open_b.isHidden())
d.close()
# ---- a job runs and the results panel is open: everything fits in the window
w.select_mode("chat")
w.resize(1280, 800)
c = w.panels["chat"]
c.meter.set(17400, 32768)
c.pane.show()
pump(0.3)
c.stopb.show()
c.stopb.setText("Pause task")
c.stopb.setProperty("task", True)
c.send.setText("Tell it")
c.send.setAccessibleName("Tell it")
c.fit_row()
pump(0.3)
right = lambda b: b.mapTo(w, b.rect().topRight()).x()  # noqa: E731
ok("nothing runs off the right edge", right(c.pane) <= w.width() and right(c.send) < c.pane.mapTo(w, c.pane.rect().topLeft()).x())


def squeezed() -> list:
    """Buttons under the typing box that are cut short, or lie over the next one."""
    row = sorted((b for b in (c.modeb, c.attachb, c.windowb, c.chromeb, c.files_b, c.memb, c.schedb, c.meter, c.stopb, c.send) if not b.isHidden()), key=lambda b: b.x())
    return [(b.accessibleName(), b.width(), b.sizeHint().width()) for b in row if b.width() < b.sizeHint().width()] + \
        [(x.accessibleName(), "over", y.accessibleName()) for x, y in zip(row, row[1:]) if x.x() + x.width() > y.x()]


keep, c.context, c.visible_now = (c.context, c.visible_now), lambda: 32768, lambda: True
c.pane.hide()
c.set_usage(0)
pump(0.2)
c.set_usage(20500)                                  # in the middle of a job: only the counter changes
pump(0.2)
pump(3, lambda: not squeezed())                    # (a busy PC lays out later; what stays wrong still fails)
ok("the memory counter appears: the buttons make room", not c.meter.isHidden() and not squeezed()) or print(squeezed())
c.pane.show()
for size in (1000, 1100, 1240, 1280):
    w.resize(size, 800)
    pump(0.2)
    pump(3, lambda: not squeezed())
    ok(f"results open, {size} wide: nothing cut or on top of each other", not squeezed()) or print(squeezed())
c.context, c.visible_now = keep
from PySide6.QtGui import QFont, QFontMetrics  # noqa: E402
for b in w.mode_buttons.values():
    b.running = True
f = QFont(w.mode_buttons["read"].font())
ok("every tool's name fits on its button, also with the green dot", all(QFontMetrics(f).horizontalAdvance(b.words()) <= b.words_rect().width() for b in w.mode_buttons.values() if b.compact))
for b in w.mode_buttons.values():
    b.running = False
c.pane.hide()
w.resize(1500, 800)
pump(0.3)
ok("no button is squeezed", all(b.width() >= b.sizeHint().width() for b in (c.modeb, c.attachb, c.files_b, c.memb, c.send)))
ok("with room again, the words are back", [b.text().strip() for b in (c.attachb, c.files_b, c.stopb)] == ["Attach", "Results", "Pause task"])
c.stopb.hide()
# ---- one arrow on the settings card; the way back while the top bar is hidden
ok("one arrow on the settings card", w.top_btn.isHidden() and not w.room_btn.isHidden())
w.room_btn.click()
ok("more room: the card has the way back", not w.top_btn.isHidden() and w.header.isHidden())
w.top_btn.click()
ok("and back", w.top_btn.isHidden() and not w.header.isHidden())
# ---- how the Agent works stands under the typing box
ok("questions first, in the mode menu", c.modeb.first is not None and "asks first" not in c.modeb.text())
c.modeb.first.trigger()
ok("shown on the button and kept", "asks first" in c.modeb.text() and w.state["agent.ask_first"] is True)
c.modeb.first.trigger()
ok("Window and My Chrome beside it, while websites are ticked", not c.windowb.isHidden() and not c.chromeb.isHidden())
w.agent_tools.boxes["browse"].click()
ok("and gone when they are not", c.windowb.isHidden() and c.chromeb.isHidden())
w.agent_tools.boxes["browse"].click()
# ---- the first time a switch is used
w.state["told"] = []
for sw in (w.sw_net, w.sw_cmd):
    was = sw.isChecked()
    sw.click()
    n = w.first_note
    ok(f"{sw.text()}: said what it does, once", n.isVisible() and w.rect().contains(n.geometry()) and len(w.state["told"]) % 2 == 1)
    sw.click()
    m = w.first_note
    ok("and what off means", m is not n and sw.isChecked() == was)
    sw.click()
    ok("not a third time", w.first_note is m)
    sw.click()
m.close()
# ---- a picture in the conversation: its address leads back to the file (also C:\\... and names with spaces), and it is drawn
import re  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402
from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from aikit.panels import chat as chat_page, task_view as TV  # noqa: E402

pic = Path(tempfile.mkdtemp()).resolve() / "a pic #1 50%.png"
img = QImage(320, 180, QImage.Format_RGB32)
img.fill(0x3366CC)
img.save(str(pic))
page = TV.picture_html(pic, 300)
address = QUrl(re.search(r"<img src='([^']+)'", page)[1])
try:
    back = TV.picture_of(address)
except ValueError as e:
    back = e
ok("a picture's address leads back to its file", back == (pic, 300))
ok("an address that is not one is no picture", TV.picture_of(QUrl("chatpic:///nonsense")) is None and TV.picture_of(QUrl("file:///x.png")) is None)
view = chat_page.ChatView()
view.resize(600, 400)
view.setHtml(page)
view.show()
pump(0.3)
drawn = list(view._pics.values())
ok("and it is drawn in the conversation", len(drawn) == 1 and not drawn[0].isNull() and drawn[0].pixelColor(5, 5).blue() > 180)
view.close()
# ---- a click on a file, a sound, the task's folder, "Saved: ...": the path that arrives is the file's (on Windows Qt writes C:%5CUsers%5C...)
import html as _html  # noqa: E402
from aikit import desk, plat  # noqa: E402
from aikit.agent import tools as agent_tools  # noqa: E402
from aikit.panels import base as base_page  # noqa: E402

ws = Path(tempfile.mkdtemp()).resolve() / "a task"
(ws / "charts").mkdir(parents=True)
names = ["one.png", "charts/two pictures.png"] + (["charts/3 #1 50%.png"] if plat.WINDOWS else [])
for n in names:
    img.save(str(ws / n))
clicked, opened = [], []
real_open, chat.open_result = chat.open_result, lambda p, play=False: clicked.append((Path(p), play))
real_desk = desk.open_path, desk.show_in_folder
desk.open_path = desk.show_in_folder = lambda p: opened.append(Path(p))


def click(markup: str) -> None:
    for href in re.findall(r"href='([^']+)'", markup):
        chat.link(QUrl(_html.unescape(href)))


for n in names:
    click(TV.file_html(ws, n))
ok("a click on a result opens that file", clicked == [(ws / n, False) for n in names])
(ws / "song 1.mp3").write_bytes(b"x")
click(TV.file_html(ws, "song 1.mp3"))
ok("and on a sound", clicked[-1] == (ws / "song 1.mp3", True))
click(TV.picture_html(ws / names[1], 300))
ok("and on a picture in the text", clicked[-1] == (ws / names[1], False))
click(TV.button(f"folder:{ws}", "Task folder"))
ok("Task folder opens the task's folder", opened == [ws])
for link in re.findall(r"href='([^']+)'", base_page.saved_link(ws / names[1])):
    base_page.show_link(link)
ok("Saved: … shows the file", opened[-1] == ws / names[1])
from aikit import OUTPUTS  # noqa: E402
w.files_btn.click()
ok("My files opens the outputs folder", opened[-1] == OUTPUTS and OUTPUTS.name == "outputs")
desk.open_path, desk.show_in_folder = real_desk
chat.open_result = real_open
chat.link(QUrl("open:" + str(ws / names[1])))
pump(0.3)
ok("the results panel shows the picture, not \"renamed or removed\"", chat.pane.path == ws / names[1] and chat.pane.kind == "picture" and chat.pane.stack.currentWidget() is chat.pane.shot)
ok("its tab names the path like on Linux", chat.pane.tabs.tabToolTip(chat.pane.tabs.currentIndex()) in ("two pictures.png", "charts/two pictures.png"))
chat.pane.close_pane()
ok("files made by a command are written with /", set(agent_tools._media_in(ws)) == {*names, "song 1.mp3"})
done()
