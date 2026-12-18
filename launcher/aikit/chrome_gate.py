"""The gatekeeper between the kit's browser agent and the user's own Chrome.

Chrome can let a program on this computer use the browser that is already open (chrome://inspect/#remote-debugging, and an "Allow"
in Chrome for every connection). What it gives away then is everything: all tabs, cookies, saved data. The browser agent therefore
never gets that connection. It lives in its sandbox and talks only to this gate, which is outside of it and passes on just this:
* the tabs the agent opened itself, and tabs the user ticked; it is not even told that others exist;
* addresses the user allowed: Chrome holds back every other page before it is requested, wherever the link, form, script or redirect
  came from;
* what reading and using a page needs. Nothing about cookies, passwords, the browser's settings, downloads or other profiles; cookies
  in network messages are blanked;
* typing and attaching files only when the user allowed that, and only files the kit has laid out for this job.
The rules can change at any time and count from the next message on. No connection: no access, whatever the rules say."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import socket
import struct
import threading
import time
from dataclasses import asdict, dataclass, field
from urllib.parse import urlsplit

from .accounts import site as clean_site

NEVER = ["myaccount.google.com", "passwords.google.com", "accounts.google.com", "chromewebstore.google.com"]
DOMAINS = {"Page", "Runtime", "DOM", "DOMSnapshot", "Input", "Accessibility", "Emulation", "Network", "Log", "Overlay", "CSS", "Performance",
           "Inspector", "Console", "Target"}
REFUSED = re.compile(r"Network\.(get.*Cookies|setCookies?|deleteCookies|clear.*|loadNetworkResource|setExtraHTTPHeaders|setRequestInterception|"
                     r"getResponseBody.*|takeResponseBody.*|streamResourceContent|getRequestPostData)|Page\.(setDownloadBehavior|captureSnapshot|"
                     r"setBypassCSP|getCookies|deleteCookie)|Runtime\.terminateExecution|"
                     r"Target\.(?!setAutoAttach$).*|Emulation\.set(UserAgent|Automation|Locale|Geolocation|Timezone)Override|Network\.setUserAgentOverride")
SECRET = re.compile(r"^(cookie|set-cookie|authorization|proxy-authorization|x-csrf.*|.*-token)$", re.I)
QUIET_KEYS = {"", "\r", "\n", " ", "\t"}


@dataclass
class Rules:
    """What the user allows in their own Chrome. Everything starts off, and only the list of sites is kept for the next time."""
    sites: list[str] = field(default_factory=list)       # it may open these ...
    any_site: bool = False                               # ... or every site
    never: list[str] = field(default_factory=lambda: list(NEVER))      # but never these
    typing: bool = False                                 # fill in forms
    attach: bool = False                                 # attach the files it was given (asks each time)
    press: bool = False                                  # Submit, Send, Buy … (asks each time); off: left to the user
    agent: bool = False                                  # the Agent may use it without asking for each task

    def may_open(self, url: str) -> bool:
        if url in ("about:blank", ""):
            return True
        u = urlsplit(url)
        host = (u.hostname or "").lower().rstrip(".")
        if u.scheme not in ("http", "https") or not host or _on(host, self.never):
            return False
        return self.any_site or _on(host, self.sites)

    def for_agent(self) -> dict:
        """What the browser agent is told, so that it does not try what it may not do."""
        d = asdict(self)
        return {"sites": ["*"] if self.any_site else self.sites, **{k: d[k] for k in ("never", "typing", "attach", "press")}}


def _on(host: str, names: list[str]) -> bool:
    return any(host == n or host.endswith("." + n) for n in names)


def clean(names: list[str]) -> list[str]:
    return list(dict.fromkeys(s for x in names if (s := clean_site(x))))


# ---------------------------------------------------------------- WebSocket, as much as is needed
class Closed(Exception):
    pass


class Wire:
    def __init__(self, sock: socket.socket, client: bool) -> None:
        self.sock, self.client, self.buf, self.lock = sock, client, b"", threading.Lock()

    def _take(self, n: int) -> bytes:
        while len(self.buf) < n:
            try:
                d = self.sock.recv(max(65536, n - len(self.buf)))
            except OSError as e:
                raise Closed(str(e)) from None
            if not d:
                raise Closed("closed")
            self.buf += d
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, op: int, data: bytes) -> None:
        n, m = len(data), 0x80 if self.client else 0            # (a client has to mask; all zeros is a mask too)
        head = bytes([0x80 | op]) + (bytes([m | n]) if n < 126 else bytes([m | 126]) + struct.pack(">H", n) if n < 65536 else
                                     bytes([m | 127]) + struct.pack(">Q", n)) + (b"\0\0\0\0" if m else b"")
        with self.lock:
            try:
                self.sock.sendall(head + data)
            except OSError as e:
                raise Closed(str(e)) from None

    def send(self, obj: dict) -> None:
        self._frame(1, json.dumps(obj).encode())

    def recv(self) -> dict:
        whole = b""
        while True:
            a, b = self._take(2)
            n = b & 127
            n = struct.unpack(">H", self._take(2))[0] if n == 126 else struct.unpack(">Q", self._take(8))[0] if n == 127 else n
            if n > 300_000_000:
                raise Closed("too long")
            mask = self._take(4) if b & 128 else b""
            data = self._take(n)
            if mask and mask != b"\0\0\0\0":
                key = int.from_bytes((mask * (n // 4 + 1))[:n], "big")
                data = (int.from_bytes(data, "big") ^ key).to_bytes(n, "big")
            op = a & 15
            if op == 8:
                raise Closed("closed")
            if op == 9:
                self._frame(10, data)
            if op in (0, 1, 2):
                whole += data
                if a & 128:
                    return json.loads(whole)

    def close(self) -> None:
        for f in (lambda: self.sock.shutdown(socket.SHUT_RDWR), self.sock.close):
            try:
                f()
            except OSError:
                pass


def _head(sock: socket.socket) -> tuple[str, dict]:
    raw = b""
    while b"\r\n\r\n" not in raw:
        d = sock.recv(1)                                     # (byte by byte: what follows belongs to the first message)
        if not d or len(raw) > 16000:
            raise Closed("no answer")
        raw += d
    lines = raw.decode("latin-1").split("\r\n")
    return lines[0], {k.strip().lower(): v.strip() for k, _, v in (x.partition(":") for x in lines[1:]) if k}


def dial(port: int, path: str, wait: float, stopped=lambda: False) -> Wire:
    """Opens Chrome's connection. Chrome answers only after the user has pressed Allow (or refuses)."""
    s = socket.create_connection(("127.0.0.1", port), 5)
    s.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
               f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n\r\n").encode())
    end = time.time() + wait
    try:
        while True:
            s.settimeout(0.5)
            try:
                if not s.recv(1, socket.MSG_PEEK):
                    raise PermissionError("Chrome closed the connection (Cancel was pressed, or its switch is off)")
                break
            except TimeoutError:
                if stopped():
                    raise PermissionError("stopped") from None
                if time.time() > end:
                    raise PermissionError("nobody pressed Allow in Chrome") from None
        s.settimeout(10)
        first, _ = _head(s)
    except (Closed, PermissionError, OSError) as e:
        s.close()
        raise PermissionError(str(e)) from None
    if " 101" not in first:
        s.close()
        raise PermissionError(f"Chrome said no ({first[9:60]})")
    s.settimeout(None)
    return Wire(s, client=True)


# ---------------------------------------------------------------- the gate
class Gate:
    def __init__(self, rules: Rules, internet=lambda: True, files: str = "", changed=lambda: None) -> None:
        self.rules, self.internet, self.files, self.changed = rules, internet, os.path.realpath(files) if files else "", changed
        self.chrome: Wire | None = None
        self.kit: Wire | None = None
        self.token = secrets.token_urlsafe(24)
        self.server: socket.socket | None = None
        self.n = 0
        self.lock = threading.Lock()
        self.calls: dict[int, dict] = {}                     # questions of the gate itself
        self.asked: dict[int, tuple[int, str | None]] = {}   # the agent's: our number -> its number, session
        self.sessions: dict[str, dict] = {}                  # what the agent may talk to: session -> {target, page, own}
        self.shared: set[str] = set()                        # tabs of the user that they ticked
        self.touched = 0.0                                   # when the agent last did something on a page
        self.used = time.time()
        self.blocked: list[str] = []                         # sites it was kept from (shown to the user)

    # ------------------------------------------------------------ Chrome's side
    @property
    def connected(self) -> bool:
        return self.chrome is not None

    def connect(self, port: int, path: str, wait: float = 120, stopped=lambda: False) -> None:
        self.disconnect()
        self.chrome = dial(port, path, wait, stopped)
        self.used = time.time()
        threading.Thread(target=self._from_chrome, args=(self.chrome,), daemon=True).start()
        self.call("Target.setDiscoverTargets", {"discover": True, "filter": [{"type": "page"}]})
        self.changed()

    def disconnect(self) -> None:
        """Everything ends at once: Chrome takes the access back when the connection closes."""
        c, self.chrome = self.chrome, None
        k, self.kit = self.kit, None
        for w in (k, c):
            if w is not None:
                w.close()
        self.sessions.clear()
        self.shared.clear()
        self.asked.clear()
        for box in list(self.calls.values()):
            box["error"] = {"message": "disconnected"}
            box["done"].set()
        if c is not None:
            self.changed()

    def _number(self) -> int:
        with self.lock:
            self.n += 1
            return self.n

    def call(self, method: str, params: dict | None = None, session: str | None = None, wait: float = 15) -> dict:
        c = self.chrome
        if c is None:
            raise Closed("not connected")
        i, box = self._number(), {"done": threading.Event()}
        self.calls[i] = box
        c.send({"id": i, "method": method, "params": params or {}, **({"sessionId": session} if session else {})})
        box["done"].wait(wait)
        self.calls.pop(i, None)
        if "result" not in box:
            raise RuntimeError(str((box.get("error") or {}).get("message") or f"{method}: no answer"))
        return box["result"]

    def tell(self, method: str, params: dict, session: str) -> None:
        """Like call, without waiting (from the thread that reads the answers)."""
        if self.chrome is not None:
            self.chrome.send({"id": self._number(), "method": method, "params": params, "sessionId": session})

    def open_tabs(self) -> list[dict]:
        """The user's own tabs, for the list in the launcher only: [{id, title, url, shared}]."""
        own = {s["target"] for s in self.sessions.values() if s["own"]}
        return [{"id": t["targetId"], "title": t.get("title") or t.get("url", ""), "url": t.get("url", ""), "shared": t["targetId"] in self.shared}
                for t in self.call("Target.getTargets").get("targetInfos", [])
                if t.get("type") == "page" and t["targetId"] not in own and re.match(r"https?://", t.get("url", ""))]

    def share(self, target: str, on: bool) -> None:
        """The user ticks (or unticks) one of their own tabs."""
        if on:
            self.shared.add(target)
            if self.kit is not None and not any(s["target"] == target for s in self.sessions.values()):
                self._adopt(target, own=False)
        else:
            self._release(target)

    def _adopt(self, target: str, own: bool) -> str:
        s = self.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        self.sessions[s] = {"target": target, "page": True, "own": own}
        self.call("Fetch.enable", {"patterns": [{"urlPattern": "*", "resourceType": "Document"}]}, s)
        info = self.call("Target.getTargetInfo", {"targetId": target})["targetInfo"]
        self._to_kit({"method": "Target.attachedToTarget", "params": {"sessionId": s, "targetInfo": info, "waitingForDebugger": False}})
        return s

    def _release(self, target: str) -> None:
        self.shared.discard(target)
        for s, x in list(self.sessions.items()):
            if x["target"] == target and x["page"]:
                self._forget(s)
                try:
                    self.chrome and self.chrome.send({"id": self._number(), "method": "Target.detachFromTarget", "params": {"sessionId": s}})
                except Closed:
                    pass

    def _forget(self, session: str) -> None:
        x = self.sessions.pop(session, None)
        if x and x["page"]:
            self._to_kit({"method": "Target.detachedFromTarget", "params": {"sessionId": session, "targetId": x["target"]}})

    def _to_kit(self, m: dict) -> None:
        k = self.kit
        if k is not None:
            try:
                k.send(m)
            except Closed:
                pass

    def _from_chrome(self, wire: Wire) -> None:
        try:
            while True:
                m = wire.recv()
                if "id" in m:
                    if (box := self.calls.get(m["id"])) is not None:
                        box.update({k: m[k] for k in ("result", "error") if k in m})
                        box["done"].set()
                    elif (who := self.asked.pop(m["id"], None)) is not None:
                        self._to_kit({**{k: m[k] for k in ("result", "error") if k in m}, "id": who[0], **({"sessionId": who[1]} if who[1] else {})})
                    continue
                self._event(m)
        except Exception:  # noqa: BLE001 - Chrome was closed, or took the access back; or it sent nonsense: no access either
            if self.chrome is wire:
                self.disconnect()

    def _event(self, m: dict) -> None:
        name, p, s = m.get("method", ""), m.get("params") or {}, m.get("sessionId")
        if s is None:
            if name == "Target.targetCreated":               # a page of the agent opened a new tab: it belongs to it as well
                t = p.get("targetInfo", {})
                if t.get("openerId") in {x["target"] for x in self.sessions.values() if x["own"]} and t.get("type") == "page":
                    threading.Thread(target=self._try_adopt, args=(t["targetId"],), daemon=True).start()
            elif name in ("Target.detachedFromTarget",) and p.get("sessionId") in self.sessions:
                self._forget(p["sessionId"])
            elif name == "Target.targetDestroyed":
                self.shared.discard(p.get("targetId", ""))
            return
        if s not in self.sessions:
            return
        if name == "Fetch.requestPaused":
            return self._page_request(s, p)
        if name == "Target.attachedToTarget":                # a frame or worker inside such a page
            self.sessions[p["sessionId"]] = {"target": p["targetInfo"]["targetId"], "page": False, "own": self.sessions[s]["own"]}
        elif name == "Target.detachedFromTarget":
            self.sessions.pop(p.get("sessionId", ""), None)
        elif name.startswith("Network."):
            _blank(p)
        self._to_kit(m)

    def _try_adopt(self, target: str) -> None:
        try:
            self._adopt(target, own=True)
        except (RuntimeError, Closed):
            pass                                             # closed again already

    def _page_request(self, s: str, p: dict) -> None:
        """Chrome is about to load a page in one of the agent's tabs."""
        x, url = self.sessions[s], p.get("request", {}).get("url", "")
        main = p.get("frameId") == x["target"]               # (frames inside a page are the page's own business)
        ok = not main or self.internet() and self.rules.may_open(url)
        if not ok and not x["own"] and time.time() - self.touched > 3:
            self.tell("Fetch.continueRequest", {"requestId": p["requestId"]}, s)       # the user goes elsewhere in their own tab:
            self._release(x["target"])                                                 # let them, and stop looking
            return
        if ok:
            return self.tell("Fetch.continueRequest", {"requestId": p["requestId"]}, s)
        host = urlsplit(url).hostname or url[:40]
        self.blocked = [host] + [h for h in self.blocked if h != host][:9]
        self.tell("Fetch.failRequest", {"requestId": p["requestId"], "errorReason": "BlockedByClient"}, s)
        self.changed()

    # ------------------------------------------------------------ the agent's side
    def listen(self, port: int) -> str:
        """Waits for the browser agent; gives the address it has to use. Only who knows the key in it gets in."""
        if self.server is None:
            s = socket.socket()
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", port))
            s.listen(4)
            self.server = s
            threading.Thread(target=self._door, args=(s,), daemon=True).start()
        return f"ws://127.0.0.1:{port}/{self.token}"

    def close(self) -> None:
        self.disconnect()
        s, self.server = self.server, None
        if s is not None:
            Wire(s, False).close()

    def _door(self, server: socket.socket) -> None:
        while self.server is server:
            try:
                c, _ = server.accept()
            except OSError:
                return
            threading.Thread(target=self._guest, args=(c,), daemon=True).start()

    def _guest(self, c: socket.socket) -> None:
        try:
            c.settimeout(10)
            first, h = _head(c)
            path = first.split(" ")[1] if " " in first else ""
            if not secrets.compare_digest(path.encode(), f"/{self.token}".encode()) or "origin" in h or self.chrome is None:
                c.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                return c.close()
            key = base64.b64encode(hashlib.sha1((h.get("sec-websocket-key", "") + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            c.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {key}\r\n\r\n".encode())
            c.settimeout(None)
        except (OSError, Closed):
            return c.close()
        old, self.kit = self.kit, Wire(c, client=False)
        if old is not None:
            old.close()
            self._drop_sessions()
        me = self.kit
        try:
            while True:
                self._from_kit(me.recv())
        except Exception:  # noqa: BLE001 - it left, or sent nonsense: its access ends
            me.close()
            if self.kit is me:
                self.kit = None
                self._drop_sessions()

    def _drop_sessions(self) -> None:
        """The agent is gone. Its tabs stay open for the user (a form may wait there), but nobody is attached to them any more."""
        for s, x in list(self.sessions.items()):
            self.sessions.pop(s, None)
            if x["page"] and self.chrome is not None:
                try:
                    self.chrome.send({"id": self._number(), "method": "Target.detachFromTarget", "params": {"sessionId": s}})
                except Closed:
                    pass

    def _from_kit(self, m: dict) -> None:
        i, name, p, s = m["id"], str(m.get("method", "")), m.get("params") or {}, m.get("sessionId")
        self.used = time.time()

        def answer(result: dict | None = None, error: str = "") -> None:
            self._to_kit({"id": i, **({"error": {"code": -32000, "message": error}} if error else {"result": result or {}}),
                          **({"sessionId": s} if s else {})})
        if self.chrome is None or not self.internet():
            return answer(error="not connected to the user's Chrome")
        if s is None:
            try:
                return self._browser_wide(name, p, answer)
            except RuntimeError as e:
                return answer(error=str(e))
        if s not in self.sessions:
            return answer(error="this tab is not open to the kit")
        why = self._why_not(name, p)
        if why:
            return answer(error=why)
        if name.startswith("Input.") or name == "Page.navigate":
            self.touched = time.time()
        n = self._number()
        self.asked[n] = i, s
        self.chrome.send({"id": n, "method": name, "params": p, "sessionId": s})

    def _why_not(self, name: str, p: dict) -> str:
        """The reason why this may not be passed on; "" when it may."""
        r = self.rules
        if name == "DOM.setFileInputFiles":
            paths = [os.path.realpath(str(f)) for f in p.get("files") or []]
            if not r.attach:
                return "attaching files is switched off for the user's Chrome"
            return "" if self.files and all(f.startswith(self.files + os.sep) for f in paths) else "only files of the kit's job can be attached"
        if name.split(".")[0] not in DOMAINS or REFUSED.fullmatch(name):
            return f"{name} is not passed on to the user's Chrome"
        if name == "Page.navigate" and not r.may_open(str(p.get("url", ""))):
            host = urlsplit(str(p.get("url", ""))).hostname or "this address"
            self.blocked = [host] + [h for h in self.blocked if h != host][:9]
            self.changed()
            return f"net::ERR_BLOCKED_BY_CLIENT: {host} is not on the user's list for their Chrome"
        if not r.typing and (name in ("Input.insertText", "Input.imeSetComposition") or
                             name == "Input.dispatchKeyEvent" and str(p.get("text") or "") not in QUIET_KEYS):
            return "typing is switched off for the user's Chrome"
        return ""

    def _browser_wide(self, name: str, p: dict, answer) -> None:
        """Messages about the whole browser: only opening and closing the agent's own tabs is real, the rest is answered here."""
        if name == "Target.createTarget":
            url = str(p.get("url") or "about:blank")
            if not self.rules.may_open(url):
                return answer(error="not on the user's list")
            t = self.call("Target.createTarget", {"url": url, "newWindow": True})["targetId"]
            self._adopt(t, own=True)
            return answer({"targetId": t})
        if name == "Target.closeTarget":
            if any(x["target"] == p.get("targetId") and x["own"] for x in self.sessions.values()):
                return answer(self.call("Target.closeTarget", {"targetId": p["targetId"]}))
            return answer({"success": False})
        if name == "Browser.getVersion":
            return answer(self.call(name))
        if name == "Target.setAutoAttach":                   # "tell me about all tabs": it hears of the ticked ones
            answer()
            for t in list(self.shared):
                if not any(x["target"] == t for x in self.sessions.values()):
                    self._try_shared(t)
            return None
        if name == "Target.getTargetInfo":
            return answer({"targetInfo": {"targetId": "kit", "type": "browser", "title": "", "url": "", "attached": True, "canAccessOpener": False}})
        if name in ("Browser.setDownloadBehavior", "Browser.close", "Target.setDiscoverTargets"):
            return answer()                                  # (its wish is heard, the user's browser stays as it is)
        return answer(error=f"{name} is not passed on to the user's Chrome")

    def _try_shared(self, target: str) -> None:
        try:
            self._adopt(target, own=False)
        except (RuntimeError, Closed):
            self.shared.discard(target)


def _blank(x) -> None:
    """Cookies and keys in what Chrome says about network traffic are none of the agent's business."""
    if isinstance(x, dict):
        for k in list(x):
            if k in ("headersText", "requestHeadersText", "associatedCookies", "blockedCookies", "exemptedCookies"):
                x[k] = [] if isinstance(x[k], list) else ""
            elif k in ("headers", "requestHeaders") and isinstance(x[k], dict):
                x[k] = {a: "(hidden)" if SECRET.match(a) else b for a, b in x[k].items()}
            else:
                _blank(x[k])
    elif isinstance(x, list):
        for y in x:
            _blank(y)
