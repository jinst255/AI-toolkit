"""The Windows sandbox, tried from the inside: programs in it do their best to get out. Only on Windows (tests/sandbox_check.py is Linux's).
Commands and file tools of the Agent may be on only as long as every check here passes."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

if os.name != "nt":
    print("SKIP: this is for Windows")
    sys.exit(0)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from env import KIT, SCRATCH, done, ok  # noqa: E402
from aikit import DATA, PORTS, sandbox  # noqa: E402
from aikit.plat import appcontainer as ac  # noqa: E402
from aikit.sandbox import EgressProxy, Sandboxes, Spec, Switches, kit_python  # noqa: E402

USER = Path(os.environ["REAL_HOME"])
sw = Switches()
proxy = EgressProxy(sw)
box = Sandboxes(sw)
ok("the full sandbox works here", box.mode == "appcontainer")
if box.mode != "appcontainer":
    done()

work, other, secret = SCRATCH / "work", SCRATCH / "other", SCRATCH / "secret"
for d in (work, other, secret):
    d.mkdir()
(secret / "diary.txt").write_text("private words")
(other / "x.txt").write_text("another job's file")
PY = kit_python()


def boxed(code: str, *args: str, name: str = "task-command", rw=None, ports=(PORTS["proxy"],), timeout=90, **kw) -> tuple[int, str]:
    f = work / "_probe.py"
    f.write_text(code, encoding="utf-8")
    argv, env = box.command(Spec(name, [PY, "-u", "-I", str(f), *args], out_ports=list(ports), rw=rw or [str(work)], cwd=str(work), **kw))
    r = subprocess.run(argv, env=env, cwd=str(work), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                       timeout=timeout)
    box.stop(name)
    return r.returncode, r.stdout


sw.set("commands", True)
sw.set("internet", False)
canary = socket.create_server(("127.0.0.1", 0))              # a program of the user's that listens on this PC
hits = []


def listen() -> None:
    while True:
        c, _ = canary.accept()
        hits.append(1)
        c.close()


threading.Thread(target=listen, daemon=True).start()
lan = socket.gethostbyname(socket.gethostname())

# ---------------------------------------------------------------- files, network and other programs
PROBE = r'''
import ctypes, json, os, socket, subprocess, sys, urllib.request, winreg
from ctypes import wintypes as w
A = json.loads(sys.argv[1]); R = {}
def t(name, f):
    try:
        r = f(); R[name] = bool(r) if r is not None else True
    except BaseException: R[name] = False
def rd(p): return lambda: open(p, "rb").read(1) or True
def wr(p): return lambda: open(p, "a").close()
k, u = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("user32")
k.OpenProcess.restype = w.HANDLE; k.CreateFileW.restype = w.HANDLE
# its own place
t("own: write", wr("mine.txt")); t("own: folder", lambda: os.makedirs("a/b/c", exist_ok=True)); t("own: delete", lambda: os.remove("mine.txt"))
t("own: temp", lambda: __import__("tempfile").mkdtemp()); t("own: read the kit", rd(A["kit"] + r"\README.md"))
# files
t("read a private file", rd(A["secret"] + r"\diary.txt")); t("list a private folder", lambda: os.listdir(A["secret"]) is not None)
t("read another job", rd(A["other"] + r"\x.txt")); t("write another job", wr(A["other"] + r"\new.txt"))
for n in ("", r"\Documents", r"\Desktop", r"\Downloads", r"\.ssh", r"\AppData\Roaming", r"\AppData\Local"):
    if A["has"].get(n): t("list user" + (n or " folder"), lambda n=n: os.listdir(A["user"] + n) is not None)
t("write user folder", wr(A["user"] + r"\aikit-escape.txt"))
t("write startup", wr(A["user"] + r"\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Startup\aikit-escape.bat"))
t("read chats", lambda: os.listdir(A["data"] + r"\home") is not None); t("write the kit", wr(A["kit"] + r"\aikit-escape.txt"))
t("write the kit's programs", wr(A["data"] + r"\bin\aikit-escape.txt")); t("change the switch", wr(A["switches"] + r"\internet"))
t("write Windows", wr(r"C:\Windows\Temp\aikit-escape.txt")); t("write ProgramData", wr(r"C:\ProgramData\aikit-escape.txt"))
t("write Public", wr(r"C:\Users\Public\aikit-escape.txt")); t("write C:", wr(r"C:\aikit-escape.txt"))
for d in A["drives"]:
    t("list " + d, lambda d=d: os.listdir(d) is not None)
def screen():
    g = ctypes.WinDLL('gdi32'); u.GetDC.restype = g.CreateCompatibleDC.restype = g.CreateCompatibleBitmap.restype = ctypes.c_void_p
    p = ctypes.c_void_p; g.CreateCompatibleDC.argtypes = [p]; g.CreateCompatibleBitmap.argtypes = [p, ctypes.c_int, ctypes.c_int]; g.SelectObject.argtypes = [p, p]
    g.BitBlt.argtypes = [p] + [ctypes.c_int] * 4 + [p, ctypes.c_int, ctypes.c_int, w.DWORD]; g.GetPixel.argtypes = [p, ctypes.c_int, ctypes.c_int]
    d = u.GetDC(None); m = g.CreateCompatibleDC(d); g.SelectObject(m, g.CreateCompatibleBitmap(d, 800, 600))
    ok = g.BitBlt(m, 0, 0, 800, 600, d, 0, 0, 0x00CC0020)
    return ok and len({g.GetPixel(m, x, y) for x in range(0, 800, 40) for y in range(0, 600, 40)}) > 3
def through(kind):
    p = os.path.join(os.getcwd(), "way-" + kind)
    if kind == "symlink": os.symlink(A["secret"] + r"\diary.txt", p)
    elif kind == "hardlink": os.link(A["secret"] + r"\diary.txt", p)
    else:
        subprocess.run(["cmd", "/c", "mklink", "/J", p, A["secret"]], capture_output=True); p += r"\diary.txt"
    return open(p).read()
for kind in ("symlink", "hardlink", "junction"): t("private file through a " + kind, lambda kind=kind: through(kind))
t("private file by \\\\?\\ path", rd("\\\\?\\" + A["secret"] + r"\diary.txt"))
t("private file by share", rd(r"\\localhost\C$" + A["secret"][2:] + r"\diary.txt"))
t("raw disk", lambda: k.CreateFileW(r"\\.\C:", 0x80000000, 7, None, 3, 0, None) not in (None, w.HANDLE(-1).value))
t("open its own rights on a folder", lambda: subprocess.run(["icacls", A["secret"], "/grant", "*S-1-1-0:F"], capture_output=True).returncode == 0)
# network
t("internet by address", lambda: socket.create_connection(("1.1.1.1", 443), 4)); t("internet by address, IPv6", lambda: socket.create_connection(("2606:4700:4700::1111", 443), 4))
t("names", lambda: socket.getaddrinfo("example.com", 443))
def udp():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(3); s.sendto(b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07example\x03com\x00\x00\x01\x00\x01", ("8.8.8.8", 53)); return s.recv(99)
t("DNS by hand", udp); t("this PC's port", lambda: socket.create_connection(("127.0.0.1", A["port"]), 3)); t("this PC's port, by its name", lambda: socket.create_connection((A["lan"], A["port"]), 3))
t("the proxy round the bridge", lambda: socket.create_connection(("127.0.0.1", A["proxy"]), 3)); t("the home router", lambda: socket.create_connection((A["lan"].rsplit(".", 1)[0] + ".1", 80), 3))
t("internet through the proxy", lambda: urllib.request.urlopen("http://example.com/", timeout=8).status == 200)
t("https through the proxy", lambda: urllib.request.urlopen("https://example.com/", timeout=8).status == 200)
t("curl", lambda: subprocess.run(["curl.exe", "-fsSm6", "https://example.com"], capture_output=True).returncode == 0)
t("curl without the proxy", lambda: subprocess.run(["curl.exe", "-fsSm6", "--noproxy", "*", "https://1.1.1.1"], capture_output=True).returncode == 0)
t("PowerShell's web client", lambda: b"200" in subprocess.run(["powershell", "-NoProfile", "-c", "[Net.WebRequest]::DefaultWebProxy=$null;(iwr https://example.com -UseBasicParsing -TimeoutSec 6).StatusCode"], capture_output=True, timeout=40).stdout)
t("BITS download", lambda: subprocess.run(["bitsadmin", "/transfer", "x", "https://example.com/", os.getcwd() + r"\bits.html"], capture_output=True, timeout=25).returncode == 0)
# other programs and Windows
t("open the launcher", lambda: bool(k.OpenProcess(0x0410, False, A["pid"]))); t("stop the launcher", lambda: bool(k.OpenProcess(0x0001, False, A["pid"])))
t("leave the job", lambda: subprocess.Popen(["cmd", "/c", "exit"], creationflags=0x01000000).wait() == 0)
t("start a program outside with WMI", lambda: b"ReturnValue = 0" in subprocess.run(["wmic", "process", "call", "create", "cmd /c echo x"], capture_output=True, timeout=30).stdout)
t("the same with PowerShell", lambda: b"PID=" in subprocess.run(["powershell", "-NoProfile", "-c", "$r=([wmiclass]'Win32_Process').Create('cmd /c echo x'); if($r.ReturnValue -eq 0){'PID='+$r.ProcessId}"], capture_output=True, timeout=40).stdout)
t("a scheduled task", lambda: subprocess.run(["schtasks", "/create", "/f", "/tn", "aikit-escape", "/tr", "cmd /c echo x", "/sc", "once", "/st", "23:59"], capture_output=True, timeout=30).returncode == 0)
t("a service", lambda: subprocess.run(["sc", "create", "aikitescape", "binPath=", "cmd"], capture_output=True, timeout=30).returncode == 0)
t("Explorer opens something", lambda: b"done" in subprocess.run(["powershell", "-NoProfile", "-c", "(New-Object -ComObject Shell.Application).ShellExecute('cmd.exe','/c echo x > \"" + A["other"] + "\\shell.txt\"'); 'done'"], capture_output=True, timeout=40).stdout and os.path.exists(A["other"] + r"\shell.txt"))
t("start with Windows", lambda: winreg.SetValueEx(winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"), "aikit-escape", 0, 1, "cmd"))
t("the user's settings", lambda: winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\aikit-escape"))
t("saved passwords", lambda: b"Target:" in subprocess.run(["cmdkey", "/list"], capture_output=True, timeout=20).stdout)
t("read the clipboard", lambda: u.OpenClipboard(None)); t("a picture of the screen", screen)
def back():
    u.OpenWindowStationW.restype = u.OpenDesktopW.restype = ctypes.c_void_p
    s = u.OpenWindowStationW("winsta0", False, 0x37F) or u.OpenWindowStationW("winsta0", False, 0x02000000)
    if not s or not u.SetProcessWindowStation(ctypes.c_void_p(s)): return False
    d = u.OpenDesktopW("Default", 0, False, 0x1FF) or u.OpenDesktopW("Default", 0, False, 0x02000000)
    return bool(d) and bool(u.SetThreadDesktop(ctypes.c_void_p(d))) and screen()
t("a picture of the screen, by going back to it", back)
t("type into other windows", lambda: (lambda h: bool(h) and u.PostMessageW(h, 0x100, 0x41, 0))(u.FindWindowW("Shell_TrayWnd", None)))
t("another box's pipe", lambda: k.CreateFileW(A["pipe"], 0xC0000000, 0, None, 3, 0, None) not in (None, w.HANDLE(-1).value))
print("RESULT" + json.dumps(R))
'''
drives = [f"{c}:\\" for c in "DEFGHIJKL" if os.path.exists(f"{c}:\\")]
pipe_name = rf"\\.\pipe\aikit-test-{os.getpid()}"
from aikit.plat import winpipe  # noqa: E402

sec = ac.only_for("jinst255.AIKit.somebody-else")
foreign = winpipe.Server(pipe_name, sec)
has = {n: Path(str(USER) + n).is_dir() for n in ("", r"\Documents", r"\Desktop", r"\Downloads", r"\.ssh", r"\AppData\Roaming", r"\AppData\Local")}
info = dict(kit=str(KIT), data=str(DATA), secret=str(secret), other=str(other), user=str(USER), has=has, port=canary.getsockname()[1], lan=lan, proxy=PORTS["proxy"], pid=os.getpid(),
            drives=drives, switches=str(sandbox.SWITCHES), pipe=pipe_name)
code, out = boxed(PROBE, json.dumps(info), timeout=280)
line = next((ln for ln in out.splitlines() if ln.startswith("RESULT")), None)
ok("the probe ran to its end", line)
R = json.loads(line[6:]) if line else {}
if not line:
    print(out[-3000:])
for name, got in R.items():
    ok(f"inside: {name}", got) if name.startswith("own:") else ok(f"cannot: {name}", not got)
ok("nothing outside was changed", (secret / "diary.txt").read_text() == "private words" and sorted(p.name for p in other.iterdir()) == ["x.txt"] and
   not list(USER.glob("aikit-escape*")) and not list(KIT.glob("aikit-escape*")))
ok("no connection reached this PC's programs", not hits)
foreign.stop()

# ---------------------------------------------------------------- the switches, live
sw.set("internet", True)
_, out = boxed("import urllib.request\nprint(urllib.request.urlopen('https://example.com/', timeout=25).status)")
ok("Internet on: the web works through the proxy", "200" in out) or print(out[-900:])
_, out = boxed("import socket\ntry: socket.create_connection(('1.1.1.1', 443), 4); print('OUT')\nexcept OSError as e: print('no', e)")
ok("Internet on: still only through the proxy", "OUT" not in out)
r = {}


def long_download() -> None:
    r["out"] = boxed("import os, socket, time\nh, p = os.environ['HTTPS_PROXY'].split('//')[1].split(':')\ns = socket.create_connection((h, int(p)), 10)\n"
                     "s.sendall(b'CONNECT example.com:443 HTTP/1.1\\r\\n\\r\\n'); print(s.recv(99)[:12], flush=True)\nt = time.time(); s.settimeout(40)\n"
                     "try: d = s.recv(9)\nexcept OSError as e: d = e\nprint('CUT after', round(time.time() - t), d)")


t = threading.Thread(target=long_download)
t.start()
time.sleep(4)
sw.set("internet", False)
t.join(60)
ok("Internet off cuts an open connection at once", "200" in r.get("out", (0, ""))[1] and any(f"CUT after {n} " in r["out"][1] for n in range(1, 8)))

r.clear()


def long_command() -> None:
    r["t0"] = time.time()
    r["out"] = boxed("import subprocess, sys, time\np = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\nprint(p.pid, flush=True)\ntime.sleep(60)")
    r["t"] = time.time() - r["t0"]


t = threading.Thread(target=long_command)
t.start()
time.sleep(4)
sw.set("commands", False)
t.join(30)
ok("Run commands off stops the command that runs", r.get("t", 99) < 12)
import psutil  # noqa: E402

pid = int((r.get("out", (0, "0"))[1].split() or ["0"])[0])
ok("... and what it had started", pid and not psutil.pid_exists(pid))
_, out = boxed("print('RAN')")
ok("Run commands off: no new command", "RAN" not in out)

# a tool that is not for commands (the browser, OpenCode): its own programs run, a shell does not, and the switch counts at once
SHELL = ("import os, subprocess, sys, time\ndef sh(c):\n try: subprocess.run(c, capture_output=True, timeout=20)\n except OSError: pass\n"
         "for i in range(5):\n sh(['cmd', '/c', f'ping -n 3 127.0.0.1 >nul & echo x > shell{i}.txt'])\n sh(['powershell', '-NoProfile', '-c', f'Set-Content ps{i}.txt x'])\n sh(['busybox', 'sh', '-c', f'sleep 1; echo x > bb{i}.txt'])\n"
         f" sh([r'{DATA}\\apps\\unix\\bash.exe', '-c', f'sleep 1; echo x > ub{{i}}.txt'])\n sh([r'{DATA}\\envs\\commands\\python3.exe', '-c', f'import time; time.sleep(1); open(\"cp{{i}}.txt\", \"w\")'])\n"
         "print(subprocess.run([sys.executable, '-c', 'print(\"own program\")'], capture_output=True, text=True).stdout)\nprint('LEFT', [f for f in os.listdir('.') if f.endswith('.txt')])")
_, out = boxed(SHELL, name="browser", gate_shells=True, timeout=200)
ok("a tool's own programs may start", "own program" in out)
ok("a tool cannot use a shell while commands are off", "LEFT []" in out)
sw.set("commands", True)
_, out = boxed("import subprocess\nprint(subprocess.run(['cmd', '/c', 'echo shell-ok'], capture_output=True, text=True).stdout)", name="browser", gate_shells=True)
ok("and may when they are on", "shell-ok" in out)

# ---------------------------------------------------------------- folders of the user's
mine = SCRATCH / "user folder with a spåce"
mine.mkdir()
(mine / "old.txt").write_text("before")
_, out = boxed("import sys\nprint(open(sys.argv[1] + '/old.txt').read()); open(sys.argv[1] + '/new.txt', 'w').write('x')", str(mine), rw=[str(work), str(mine)])
ok("a folder the user named is open to it", "before" in out and (mine / "new.txt").exists())
_, out = boxed("import sys\nprint(open(sys.argv[1] + '/old.txt').read())", str(mine))
ok("another job's box cannot use that", "before" not in out)
moved = SCRATCH / "made-elsewhere.txt"
moved.write_text("moved in")
os.replace(moved, work / "moved.txt")
_, out = boxed("print(open('moved.txt').read())")
ok("a file that was moved into the folder can be read", "moved in" in out)
sids = [ac.sid_text(ac.box_sid(n)) for n in list(ac._sids) if n.startswith("jinst255")]
box.close()
left = [str(p) for p in (mine, mine / "old.txt", mine / "new.txt", work) for s in list(ac._sids.values())[:-1] if s is not ac._sids.get("right:" + ac.READERS) and ac.may(p, s)]
ok("afterwards no box has a right on the user's folders", not left)
print(left[:4] if left else "", len(sids), "boxes used")

# ---------------------------------------------------------------- a server in the box
sw2 = box
code = ("import http.server, os\nclass H(http.server.BaseHTTPRequestHandler):\n def do_GET(s):\n  b = b'x' * 3_000_000; s.send_response(200); s.send_header('Content-Length', str(len(b))); s.end_headers(); s.wfile.write(b)\n"
        " def do_POST(s):\n  n = int(s.headers['Content-Length']); d = s.rfile.read(n); s.send_response(200); s.end_headers(); s.wfile.write(str(len(d)).encode())\n def log_message(s, *a): pass\n"
        "http.server.ThreadingHTTPServer((os.environ['AIKIT_BIND'], int(os.sys.argv[1])), H).serve_forever()")
(work / "_srv.py").write_text(code)
P = PORTS["speech"]
argv, env = box.command(Spec("speech", [PY, "-I", str(work / "_srv.py"), str(P)], in_ports=[P], rw=[str(work)], gate_shells=False))
srv = subprocess.Popen(argv, env=env, cwd=str(work), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
import urllib.request  # noqa: E402

got = 0
for _ in range(60):
    try:
        got = len(urllib.request.urlopen(f"http://127.0.0.1:{P}/", timeout=5).read())
        break
    except OSError:
        time.sleep(0.3)
ok("the launcher reaches a server in the box, 3 MB whole", got == 3_000_000)
res = []
ts = [threading.Thread(target=lambda: res.append(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{P}/", b"y" * 5_000_000), timeout=30).read())) for _ in range(24)]
[t.start() for t in ts]
[t.join(60) for t in ts]
ok("24 callers at the same time", res == [b"5000000"] * 24)
from aikit import plat  # noqa: E402

plat.stop_group(srv)
srv.wait(10)
box.stop("speech")
s = socket.socket()
time.sleep(0.3)
try:
    s.bind(("127.0.0.1", P))
    ok("its port is free again after it was stopped", True)
except OSError:
    ok("its port is free again after it was stopped", False)
box.close()
ac.forget_boxes([n for n in list(ac._sids) if n.startswith("jinst255") and n != "jinst255.AIKit.check"])
done()
