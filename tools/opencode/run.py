"""Start OpenCode inside the kit's sandbox.

OpenCode normally starts its own server on a random port (or as a background service). The Landlock
sandbox only allows listed ports, and the kit must not install services, so this starts the server on
a fixed port and points the OpenCode client at it. Both run in the same sandbox.

    python run.py PORT opencode [client args...]      e.g.  run.py 47773 /kit/bin/opencode /my/project
"""
import os
import secrets
import socket
import subprocess
import sys
import time

port, exe, args = sys.argv[1], sys.argv[2], sys.argv[3:]
at = os.environ.get("AIKIT_BIND", "127.0.0.1")
url = f"http://{at}:{port}"
# a fresh password each start, so no other program on this computer can use the server
pw = secrets.token_urlsafe(24)
os.environ["OPENCODE_SERVER_PASSWORD"] = os.environ["OPENCODE_PASSWORD"] = pw
server = subprocess.Popen([exe, "serve", "--hostname", at, "--port", port],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def fail(msg: str) -> None:
    """The terminal window closes when this script ends: keep the reason on screen first."""
    print(msg, file=sys.stderr)
    try:
        input("Press Enter to close this window.")
    except EOFError:
        pass
    sys.exit(1)


for _ in range(300):
    if server.poll() is not None:
        fail(f"OpenCode's server stopped while starting (exit code {server.returncode}).")
    try:
        socket.create_connection((at, int(port)), timeout=0.2).close()
        break
    except OSError:
        time.sleep(0.1)
try:
    code = subprocess.call([exe, "--server", url, *args] if not args or args[0] != "run"
                           else [exe, "run", "--server", url, *args[1:]])
finally:
    server.terminate()
    try:
        server.wait(10)
    except subprocess.TimeoutExpired:
        server.kill()
sys.exit(code)
