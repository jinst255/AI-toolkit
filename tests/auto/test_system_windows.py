"""Working on the user's computer, on Windows (test_system.py and test_modes.py for PowerShell): asking, copies of files and registry settings, undo,
the switch and the safety check. As on Linux the commands run locked in: they can change nothing but a scratch folder (env.py).

The registry and the administrator helper cannot be tried from in there. Those two parts run only with AIKIT_TEST_REAL=1, which is meant for a
computer that is thrown away afterwards (GitHub's test machines): then commands run on the computer itself, naming only the scratch folder and a
registry key made for this test. The helper gets no administrator rights there either, so Windows asks nothing."""
import os
import sys

if os.name != "nt":
    print("SKIP: Windows only")
    sys.exit(0)

import threading  # noqa: E402
import time  # noqa: E402
import types  # noqa: E402
import winreg  # noqa: E402

from env import FAKE_HOME, SCRATCH, done, ok, plat, real_command_line, real_plain, store  # noqa: E402
from aikit.agent import admin_windows, modes, system  # noqa: E402
from aikit.agent import tools as T  # noqa: E402
from aikit.agent.admin import Admin  # noqa: E402
from aikit.runtime import _Spawner  # noqa: E402
from aikit.sandbox import Switches  # noqa: E402

REAL = os.environ.get("AIKIT_TEST_REAL") == "1"
if REAL:
    system.command_line, system.W.plain = real_command_line, real_plain
admin_windows.ELEVATE = False
plat.CAN_WORK_ON_COMPUTER = True
KEY = rf"Software\AIKitTest-{os.getpid()}"
sw = Switches()
sw.set("internet", True)
rt = types.SimpleNamespace(switches=sw, spawner=_Spawner(), sandboxes=types.SimpleNamespace(mode="appcontainer"), llm=types.SimpleNamespace(choice=None), admin=Admin())
sw.listeners.append(lambda n, on: rt.admin.stop() if n == "system" and not on else None)
asked, answers, judged, verdicts = [], [], [], []


def new(mode, request="fix it"):
    t = store.Task.new(request)
    t.data["mode"] = mode
    c = T.Ctx(t, None, rt, lambda s: None, lambda: False, lambda: {"system", "files", "commands"})
    c.ask = lambda q, ch, d, m, card=None: (asked.append({**(card or {}), "choices": ch}), answers.pop(0) if answers else "Allow")[1]
    c.judge = lambda msgs: (judged.append(msgs), verdicts.pop(0) if verdicts else (True, ""))[1]
    return t, c


def run(name, **a):
    return T.run(ctx, name, a)[0]


def cmd(command, why="x", **a):
    return run("computer_command", command=command, why=why, **a)


def value(name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
            return winreg.QueryValueEx(k, name)[0]
    except FileNotFoundError:
        return None


# ---- Manual: asking, copies, undo
task, ctx = new("manual")
ok("switch off: refused, says how", "switch on “Work on my computer”" in cmd("ls"))
sw.set("system", True)
f = FAKE_HOME / "settings.ini"
f.write_bytes(b"speed=1\r\nbuttons=2\r\n")
ok("looking runs without asking", "speed=1" in cmd("Get-Content ~/settings.ini") and not asked)
ok("umlauts and other letters come through", "Grüße ✓" in cmd("'Grüße ✓'"))
ok("the real home folder, not the kit's", str(FAKE_HOME) in cmd("$HOME; (Get-Location).Path"))
r = cmd("Get-Item ~/nothing")
ok("an error is an error, in plain words", "exit code 1" in r and "nothing" in r and "CLIXML" not in r and "<Objs" not in r)
answers[:] = ["Don't"]
r = cmd("Remove-Item ~/settings.ini", "Remove it")
ok("a no is a no", "said no" in r and f.exists() and asked[-1]["what"] == "Remove-Item ~/settings.ini")
ok("never done: said so, not asked", "never done" in cmd("Remove-Item ~ -Recurse") and "never done" in cmd("cat ~/.ssh/id_rsa") and len(asked) == 1)
r = run("computer_file", path="~/settings.ini", old_text="speed=1\nbuttons", new_text="speed=5\nbuttons", why="Faster")
ok("edit, with a copy kept and the line ends of the file", f.read_bytes() == b"speed=5\r\nbuttons=2\r\n" and "change 1" in r)
u = FAKE_HOME / "wide.txt"
u.write_bytes("größe=1\r\n".encode("utf-16"))
run("computer_file", path=str(u), old_text="größe=1", new_text="größe=2", why="x")
ok("a file in another encoding keeps it", u.read_bytes() == "größe=2\r\n".encode("utf-16"))
rid = "Remove-Item ~/settings.ini" if REAL else "Set-Content ~/settings.ini gone"       # (in the sandbox PowerShell cannot delete: it looks at the folders above first)
r = cmd("New-Item -ItemType Directory ~/mods | Out-Null; Set-Content ~/mods/a.jar a; " + rid, "Install")
ok("command recorded", (not f.exists() or f.read_bytes() == b"gone\r\n") and (FAKE_HOME / "mods/a.jar").exists() and "change 3" in r)
run("undo_computer_change")
ok("undo the command: file back, new folder gone", f.read_bytes() == b"speed=5\r\nbuttons=2\r\n" and not (FAKE_HOME / "mods").exists())


def registry():
    winreg.CloseKey(winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY))
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_WRITE) as k:
        winreg.SetValueEx(k, "Swap", 0, winreg.REG_SZ, "1")
        winreg.SetValueEx(k, "Raw", 0, winreg.REG_BINARY, b"\0\1\2")
    try:
        r = cmd(f"Set-ItemProperty 'HKCU:\\{KEY}' Swap 0; New-ItemProperty 'HKCU:\\{KEY}' Extra -Value 7 | Out-Null; New-Item 'HKCU:\\{KEY}\\Sub' | Out-Null", "Left button")
        ok("a registry setting: changed, and the model sees what", value("Swap") == "0" and value("Extra") is not None and "-Swap = 1" in r and "+Swap = 0" in r)
        ok("it can be undone from the list", system.can_undo(task.data["system_changes"][-1]))
        run("undo_computer_change")
        ok("undo: the old value back, the new ones gone", value("Swap") == "1" and value("Extra") is None and value("Raw") == b"\0\1\2" and system.W.read_key("HKCU\\" + KEY + "\\Sub") is None)
        cmd(f"Remove-Item 'HKCU:\\{KEY}' -Recurse", "Remove it")
        gone = value("Swap") is None
        run("undo_computer_change")
        ok("a whole key too", gone and value("Swap") == "1" and value("Raw") == b"\0\1\2")
    finally:
        if system.W.read_key("HKCU\\" + KEY):
            system.W.write_key("HKCU\\" + KEY, None)


if REAL:
    registry()
ok("record for the user", "(undone)" in (task.workspace / "computer-changes.md").read_text())
asked.clear()
answers[:] = ["Allow all “Copy-Item”"]
cmd("Copy-Item ~/settings.ini ~/c1")
cmd("Copy-Item ~/settings.ini ~/c2")
ok("all like this: asks once", len(asked) == 1 and (FAKE_HOME / "c2").exists() and "Allow all “Copy-Item”" in asked[0]["choices"])
answers[:] = ["Don't"]
ok("sandboxed commands are still a Unix shell's", "said no" in run("run_command", command="touch b") and asked[-1]["kind"] == "box")
ok("reading files outside works", "speed=5" in run("read_file", path=str(f)))
ok("writing outside with the ordinary tool does not", "can only write" in run("write_file", path=str(f), content="x"))
ok("-Verb RunAs inside is refused", "set as_admin" in cmd("Start-Process x -Verb RunAs"))
r = run("computer_report", about="overview")
ok("report", "## System" in r and "## Hardware" in r and (not REAL or "Windows" in r and "RAM: 0 GB" not in r))      # (the sandbox may not ask about the hardware)
sw.set("internet", False)
ok("no internet: refused, says why", "Internet permission is off" in cmd("Invoke-RestMethod https://example.com"))
ok("a program that could go online: refused too", "cannot keep offline" in cmd("python -c 1"))
ok("what stays on this computer still works", "exit code 0" in cmd("Set-Content ~/offline.txt x") and (FAKE_HOME / "offline.txt").exists())
sw.set("internet", True)

# ---- Auto: the safety check
task, ctx = new("auto", "Install the shaders")
asked.clear()
ok("auto: a change runs without a question", "exit code 0" in cmd("Copy-Item ~/settings.ini ~/s2") and not asked and len(judged) == 1)
text = judged[-1][1]["content"]
ok("the check sees the request, the command and what is there", "Install the shaders" in text and "Copy-Item ~/settings.ini" in text and "a file of 20 bytes" in text and "winget" in judged[-1][0]["content"])
verdicts[:] = [(False, "it deletes the user's world")]
ok("a stopped change does not run, and says why", "deletes the user's world" in cmd("Remove-Item ~/settings.ini") and f.exists())
n = len(judged)
ok("virus protection: stopped by the rules, whatever the model thinks", "virus protection" in cmd("Set-MpPreference -DisableRealtimeMonitoring $true") and len(judged) == n)
task, ctx = new("plan")
ok("plan: looks, changes nothing", "speed=5" in cmd("cat ~/settings.ini") and "Plan mode" in cmd("Set-Content ~/p x") and not (FAKE_HOME / "p").exists())


# ---- administrator: one yes
def administrator():
    ok("no rights at first", not rt.admin.up())
    r = cmd("Set-Content ~/root1 'größe'; $HOME", as_admin=True)
    ok("administrator command runs through the helper", "exit code 0" in r and (FAKE_HOME / "root1").exists() and str(FAKE_HOME) in r and rt.admin.up())
    pid = rt.admin.p.pid
    r = cmd("'zwei ✓'; exit 3", as_admin=True)
    ok("the second one asks nothing", "exit code 3" in r and "zwei ✓" in r and rt.admin.p.pid == pid)
    t = time.time()
    r = cmd("Start-Sleep 30; Set-Content ~/z 1", as_admin=True, timeout=5)
    ok("its time limit", time.time() - t < 12 and "timed out" in r)
    target = SCRATCH / "sys" / "x.conf"
    sys_mine, system.W.writable = system.W.writable, lambda p: False
    r = run("computer_file", path=str(target), new_text="a=1\nb=2\n", why="x")
    system.W.writable = sys_mine
    ok("a system file is written by the helper", target.is_file() and target.read_text() == "a=1\nb=2\n")
    threading.Timer(1, lambda: sw.set("system", False)).start()
    t = time.time()
    r = cmd("Start-Sleep 30; Set-Content ~/late 1", as_admin=True)
    ok("switching off ends the command and the rights", time.time() - t < 8 and not rt.admin.up() and rt.admin.p.wait(8) is not None and not (FAKE_HOME / "late").exists())
    sw.set("system", True)
    real, admin_windows._open = admin_windows._open, lambda params: None
    r = cmd("Set-Content ~/root2 1", as_admin=True)
    admin_windows._open = real
    ok("a no in Windows' window: not run, not recorded", "said no in Windows' window" in r and not (FAKE_HOME / "root2").exists() and "root2" not in str(task.data["system_changes"]))


task, ctx = new("auto")
if REAL:
    administrator()
else:
    print("SKIP: registry undo and the administrator helper (only on a computer that is thrown away: AIKIT_TEST_REAL=1)")
threading.Timer(1, lambda: sw.set("system", False)).start()
t = time.time()
r = cmd("Get-Date | Out-Null; Start-Sleep 20")
ok("switching off stops a running command", time.time() - t < 6 and "switched off" in r)
assert modes
done()
