""""Use my own Chrome": finds the browser, connects it through the gate (chrome_gate.py), and lets go of it again.

Off is the normal state. The kit's own browser is used until the user presses Connect here and Allow in Chrome; then it lasts until they
press Disconnect, switch the Internet permission off, close the kit or Chrome, or do not use it for half an hour. Of the permissions
only the lists of sites are remembered; the rest is off again at the next start.
All the kit reads in the user's Chrome folder is one little file, DevToolsActivePort: where the door is that they opened."""
from __future__ import annotations

import json
import shutil
import socket
import threading
import time
from pathlib import Path

from . import KIT, OUTPUTS, PORTS, REAL_HOME
from .chrome_gate import NEVER, Gate, Rules, clean

SWITCH_PAGE = "chrome://inspect/#remote-debugging"
IDLE = 30 * 60
KNOWN = [("Google Chrome", ("google-chrome", "google-chrome-stable"), ".config/google-chrome"),
         ("Brave", ("brave-browser", "brave"), ".config/BraveSoftware/Brave-Browser"),
         ("Chromium", ("chromium", "chromium-browser"), ".config/chromium"),
         ("Microsoft Edge", ("microsoft-edge", "microsoft-edge-stable"), ".config/microsoft-edge"),
         ("Vivaldi", ("vivaldi", "vivaldi-stable"), ".config/vivaldi"),
         ("Google Chrome (Flatpak)", (), ".var/app/com.google.Chrome/config/google-chrome"),
         ("Brave (Flatpak)", (), ".var/app/com.brave.Browser/config/BraveSoftware/Brave-Browser"),
         ("Chromium (Flatpak)", (), ".var/app/org.chromium.Chromium/config/chromium"),
         ("Chromium (Snap)", (), "snap/chromium/common/chromium")]


def browsers() -> list[tuple[str, Path]]:
    """The Chrome-like browsers this user has used: (name, folder)."""
    return [(name, REAL_HOME / d) for name, cmds, d in KNOWN if (REAL_HOME / d).is_dir() and (not cmds or any(map(shutil.which, cmds)))]


def door(folder: Path) -> tuple[int, str] | None:
    """Where the browser listens, when it is open and its switch is on."""
    try:
        port, path = (folder / "DevToolsActivePort").read_text().split()[:2]
        socket.create_connection(("127.0.0.1", int(port)), 1).close()       # (the file stays behind when the browser was closed)
        return int(port), path
    except (OSError, ValueError):
        return None


class OwnChrome:
    def __init__(self, switches, sandboxes) -> None:
        self.switches, self.sandboxes = switches, sandboxes
        self.file = KIT / "home" / "own-chrome.json"
        try:
            d = json.loads(self.file.read_text())
        except (OSError, ValueError):
            d = {}
        d = d if isinstance(d, dict) else {}
        self.rules = Rules(sites=clean(d.get("sites") or []), never=clean(d.get("never") if isinstance(d.get("never"), list) else NEVER))
        self.browser = str(d.get("browser") or "")
        self.listeners: list = []
        self.gate = Gate(self.rules, lambda: switches.get("internet"), str(OUTPUTS / "downloads" / ".attached"), self._changed)
        switches.listeners.append(lambda name, on: self.disconnect() if name == "internet" and not on else None)

    @property
    def connected(self) -> bool:
        return self.gate.connected

    @property
    def possible(self) -> bool:
        """Only with the full sandbox: without it the browser agent could go round the gate."""
        return self.sandboxes.mode == "bwrap"

    def _changed(self) -> None:
        for fn in list(self.listeners):
            fn()

    def folder(self) -> tuple[str, Path] | None:
        found = browsers()
        return next((b for b in found if b[0] == self.browser), None) or next((b for b in found if door(b[1])), found[0] if found else None)

    def connect(self, stopped=lambda: False) -> None:
        """Waits until the user has pressed Allow in Chrome. Raises with words for them when it does not come to that."""
        if not self.possible:
            raise RuntimeError("This needs the full sandbox (bubblewrap): see Help.")
        if not self.switches.get("internet"):
            raise RuntimeError("The Internet permission is blocked. Allow it first (bottom of the side bar).")
        b = self.folder()
        if b is None:
            raise RuntimeError("No Chrome, Brave, Edge, Chromium or Vivaldi was found on this computer.")
        at = door(b[1])
        if at is None:
            raise RuntimeError(f"{b[0]} is closed, or its switch is still off. Open {b[0]}, go to {SWITCH_PAGE} and tick "
                               "“Allow remote debugging for this browser instance”. Then press Connect again.")
        try:
            self.gate.connect(*at, wait=120, stopped=stopped)
        except (PermissionError, OSError) as e:
            raise RuntimeError(f"Not connected: {e}.") from None
        self.browser = b[0]
        self.save()
        threading.Thread(target=self._watch, args=(self.gate.chrome,), daemon=True).start()

    def _watch(self, wire) -> None:
        while self.gate.chrome is wire:
            time.sleep(5)
            if time.time() - self.gate.used > IDLE and self.gate.chrome is wire:
                self.disconnect()

    def disconnect(self) -> None:
        self.gate.disconnect()

    def reset(self) -> None:
        """Everything off: no connection, no sites, no permissions."""
        self.disconnect()
        r = Rules()
        for k in ("sites", "any_site", "never", "typing", "attach", "press", "agent"):
            setattr(self.rules, k, getattr(r, k))
        self.save()

    def allow(self, **what) -> None:
        """The user changed something: it counts at once."""
        for k, v in what.items():
            setattr(self.rules, k, clean(v) if k in ("sites", "never") else bool(v))
        if not self.rules.typing:
            self.rules.attach = False                        # (a form is not half filled in)
        self.save()

    def save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps({"sites": self.rules.sites, "never": self.rules.never, "browser": self.browser}, indent=1))
        self._changed()

    def address(self) -> str:
        """For the browser agent: where the gate is, with its key."""
        return self.gate.listen(PORTS["chrome"])
