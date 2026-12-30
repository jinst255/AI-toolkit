"""Administrator commands on Windows (admin.py does this on Linux): one yes in Windows' own window (User Account Control), not one for each.

The first command starts a small helper with administrator rights: Windows' own PowerShell, never a program from a folder the user can write to.
It connects back over a named pipe that only this user and administrators may open, runs what it is sent, and ends when "Work on my
computer" goes off and when the launcher closes or dies (the pipe breaks). The kit sees no password."""
from __future__ import annotations

import base64
import ctypes
import json
import os
import secrets
import subprocess
import threading
import time
from ctypes import wintypes as w
from pathlib import Path

from ..plat import appcontainer, winpipe
from ..plat.winjob import k32

ELEVATE = True                       # (the tests run the same helper without asking for rights)
POWERSHELL = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")

# One JSON line per command: {"id", "file", "args", "timeout"} or {"kill": true}. Answers {"id", "code", "out"}.
HELPER = r"""
$ErrorActionPreference = 'Stop'
$u = New-Object Text.UTF8Encoding $false
$c = New-Object IO.Pipes.NamedPipeClientStream('.', '@NAME@', [IO.Pipes.PipeDirection]::InOut, [IO.Pipes.PipeOptions]::Asynchronous)
$c.Connect(20000)
$r = New-Object IO.StreamReader($c, $u)
$w = New-Object IO.StreamWriter($c, $u)
$w.AutoFlush = $true
$w.WriteLine('{"ready": 1}')
$next = $r.ReadLineAsync()
while ($true) {
  try { $line = $next.Result } catch { break }
  if ($line -eq $null) { break }
  $next = $r.ReadLineAsync()
  $j = $line | ConvertFrom-Json
  if ($j.kill) { continue }
  $code = 127; $text = ''
  try {
    $i = New-Object Diagnostics.ProcessStartInfo([string]$j.file, [string]$j.args)
    $i.UseShellExecute = $false; $i.CreateNoWindow = $true
    $i.RedirectStandardInput = $true; $i.RedirectStandardOutput = $true; $i.RedirectStandardError = $true
    $i.StandardOutputEncoding = $u; $i.StandardErrorEncoding = $u
    $i.WorkingDirectory = $env:SystemDrive + '\'
    $p = [Diagnostics.Process]::Start($i)
    $p.StandardInput.Close()
    $o = $p.StandardOutput.ReadToEndAsync(); $e = $p.StandardError.ReadToEndAsync()
    $end = (Get-Date).AddSeconds([int]$j.timeout)
    while (-not $p.WaitForExit(100)) {
      if ($next.IsCompleted -or (Get-Date) -gt $end) {
        & "$env:SystemRoot\System32\taskkill.exe" /T /F /PID $p.Id *> $null
        $code = 124
        [void]$p.WaitForExit(5000)
        break
      }
    }
    if ($code -ne 124) { $code = $p.ExitCode }
    if ([Threading.Tasks.Task]::WaitAll(@($o, $e), 3000)) { $text = [string]$o.Result + [string]$e.Result }
  } catch { $text = [string]$_ }
  if ($text.Length -gt 2000000) { $text = $text.Substring(0, 2000000) }
  try { $w.WriteLine((ConvertTo-Json -Compress @{ id = $j.id; code = $code; out = $text })) } catch { break }
}
"""


class _Info(ctypes.Structure):       # SHELLEXECUTEINFOW
    _fields_ = [("cbSize", w.DWORD), ("fMask", w.ULONG), ("hwnd", w.HWND), ("lpVerb", w.LPCWSTR), ("lpFile", w.LPCWSTR), ("lpParameters", w.LPCWSTR),
                ("lpDirectory", w.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", w.HINSTANCE), ("lpIDList", ctypes.c_void_p), ("lpClass", w.LPCWSTR),
                ("hkeyClass", w.HKEY), ("dwHotKey", w.DWORD), ("hIcon", w.HANDLE), ("hProcess", w.HANDLE)]


shell32 = ctypes.WinDLL("shell32", use_last_error=True)
shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_Info)]
k32.GetProcessId.argtypes = [w.HANDLE]
k32.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
k32.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
k32.GetNamedPipeClientProcessId.argtypes = [w.HANDLE, ctypes.POINTER(w.ULONG)]


class _Proc:
    """The helper's process (what Admin needs of subprocess.Popen)."""

    def __init__(self, handle: int) -> None:
        self.h, self.pid = handle, k32.GetProcessId(handle)

    def poll(self) -> int | None:
        if k32.WaitForSingleObject(self.h, 0):
            return None
        code = w.DWORD()
        k32.GetExitCodeProcess(self.h, ctypes.byref(code))
        return code.value

    def wait(self, timeout: float = 0xFFFFFFF) -> int:
        if k32.WaitForSingleObject(self.h, int(timeout * 1000)):
            raise subprocess.TimeoutExpired("the administrator helper", timeout)
        return self.poll()


def _open(params: str) -> _Proc | None:
    """Start the helper; Windows shows its window and this waits for the answer. None: the user said no."""
    i = _Info(cbSize=ctypes.sizeof(_Info), fMask=0x40 | 0x400, lpVerb="runas" if ELEVATE else "open", lpFile=POWERSHELL, lpParameters=params,
              lpDirectory=os.environ.get("SystemRoot", r"C:\Windows"), nShow=0)
    if not shell32.ShellExecuteExW(ctypes.byref(i)):
        e = ctypes.get_last_error()
        if e == 1223:
            return None
        raise OSError(e, ctypes.FormatError(e).strip())
    return _Proc(i.hProcess)


class Admin:
    def __init__(self) -> None:
        self.p: _Proc | None = None
        self.pipe: winpipe.Pipe | None = None
        self.rest = b""
        self.n = 0
        self.lock = threading.Lock()
        self.changed = lambda: None           # (called from any thread when the rights come or go)

    def up(self) -> bool:
        return self.p is not None and self.p.poll() is None and self.pipe is not None

    def start(self, cancelled=lambda: False, env: dict | None = None) -> str:
        """Show Windows' window and wait. "" when administrator commands can run now, otherwise why not."""
        from .admin import PASSWORD_WAIT
        with self.lock:
            if self.up():
                return ""
            self._close()
            name = "aikit-admin-" + secrets.token_hex(16)
            server = winpipe.Server("\\\\.\\pipe\\" + name, appcontainer.only_for_me())
            code = base64.b64encode(HELPER.replace("@NAME@", name).encode("utf-16le")).decode()
            box: dict = {}

            def ask() -> None:
                try:
                    box["p"] = _open(f"-NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand {code}")
                except OSError as e:
                    box["error"] = str(e)
            asking = threading.Thread(target=ask, daemon=True, name="UAC")
            asking.start()
            t0 = time.time()
            while asking.is_alive():
                asking.join(0.2)
                if cancelled() or time.time() - t0 > PASSWORD_WAIT:
                    server.stop()             # (a late yes finds no pipe, and the helper ends by itself)
                    return "stopped" if cancelled() else f"nobody answered Windows' question in {PASSWORD_WAIT // 60} minutes"
            if box.get("p") is None:
                server.stop()
                return f"Windows could not ask for administrator rights ({box['error']})" if "error" in box else "the user said no in Windows' window"
            self.p = box["p"]
            threading.Timer(30, server.stop).start()
            while (pipe := server.accept()) is not None:
                who = w.ULONG()
                k32.GetNamedPipeClientProcessId(pipe.h, ctypes.byref(who))
                if who.value == self.p.pid:   # (nobody but the helper that was just started)
                    break
                pipe.close()
            server.stop()
            self.pipe, self.rest = pipe, b""
            if pipe is None or "ready" not in (self._line() or ""):
                self._close()
                return "the administrator helper did not start"
            self.changed()
            return ""

    def _line(self) -> str | None:
        while b"\n" not in self.rest:
            data = self.pipe.read() if self.pipe else b""
            if not data:
                return None
            self.rest += data
        line, self.rest = self.rest.split(b"\n", 1)
        return line.decode("utf-8", "replace")

    def run(self, argv: list[str], timeout: int, why_stop=lambda: "") -> tuple[int, str, str]:
        """(exit code, output, why it was stopped)."""
        with self.lock:
            if not self.up():
                return 126, "", ""
            self.n += 1
            box: dict = {}

            def read() -> None:
                while (line := self._line()) is not None:
                    j = json.loads(line)
                    if j.get("id") == self.n:
                        box.update(j)
                        return
            why = ""
            try:
                self.pipe.write((json.dumps({"id": self.n, "file": argv[0], "args": subprocess.list2cmdline(argv[1:]), "timeout": timeout}) + "\n").encode())
                t = threading.Thread(target=read, daemon=True)
                t.start()
                while t.is_alive():
                    t.join(0.1)
                    if not why and (why := why_stop()) and self.pipe:
                        self.pipe.write(b'{"kill": true}\n')
            except (OSError, ValueError, AttributeError):
                pass
            if "code" not in box:
                self._close()
                return -1, "", why_stop() or "the administrator helper ended"
            return box["code"], box["out"].replace("\r\n", "\n"), why or (f"timed out after {timeout} s" if box["code"] == 124 else "")

    def _close(self) -> None:
        p, self.pipe = self.pipe, None
        if p is not None:
            p.close()

    def stop(self) -> None:
        """No more administrator rights (also ends a command that is running)."""
        had = self.pipe is not None
        self._close()
        if had:
            self.changed()
