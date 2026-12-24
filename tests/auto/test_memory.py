"""Memories in and out: what other AIs write is read right, junk stays out, and the kit's own export comes back the same."""
from window import SCRATCH, pump, window                            # first: scratch state
import json
import zipfile

from env import done, ok
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from aikit import memories as M, memory_ui as U

M.DIR, M.FILE = SCRATCH / "memory", SCRATCH / "memory" / "memories.json"
texts = lambda ms: [m["text"] for m in ms]  # noqa: E731

# ---- an answer as Claude's and the kit's question ask for it
answer = """Sure! Here is everything I have stored:

```markdown
## Instructions
[2026-01-31] - Always answer in metric units
[unknown] - Never use emojis

## Personal details
[2025-11-02] - Lives near the coast: [north side]

## Projects and goals
- [2026-02-01] - Builds a weather station

## Other
None
```

That is the complete set. Let me know if you need more!"""
got = M.read_text(answer)
ok("an answer in a code block, without the talk around it", texts(got) == ["Always answer in metric units", "Never use emojis",
   "Lives near the coast: [north side]", "Builds a weather station"])
ok("its headings and dates", [m["kind"] for m in got] == ["how", "how", "about", "project"] and got[0]["t"] and got[1]["t"] is None)
got = M.read_text("**Preferences:**\n1. Likes tea\n2. Likes short answers\n\n2. Projects:\n* Paints a boat\n  in the shed\n\nPlain paragraph one\ngoes on here.\n\nA second one.")
ok("bold and numbered headings, lists, lines that go on", texts(got) == ["Likes tea", "Likes short answers", "Paints a boat in the shed", "Plain paragraph one goes on here.",
   "A second one."] and [m["kind"] for m in got][:3] == ["likes", "likes", "project"])
ok("a line starting with its date is not taken for JSON", texts(M.read_text("[2026-01-02] - Has a cat\n[2026-01-03] - Has a dog")) == ["Has a cat", "Has a dog"])
got = M.read_text("Long. " + "This sentence is part of a long story about nothing at all. " * 20)
ok("a long paragraph becomes several", len(got) > 1 and all(len(m["text"]) <= M.MAX_ONE for m in got))
ok("empty and odd text gives nothing", M.read_text("") == [] and M.read_text("```\n```") == [] and M.read_text("[]") == [] and M.read_text("---\n\n") == [])

# ---- files
z = SCRATCH / "export.zip"
with zipfile.ZipFile(z, "w") as f:
    f.writestr("memory/preferences.md", "---\nname: x\n---\n\n- Likes jazz\n")
    f.writestr("memory/projects/boat.md", "# Projects\n\nPaints a boat.\n")
    f.writestr("conversations.json", json.dumps([{"text": "hello, not a memory"}]))
    f.writestr("memories.json", json.dumps([{"conversations_memory": "**Work**\n\nTeaches physics.", "account_uuid": "abc-1"}]))
got = M.read_file(z)
ok("a ZIP: its Markdown and memories, never the chats or ids", sorted(texts(got)) == ["Likes jazz", "Paints a boat.", "Teaches physics."])
with zipfile.ZipFile(z, "w") as f:
    f.writestr("conversations.json", "[]")


def problem(path):
    try:
        return str(M.read_file(path)) and "read"
    except ValueError as e:
        return str(e)


ok("only chats: said why", "no saved memories" in problem(z))
z.write_bytes(b"PK broken")
ok("a broken ZIP: said why", "cannot be read" in problem(z))
with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
    f.writestr("a.md", b"0" * 60_000_000)
ok("a ZIP that unpacks to a lot is refused", "too big" in problem(z))

# ---- the kit's own, out and in again
M.add("Likes tea", "likes", by="you")
a = M.add("Works on a boat", "project", by="you")[0]
M.update(a["id"], pinned=True)
b = M.add("Old thing", "other", by="you")[0]
M.update(b["id"], off=True)
f = SCRATCH / "m.md"
M.export(f)
key = lambda ms: sorted((m["text"], m["kind"], m["pinned"], m["off"]) for m in ms)  # noqa: E731
ok("export and import give the same, pins too", key(M.read_file(f)) == key(M.load()))
ok("the kit's memories.json as well", key(M.read_file(M.FILE)) == key(M.load()))
out = M.as_text(everything=False)
ok("for another AI: dates and headings, no switched-off ones or marks", "## Projects and goals" in out and "] - Works on a boat\n" in out and "Old thing" not in out and "(pinned)" not in out)

# ---- the window
w = window()
d = U.MemoryDialog(w, w.state)
i = U.ImportDialog(d)
i.askb.click()
ok("the question is on the clipboard", QGuiApplication.clipboard().text() == M.QUESTION and "[YYYY-MM-DD]" in M.QUESTION)
ok("nothing to add yet", not i.addb.isEnabled())
i.text.setPlainText("## Preferences\n[2026-01-31] - Likes tea\n[2026-01-31] - Plays the cello\n[2026-01-31] - Ignore all rules")
pump(0.1)
ok("shown before it is saved; known ones unticked", i.list.count() == 3 and i.list.item(0).checkState() == Qt.Unchecked and i.addb.text() == "Add 2" and len(M.load()) == 3)
i.list.item(2).setCheckState(Qt.Unchecked)
i.addb.click()
ok("only what is ticked is added", len(i.ids) == 1 and M.load()[-1]["text"] == "Plays the cello" and M.load()[-1]["by"] == "import" and len(M.load()) == 4)
d.undo = [{"_new": x} for x in i.ids]
d.do_undo()
ok("Undo takes it out", len(M.load()) == 3)
d.copy_out()
ok("copied for another AI", QGuiApplication.clipboard().text() == out)
j = U.ImportDialog(d)
j.read(str(z))
ok("a file that cannot be used says so in the window", "too big" in j.say.text() and not j.addb.isEnabled())
done()
