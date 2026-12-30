"""Windows job objects: a group of programs that ends together. What a session and its process group are on Linux.

Every program the kit starts with start_new_session=True gets a job of its own (windows.py), and everything that program
starts is in it too. The job ends with the launcher, also when the launcher crashes, so no model server is left behind."""
from __future__ import annotations

import ctypes
from ctypes import wintypes as w

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")

KILL_ON_CLOSE, ACTIVE_PROCESS, DIE_ON_ERROR = 0x2000, 0x8, 0x400
EXTENDED_LIMIT, BASIC_ACCOUNTING_IO, UI_RESTRICTIONS, PROCESS_LIST = 9, 8, 4, 3


class _Basic(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", w.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", w.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", w.DWORD), ("SchedulingClass", w.DWORD)]


class _Io(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOps", "WriteOps", "OtherOps", "Read", "Write", "Other")]


class _Extended(ctypes.Structure):
    _fields_ = [("Basic", _Basic), ("Io", _Io), ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class _Accounting(ctypes.Structure):
    _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64), ("ThisPeriodTotalUserTime", ctypes.c_int64),
                ("ThisPeriodTotalKernelTime", ctypes.c_int64), ("TotalPageFaultCount", w.DWORD), ("TotalProcesses", w.DWORD),
                ("ActiveProcesses", w.DWORD), ("TotalTerminatedProcesses", w.DWORD), ("Io", _Io)]


k32.CreateJobObjectW.restype = w.HANDLE
k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
k32.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
k32.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
k32.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
k32.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
k32.CloseHandle.argtypes = [w.HANDLE]
ntdll.NtResumeProcess.argtypes = [w.HANDLE]


def error(what: str) -> OSError:
    e = ctypes.get_last_error()
    return OSError(e, f"{what}: {ctypes.FormatError(e).strip()}")


class Job:
    def __init__(self, limit: int = 0, ui: int = 0) -> None:
        """limit: at most so many programs at the same time (0: any number). ui: what is taken away from them (JOB_OBJECT_UILIMIT_*)."""
        self.h = k32.CreateJobObjectW(None, None)
        if not self.h:
            raise error("no job object")
        self.set_limit(limit)
        if ui:
            v = w.DWORD(ui)
            if not k32.SetInformationJobObject(self.h, UI_RESTRICTIONS, ctypes.byref(v), 4):
                raise error("the job's desktop limits")

    def set_limit(self, most: int) -> None:
        """Counts at once, also for programs that run already: beyond it, a new one is not started."""
        x = _Extended()
        x.Basic.LimitFlags = KILL_ON_CLOSE | DIE_ON_ERROR | (ACTIVE_PROCESS if most else 0)
        x.Basic.ActiveProcessLimit = most
        if not k32.SetInformationJobObject(self.h, EXTENDED_LIMIT, ctypes.byref(x), ctypes.sizeof(x)):
            raise error("the job's limits")

    def add(self, process_handle: int) -> None:
        if not k32.AssignProcessToJobObject(self.h, process_handle):
            raise error("a program could not be put in its job")

    def account(self) -> _Accounting:
        a = _Accounting()
        k32.QueryInformationJobObject(self.h, BASIC_ACCOUNTING_IO, ctypes.byref(a), ctypes.sizeof(a), None)
        return a

    def active(self) -> int:
        return self.account().ActiveProcesses if self.h else 0

    def pids(self) -> list[int]:
        n = 1024

        class _List(ctypes.Structure):
            _fields_ = [("Assigned", w.DWORD), ("InList", w.DWORD), ("Ids", ctypes.c_size_t * n)]
        x = _List()
        if not self.h or not k32.QueryInformationJobObject(self.h, PROCESS_LIST, ctypes.byref(x), ctypes.sizeof(x), None):
            return []
        return [int(i) for i in x.Ids[:x.InList]]

    def kill(self, code: int = 1) -> None:
        if self.h:
            k32.TerminateJobObject(self.h, code)

    def close(self) -> None:
        """Ends what is still in it."""
        h, self.h = self.h, None
        if h:
            k32.CloseHandle(h)


def resume(process_handle: int) -> None:
    ntdll.NtResumeProcess(process_handle)
