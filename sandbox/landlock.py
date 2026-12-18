"""Landlock (Linux 6.7+): limit the current process and its children, no root needed.

Used as the fallback sandbox when bubblewrap cannot make namespaces (e.g. Ubuntu's AppArmor
blocks them and its fix was not installed). It is weaker than bubblewrap: allowed TCP ports
are allowed on every host, so the kit uses unusual port numbers. Landlock only covers TCP, so a
seccomp filter (no_udp) refuses every other kind of network socket: UDP (it reached other computers
with Internet off), raw, SCTP, and io_uring (which can open sockets past seccomp).

    restrict(ports=[47080], rw=["/path/workspace"], ro=["/path/kit"])

Reading is limited to the system folders below plus `ro` and `rw`: a tool cannot read the user's own
files (home folder, other drives), only the kit and the folders it was given.
"""
import ctypes
import os
import platform
import sys

SYS_CREATE, SYS_ADD_RULE, SYS_RESTRICT = 444, 445, 446
RULE_PATH_BENEATH, RULE_NET_PORT = 1, 2
PR_SET_NO_NEW_PRIVS = 38
EXECUTE, WRITE_FILE, READ_FILE, READ_DIR = 1, 2, 4, 8
ALL_FS_V1 = (1 << 13) - 1
REFER, TRUNCATE, IOCTL_DEV = 1 << 13, 1 << 14, 1 << 15
NET_BIND, NET_CONNECT = 1, 2
FILE_ONLY = EXECUTE | WRITE_FILE | READ_FILE | TRUNCATE | IOCTL_DEV


class _Attr(ctypes.Structure):
    _fields_ = [("fs", ctypes.c_uint64), ("net", ctypes.c_uint64), ("scoped", ctypes.c_uint64)]


class _Path(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("allowed", ctypes.c_uint64), ("fd", ctypes.c_int32)]


class _Port(ctypes.Structure):
    _fields_ = [("allowed", ctypes.c_uint64), ("port", ctypes.c_uint64)]


_libc = ctypes.CDLL(None, use_errno=True)
_libc.syscall.restype = ctypes.c_long


def abi() -> int:
    return max(0, _libc.syscall(SYS_CREATE, None, 0, 1))


# system folders every program needs to read (programs, libraries, settings, fonts, devices)
SYSTEM_RO = ["/usr", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/libx32", "/etc", "/opt", "/snap",
             "/proc", "/sys", "/dev", "/run", "/var", "/tmp/.X11-unix", "/tmp/.ICE-unix"]


# ---------------------------------------------------------------- seccomp: only TCP may reach the network
_ARCH = {"x86_64": (0xC000003E, 41), "aarch64": (0xC00000B7, 198)}   # audit arch, socket() number
IO_URING_SETUP = 425
AF_UNIX, AF_INET, AF_INET6, AF_NETLINK = 1, 2, 10, 16


class _Filter(ctypes.Structure):
    _fields_ = [("code", ctypes.c_uint16), ("jt", ctypes.c_uint8), ("jf", ctypes.c_uint8), ("k", ctypes.c_uint32)]


class _Prog(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(_Filter))]


def no_udp() -> bool:
    """Network sockets may only be TCP (which Landlock limits by port); unix and netlink stay local. Returns
    False when this CPU type is not known (nothing installed)."""
    if platform.machine() not in _ARCH:
        return False
    arch, sock = _ARCH[platform.machine()]
    LD, JEQ, JGE, AND, RET = 0x20, 0x15, 0x35, 0x54, 0x06
    ALLOW, DENY = 0x7FFF0000, 0x00050000 | 1            # (EPERM)
    arg = lambda i: 16 + 8 * i                          # noqa: E731 - seccomp_data.args[i], low half
    prog = [(LD, 0, 0, 4), (JEQ, 0, 16, arch),          # 0-1  another CPU mode (32-bit calls): refuse
            (LD, 0, 0, 0), (JGE, 14, 0, 0x40000000),    # 2-3  x32 calls: refuse
            (JEQ, 13, 0, IO_URING_SETUP),               # 4
            (JEQ, 0, 11, sock),                         # 5    not socket(): allow
            (LD, 0, 0, arg(0)),                         # 6    family
            (JEQ, 9, 0, AF_UNIX), (JEQ, 8, 0, AF_NETLINK), (JEQ, 1, 0, AF_INET), (JEQ, 0, 7, AF_INET6),  # 7-10
            (LD, 0, 0, arg(1)), (AND, 0, 0, 0xF), (JEQ, 0, 4, 1),   # 11-13 type must be SOCK_STREAM
            (LD, 0, 0, arg(2)), (JEQ, 1, 0, 0), (JEQ, 0, 1, 6),     # 14-16 protocol 0 or TCP
            (RET, 0, 0, ALLOW), (RET, 0, 0, DENY)]                  # 17, 18
    arr = (_Filter * len(prog))(*[_Filter(*f) for f in prog])
    fprog = _Prog(len(prog), arr)
    if _libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0 or \
            _libc.prctl(22, 2, ctypes.byref(fprog), 0, 0) != 0:      # PR_SET_SECCOMP, SECCOMP_MODE_FILTER
        raise OSError(ctypes.get_errno(), "seccomp")
    return True


def restrict(ports: list[int] | None = None, rw: list[str] | None = None, ro: list[str] | None = None) -> None:
    v = abi()
    if v < 1:
        raise OSError("Landlock is not available on this kernel")
    fs = ALL_FS_V1 | (REFER if v >= 2 else 0) | (TRUNCATE if v >= 3 else 0) | (IOCTL_DEV if v >= 5 else 0)
    net = (NET_BIND | NET_CONNECT) if (ports is not None and v >= 4) else 0
    attr = _Attr(fs, net, 0)
    size = ctypes.sizeof(attr) if v >= 6 else 16
    rs = _libc.syscall(SYS_CREATE, ctypes.byref(attr), ctypes.c_size_t(size), 0)
    if rs < 0:
        raise OSError(ctypes.get_errno(), "landlock_create_ruleset")

    def add(path: str, access: int) -> None:
        if not os.path.exists(path):
            return
        fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
        if not os.path.isdir(path):
            access &= FILE_ONLY
        rule = _Path(access & fs, fd)
        if _libc.syscall(SYS_ADD_RULE, rs, RULE_PATH_BENEATH, ctypes.byref(rule), 0) != 0:
            raise OSError(ctypes.get_errno(), f"landlock rule {path}")
        os.close(fd)

    for p in SYSTEM_RO + (ro or []):
        add(p, EXECUTE | READ_FILE | READ_DIR)
    # devices (GPU, sound, /dev/shm) and /proc (CUDA writes there; Landlock already keeps other
    # processes out of reach); /tmp is not shared: each tool gets its own TMPDIR
    for p in ["/dev", "/proc"] + (rw or []):
        add(p, fs)
    for p in ports or []:
        rule = _Port(NET_BIND | NET_CONNECT, int(p))
        if _libc.syscall(SYS_ADD_RULE, rs, RULE_NET_PORT, ctypes.byref(rule), 0) != 0:
            raise OSError(ctypes.get_errno(), f"landlock port {p}")
    if _libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "no_new_privs")
    if _libc.syscall(SYS_RESTRICT, rs, 0) != 0:
        raise OSError(ctypes.get_errno(), "landlock_restrict_self")
    os.close(rs)
    if ports is not None:
        try:
            if not no_udp():
                sys.stderr.write(f"sandbox: UDP is not blocked on this CPU type ({platform.machine()})\n")
        except OSError as e:
            sys.stderr.write(f"sandbox: could not block UDP ({e})\n")
