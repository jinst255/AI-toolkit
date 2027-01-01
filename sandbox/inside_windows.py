"""First program inside a tool's sandbox on Windows (inside.py does this on Linux). Sets up the bridges, then runs the tool.

    inside_windows.py --at ADDRESS --pipe NAME [--out PORT]... [--in PORT]... -- CMD ARGS...

The sandbox (an AppContainer) has no network; only programs in it reach each other over this PC's loopback addresses. The
port numbers are shared with the rest of the PC, so each sandbox has a loopback address of its own (ADDRESS, 127.77.x.y).
--out PORT  the tool may connect to ADDRESS:PORT; the launcher passes it on to its own port PORT (the model server, or the
            proxy that is the internet switch), through the named pipe NAME-out-PORT.
--in PORT   the tool listens on ADDRESS:PORT; the launcher reaches it through NAME-in-PORT."""
import os
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "launcher", "aikit", "plat"))
import winpipe  # noqa: E402

SPARE = 8                                       # connections that wait for the launcher to use them


def out_bridge(at: str, port: int, name: str) -> None:
    lis = socket.create_server((at, port), backlog=64)

    def one(c: socket.socket) -> None:
        try:
            p = winpipe.connect(name)
        except OSError:
            c.close()
            return
        winpipe.join(c, p)

    def serve() -> None:
        while True:
            c, _ = lis.accept()
            threading.Thread(target=one, args=(c,), daemon=True).start()
    threading.Thread(target=serve, daemon=True).start()


def in_bridge(at: str, port: int, name: str) -> None:
    def wait() -> None:
        while True:
            try:
                p = winpipe.connect(name, 60)
            except OSError:
                return                          # (the launcher has stopped this bridge)
            if p.read() == b"\x01":             # a program outside wants in
                break
            p.close()
            time.sleep(0.05)
        threading.Thread(target=wait, daemon=True).start()
        try:
            s = socket.create_connection((at, port), 5)
            s.settimeout(None)
        except OSError:
            p.close()
            return
        winpipe.join(s, p)
    for _ in range(SPARE):
        threading.Thread(target=wait, daemon=True).start()


def main(argv: list[str]) -> int:
    i = argv.index("--")
    opts, cmd = argv[:i], argv[i + 1:]
    at, name, todo = "127.0.0.1", "", []
    it = iter(opts)
    for a in it:
        v = next(it)
        if a == "--at":
            at = v
        elif a == "--pipe":
            name = v
        else:
            todo.append((a, int(v)))
    for a, port in todo:
        (out_bridge if a == "--out" else in_bridge)(at, port, f"{name}{a[1:]}-{port}")
    env = dict(os.environ)
    if tmp := env.get("TMPDIR"):                # (Windows points these two at a folder of its own when it starts a sandbox)
        env["TEMP"] = env["TMP"] = tmp
    try:
        p = subprocess.Popen(cmd, env=env)
    except OSError as e:
        sys.stderr.write(f"sandbox: cannot start {cmd[0]}: {e}\n")
        return 127
    while True:
        try:
            return p.wait()
        except KeyboardInterrupt:               # (Ctrl+C in a console is for the tool)
            continue


if __name__ == "__main__":
    code = main(sys.argv[1:])
    sys.stdout.flush()
    os._exit(code & 0xFFFFFFFF if code < 0 else code)
