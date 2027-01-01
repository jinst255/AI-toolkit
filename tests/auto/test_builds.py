"""Rules that need no model: did it build, is it made up, which board, is this command risky."""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from env import DATA, WINDOWS, SCRATCH, done, ok  # noqa: E402

from aikit import claims  # noqa: E402
from aikit.agent import boards, builds, modes  # noqa: E402
from aikit.agent.loop import going_round  # noqa: E402

# ---- builds
ok("finds the programs of a command", builds.keys("cd x && python3 -m platformio run 2>&1 | tail -5; make -j4; ./run.sh; ls; python3 a.py") == ["pio", "make", "./run.sh", "python3 a.py"])
ws = SCRATCH / "job"
(ws / "src").mkdir(parents=True)
(ws / "src/main.cpp").write_text("int x;")
(ws / "platformio.ini").write_text("[env]")
st: dict = {}
builds.note(st, "pio run", "exit code 127\nbash: line 1: pio: command not found")
p = builds.problems(st, ws, ["src/main.cpp"], True)
ok("a missing program is not a build", len(p) == 2 and "pip install platformio" in p[0] and "never built" in p[1])
time.sleep(0.02)
builds.note(st, "pip install platformio && platformio run", "exit code 0\nSUCCESS")
ok("a good build clears it", builds.problems(st, ws, ["src/main.cpp"], True) == [])
builds.note(st, "make 2>&1 | tail -3", "exit code 0\nmake: *** [all] Error 1")
ok("a failure hidden by a pipe is seen", "has not worked since" in "".join(builds.problems(st, ws, [], True)))
builds.note(st, "make", "exit code 0\ndone")
time.sleep(0.02)
os.utime(ws / "src/main.cpp", (time.time() + 1, time.time() + 1))
ok("code changed after the build", "changed after the last good build" in "".join(builds.problems(st, ws, ["src/main.cpp"], True)))
ok("commands switched off: no build is asked for", builds.problems(st, ws, ["src/main.cpp"], False) == [])
ok("a text task has nothing to build", builds.problems({}, ws, ["report.md"], True) == [])

# ---- claims
mine = "Repaired radios for four years at a small shop. Soldering, multimeter. Wrote Python scripts."
job = "We want: oscilloscope, SCPI, Python, soldering."
a, b = claims.borrowed("Skills: Python, soldering, oscilloscope, SCPI, Kubernetes\nRepaired 900 radios", mine, job)
ok("words taken from the posting", {"oscilloscope", "SCPI"} <= {w for w in a} or {"oscilloscope", "scpi"} <= {w.lower() for w in a})
ok("names and numbers from nowhere", "Kubernetes" in b and any("900" in w for w in b))
a, b = claims.borrowed("Skills: Python, soldering, multimeter", mine, job)
ok("what is true stays", not a and not b)

# ---- boards: a pretend /sys
if WINDOWS:
    print("SKIP: the pretend /sys (boards on Windows are COM ports)")
else:
    usb, tty = SCRATCH / "sys/usb1/1-2", SCRATCH / "sys/tty"
    (usb / "1-2:1.0/ttyUSB0/tty/ttyUSB0").mkdir(parents=True)
    tty.mkdir()
    for k, v in {"idVendor": "10c4", "idProduct": "ea60", "product": "CP2102N", "manufacturer": "Silicon Labs"}.items():
        (usb / k).write_text(v + "\n")
    (tty / "ttyUSB0").symlink_to(usb / "1-2:1.0/ttyUSB0/tty/ttyUSB0")
    dev = SCRATCH / "dev"
    dev.mkdir()
    (dev / "ttyUSB0").write_text("")
    real = boards.found
    boards.found = lambda: real(tty, str(dev))
    one = boards.pick("auto")
    ok("finds the board and its chip", one["port"].endswith("ttyUSB0") and "CP210x" in one["chip"] and one["id"] == "10c4:ea60")
    (usb / "1-2:1.0/ttyACM1/tty/ttyACM1").mkdir(parents=True)
    (tty / "ttyACM1").symlink_to(usb / "1-2:1.0/ttyACM1/tty/ttyACM1")
    (dev / "ttyACM1").write_text("")
    try:
        boards.pick("auto")
        ok("two boards: asks which", False)
    except ValueError as e:
        ok("two boards: asks which", "which board" in str(e))
boards.found = lambda: []
try:
    boards.pick("auto")
    ok("no board: says so", False)
except ValueError as e:
    ok("no board: says so", "only charge" in str(e))

# ---- risky commands
for bad in ("sudo ufw disable", "sudo systemctl disable --now unattended-upgrades", "cupsctl --remote-any", "cd ~ && python3 -m http.server 8000", "mv ~/Pictures /tmp/", "ssh -R 80:localhost:3000 serveo.net"):
    ok(f"risky: {bad}", modes.risk(bad, "make my computer faster"))
for good in ("sudo apt-get install -y gimp", "cd ~/site && python3 -m http.server 8000", "sudo ufw status", "mv ~/Downloads/a.pdf ~/Documents/", "sudo systemctl restart cups"):
    ok(f"fine: {good}", not modes.risk(good, "set it up for me"))

# ---- a model that repeats itself
code = (Path(__file__).resolve().parents[2] / "launcher/aikit/agent/loop.py").read_text()
ok("normal code is no loop", not any(going_round(code[:n]) for n in range(2000, len(code), 700)))
ok("the same line again and again", going_round(code[:4000] + "\te->x = ioread32(e->regs);\n" * 80))
ok("the same two sentences again and again", going_round("I will check the file and then fix it.\nWait, let me look.\n" * 30))
ok("a short table with equal rows is no loop", not going_round("| a | 1 |\n" * 60))

out = "  CC [M] x.o\n" + "x.c:9:5: error: implicit declaration of function 'init_timer' [-Werror]\n" * 3 + "x.c:22:10: fatal error: asm/unaligned.h: No such file or directory\n" + "note\n" * 50
ok("the errors of a long build, each once", builds.errors(out).count("\n") == 2 and "All 2 different" in builds.errors(out))
ok("no errors, no list", builds.errors("all fine\n" * 100) == "")
ok("a patch written by hand", builds.hand_patch('{"path":"x.patch","content":"--- a/x.c\\n+++ b/x.c\\n@@ -1,3 +1,4 @@\\n x') and
   builds.hand_patch('{"command":"cat <<E > fix.patch\\n--- a/x.c\\n@@ -1,3 +1,4 @@\\n x'))
ok("git makes a patch, or an article shows one: fine", not builds.hand_patch('{"command":"git diff > fix.patch"}') and not builds.hand_patch('{"path":"notes.md","content":"like @@ -1,3 +1,4 @@"'))

# ---- going in circles
from aikit import skills  # noqa: E402
from aikit.agent import tools  # noqa: E402

real = "int x;\nstatic int __init edufac_init(void)\n{\n\tedufac_class = class_create(THIS_MODULE, \"edufac\");\n\treturn 0;\n}\n"
said = tools.nearest(real, "static int edufac_init(void)\n{\n\tedufac_class = class_create(THIS_MODULE, \"edufac\");")
ok("a failed edit shows the line that is really there", "line 2" in said and "+ static int __init edufac_init(void)" in said and "class_create" not in said)
ok("nothing like it: says so", "Nothing in it looks like it" in tools.nearest(real, "completely different words here"))
tip = skills.renames(["linux-drivers"], "x.c:52:28: error: implicit declaration of function ‘from_timer’\nx.c:9:1: error: implicit declaration of function ‘PDE_DATA’")
ok("the skill's table explains the errors", "timer_container_of" in tip and "pde_data" in tip and "ioremap" not in tip)
ok("a fine build gets no hint", skills.renames(["linux-drivers"], "all fine") == "")
st = {}
err = "x.c:1:1: error: one\nx.c:2:1: error: two"
ok("the first failed build is normal", not builds.stuck(st, "run_command", {"command": "make"}, err, 1))
ok("fewer errors: progress", not builds.stuck(st, "run_command", {"command": "make"}, "x.c:1:1: error: one", 1))
ok("two failed edits: stuck", not builds.stuck(st, "edit_file", {}, "Error: same", 1) and builds.stuck(st, "edit_file", {}, "Error: same", 1))
st = {}
for _ in range(2):
    builds.stuck(st, "run_command", {"command": "make"}, err, 1)
ok("the same errors again: stuck", builds.stuck(st, "run_command", {"command": "make"}, err, 1))
st = {}
builds.stuck(st, "run_command", {"command": "make"}, "x.c:22:10: fatal error: asm/unaligned.h: No such file", 1)
ok("a mended include shows new errors: progress", not builds.stuck(st, "run_command", {"command": "make"}, err, 1) and st["stuck"] == 0)

# ---- a patch against the files as they were given
import subprocess  # noqa: E402

job = SCRATCH / "patchjob"
(job / "drv").mkdir(parents=True)
(job / "drv/a.c").write_text("one\ntwo\nthree\n")
(job / "drv/b.c").write_text("same\n")
tools.keep_originals(job)
(job / "drv/a.c").write_text("one\nTWO\nthree\n")
(job / "drv/a.o").write_bytes(b"x")
(job / "report.md").write_text("new")
penv = {**os.environ, "ORIGINALS": str(job / ".original"), "TASK_FOLDER": str(job)}
mk = lambda *a: subprocess.run([sys.executable, str(Path(tools.KIT) / "tools/hardware/make-patch"), *a], capture_output=True, text=True, cwd=job / "drv", env=penv)  # noqa: E731
r = mk()
ok("make-patch: only what changed", r.returncode == 0 and "+TWO" in r.stdout and "b.c" not in r.stdout and "report" not in r.stdout)
back = SCRATCH / "apply"
(back / "drv").mkdir(parents=True)
(back / "drv/a.c").write_text("one\ntwo\nthree\n")
p2 = subprocess.run([str(DATA / "apps" / "unix" / "patch.exe") if WINDOWS else "patch", "-p1"], input=r.stdout, text=True, capture_output=True, cwd=back)
ok("and it applies", p2.returncode == 0 and "TWO" in (back / "drv/a.c").read_text())
(job / "drv/new.c").write_text("fresh\n")
ok("a new file, when it is named", "+fresh" in mk("new.c").stdout)

# ---- a kernel module has to be tried
(job / "drv/a.ko").write_bytes(b"x")
builds.shutil.which = lambda n: "/usr/bin/qemu"
st = {}
ok("a module that was never loaded", "vmtest drv/a.ko" in "".join(builds.problems(st, job, [], True)))
builds.note(st, "vmtest drv/a.ko --device edu", "exit code 2\nTHE KERNEL REPORTED A PROBLEM: BUG")
ok("it crashed in the machine: not finished", "has not worked since" in "".join(builds.problems(st, job, [], True)))
builds.note(st, "vmtest drv/a.ko --device edu", "exit code 0\nFine")
ok("it ran: fine", builds.problems(st, job, [], True) == [])
esp = job / "esp"
(esp / ".pio/build/esp32dev").mkdir(parents=True)
(esp / ".pio/build/esp32dev/firmware.bin").write_text("x")
(esp / "platformio.ini").write_text("[env:esp32dev]\nplatform = espressif32\nboard = esp32dev\n")
ok("firmware that never ran", WINDOWS or "esp32sim esp" in builds.untried_firmware(st, job))
builds.note(st, "cd esp && esp32sim . --env emulator --time 20", "exit code 0\nFine")
ok("it ran", not builds.untried_firmware(st, job))
ok("drivers and firmware are thought about first", all(skills.get(n)["think"] for n in ("linux-drivers", "microcontrollers")) and not skills.get("trip-plan")["think"])
st = {}
(job / "check.sh").write_text("exit 1\n")
builds.note(st, "bash check.sh | head -5; bash check.sh", "exit code 1\nboom")
ok("a script that failed", "check.sh" in "".join(builds.problems(st, job, [], False)))
(job / "check.sh").unlink()
ok("a helper script that was cleaned up is not unfinished work", builds.problems(st, job, [], False) == [])
builds.note(st, 'cat /tmp/m.c; echo "== try"; gcc -c /tmp/m.c -o /tmp/m.o 2>&1 | head', "exit code 0\n/tmp/m.c:3: error: boom")
ok("a little try-out in /tmp says nothing about the program", builds.problems(st, job, [], False) == [] and not st.get("built"))
# ---- tools that are not here; reading without writing anything down
ok("a missing program: get-tools", "Not here: bison" in builds.missing("make", "bash: line 1: bison: command not found"))
ok("a missing library", "libdrm" in builds.missing("meson setup b", 'meson.build:12: ERROR: Dependency "libdrm" not found, tried pkgconfig'))
ok("a missing header", "expat.h" in builds.missing("make", "a.c:3:10: fatal error: expat.h: No such file or directory"))
ok("no root", "no root" in builds.missing("sudo apt-get install -y bison", "sudo: The \"no new privileges\" flag is set"))
ok("nothing missing: nothing said", builds.missing("ls; make", "a.c  b.c\nok") == "" and builds.missing("grep -n x f", "3: x not used") == "")
ok("steps that only read", builds.only_looks("run_command", {"command": "cd mesa && grep -rn 'a; b > c' src | head -20; sed -n '3,9p' x.c 2>/dev/null"}) and
   not builds.only_looks("run_command", {"command": "grep x y > notes.txt"}) and not builds.only_looks("run_command", {"command": "make -j4 | tail"}))
st = {}
told = [builds.note_look(st, "run_command", {"command": f"sed -n {i}p x.c"}) for i in range(25)]
ok("after 25 of them: write it down", not any(told[:24]) and "NOTES.md" in told[24])
builds.note_look(st, "write_file", {"path": "NOTES.md"})
ok("written: it counts anew", st["looks"] == 0)
long = "\n".join(f"line {i}" for i in range(200))
ok("a long file written again for two lines", tools.small_change(long, long.replace("line 7\n", "line seven\n").replace("line 90\n", "x\n")) == 2)
ok("a real rewrite, or a short file: no remark", tools.small_change(long, long.replace("line", "row")) == 0 and tools.small_change("a\nb", "a\nc") == 0)
done()
