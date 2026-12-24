"""First program inside a tool's sandbox. Sets up the network bridges, then runs the tool.

    inside.py [--out PORT]... [--in PORT]... [--landlock-ports P,P] -- CMD ARGS...

--out PORT  the tool may connect to 127.0.0.1:PORT; it reaches the launcher's port PORT through
            /run/aikit/net/out-PORT.sock (used for the model server and the internet switch proxy).
--in PORT   the tool listens on 127.0.0.1:PORT; the launcher reaches it through
            /run/aikit/net/in-PORT.sock (used for ComfyUI, the TTS worker, ...).
--landlock-ports  fallback when there is no network namespace: TCP connect/bind limited to these.

Inside a bubblewrap sandbox with --unshare-net the tool has no network at all apart from these
bridges, so "No internet" cannot be bypassed: the only way out is the launcher's proxy.
"""
import os
import signal
import socket
import sys
import threading

NET = "/run/aikit/net"


def pump(a: socket.socket, b: socket.socket) -> None:
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def serve(listener: socket.socket, connect) -> None:
    while True:
        c, _ = listener.accept()
        try:
            u = connect()
        except OSError:
            c.close()
            continue
        threading.Thread(target=pump, args=(c, u), daemon=True).start()
        threading.Thread(target=pump, args=(u, c), daemon=True).start()


def out_bridge(port: int) -> None:
    lis = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    lis.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    lis.bind(("127.0.0.1", port))
    lis.listen(64)

    def connect():
        u = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        u.connect(f"{NET}/out-{port}.sock")
        return u
    threading.Thread(target=serve, args=(lis, connect), daemon=True).start()


def in_bridge(port: int) -> None:
    path = f"{NET}/in-{port}.sock"
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
    lis = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    lis.bind(path)
    lis.listen(64)
    threading.Thread(target=serve, args=(lis, lambda: socket.create_connection(("127.0.0.1", port))),
                     daemon=True).start()


def main(argv: list[str]) -> None:
    i = argv.index("--")
    opts, cmd = argv[:i], argv[i + 1:]
    outs, ins, ll_ports = [], [], None
    it = iter(opts)
    for a in it:
        v = next(it)
        if a == "--out":
            outs.append(int(v))
        elif a == "--in":
            ins.append(int(v))
        elif a == "--landlock-ports":
            ll_ports = [int(p) for p in v.split(",") if p]
    if ll_ports is not None:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import landlock
        kit = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ro = [kit] + [x for x in os.environ.get("AIKIT_RO", "").split(":") if x]
        if os.environ.get("XAUTHORITY"):
            ro.append(os.environ["XAUTHORITY"])
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
        landlock.restrict(ports=ll_ports, rw=[x for x in os.environ.get("AIKIT_RW", "").split(":") if x], ro=ro)
        os.execvp(cmd[0], cmd)
    for p in outs:
        out_bridge(p)
    for p in ins:
        in_bridge(p)
    # Run the tool as a child so the bridges (threads of this process) stay alive.
    pid = os.fork()
    if pid == 0:
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)       # (Python ignores it, and programs would inherit that: "x | head" never ends)
        try:
            os.execvp(cmd[0], cmd)
        except OSError as e:
            sys.stderr.write(f"sandbox: cannot start {cmd[0]}: {e}\n")
            os._exit(127)
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, lambda s, f: os.kill(pid, s))
    while True:
        try:
            _, status = os.waitpid(pid, 0)
            break
        except InterruptedError:
            continue
    sys.exit(os.waitstatus_to_exitcode(status))


if __name__ == "__main__":
    main(sys.argv[1:])
