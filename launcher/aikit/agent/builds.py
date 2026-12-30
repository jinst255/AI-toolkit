"""Did it build? A model likes to write a program, see its build fail once (or not start at all), and report it as finished. This keeps count, without asking
a model: which build and test commands failed and never worked afterwards, and which code was changed after its last good build."""
from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path

from .. import plat

TOOLS = {"make", "cmake", "ninja", "meson", "pio", "gcc", "g++", "cc", "clang", "clang++", "cargo", "rustc", "go", "npm", "npx", "node", "pytest", "vmtest", "esp32sim", "dkms",
         "arduino-cli", "idf.py", "javac", "mvn", "gradle", "dotnet", "ctest", "tox", "unittest", "swiftc", "zig", "west", "docker"}
BUILDERS = {"make", "cmake", "ninja", "meson", "pio", "gcc", "g++", "cc", "clang", "clang++", "cargo", "rustc", "go", "arduino-cli", "idf.py", "dkms", "javac", "mvn", "gradle", "dotnet", "zig", "west"}
SAME = {"platformio": "pio", "python": "python3", "py.test": "pytest", "clang++": "g++", "clang": "gcc", "cc": "gcc"}
CODE = {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".ino", ".rs", ".go", ".s", ".java", ".zig"}
PROJECTS = ("platformio.ini", "Cargo.toml", "CMakeLists.txt", "meson.build", "go.mod", "Makefile", "makefile", "Kbuild", "build.gradle", "pom.xml")
BROKEN = re.compile(r"\bmake(\[\d+\])?: \*\*\*|(^|[\s:])(fatal )?error:|undefined reference|build stopped|\bFAILED\b|error\[E\d+\]", re.I | re.M)
GET = {"pio": "pip install platformio", "meson": "pip install meson ninja", "ninja": "pip install ninja", "cmake": "pip install cmake", "pytest": "pip install pytest",
       "west": "pip install west", "cargo": "rustup's installer script, downloaded and read first (it goes to $CARGO_HOME)"}


SCRATCH = re.compile(r"(?:^|[;&|(]\s*)(?:gcc|g\+\+|cc|clang|clang\+\+|rustc)\b[^;&|\n]*\s/tmp/\S+\.(?:c|cc|cpp|cxx|rs)\b", re.M)     # a little try-out in /tmp


def keys(command: str) -> list[str]:
    """The programs of a command that build or test something: "make", "pio", "python3 report.py"."""
    out = []
    for part in re.split(r"&&|\|\||[;|\n]", command):
        words = [w for w in part.split() if not re.fullmatch(r"[A-Za-z_]\w*=\S*", w)]
        while words and words[0] in ("timeout", "time", "env", "nice", "exec", "sudo", "(", "{", "then", "do", "if", "!"):
            words = words[2:] if words[0] == "timeout" else words[1:]
        if not words:
            continue
        w = os.path.basename(words[0].strip("(\"'"))
        w = SAME.get(w, w)
        if w == "python3" and len(words) > 2 and words[1] == "-m":
            w = SAME.get(words[2], words[2])
        if w in TOOLS:
            out.append(w)
        elif w in ("python3", "bash", "sh") and len(words) > 1 and words[1].endswith((".py", ".sh")):
            out.append(f"{w} {os.path.basename(words[1])}")
        elif words[0].startswith("./"):
            out.append(words[0])
    return list(dict.fromkeys(out))


def note(st: dict, command: str, result: str) -> None:
    """After run_command. st: the task's record ({"failing": {program: (command, last lines)}, "built": when the last build went well})."""
    m = re.match(r"exit code (-?\d+)", result)
    if not m:
        return
    code, failing = int(m[1]), st.setdefault("failing", {})
    gone = re.findall(r"(?:line \d+: |: )?([\w.+-]+): command not found", result)
    ks = keys(command)
    builds = [k for k in ks if k in BUILDERS]
    if SCRATCH.search(command):                                    # it says nothing about the program that is being made
        builds = [k for k in builds if k not in ("gcc", "g++", "rustc")]
        ks = [k for k in ks if k not in ("gcc", "g++", "rustc")]
    bad = code != 0 or bool(builds and BROKEN.search(result))      # (`make | tail` ends well whatever make did)
    if "vmtest" in ks and code in (0, 1, 2):
        st["vm"] = time.time()
    if "esp32sim" in ks and code in (0, 1, 2) or code == 0 and re.search(r"-t\s+\w*upload|--target\s+upload", command):
        st["sim"] = time.time()
    if not bad:
        for k in ks:
            failing.pop(k, None)
        if builds:
            st["built"] = time.time()
        return
    tail = " ".join(result.strip().splitlines()[-1:])[:220]
    for g in gone[:3]:
        failing[SAME.get(g, g)] = [command[:200], "not installed"]
    if not gone:
        for k in ks[-1:]:
            failing[k] = [command[:200], tail]


def problems(st: dict, ws: Path, files: list[str], may_run: bool) -> list[str]:
    """What is not right yet, in words for the model."""
    out = []
    failing = {k: v for k, v in st.get("failing", {}).items() if not deleted(k, ws)}
    for k, (command, why) in list(failing.items())[-4:]:
        if why == "not installed":
            out.append(f"`{k}` is not installed, so “{command[:100]}” never ran. " + (f"Get it: {GET[k]}." if k in GET else
                       "Get it: get-tools NAME (programs and libraries, ready-made, no root); Python tools: pip install."))
        else:
            out.append(f"“{command[:140]}” failed and has not worked since: {why}")
    code = [ws / f for f in files if Path(f).suffix.lower() in CODE and (ws / f).is_file()]
    if code and may_run:
        newest = max(p.stat().st_mtime for p in code)
        if newest > st.get("built", 0):
            how = "it"
            for p in code:
                d = p.parent
                while True:
                    hit = next((x for x in PROJECTS if (d / x).is_file()), "")
                    if hit or d == ws or d.parent == d:
                        break
                    d = d.parent
                if hit:
                    how = f"the project of {hit}"
                    break
            names = ", ".join(p.name for p in sorted(code, key=lambda p: -p.stat().st_mtime)[:4])
            out.append((f"{names}: changed after the last good build. Build {how} again" if st.get("built") else f"{names}: never built. Build {how}") +
                       " (run_command) and fix every error")
    if may_run and (untried := untried_module(st, ws) or untried_firmware(st, ws)):
        out.append(untried)
    return out


NO_ROOT = re.compile(r"\bsudo\b|\b(apt|apt-get|dnf|yum|pacman|zypper|xbps-install|apk)\s+(-\S+\s+)*(install|add|-S)|\bpacman -S")
NOT_THERE = re.compile(r"(?:line \d+: |: )?([\w.+-]+): (?:command )?not found|Dependency \"([\w.+-]+)\" not found|No package '([\w.+-]+)' found|Program '?([\w.+-]+)'? .*not found|"
                       r"fatal error: ([\w./+-]+\.h): No such file|cannot find -l([\w.+-]+)|configure: error: .*\b(\w+) .*not found")


def missing(command: str, out: str) -> str:
    """A tool or a library that is not here: how to get it. (Without this a model built bison from its sources for half an hour.)"""
    names = [n for m in NOT_THERE.finditer(out[-20000:]) if (n := next((g for g in m.groups() if g), ""))]
    names = [n for n in dict.fromkeys(names) if n not in ("sudo", "pip", "NAME") and not n.startswith("linux/")][:5]
    if not names and not (NO_ROOT.search(command) and re.search(r"permission denied|are you root|must be root|no new privileges|sudo:|superuser|not found|unable to", out, re.I)):
        return ""
    return ((f"Not here: {', '.join(names)}. " if names else "There is no root in this sandbox. ") + "Get tools and libraries with: get-tools NAME … (ready-made builds, with headers, no root needed: bison, flex, "
            "gettext, libdrm, expat, elfutils, dtc, cmake…); Python tools: pip install. Never build such a tool from its sources.")


def deleted(key: str, ws: Path) -> bool:
    """A script that is not there any more ("bash check.sh"): a helper that was cleaned up is not unfinished work."""
    name = key.split(" ", 1)[1] if key.startswith(("bash ", "sh ", "python3 ")) else key[2:] if key.startswith("./") else ""
    return bool(name) and not any(True for _ in ws.rglob(os.path.basename(name)))


def untried_module(st: dict, ws: Path) -> str:
    """A kernel module that was built (again) and not loaded in the virtual machine since."""
    ko = [f for f in ws.rglob("*.ko") if ".original" not in f.parts][:3]
    if not ko or max(f.stat().st_mtime for f in ko) <= st.get("vm", 0) or not shutil.which("qemu-system-x86_64"):
        return ""
    return (f"{', '.join(f.name for f in ko)}: built, but not loaded since. This sandbox HAS a virtual machine with emulated cards: vmtest {ko[0].relative_to(ws).as_posix()} --device NAME "
            "--run 'commands that use every part of it' (vmtest --devices lists the cards). It shows crashes that no compiler sees")


def untried_firmware(st: dict, ws: Path) -> str:
    """Firmware for an ESP32 that was built and never ran, neither in the emulator nor on a board."""
    if st.get("sim") or plat.WINDOWS or os.uname().machine != "x86_64":
        return ""
    for ini in [f for f in (ws / "platformio.ini", *ws.glob("*/platformio.ini"), *ws.glob("*/*/platformio.ini")) if f.is_file() and ".original" not in f.parts]:
        text = ini.read_text(errors="replace")
        if "espressif32" in text and not re.search(r"board\s*=.*(s2|c2|c6|h2|p4)", text, re.I) and any(ini.parent.glob(".pio/build/*/firmware.bin")):
            d = ini.parent.relative_to(ws).as_posix()
            return (f"{d}: the firmware was built, but it never ran. This sandbox HAS an ESP32 emulator that shows its serial messages: esp32sim {d} --time 20 "
                    "--expect 'a line it must print'. It has no sensors (good: does the program say so and go on?) and no radio, so leave out the Wi-Fi start in a variant: "
                    "[env:emulator] with extends = env:NAME and build_flags = ${env:NAME.build_flags} -D EMULATOR, pio run -e emulator, esp32sim " + f"{d} --env emulator …")
    return ""


def error_lines(out: str) -> list[str]:
    return [m[0] for m in ERROR.finditer(out)]


def stuck(st: dict, name: str, args: dict, text: str, seen: int) -> bool:
    """Is the model going in circles? Counts edits that failed, calls repeated word for word, and builds where not one of the last errors is gone.
    True when it is time to think first."""
    n = st.get("stuck", 0)
    if name == "edit_file":
        n = n + 1 if text.startswith("Error") else n
    elif name == "run_command" and any(k in BUILDERS for k in keys(str(args.get("command", "")))):
        now, before = sorted({re.sub(r"^\S+?:\d+(:\d+)?: ", "", x) for x in error_lines(text)}), st.get("errors", [])
        st["errors"] = now                        # (a mended include brings up errors that it hid: more of them, and still progress)
        n = 0 if set(before) - set(now) or not now else n + (1 if before else 0)
    elif seen >= 3 and name not in ("list_files", "read_file", "update_plan"):
        n += 1
    st["stuck"] = 0 if n >= 2 else n
    return n >= 2


LOOK = re.compile(r"\s*(cd|ls|cat|head|tail|sed -n|grep|egrep|rg|find|git (grep|log|show|status|diff|ls-files)|wc|sort|uniq|awk|tr|cut|echo|printf|file|stat|nl|less|which|test|\[|true|tree|du)\b")
LOOKS = 25


def only_looks(name: str, args: dict) -> bool:
    """A step that reads and changes nothing."""
    if name in ("read_file", "find_in_files", "list_files"):
        return True
    if name != "run_command":
        return False
    c = re.sub(r"'[^']*'|\"[^\"]*\"", "_", str(args.get("command", "")))
    c = re.sub(r"\d?>&\d|\d?>\s*/dev/null", "", c)
    return ">" not in c and all(LOOK.match(p) for p in re.split(r"&&|\|\||[;|\n]", c) if p.strip())


def note_look(st: dict, name: str, args: dict) -> str:
    """After every so many steps of only reading: write down what is known, before the memory is condensed and all of it has to be read again."""
    if name in ("write_file", "edit_file") or name == "run_command" and re.search(r"\bcat\s*>|\btee\b", str(args.get("command", ""))):
        st["looks"] = 0
        return ""
    if not only_looks(name, args):
        return ""
    st["looks"] = st.get("looks", 0) + 1
    if st["looks"] % LOOKS:
        return ""
    return (f"{st['looks']} steps of only reading, and nothing written down. Do it now: put what you found (file:line, what it does, what follows from it) into the file the user wants, "
            "or into NOTES.md, with what is still unknown. Then do the next step of the plan with what you know; look up only what that step needs.")


def hand_patch(arguments: str) -> bool:
    """A tool call that writes a patch file line by line. The line counts in it are wrong nearly every time, so it never applies."""
    head = arguments[:3000]
    return bool(re.search(r"@@ -\d+(,\d+)? \+\d+", head) and re.search(r"\.(patch|diff)\b|\bpatch -p|git apply", arguments[:400] + arguments[-400:]) and
                ("<<" in head or '"content"' in head))


ERROR = re.compile(r"^(?P<where>[^\s:][^:\n]*:\d+)(:\d+)?: (?:fatal )?error: (?P<what>.+)$|^(?P<rust>error(?:\[E\d+\])?: .+)$|^(?P<ld>.*undefined reference to .+)$", re.M)


def errors(out: str, most: int = 40) -> str:
    """The errors of a long build output, one line each and each message once, so that all can be fixed in one go."""
    seen: dict[str, list[str]] = {}
    for m in ERROR.finditer(out):
        what = (m["what"] or m["rust"] or m["ld"]).strip()[:200]
        seen.setdefault(what, []).append(m["where"] or "")
    if len(seen) < 2:
        return ""
    lines = [f"- {', '.join(dict.fromkeys(w for w in where[:4] if w)) or 'link'}{' …' if len(where) > 4 else ''}: {what}" for what, where in seen.items()]
    more = f"\n- … and {len(lines) - most} more" if len(lines) > most else ""
    return f"All {len(lines)} different errors (fix them together, then build again):\n" + "\n".join(lines[:most]) + more
