"""Administrator commands with one password instead of one for each command.

The first one starts a small helper through the system's own password window (pkexec): a few lines of Python that run what
they are sent. The kit never sees the password. The helper ends when "Work on my computer" goes off and when the launcher
closes or dies (its line to the launcher breaks). That line is a socket pair: unlike a pipe, another program of the same
user cannot open it.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
import time

from .. import REAL_HOME, plat

PASSWORD_WAIT = 600                   # seconds the password window may stay open
PKEXEC = ["pkexec", "--disable-internal-agent"]
PYTHON = "/usr/bin/python3"           # (root runs the system's own Python, never one from a folder the user can write to)
# Reads one JSON line per command: {"id", "argv", "timeout", "env"} or {"kill": true}. Answers {"id", "code", "out"}.
HELPER = r'''
import json, os, signal, subprocess, sys, tempfile, threading, time
out, now = os.fdopen(os.dup(1), "w"), [None]
def run(j):
    code, text = 127, ""
    with tempfile.TemporaryFile() as f:
        try:
            p = now[0] = subprocess.Popen(j["argv"], stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, cwd="/", env=j["env"], start_new_session=True)
            try:
                code = p.wait(j["timeout"])
            except subprocess.TimeoutExpired:
                kill(); code = 124
            f.seek(0); text = f.read(4000000).decode(errors="replace")
        except OSError as e:
            text = str(e)
    now[0] = None
    out.write(json.dumps({"id": j["id"], "code": code, "out": text}) + "\n"); out.flush()
def kill():
    p = now[0]
    if p and p.poll() is None:
        try: os.killpg(p.pid, signal.SIGKILL)
        except OSError: pass
out.write('{"ready": 1}\n'); out.flush()
for line in sys.stdin:
    j = json.loads(line)
    if j.get("kill"): kill()
    else: threading.Thread(target=run, args=(j,), daemon=True).start()
kill()
'''


class Admin:
    def __init__(self) -> None:
        self.p: subprocess.Popen | None = None
        self.sock: socket.socket | None = None
        self.lines = None
        self.n = 0
        self.lock = threading.Lock()
        self.changed = lambda: None           # (called from any thread when the rights come or go)

    def up(self) -> bool:
        return self.p is not None and self.p.poll() is None and self.sock is not None

    def start(self, cancelled=lambda: False, env: dict | None = None) -> str:
        """Show the password window and wait. "" when administrator commands can run now, otherwise why not."""
        with self.lock:
            if self.up():
                return ""
            self._close()
            mine, its = socket.socketpair()
            try:
                self.p = subprocess.Popen([*PKEXEC, PYTHON, "-I", "-c", HELPER], stdin=its, stdout=its, stderr=subprocess.DEVNULL,
                                          env=env, start_new_session=True)
            except OSError as e:
                mine.close()
                return f"the system could not ask for the password ({e})"
            finally:
                its.close()
            self.sock = mine
            mine.settimeout(0.3)
            t0, got = time.time(), b""
            while b"\n" not in got:
                try:
                    piece = mine.recv(4096)
                    if not piece:
                        break
                    got += piece
                except TimeoutError:
                    if cancelled() or time.time() - t0 > PASSWORD_WAIT:
                        break
            if b"ready" in got:
                mine.settimeout(None)
                self.lines = mine.makefile("r", encoding="utf-8")
                self.changed()
                return ""
            late = time.time() - t0 > PASSWORD_WAIT
            self._close()
            try:
                code = self.p.wait(3)
            except subprocess.TimeoutExpired:
                self.p.terminate()
                code = 126
            if late:
                return f"nobody typed the password in {PASSWORD_WAIT // 60} minutes"
            return ("the password window was closed, or the password was wrong" if code == 126 else
                    "the system could not ask for the password")

    def run(self, argv: list[str], timeout: int, why_stop=lambda: "") -> tuple[int, str, str]:
        """(exit code, output, why it was stopped)."""
        with self.lock:
            if not self.up():
                return 126, "", ""
            self.n += 1
            env = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": str(REAL_HOME), "TERM": "dumb",
                   "LANG": os.environ.get("LANG", "C.UTF-8"), "DEBIAN_FRONTEND": "noninteractive", "PAGER": "cat", "SYSTEMD_PAGER": "cat"}
            box: dict = {}

            def read():
                for line in self.lines:
                    j = json.loads(line)
                    if j.get("id") == self.n:
                        box.update(j)
                        return

            try:
                self.sock.sendall((json.dumps({"id": self.n, "argv": argv, "timeout": timeout, "env": env}) + "\n").encode())
                t = threading.Thread(target=read, daemon=True)
                t.start()
                why = ""
                while t.is_alive():
                    t.join(0.1)
                    if not why and (why := why_stop()):
                        self.sock.sendall(b'{"kill": true}\n')
            except (OSError, ValueError):
                pass
            if "code" not in box:
                self._close()
                return -1, "", why_stop() or "the administrator helper ended"
            return box["code"], box["out"], why or (f"timed out after {timeout} s" if box["code"] == 124 else "")

    def _close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.sock.close()
        self.sock = self.lines = None

    def stop(self) -> None:
        """No more administrator rights (also ends a command that is running)."""
        had = self.sock is not None
        self._close()
        if had:
            self.changed()


if plat.WINDOWS:
    from .admin_windows import Admin  # noqa: F401, F811
