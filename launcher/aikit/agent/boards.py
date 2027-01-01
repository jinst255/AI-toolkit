"""Small boards on a USB port (ESP32, Arduino, Raspberry Pi Pico, STM32…): which are plugged in, and may the Agent use one. The Agent's commands run
in a sandbox without any devices; run_command(port=…) lets one serial port in, after the user allowed it once for that job."""
from __future__ import annotations

import glob
import os
from pathlib import Path

from .. import plat

SYS = Path("/sys/class/tty")
CHIPS = {"303a": "Espressif (built-in USB)", "10c4": "CP210x adapter (many ESP32 boards)", "1a86": "CH340 adapter (many ESP32 and Arduino boards)",
         "0403": "FTDI adapter", "2341": "Arduino", "2a03": "Arduino", "2e8a": "Raspberry Pi Pico", "0483": "STMicroelectronics", "239a": "Adafruit",
         "16c0": "Teensy or V-USB", "067b": "Prolific adapter", "1366": "SEGGER J-Link", "0d28": "DAPLink"}


def found(root: Path = SYS, dev: str = "/dev") -> list[dict]:
    """Serial ports of USB devices: {"port", "name", "chip", "ok" (this user may open it)}."""
    if plat.WINDOWS:
        from ..plat import winserial
        return [{"port": d["port"], "name": d["name"], "chip": CHIPS.get(d["vendor"], ""), "id": f"{d['vendor']}:{d['product']}", "ok": True}
                for d in winserial.usb_ports()]
    out = []
    for p in sorted(glob.glob(str(root / "ttyUSB*")) + glob.glob(str(root / "ttyACM*"))):
        port = f"{dev}/{os.path.basename(p)}"
        d, info = Path(os.path.realpath(p)), {}
        for up in [d, *d.parents][:9]:                       # the USB device is a few folders up
            if (up / "idVendor").exists():
                for k in ("idVendor", "idProduct", "product", "manufacturer"):
                    try:
                        info[k] = (up / k).read_text().strip()
                    except OSError:
                        pass
                break
        chip = CHIPS.get(info.get("idVendor", ""), "")
        name = " ".join(x for x in (info.get("manufacturer", ""), info.get("product", "")) if x) or "USB serial device"
        out.append({"port": port, "name": name, "chip": chip, "id": f"{info.get('idVendor', '?')}:{info.get('idProduct', '?')}",
                    "ok": os.access(port, os.R_OK | os.W_OK)})
    return out


def text(b: dict) -> str:
    return f"{b['port']}: {b['name']}" + (f", {b['chip']}" if b["chip"] else "") + f" ({b['id']})"


def why_closed(port: str) -> str:
    """What the user has to do when the port may not be opened."""
    if plat.WINDOWS:
        return f"{port} is in use by another program (the Arduino IDE, a serial monitor…). The user has to close it, then try again"
    try:
        import grp
        g = grp.getgrgid(os.stat(port).st_gid).gr_name
    except (OSError, KeyError):
        g = "dialout"
    if g == "root":
        return f"{port} belongs to root only. Running the kit's setup.sh again adds the rule that lets you use boards; then unplug and plug it in again"
    return (f"this user may not open {port}. The user has to type once: sudo usermod -aG {g} $USER   and then log out and in again "
            "(or run the kit's setup.sh again and re-plug the board)")


def pick(want: str) -> dict:
    """The board for port=…: a path, or "auto" when there is just one. Raises ValueError with what to tell the model."""
    have = found()
    if not have:
        raise ValueError("no board is plugged in (" + ("no USB device with a COM port; some need their maker's driver first" if plat.WINDOWS else
                         "no /dev/ttyUSB* or /dev/ttyACM*") + "). Build and test without it, and tell the user how to put it on "
                         "the board later. Often the cable is the reason: many USB cables only charge")
    names = "; ".join(text(b) for b in have)
    hit = [b for b in have if b["port"] == want] if want.startswith("/") else [b for b in have if b["port"] == want.upper()] if plat.WINDOWS and want.upper().startswith("COM") else have if want.lower() in ("auto", "yes", "true", "") else \
        [b for b in have if want.lower() in text(b).lower()]
    if len(hit) != 1:
        raise ValueError(f"which board? Plugged in: {names}. Give its port")
    if not hit[0]["ok"]:
        raise ValueError(why_closed(hit[0]["port"]))
    return hit[0]
