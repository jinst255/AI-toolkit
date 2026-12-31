"""What Windows does in its own way beside the sandbox: certificates of a Wi-Fi share, USB boards over the network protocol for serial ports, folder rights
that are taken back also after a crash, graphics memory per program, and where Strata keeps its files."""
import os
import sys

if os.name != "nt":
    print("SKIP: Windows only")
    sys.exit(0)

import datetime as dt  # noqa: E402
import json  # noqa: E402
import socket  # noqa: E402
import ssl  # noqa: E402
import subprocess  # noqa: E402
import threading  # noqa: E402
import urllib.request  # noqa: E402

from env import SCRATCH, done, ok  # noqa: E402
from aikit import DATA, hw, plat, share  # noqa: E402
from aikit.agent import boards  # noqa: E402
from aikit.engines import strata_env  # noqa: E402
from aikit.plat import appcontainer as ac, wincert, winserial  # noqa: E402

# ---- the share: only on this computer (nobody else is let in, so Windows' firewall has nothing to ask)
share.CERT_DIR = SCRATCH / "certs"
share.CERT_DIR.mkdir()
share.ADDRESSES = share.CERT_DIR / "a.json"
ca_crt, ca_key = share.CERT_DIR / "ca.crt", share.CERT_DIR / "ca.key"
wincert.authority(ca_crt, ca_key, "AI Kit test")
wincert.site("192.168.7.7", ca_crt, ca_key, SCRATCH / "s.crt", SCRATCH / "s.key")


def handshake(crt, key, name: str, trusted: bool = True) -> str:
    """"" when a visitor who trusts the kit's certificate (or not) gets through, else the reason."""
    srv = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    srv.load_cert_chain(crt, key)
    door = socket.create_server(("127.0.0.1", 0))

    def one():
        try:
            srv.wrap_socket(door.accept()[0], server_side=True).recv(1)
        except OSError:
            pass
    threading.Thread(target=one, daemon=True).start()
    visitor = ssl.create_default_context(cafile=str(ca_crt)) if trusted else ssl.create_default_context()
    try:
        visitor.wrap_socket(socket.create_connection(door.getsockname(), timeout=10), server_hostname=name).close()
        return ""
    except ssl.SSLError as e:
        return str(e)
    finally:
        door.close()


ok("a visitor who trusts it gets a normal secure page", not handshake(SCRATCH / "s.crt", SCRATCH / "s.key", "192.168.7.7") and not handshake(SCRATCH / "s.crt", SCRATCH / "s.key", "127.0.0.1"))
ok("not for another address", "mismatch" in handshake(SCRATCH / "s.crt", SCRATCH / "s.key", "192.168.7.8"))
ok("nobody trusts it by himself", "CERTIFICATE_VERIFY_FAILED" in handshake(SCRATCH / "s.crt", SCRATCH / "s.key", "192.168.7.7", trusted=False))
from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

ca, k = x509.load_pem_x509_certificate(ca_crt.read_bytes()), serialization.load_pem_private_key(ca_key.read_bytes(), None)
key = wincert._new_key(SCRATCH / "e.key")
c = (wincert._builder(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "x")]), ca.subject, key.public_key(), 30)
     .add_extension(x509.SubjectAlternativeName([x509.DNSName("www.example.com")]), False).sign(k, hashes.SHA256()))
(SCRATCH / "e.crt").write_bytes(c.public_bytes(serialization.Encoding.PEM))
ok("even who steals its key cannot pretend to be a website", "permitted subtree" in handshake(SCRATCH / "e.crt", SCRATCH / "e.key", "www.example.com"))
assert dt and urllib

# ---- USB boards
import serial  # noqa: E402

ok("the list of COM ports can be read", isinstance(winserial.usb_ports(), list) and winserial.present() is not None)
if not boards.found():
    try:
        boards.pick("auto")
        ok("no board: says so", False)
    except ValueError as e:
        ok("no board: says so", "board" in str(e).lower())
b = winserial.Bridge("loop://")                     # (a pretend port that sends back what it gets)
for n in ("first", "next"):
    s = serial.serial_for_url(b.address, baudrate=115200, timeout=3)
    s.write(b"hello \xff board")                    # (0xFF is the protocol's own sign: it must come through doubled and back)
    ok(f"bytes go to the board and back, {n} program", s.read(13) == b"hello \xff board")
    s.dtr, s.rts = True, False
    s.close()
b.close()

# ---- folder rights
one, two = SCRATCH / "one", SCRATCH / "two"
one.mkdir()
two.mkdir()
box = f"jinst255.AIKit.test-{os.getpid()}"
sid = ac.box_sid(box)
other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])        # (plays another launcher that runs)
try:
    g1, g2 = ac.Grants(SCRATCH / "book.json"), ac.Grants(SCRATCH / "book.json")
    g1.me = g1._stamp(other.pid)
    g1.give(box, one, ac.CHANGE)
    g1.give(box, two, ac.CHANGE)
    g2.take_back()
    ok("another launcher's rights are left alone while it runs", ac.may(one, sid) and ac.may(two, sid))
    g2.give(box, one, ac.CHANGE)
    g2.take_back()
    ok("a folder both use stays open for the other", ac.may(one, sid))
    other.kill()
    other.wait()
    g2.take_back()
    ok("after a crash they are taken back", not ac.may(one, sid) and not ac.may(two, sid) and json.loads((SCRATCH / "book.json").read_text()) == [])
finally:
    other.kill()
    ac.forget_boxes([box])

# ---- graphics memory, Strata's folders
m = plat.card_memory()
ok("graphics memory per program", m is None or all(n > 0 for n in m.values()))
if hw.gpus() and m:
    ok("and it belongs to a card", hw.gpu_used_by_pids({p for p, _bus in m}) != {})
e = strata_env()
ok("Strata keeps its parts, settings and logs in the data folder", all(str(DATA).lower() in e[n].lower() for n in ("STRATA_COMPONENTS_DIR", "LOCALAPPDATA", "APPDATA")))
done()
