"""Open a folder on a phone or another computer on the same Wi-Fi: a small read-only web server for one folder.

* HTTPS: phones only allow the microphone, camera and motion sensors on secure pages. The certificate is signed by
  this computer's own certificate authority, which may only vouch for home-network addresses (10.x, 172.16-31.x,
  192.168.x), never for a real website. Without it, the phone warns once ("not private"; Advanced → Continue) and
  the page works, but browsers do not install web apps or start their service workers there. Trusting it once on
  the phone (https://<address>/certificate explains how) makes the share a normal secure site.
* On this computer the same folder is also at http://127.0.0.1:<port>/..., which browsers already treat as secure.
* The address has a random part, so others on the network cannot guess it; nothing outside the folder is served.
* A folder keeps its address (saved in home/share/addresses.json): sharing it again, also after a restart, gives
  the same link, so a QR code that was scanned or saved keeps working.
* Pages are cross-origin isolated (COOP/COEP), so WebAssembly threads and SharedArrayBuffer work (fast on-device AI).
* It runs until the launcher closes or the user presses Stop (sidebar).

It runs in the launcher, not in a tool sandbox (a server started inside a sandbox ends with its command).
"""
from __future__ import annotations

import functools
import html
import http.server
import json
import secrets
import socket
import ssl
import subprocess
import threading
import time
from pathlib import Path

from . import DATA, PORTS, plat

CERT_DIR = DATA / "home" / "share"
FIRST_PORT = PORTS["llm"] + 230         # 47310 and up (fixed and unusual, like the kit's other ports)
LOCAL_SHIFT = 100                       # the plain-HTTP copy for this computer only: 47410 and up

ADDRESSES = CERT_DIR / "addresses.json"   # folder -> {"token", "port"}: the same link every time
_lock = threading.Lock()
_shares: dict[str, "Share"] = {}         # folder -> running share


def _saved() -> dict:
    try:
        return json.loads(ADDRESSES.read_text())
    except (OSError, ValueError):
        return {}


def _save(folder: Path, token: str, port: int) -> None:
    a = _saved()
    a[str(folder)] = {"token": token, "port": port}
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    ADDRESSES.write_text(json.dumps(a, indent=1))


def lan_ip() -> str | None:
    """This computer's address on the local network (no packet is sent)."""
    for probe in ("10.255.255.255", "192.168.255.255", "172.31.255.255"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((probe, 1))
            ip = s.getsockname()[0]
            if not ip.startswith("127."):
                return ip
        except OSError:
            pass
        finally:
            s.close()
    return None


# The kit's certificate authority may only sign home-network addresses (name constraints), so trusting it on a
# phone cannot let it pass for a real website. (A permitted DNS subtree that no real name is in closes DNS names.)
_PRIVATE = ("permitted;IP:10.0.0.0/255.0.0.0,permitted;IP:172.16.0.0/255.240.0.0,"
            "permitted;IP:192.168.0.0/255.255.0.0,permitted;IP:127.0.0.0/255.0.0.0,permitted;DNS:home.arpa")


def _ssl(*args: str) -> None:
    subprocess.run(["openssl", *args], check=True, capture_output=True, timeout=60)


def ca_files() -> tuple[Path, Path]:
    """(ca.crt in PEM, ca.der to install on a phone): made once per computer."""
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    crt, key, der = CERT_DIR / "ca.crt", CERT_DIR / "ca.key", CERT_DIR / "ca.der"
    if not (crt.exists() and key.exists()):
        name = f"AI Kit on this computer ({secrets.token_hex(3)}), home network only"
        if plat.WINDOWS:
            from .plat import wincert
            wincert.authority(crt, key, name)
            wincert.der(crt, der)
            return crt, der
        _ssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650", "-keyout", str(key), "-out", str(crt),
             "-subj", f"/CN={name}",
             "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
             "-addext", "keyUsage=critical,keyCertSign,cRLSign",
             "-addext", f"nameConstraints=critical,{_PRIVATE}")
        key.chmod(0o600)
        der.unlink(missing_ok=True)
    if not der.exists() and plat.WINDOWS:
        from .plat import wincert
        wincert.der(crt, der)
    elif not der.exists():
        _ssl("x509", "-in", str(crt), "-outform", "der", "-out", str(der))
    return crt, der


def _cert(ip: str) -> tuple[Path, Path]:
    """This computer's certificate for `ip`, signed by the kit's authority (made again when the address changes
    and before it runs out: phones accept at most about 13 months)."""
    ca, _der = ca_files()
    crt, key, tag = CERT_DIR / "site.crt", CERT_DIR / "site.key", CERT_DIR / "site.ip"
    fresh = crt.exists() and key.exists() and tag.exists() and tag.read_text() == ip and \
        time.time() - crt.stat().st_mtime < 380 * 86400
    if not fresh and plat.WINDOWS:
        from .plat import wincert
        wincert.site(ip, ca, CERT_DIR / "ca.key", crt, key)
        tag.write_text(ip)
    elif not fresh:
        csr, ext = CERT_DIR / "site.csr", CERT_DIR / "site.ext"
        ext.write_text(f"subjectAltName=IP:{ip},IP:127.0.0.1\nbasicConstraints=critical,CA:FALSE\n"
                       "keyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n"
                       "authorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n")
        _ssl("req", "-new", "-newkey", "rsa:2048", "-nodes", "-subj", "/O=AI Kit share", "-keyout", str(key),
             "-out", str(csr))
        key.chmod(0o600)
        _ssl("x509", "-req", "-in", str(csr), "-CA", str(ca), "-CAkey", str(CERT_DIR / "ca.key"),
             "-set_serial", str(secrets.randbits(63)), "-days", "397", "-extfile", str(ext), "-out", str(crt))
        csr.unlink(missing_ok=True)
        ext.unlink(missing_ok=True)
        tag.write_text(ip)
    return crt, key


CERT_PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Trust this computer</title><style>body{{font:17px/1.5 system-ui,sans-serif;max-width:40em;margin:1.2em auto;
padding:0 1em}}a.b{{display:inline-block;padding:.7em 1.2em;background:#2563eb;color:#fff;border-radius:.5em;
text-decoration:none}}li{{margin:.4em 0}}</style>
<h1>Trust this computer (once)</h1>
<p>Pages shared from the AI Kit work without this. Do it only to <b>install</b> a shared web app on your home screen
or to stop the "not private" warning. The certificate can only vouch for home-network addresses such as
<code>{ip}</code>, never for a real website.</p>
<p><a class=b href="/certificate/ai-kit.crt">Download the certificate</a></p>
<h2>Android</h2><ol><li>Download it with the button above.</li>
<li>Open <b>Settings → Security (and privacy) → More security settings → Encryption &amp; credentials → Install a
certificate → CA certificate</b> (search Settings for "CA certificate"), tap <b>Install anyway</b> and pick
<code>ai-kit.crt</code>.</li><li>Close the browser fully and open the shared address again.</li></ol>
<h2>iPhone / iPad</h2><ol><li>Open this page in Safari and download it; allow the profile.</li>
<li><b>Settings → General → VPN &amp; Device Management</b>: install the AI Kit profile.</li>
<li><b>Settings → General → About → Certificate Trust Settings</b>: turn it on.</li></ol>
<h2>To undo</h2><p>Android: Encryption &amp; credentials → Trusted credentials → User → remove it. iPhone: delete
the profile.</p>"""


class _Handler(http.server.SimpleHTTPRequestHandler):
    token = ""
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".mjs": "text/javascript", ".js": "text/javascript", ".wasm": "application/wasm",
                      ".webmanifest": "application/manifest+json", ".json": "application/json",
                      ".onnx": "application/octet-stream", ".svg": "image/svg+xml"}

    def log_message(self, *_a) -> None:      # quiet
        pass

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-cache")
        # cross-origin isolated: WebAssembly threads and SharedArrayBuffer work ("credentialless" still lets the
        # page load pictures and scripts from other sites)
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "credentialless")
        super().end_headers()

    def _send(self, code: int, ctype: str, body: bytes, head: bool) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _certificate(self, head: bool) -> bool:
        """/certificate: how to trust this computer once; /certificate/ai-kit.crt: the authority to install."""
        path = self.path.split("?")[0].rstrip("/")
        if path == "/certificate":
            ip = self.headers.get("Host", "").rsplit(":", 1)[0]
            self._send(200, "text/html; charset=utf-8", CERT_PAGE.format(ip=html.escape(ip)).encode(), head)
            return True
        if path == "/certificate/ai-kit.crt":
            self._send(200, "application/x-x509-ca-cert", ca_files()[1].read_bytes(), head)
            return True
        return False

    def _strip(self, head: bool = False) -> bool:
        if self._certificate(head):
            return False
        pre = f"/{self.token}"
        if self.path == pre:                  # /token -> /token/ (relative links need the slash)
            self.send_response(301)
            self.send_header("Location", pre + "/")
            self.end_headers()
            return False
        if not self.path.startswith(pre + "/"):
            self.send_error(404)
            return False
        self.path = self.path[len(pre):]
        return True

    def do_GET(self) -> None:
        if self._strip():
            super().do_GET()

    def do_HEAD(self) -> None:
        if self._strip(head=True):
            super().do_HEAD()


class Share:
    def __init__(self, folder: Path, ip: str) -> None:
        self.folder = folder
        was = _saved().get(str(folder), {})
        self.token = was.get("token") or secrets.token_urlsafe(6).replace("-", "x").replace("_", "y")
        crt, key = _cert(ip)
        handler = type("H", (_Handler,), {"token": self.token})
        handler = functools.partial(handler, directory=str(folder))
        self.server = self.local = None
        ports = list(range(FIRST_PORT, FIRST_PORT + 20))
        if was.get("port") in ports:                  # its own port first: the same link as last time
            ports.remove(was["port"])
            ports.insert(0, was["port"])
        for port in ports:
            try:
                self.server = http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)
                break
            except OSError:
                continue
        if self.server is None:
            raise RuntimeError("no free port to share on")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(crt), str(key))
        self.server.socket = ctx.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        _save(folder, self.token, self.port)
        threading.Thread(target=self.server.serve_forever, daemon=True, name="share").start()
        try:     # plain HTTP for this computer only (127.0.0.1 counts as secure: web apps install from it)
            self.local = http.server.ThreadingHTTPServer(("127.0.0.1", self.port + LOCAL_SHIFT), handler)
            threading.Thread(target=self.local.serve_forever, daemon=True, name="share-local").start()
        except OSError:
            self.local = None

    def url(self, ip: str) -> str:
        return f"https://{ip}:{self.port}/{self.token}/"

    def local_url(self) -> str | None:
        return f"http://127.0.0.1:{self.port + LOCAL_SHIFT}/{self.token}/" if self.local else None

    def stop(self) -> None:
        with _lock:
            if _shares.get(str(self.folder)) is self:
                _shares.pop(str(self.folder), None)
        for srv in (self.server, self.local):
            try:
                if srv:
                    srv.shutdown()
                    srv.server_close()
            except Exception:  # noqa: BLE001 - stopping twice is fine
                pass


def start(folder: Path) -> tuple[str, Share]:
    """Share `folder` until the kit closes or Stop is pressed. Returns (address, share). A folder that is already
    shared keeps its server and its address."""
    ip = lan_ip()
    if not ip:
        raise RuntimeError("this computer is not on a local network (Wi-Fi or cable), so there is nothing to share on")
    with _lock:
        sh = _shares.get(str(folder))
    if not sh:
        sh = Share(folder, ip)
        with _lock:
            _shares[str(folder)] = sh
    return sh.url(ip), sh


def stop(folder: Path | str) -> None:
    with _lock:
        sh = _shares.get(str(folder))
    if sh:
        sh.stop()


def stop_all() -> None:
    for sh in list(_shares.values()):
        sh.stop()


def running() -> list[tuple[Path, str]]:
    """(folder, address) of what is shared now."""
    ip = lan_ip() or "?"
    return [(s.folder, s.url(ip)) for s in list(_shares.values())]


def cert_page(ip: str | None = None) -> str:
    """Where a phone learns to trust this computer (on any running share's port)."""
    port = next((s.port for s in list(_shares.values())), FIRST_PORT)
    return f"https://{ip or lan_ip() or '?'}:{port}/certificate"


def qr_png(text: str, dest: Path) -> Path:
    import segno
    segno.make(text, error="m").save(str(dest), scale=10, border=3, dark="#111111", light="#ffffff")
    return dest
