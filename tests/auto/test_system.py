"""Working on the user's computer: asking, copies of files, undo, the switch. Commands run in a closed box (see env.py):
the computer is read-only there and only a scratch home folder can change."""
import os
import sys

if os.name == "nt":
    print("SKIP: Linux commands (on Windows: test_system_windows.py and test_rules_windows.py)")
    sys.exit(0)

import threading  # noqa: E402
import time  # noqa: E402
import types  # noqa: E402

from env import FAKE_HOME, done, ok, real_command_line, store
from aikit.agent import system
from aikit.agent.admin import Admin
from aikit.agent import tools as T
from aikit.runtime import _Spawner
from aikit.sandbox import Switches

sw = Switches()
ok("off at start", not sw.get("system"))
sw.set("internet", True)
rt = types.SimpleNamespace(switches=sw, spawner=_Spawner(), sandboxes=types.SimpleNamespace(mode="bwrap"),
                           llm=types.SimpleNamespace(choice=None), admin=Admin())
sw.listeners.append(lambda n, on: rt.admin.stop() if n == "system" and not on else None)
task = store.Task.new("fix it")
task.data["mode"] = "manual"                     # (Auto and Plan: test_modes.py)
ctx = T.Ctx(task, None, rt, lambda s: None, lambda: False, lambda: {"system", "files"})
asked, answers = [], []
ctx.ask = lambda q, ch, d, m, card=None: (asked.append(card), answers.pop(0) if answers else "Allow")[1]


def run(name, **a):
    return T.run(ctx, name, a)[0]


ok("switch off: refused, says how", "switch on “Work on my computer”" in run("computer_command", command="ls", why="x"))
sw.set("system", True)
f = FAKE_HOME / "settings.ini"
f.write_text("speed=1\nbuttons=2\n")
ok("looking runs without asking", "speed=1" in run("computer_command", command="cat ~/settings.ini", why="read") and not asked)
answers[:] = ["Don't"]
r = run("computer_command", command="rm ~/settings.ini", why="Remove it")
ok("a no is a no", "said no" in r and f.exists() and asked[-1]["what"] == "rm ~/settings.ini")
n = len(asked)
r = run("computer_command", command="rm  ~/settings.ini", why="Again")
ok("the same thing is not asked twice", "already said no" in r and len(asked) == n)
answers[:] = ["Don't", "Don't"]
run("computer_command", command="touch ~/n1", why="x")
ok("three times no: stop asking", "no 3 times" in run("computer_command", command="touch ~/n2", why="x"))
task.data.pop("system_no")                       # (as when the user writes something while it works)
answers[:] = ["use the other file please"]
ok("a typed answer reaches the model", "use the other file" in run("computer_command", command="rm ~/settings.ini", why="x") and f.exists())
r = run("computer_file", path="~/settings.ini", old_text="speed=1", new_text="speed=5", why="Faster")
ok("edit, with a copy kept", f.read_text() == "speed=5\nbuttons=2\n" and "change 1" in r)
r = run("computer_command", command="mkdir -p ~/mods && echo a > ~/mods/a.jar && rm ~/settings.ini", why="Install")
ok("command recorded", not f.exists() and (FAKE_HOME / "mods/a.jar").exists() and "change 2" in r)
r = run("undo_computer_change")
ok("undo the command: file back, new folder gone", f.read_text() == "speed=5\nbuttons=2\n" and not (FAKE_HOME / "mods").exists())
run("undo_computer_change")
ok("undo the edit", f.read_text() == "speed=1\nbuttons=2\n")
ok("nothing left to undo", "nothing to undo" in run("undo_computer_change"))
ok("record for the user", "(undone)" in (task.workspace / "computer-changes.md").read_text())
only_looks, refused = system.only_looks, system.refused
LOOK = ["D=~/x/y; cat \"$D/a.json\" | jq .; echo ---; ls \"$D/mods\" 2>/dev/null || echo none", "A=1.21\nB='two words'\necho $A ${B}",
        "curl -sG https://api.modrinth.com/v2/project/iris/version --data-urlencode 'loaders=[\"fabric\"]' | jq '.[0]'",
        "curl -sv -m 10 -H 'User-Agent: x' https://example.com 2>&1 | head -5", "grep -rn error ~/x/logs", "ls -la ~/.*", "cat ~/*.txt",
        "grep -rn BTN_LEFT ~/.config", "xinput get-button-map 8", "setxkbmap -query", "swapon --show"]
ASK = ["xinput test 8", "xinput set-button-map 8 0 2 3", "setxkbmap us", "xset r off", "swapon -a", "PATH=~/evil; ls", "LD_PRELOAD=~/x.so; ls", "A=rm; $A ~/x", "A=x; A=y; cat $A", "PAGER=evil man ls", "F='-delete'; find ~/x $F",
       "D=~/x; cat $D/a > $D/b", "curl -s https://example.com -d a=b", "curl -s -H 'Cookie: a' https://example.com", "grep -r key ~", "grep -r key /",
       "cd ~ && grep -rn key", "cat ~/.ss*/*", "grep -r token ~/.config", "grep -r . ~/.config", "cat ~/{a,.sshx}/id", "cat $'\\x2e'x"]
NO = ["D=~/.ssh; cat $D/id_rsa", "cat ~/.s\"\"sh/id_rsa", "cat ~/.s\\sh/id_rsa", "D=/; rm -rf $D"]
(FAKE_HOME / ".ssh").mkdir()
(FAKE_HOME / ".ssh/id_rsa").write_text("not a real key")
for c in LOOK:
    ok(f"only looks: {c[:50]!r}", only_looks(c) and not refused(c))
for c in ASK:
    ok(f"asks: {c[:50]!r}", not only_looks(c))
for c in NO:
    ok(f"refused: {c[:50]!r}", bool(refused(c)))
n = len(asked)
answers[:] = ["Allow all in this task"]
run("computer_command", command="touch ~/a1", why="one")
run("computer_command", command="touch ~/a2", why="two")
ok("allow all asks once", len(asked) == n + 1 and (FAKE_HOME / "a2").exists())
ok("sudo inside is refused", "no sudo inside" in run("computer_command", command="ls; sudo true", why="x"))
answers[:] = ["Don't"]
run("computer_command", command="sudo touch /x", why="Try")
ok("sudo in front becomes administrator, and asks even after allow all", asked[-1]["admin"] and asked[-1]["what"] == "touch /x")
answers[:] = ["Don't"]
run("computer_command", command="echo hi | sudo tee /etc/x && sudo chmod 600 /etc/x", why="Try")
ok("sudo at every step: one administrator question", asked[-1]["admin"] and asked[-1]["what"] == "echo hi | tee /etc/x && chmod 600 /etc/x")
ok("a swap file may be made, a swap partition not", not refused("mkswap /swapfile2") and refused("mkswap -L x /dev/sdb1"))
task.data.pop("system_no", None)
ok("the real home folder, not the kit's", str(FAKE_HOME) in run("computer_command", command="echo $HOME; pwd", why="x"))
ok("names of files with a word: looks; anything else through xargs does not", only_looks("find ~/.config -name 'plasma*' | xargs -r grep -l weather")
   and not only_looks("ls | xargs rm") and not only_looks("ls ~ | xargs grep -h x") and only_looks("hexdump -C ~/a.so | head"))
answers[:] = ["Allow"] * 6
ini = FAKE_HOME / ".config/applets"
ini.parent.mkdir(exist_ok=True)
ini.write_text("[31]\nplugin=weather\n\n[5]\nplugin=clock\n")
got = run("computer_command", command=r"sed -i '/^\[31\]$/,/^\[/d' ~/.config/applets", why="Take the widget out")
ok("a sed that took too much is shown to the model", "-[5]" in got and "did not mean" in got and " plugin=clock" in got)
ok("and stands in the record", "-[5]" in (task.workspace / "computer-changes.md").read_text())
ok("a deleted folder too", "the folder is gone" in run("computer_command", command="mkdir -p ~/w1/x && touch ~/w1/x/y", why="x") + run("computer_command", command="rm -r ~/w1", why="Remove it"))
task.data["looked"] = 0
said = [run("computer_command", command="ls ~", why="x") for _ in range(20)]
ok("many looks without a change: told to decide twice, two are not run, then it may again",
   [n for n, x in enumerate(said, 1) if "times without" in x] == [10, 14] and [n for n, x in enumerate(said, 1) if "not run" in x] == [17, 18])
task.data["looked"] = 9
run("computer_command", command="true; python3 -c 1", why="Try something out")
ok("trying a program out does not start the count again", task.data["looked"] == 9)
run("computer_command", command="touch ~/a3", why="A change")
ok("a change does", task.data["looked"] == 0)
sw.set("internet", False)
ok("no internet: refused, says why", "Internet permission is off" in run("computer_command", command="curl -s https://example.com", why="x"))
argv = real_command_line("true", True, False, 60, True)
ok("administrator, offline: no network either", argv[:2] == ["unshare", "-n"] and "sudo" not in argv)
argv = real_command_line("true", False, False, 60, True)
ok("with internet off a change gets no network", "--unshare-net" in argv)
ok("and is refused when that cannot be done", real_command_line("true", False, False, 60, False) == [])
ok("reading files outside works", "speed=1" in run("read_file", path=str(f)))
ok("writing outside with the ordinary tool does not", "can only write" in run("write_file", path=str(f), content="x"))
r = run("computer_report", about="overview")
ok("report", "## System" in r and "desktop" in r)
task.data["schedule"] = "x"
ok("never for scheduled jobs", "scheduled job never" in run("computer_command", command="ls", why="x"))
task.data.pop("schedule")
threading.Timer(1, lambda: sw.set("system", False)).start()
t = time.time()
r = run("computer_command", command="sleep 20", why="x")
ok("switching off stops a running command", time.time() - t < 5 and "switched off" in r)
done()
