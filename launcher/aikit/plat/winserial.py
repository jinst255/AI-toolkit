"""USB boards on Windows: which COM ports there are, and one of them for a command in the sandbox.

A program in an AppContainer cannot open a COM port. So the launcher opens it and passes it on over the usual network protocol for serial
ports (RFC 2217), which esptool, PlatformIO's upload and monitor, and pyserial understand: the command gets an address
(rfc2217://…) where on Linux it gets /dev/ttyUSB0."""
from __future__ import annotations

import re
import select
import socket
import threading
import winreg

ENUM = r"SYSTEM\CurrentControlSet\Enum\USB"


def _keys(root, path: str) -> list[str]:
    out = []
    try:
        with winreg.OpenKey(root, path) as k:
            while True:
                out.append(winreg.EnumKey(k, len(out)))
    except OSError:
        return out


def _value(path: str, name: str) -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
            return str(winreg.QueryValueEx(k, name)[0])
    except OSError:
        return ""


def present() -> set[str]:
    """The COM ports that are there now (the registry also remembers boards that were taken out)."""
    out, i = set(), 0
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as k:
            while True:
                out.add(str(winreg.EnumValue(k, i)[1]).upper())
                i += 1
    except OSError:
        return out


def usb_ports() -> list[dict]:
    """{"port", "name", "vendor", "product"} of the USB devices with a COM port."""
    now, out = present(), []
    for dev in _keys(winreg.HKEY_LOCAL_MACHINE, ENUM) if now else []:
        m = re.match(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", dev, re.I)
        for one in _keys(winreg.HKEY_LOCAL_MACHINE, rf"{ENUM}\{dev}") if m else []:
            port = _value(rf"{ENUM}\{dev}\{one}\Device Parameters", "PortName").upper()
            if port in now:
                name = _value(rf"{ENUM}\{dev}\{one}", "FriendlyName") or "USB serial device"
                out.append({"port": port, "name": re.sub(r"\s*\(COM\d+\)$", "", name), "vendor": m[1].lower(), "product": m[2].lower()})
    out += _ftdi(now)
    return sorted({d["port"]: d for d in out}.values(), key=lambda d: int(re.sub(r"\D", "", d["port"]) or 0))


def _ftdi(now: set[str]) -> list[dict]:
    """FTDI's driver keeps its ports in a place of its own."""
    root, out = r"SYSTEM\CurrentControlSet\Enum\FTDIBUS", []
    for dev in _keys(winreg.HKEY_LOCAL_MACHINE, root):
        m = re.match(r"VID_([0-9A-F]{4})\+PID_([0-9A-F]{4})", dev, re.I)
        port = _value(rf"{root}\{dev}\0000\Device Parameters", "PortName").upper()
        if m and port in now:
            out.append({"port": port, "name": "USB Serial Port", "vendor": m[1].lower(), "product": m[2].lower()})
    return out


class Bridge:
    """One COM port on 127.0.0.1, for as long as a command runs. One program at a time, one after the other."""

    def __init__(self, port: str) -> None:
        import serial
        self.serial = serial.serial_for_url(port, do_not_open=True)
        self.serial.timeout, self.serial.write_timeout = 0.05, 5
        self.serial.dtr = self.serial.rts = False       # (opening the port must not restart the board)
        self.serial.open()
        self.over = threading.Event()
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True, name="board").start()

    @property
    def address(self) -> str:
        return f"rfc2217://127.0.0.1:{self.port}?ign_set_control"

    def _serve(self) -> None:
        while not self.over.is_set():
            try:
                c, _ = self.server.accept()
            except OSError:
                return
            with c:
                try:
                    c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    self._one(c)
                except OSError:
                    pass

    def _one(self, c: socket.socket) -> None:
        import serial
        import serial.rfc2217
        lock = threading.Lock()

        class Out:                                       # (the protocol's own answers go between the board's bytes, not into them)
            @staticmethod
            def write(data: bytes) -> None:
                with lock:
                    c.sendall(data)
        before = self.serial.get_settings()
        manager = serial.rfc2217.PortManager(self.serial, Out)
        done = threading.Event()

        def from_board() -> None:
            while not done.is_set() and not self.over.is_set():
                try:
                    if data := self.serial.read(self.serial.in_waiting or 1):
                        Out.write(b"".join(manager.escape(data)))
                except (OSError, serial.SerialException):
                    done.set()
        t = threading.Thread(target=from_board, daemon=True, name="board reader")
        t.start()
        try:
            while not done.is_set() and not self.over.is_set():
                manager.check_modem_lines()
                if not select.select([c], [], [], 0.2)[0]:
                    continue
                data = c.recv(4096)
                if not data:
                    break
                self.serial.write(b"".join(manager.filter(data)))
        except serial.SerialException:
            pass
        finally:
            done.set()
            t.join(2)
            try:
                self.serial.apply_settings(before)
            except (OSError, serial.SerialException):
                pass

    def close(self) -> None:
        self.over.set()
        self.server.close()
        try:
            self.serial.close()
        except OSError:
            pass
