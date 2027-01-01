"""Named pipes that can be read and written at the same time, for the bridges in and out of the Windows sandbox (Unix sockets do this
on Linux). Used on both sides: by the launcher (sandbox_windows.py) and inside (sandbox/inside_windows.py), so: standard library only."""
from __future__ import annotations

import _winapi
import ctypes
import socket
import threading
import time
from ctypes import wintypes as w

_k = ctypes.WinDLL("kernel32", use_last_error=True)
_k.CancelIoEx.argtypes = [w.HANDLE, ctypes.c_void_p]
_k.FlushFileBuffers.argtypes = [w.HANDLE]
OVERLAPPED = 0x40000000
SIZE = 65536


class Pipe:
    def __init__(self, handle: int) -> None:
        self.h = handle
        self.lock = threading.Lock()
        self.users = 0                       # threads in read or write: the handle is closed when the last one is out
        self.closing = False

    def _enter(self) -> None:
        with self.lock:
            if self.closing:
                raise OSError("the pipe is closed")
            self.users += 1

    def _leave(self) -> None:
        with self.lock:
            self.users -= 1
            self._shut()

    def _shut(self) -> None:
        if self.closing and not self.users and self.h is not None:
            h, self.h = self.h, None
            _winapi.CloseHandle(h)

    def read(self) -> bytes:
        """b"" at the end."""
        self._enter()
        try:
            try:
                ov, _e = _winapi.ReadFile(self.h, SIZE, overlapped=True)
                n, _e = ov.GetOverlappedResult(True)
            except OSError:                      # the other side is gone, or close() was called here
                return b""
            return bytes(ov.getbuffer()[:n])
        finally:
            self._leave()

    def write(self, data: bytes) -> None:
        view = memoryview(data)
        self._enter()
        try:
            while view:
                ov, _e = _winapi.WriteFile(self.h, view[:SIZE], overlapped=True)
                n, _e = ov.GetOverlappedResult(True)
                view = view[n:]
        finally:
            self._leave()

    def flush(self) -> None:
        """Wait until the other side has read everything (or is gone)."""
        self._enter()
        try:
            _k.FlushFileBuffers(self.h)
        finally:
            self._leave()

    def close(self) -> None:
        with self.lock:
            if self.closing:
                return
            self.closing = True
            if self.users:
                _k.CancelIoEx(self.h, None)
            self._shut()


def connect(name: str, wait: float = 10) -> Pipe:
    end = time.monotonic() + wait
    while True:
        try:
            return Pipe(_winapi.CreateFile(name, _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 0, _winapi.NULL, _winapi.OPEN_EXISTING, OVERLAPPED,
                                           _winapi.NULL))
        except OSError as e:
            if e.winerror not in (_winapi.ERROR_PIPE_BUSY, 2) or time.monotonic() > end:        # (2: it is not there yet)
                raise
            time.sleep(0.02)


class Server:
    """Waits for connections to one pipe name. `security`: who may (appcontainer.only_for)."""

    def __init__(self, name: str, security) -> None:
        self.name, self.security = name, security
        self.stopped = False
        self.waiting: Pipe | None = None
        self.first = True
        self._next()

    def _next(self) -> None:
        mode = _winapi.PIPE_ACCESS_DUPLEX | OVERLAPPED | (_winapi.FILE_FLAG_FIRST_PIPE_INSTANCE if self.first else 0)
        self.first = False
        # 0x8: not from another computer
        self.waiting = Pipe(_winapi.CreateNamedPipe(self.name, mode, _winapi.PIPE_WAIT | 0x8, _winapi.PIPE_UNLIMITED_INSTANCES, SIZE, SIZE, 0,
                                                    ctypes.addressof(self.security)))

    def accept(self) -> Pipe | None:
        """The next connection; None when the server was stopped."""
        p = self.waiting
        if self.stopped or p is None:
            return None
        try:
            p._enter()
            try:
                ov = _winapi.ConnectNamedPipe(p.h, overlapped=True)
                ov.GetOverlappedResult(True)
            finally:
                p._leave()
        except OSError as e:
            if self.stopped:
                return None
            if getattr(e, "winerror", None) not in (_winapi.ERROR_NO_DATA, _winapi.ERROR_PIPE_CONNECTED):
                raise
        if self.stopped:
            p.close()
            return None
        self._next()
        return p

    def stop(self) -> None:
        self.stopped = True
        p = self.waiting
        if p:
            p.close()


def join(s: socket.socket, p: Pipe) -> None:
    """Pass everything on between a socket and a pipe until one of them ends. Returns when both are closed."""
    def up() -> None:
        try:
            while data := s.recv(SIZE):
                p.write(data)
            p.flush()
        except OSError:
            pass
        finally:
            p.close()
    t = threading.Thread(target=up, daemon=True)
    t.start()
    try:
        while data := p.read():
            s.sendall(data)
    except OSError:
        pass
    finally:
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        p.close()
        t.join()
        s.close()
