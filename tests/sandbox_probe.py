"""Runs inside the sandbox for tests/sandbox_check.py. Records (check, expected, got) triples."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

work = Path(sys.argv[1])
kit = Path(__file__).resolve().parents[1]
res = []


def check(name, want, fn):
    try:
        got = fn()
    except Exception as e:  # noqa: BLE001
        got = f"blocked ({type(e).__name__}: {str(e)[:80]})"
    res.append((name, want, str(got)))
    print(f"{name}: {got}", flush=True)


def fetch(url="https://example.com/"):
    with urllib.request.urlopen(url, timeout=20) as r:
        return f"allowed (HTTP {r.status})"


def shell():
    r = subprocess.run(["sh", "-c", "echo hello"], capture_output=True, text=True)
    return "allowed (ran)" if r.returncode == 0 and "hello" in r.stdout else f"blocked (exit {r.returncode}: {r.stderr.strip()[:80]})"


def read(path):
    return "allowed (read " + str(len(Path(path).read_bytes())) + " bytes)"


def write(path):
    Path(path).write_text("x")
    Path(path).unlink()
    return "allowed (wrote)"


def wait(name):
    while not (work / name).exists():
        time.sleep(0.2)


user_home = Path(sys.argv[2])  # the real home folder, passed in by the launcher side
# phase 1: both switches on (internet and commands blocked)
check("read ~/.bashrc", "blocked", lambda: read(user_home / ".bashrc"))
def home_list():
    seen = sorted(os.listdir(user_home))
    path_to_kit = [kit.relative_to(user_home).parts[0]] if kit.is_relative_to(user_home) else []
    return "only the way to the kit" if seen == path_to_kit else "sees: " + ", ".join(seen[:8])


check("home folder contents", "only the way to the kit", home_list)
check("read ~/.ssh", "blocked", lambda: "allowed: " + ", ".join(os.listdir(user_home / ".ssh")))
check("write into the kit (outputs/)", "blocked", lambda: write(kit / "outputs" / "sbtest.txt"))
check("write in its own folder", "allowed", lambda: write(work / "own.txt"))
check("change a switch file", "blocked", lambda: write("/run/aikit/switches/internet"))
check("direct internet (1.1.1.1:443)", "blocked",
      lambda: (socket.create_connection(("1.1.1.1", 443), timeout=5), "allowed (connected)")[1])
check("internet through the kit proxy, switch on", "blocked", fetch)
check("run a shell command, switch on", "blocked", shell)
(work / "phase1-done").touch()

# phase 2: launcher turned both switches off
wait("go2")
check("internet, switch turned off live", "allowed", fetch)
check("run a shell command, switch turned off live", "allowed", shell)


BIG_FILE = "https://proof.ovh.net/files/1Gb.dat"  # a public speed-test file, only partly read


def stream():
    try:
        r = urllib.request.urlopen(BIG_FILE, timeout=20)
    finally:
        (work / "streaming").touch()
    got = 0
    t = time.time()
    try:
        while time.time() - t < 30:
            b = r.read(65536)
            if not b:
                return f"blocked (download cut after {got // 1_000_000} MB, {time.time() - t:.1f} s)"
            got += len(b)
    except Exception as e:  # noqa: BLE001
        return f"blocked (download cut after {got // 1_000_000} MB, {time.time() - t:.1f} s: {type(e).__name__})"
    return f"allowed (still downloading after 30 s, {got // 1_000_000} MB)"


check("running download when internet switched back on", "blocked (download cut", stream)
wait("go3")
check("internet after switching back on", "blocked", fetch)
check("shell command after switching back on", "blocked", shell)
(work / "results.json").write_text(json.dumps(res))
