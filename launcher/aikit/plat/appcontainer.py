"""Programs in an AppContainer: Windows' own closed box, without administrator rights.

Such a program may use nothing of the user's unless a file or pipe names the box itself:
* files: no reading or writing, except folders where the box (allow) or everything the kit may show its boxes (READERS) was
  let in, and the parts of Windows that every program needs;
* network: none. Not the internet, not the home network, and not this computer's own ports either; only programs in the same
  box reach each other. The kit's bridges are named pipes that only that one box may open (sandbox_windows.py);
* other programs: it cannot open, stop or read them.
On top of it a job object ends everything in the box together, limits how many programs run in it, and keeps it away from the
clipboard and the desktop's settings.

windows.Popen starts a Command (below) in its box; everything else about it is an ordinary program."""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import threading
from ctypes import wintypes as w
from pathlib import Path

from .winjob import Job, k32

adv = ctypes.WinDLL("advapi32", use_last_error=True)
userenv = ctypes.WinDLL("userenv")
kernelbase = ctypes.WinDLL("kernelbase", use_last_error=True)

P = ctypes.c_void_p
READ, CHANGE = 0x1200A9, 0x1301FF                # read and run; read, write, run and delete (never: change who may do what)
GRANT, REVOKE = 1, 4
INHERIT = 3                                      # also for what is in the folder
READERS = "aikit.readParts"                      # a right every box of the kit has: to read its programs and models
# taken away from every box: other programs' windows, the clipboard, system and display settings, the desktop, shutting down
UI_LIMITS = 0x1 | 0x2 | 0x4 | 0x8 | 0x10 | 0x20 | 0x40 | 0x80


class _SidAttr(ctypes.Structure):
    _fields_ = [("Sid", P), ("Attributes", w.DWORD)]


class _Capabilities(ctypes.Structure):
    _fields_ = [("AppContainerSid", P), ("Capabilities", ctypes.POINTER(_SidAttr)), ("Count", w.DWORD), ("Reserved", w.DWORD)]


class _Trustee(ctypes.Structure):
    _fields_ = [("Multiple", P), ("Operation", ctypes.c_int), ("Form", ctypes.c_int), ("Type", ctypes.c_int), ("Name", P)]


class _Access(ctypes.Structure):
    _fields_ = [("Permissions", w.DWORD), ("Mode", ctypes.c_int), ("Inheritance", w.DWORD), ("Trustee", _Trustee)]


class _Startup(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR), ("lpTitle", w.LPWSTR), ("dwX", w.DWORD), ("dwY", w.DWORD),
                ("dwXSize", w.DWORD), ("dwYSize", w.DWORD), ("dwXCountChars", w.DWORD), ("dwYCountChars", w.DWORD), ("dwFillAttribute", w.DWORD),
                ("dwFlags", w.DWORD), ("wShowWindow", w.WORD), ("cbReserved2", w.WORD), ("lpReserved2", P), ("hStdInput", w.HANDLE),
                ("hStdOutput", w.HANDLE), ("hStdError", w.HANDLE), ("lpAttributeList", P)]


class _Process(ctypes.Structure):
    _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


userenv.DeriveAppContainerSidFromAppContainerName.argtypes = [w.LPCWSTR, ctypes.POINTER(P)]
userenv.CreateAppContainerProfile.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, P, w.DWORD, ctypes.POINTER(P)]
userenv.DeleteAppContainerProfile.argtypes = [w.LPCWSTR]
kernelbase.DeriveCapabilitySidsFromName.argtypes = [w.LPCWSTR, P, P, P, P]
adv.ConvertSidToStringSidW.argtypes = [P, ctypes.POINTER(w.LPWSTR)]
adv.GetNamedSecurityInfoW.argtypes = [w.LPCWSTR, ctypes.c_int, w.DWORD, P, P, P, P, P]
adv.SetNamedSecurityInfoW.argtypes = [w.LPWSTR, ctypes.c_int, w.DWORD, P, P, P, P]
adv.SetEntriesInAclW.argtypes = [w.ULONG, P, P, P]
adv.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [w.LPCWSTR, w.DWORD, P, P]
k32.LocalFree.argtypes = [P]
k32.InitializeProcThreadAttributeList.argtypes = [P, w.DWORD, w.DWORD, P]
k32.UpdateProcThreadAttribute.argtypes = [P, w.DWORD, ctypes.c_size_t, P, ctypes.c_size_t, P, P]
k32.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, P, P, w.BOOL, w.DWORD, P, w.LPCWSTR, P, P]


def _text(sid) -> str:
    s = w.LPWSTR()
    if not adv.ConvertSidToStringSidW(sid, ctypes.byref(s)):
        raise ctypes.WinError(ctypes.get_last_error())
    out = s.value
    k32.LocalFree(ctypes.cast(s, P))
    return out


_sids: dict[str, P] = {}


def box_sid(name: str) -> P:
    """The identity of the box with this name (always the same for the same name). Windows starts programs only in boxes it
    knows, so it is entered for this user (forget_boxes takes them out again)."""
    if name not in _sids:
        sid = P()
        hr = userenv.CreateAppContainerProfile(name, "AI Kit sandbox", "Keeps a tool of the AI Kit in its own folder", None, 0, ctypes.byref(sid))
        if hr & 0xFFFFFFFF == 0x800700B7:        # (there already)
            hr = userenv.DeriveAppContainerSidFromAppContainerName(name, ctypes.byref(sid))
        if hr:
            raise OSError(hr, f"no sandbox called {name}")
        _sids[name] = sid
    return _sids[name]


def forget_boxes(names: list[str]) -> None:
    for n in names:
        userenv.DeleteAppContainerProfile(n)
        _sids.pop(n, None)


def right_sid(name: str) -> P:
    """The identity of a named right (a "capability"): a box that was given it may open what is marked with it."""
    key = "right:" + name
    if key not in _sids:
        groups, n1, caps, n2 = P(), w.DWORD(), P(), w.DWORD()
        if not kernelbase.DeriveCapabilitySidsFromName(name, ctypes.byref(groups), ctypes.byref(n1), ctypes.byref(caps), ctypes.byref(n2)):
            raise ctypes.WinError(ctypes.get_last_error())
        _sids[key] = P(ctypes.cast(caps, ctypes.POINTER(P))[0])
    return _sids[key]


def sid_text(sid) -> str:
    return _text(sid)


# ---------------------------------------------------------------- who may use a folder
def _change(path: Path, sid, mode: int, rights: int, inherit: int = INHERIT) -> None:
    acl, sd, new = P(), P(), P()
    p = str(path)
    if e := adv.GetNamedSecurityInfoW(p, 1, 4, None, None, ctypes.byref(acl), None, ctypes.byref(sd)):
        raise OSError(e, f"{p}: {ctypes.FormatError(e).strip()}")
    try:
        x = _Access(rights, mode, inherit if Path(p).is_dir() else 0, _Trustee(None, 0, 0, 0, sid))
        if e := adv.SetEntriesInAclW(1, ctypes.byref(x), acl, ctypes.byref(new)):
            raise OSError(e, f"{p}: {ctypes.FormatError(e).strip()}")
        if e := adv.SetNamedSecurityInfoW(p, 1, 4, None, None, new, None):
            raise OSError(e, f"{p}: {ctypes.FormatError(e).strip()}")
    finally:
        k32.LocalFree(sd)
        if new:
            k32.LocalFree(new)


def allow(path: Path, sid, rights: int = READ) -> None:
    _change(path, sid, GRANT, rights)


def forbid(path: Path, sid) -> None:
    """Take back what allow() gave (what others may do stays as it is)."""
    _change(path, sid, REVOKE, 0)


def may(path: Path, sid) -> bool:
    """Is the box or right named in this folder's own list?"""
    sd, s = P(), w.LPWSTR()
    if adv.GetNamedSecurityInfoW(str(path), 1, 4, None, None, None, None, ctypes.byref(sd)):
        return False
    try:
        fn = adv.ConvertSecurityDescriptorToStringSecurityDescriptorW
        fn.argtypes = [P, w.DWORD, w.DWORD, P, P]
        if not fn(sd, 1, 4, ctypes.byref(s), None):
            return False
        out = _text(sid) in s.value
        k32.LocalFree(ctypes.cast(s, P))
        return out
    finally:
        k32.LocalFree(sd)


class Grants:
    """Folders of the user's that a box was let into, written down first: after a crash the next start takes the rights back.
    Each line says which program gave them, so that one that starts leaves the rights of another that still runs alone."""

    def __init__(self, book: Path) -> None:
        self.book, self.lock = book, threading.Lock()
        self.me = self._stamp(os.getpid())

    @staticmethod
    def _stamp(pid: int) -> str:
        """A program, also told apart from a later one with the same number ("" = it is gone)."""
        import psutil
        try:
            return f"{pid}@{psutil.Process(pid).create_time():.0f}"
        except psutil.Error:
            return ""

    def _runs(self, who: str) -> bool:
        return bool(who) and self._stamp(int(who.partition("@")[0])) == who

    def _read(self) -> list:
        try:
            return json.loads(self.book.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _write(self, rows: list) -> None:
        self.book.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.book.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows), encoding="utf-8")
        os.replace(tmp, self.book)

    def give(self, box: str, path: Path, rights: int) -> None:
        with self.lock:
            rows = self._read()
            if [box, str(path), self.me] not in rows:
                self._write(rows + [[box, str(path), self.me]])
            allow(path, box_sid(box), rights)

    def take_back(self, mine: bool = True) -> None:
        """What this program gave, and what one gave that is not there any more. (mine=False: only the latter)"""
        with self.lock:
            rows = [(*r, "")[:3] for r in self._read()]
            keep = [[b, p, who] for b, p, who in rows if (who == self.me and not mine) or (who != self.me and self._runs(who))]
            still = {(b, p) for b, p, _who in keep}
            for b, p in dict.fromkeys((b, p) for b, p, _who in rows):
                if (b, p) in still:
                    continue
                try:
                    if Path(p).exists():
                        forbid(Path(p), box_sid(b))
                except OSError:
                    pass
            self._write(keep)


# ---------------------------------------------------------------- a desktop nobody sees
_desk: tuple | None = None
_desk_lock = threading.Lock()


def hidden_desktop() -> str:
    """A window station and desktop of their own for programs without a window: from there they cannot see the user's screen, nor
    reach the windows, keyboard and clipboard on it. Made once; it is gone when the launcher ends."""
    global _desk
    with _desk_lock:
        if _desk is None:
            u = ctypes.WinDLL("user32", use_last_error=True)
            for f in ("CreateWindowStationW", "GetProcessWindowStation", "CreateDesktopW"):
                getattr(u, f).restype = w.HANDLE
            u.CreateWindowStationW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, P]
            u.SetProcessWindowStation.argtypes = [w.HANDLE]
            u.CreateDesktopW.argtypes = [w.LPCWSTR, P, P, w.DWORD, w.DWORD, P]
            u.GetUserObjectInformationW.argtypes = [w.HANDLE, ctypes.c_int, P, w.DWORD, P]
            sd = P()
            text = f"D:P(A;;GA;;;{_my_sid()})(A;;GA;;;{_text(right_sid(READERS))})S:(ML;;NW;;;LW)"
            if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(text, 1, ctypes.byref(sd), None):
                raise ctypes.WinError(ctypes.get_last_error())
            sa = SecurityAttributes(ctypes.sizeof(SecurityAttributes), sd, False)
            station = u.CreateWindowStationW(None, 0, 0x2000000, ctypes.byref(sa))
            if not station:
                raise ctypes.WinError(ctypes.get_last_error())
            mine = u.GetProcessWindowStation()
            if not u.SetProcessWindowStation(station):
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                desk = u.CreateDesktopW("box", None, None, 0, 0x10000000, ctypes.byref(sa))
                err = ctypes.get_last_error()
            finally:
                u.SetProcessWindowStation(mine)
            if not desk:
                raise ctypes.WinError(err)
            name = ctypes.create_unicode_buffer(256)
            if not u.GetUserObjectInformationW(station, 2, name, 512, None):
                raise ctypes.WinError(ctypes.get_last_error())
            _desk = (name.value + "\\box", station, desk)
        return _desk[0]


# ---------------------------------------------------------------- starting
class Command(list):
    """A command line that windows.Popen starts in the box `box`."""

    def __init__(self, argv: list[str], box: str, rights: tuple = (READERS,), limit: int = 0, ui: int = UI_LIMITS, window: bool = False) -> None:
        super().__init__(argv)
        self.box, self.rights, self.limit, self.ui = box, rights, limit, ui
        self.window = window                     # it may show windows on the user's screen
        self.started = lambda job: None          # told as soon as it runs


def start(cmd: Command, stdin: int, stdout: int, stderr: int, env: dict | None, cwd: str | None, flags: int, console: bool = False) -> tuple:
    """(process handle, thread handle, process id, its job). The program starts inside the box and the job: there is no moment without."""
    job = Job(cmd.limit, cmd.ui)
    caps = (_SidAttr * max(1, len(cmd.rights)))(*[_SidAttr(right_sid(r), 4) for r in cmd.rights])
    sec = _Capabilities(box_sid(cmd.box), caps if cmd.rights else None, len(cmd.rights), 0)
    size = ctypes.c_size_t()
    k32.InitializeProcThreadAttributeList(None, 3, 0, ctypes.byref(size))
    attrs = ctypes.create_string_buffer(size.value)
    if not k32.InitializeProcThreadAttributeList(attrs, 3, 0, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    jobs = (w.HANDLE * 1)(job.h)
    si = _Startup()
    si.cb = ctypes.sizeof(si)
    si.lpAttributeList = ctypes.cast(attrs, P)
    if not cmd.window and not console and cmd.rights:
        si.lpDesktop = hidden_desktop()

    def attribute(which: int, value, n: int) -> None:
        if not k32.UpdateProcThreadAttribute(attrs, 0, which, value, n, None, None):
            raise ctypes.WinError(ctypes.get_last_error())
    attribute(0x20009, ctypes.byref(sec), ctypes.sizeof(sec))              # SECURITY_CAPABILITIES
    attribute(0x2000D, jobs, ctypes.sizeof(jobs))                          # JOB_LIST
    if not console:
        hs = [int(h) for h in dict.fromkeys((stdin, stdout, stderr))]
        for h in hs:
            os.set_handle_inheritable(h, True)
        handles = (w.HANDLE * len(hs))(*hs)                                # exactly these: no other handle of the launcher gets in
        attribute(0x20002, handles, ctypes.sizeof(handles))
        si.dwFlags = 0x100
        si.hStdInput, si.hStdOutput, si.hStdError = int(stdin), int(stdout), int(stderr)
    line = ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd))
    block = None
    if env is not None:
        block = ctypes.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in sorted(env.items(), key=lambda x: x[0].upper())) + "\0")
    pi = _Process()
    good = k32.CreateProcessW(None, line, None, None, not console, flags | 0x80000 | 0x400, block, cwd, ctypes.byref(si), ctypes.byref(pi))
    err = ctypes.get_last_error()
    k32.DeleteProcThreadAttributeList(attrs)
    if not good:
        job.close()
        raise OSError(err, f"{cmd[0]}: {ctypes.FormatError(err).strip()}")
    return pi.hProcess, pi.hThread, pi.pid, job


class SecurityAttributes(ctypes.Structure):
    _fields_ = [("nLength", w.DWORD), ("lpSecurityDescriptor", P), ("bInheritHandle", w.BOOL)]


def only_for(box: str) -> SecurityAttributes:
    """For a named pipe: the user's own programs and this one box, nobody else (no other box, no other user, no network)."""
    me = _my_sid()
    sd = P()
    # (the low label lets the box in, which runs with less trust than other programs)
    text = f"D:P(D;;GA;;;NU)(A;;GA;;;{me})(A;;GRGW;;;{_text(box_sid(box))})S:(ML;;NW;;;LW)"
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(text, 1, ctypes.byref(sd), None):
        raise ctypes.WinError(ctypes.get_last_error())
    return SecurityAttributes(ctypes.sizeof(SecurityAttributes), sd, False)


def only_for_me() -> SecurityAttributes:
    """For a named pipe: this user's programs and administrators (no box, no other user, no network)."""
    sd = P()
    if not adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(f"D:P(D;;GA;;;NU)(A;;GA;;;{_my_sid()})(A;;GA;;;BA)", 1, ctypes.byref(sd), None):
        raise ctypes.WinError(ctypes.get_last_error())
    return SecurityAttributes(ctypes.sizeof(SecurityAttributes), sd, False)


def _my_sid() -> str:
    adv.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, P]
    adv.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, P, w.DWORD, P]
    k32.GetCurrentProcess.restype = w.HANDLE
    t, n = w.HANDLE(), w.DWORD()
    if not adv.OpenProcessToken(k32.GetCurrentProcess(), 8, ctypes.byref(t)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        buf = ctypes.create_string_buffer(256)
        if not adv.GetTokenInformation(t, 1, buf, 256, ctypes.byref(n)):
            raise ctypes.WinError(ctypes.get_last_error())
        return _text(P(ctypes.cast(buf, ctypes.POINTER(P))[0]))
    finally:
        k32.CloseHandle(t)
