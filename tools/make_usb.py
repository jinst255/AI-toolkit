"""Pack the kit onto a USB stick (32 GB is enough, 64 GB holds the larger model) to give to somebody: the programs, squeezed to under half their size,
and the models that fit. Nothing from this PC's use goes along (chats, results, settings, logs, browser profiles).

    python3 tools/make_usb.py /media/$USER/STICK                   # the USB set; shows what and how much, then asks
    python3 tools/make_usb.py DEST --fill                          # also the most useful others, as many as fit
    python3 tools/make_usb.py DEST --with flux2-klein-4b ...       # also these downloads
    python3 tools/make_usb.py DEST --models gemma4-26b kokoro ...  # only these downloads
Any format will do (FAT32, exFAT, ext4): everything is in a few big files of at most 3.9 GB. setup.sh on the stick checks
and unpacks them. Making it takes about 20 minutes.
"""
import argparse
import getpass
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / "launcher"))
from aikit.downloads import files_for  # noqa: E402

# whole folders that go on the stick (code comes from git, so stray files are left behind)
FOLDERS = ["envs", "engines", "apps", "bin", "models/strata/tokenizer", "models/strata/packs",
           "home/.local/share/strata", "home/.config/strata/settings.json"]
SKIP = ["envs/vocalinux", "apps/vocalinux/build", "apps/acestep.cpp",   # built copy is in engines/
        "__pycache__", "*.part", "home/.local/share/strata/logs",
        ".git/logs", "engines/llama.cpp/dl.log"]             # .git/logs: the name and e-mail of whoever cloned these programs
NOT_CODE = ("tests/", "docs/RESULTS.md", ".gitignore")       # for the people who make the kit; it is all on GitHub
PART = 3_900_000_000                                         # FAT32 holds files up to 4.29 GB
SQUEEZED = 0.385                                              # programs: packed size / size (measured: 0.381)
FILL = ["gemma4-e4b", "flux2-klein-4b", "gemma4-e2b", "glm-ocr", "ace-step-15", "wan22-14b", "gemma4-26b", "wan22-14b-i2v"]
# The chat models, by what fits (the small tools marked "on_usb" in the catalog go on every stick). The 3-bit Qwen4 runs on every kind of card and
# without one from 32 GB of RAM on; Gemma 4 E4B is for 16 GB. A 32 GB stick holds only one model for all of them.
CHAT = [["qwen4-35b-ud-iq3-xxs", "qwen4-35b-vision", "gemma4-e4b", "flux2-klein-4b"], ["gemma4-26b"]]
# Strata's unpacked copy of each pack (saves a long first start); only for the packs that go on
STRATA_PREPARED = "models/strata/models/qwen4-35b-a3b/main"
PACK_DIRS = {"strata-qwen4-balanced": "balanced", "strata-qwen4-ultra": "ultra", "strata-qwen4-compact": "compact"}
README = """AI Kit: open-source AI that runs on your own computer (Linux). No account, no cloud.

To set it up:
 1. Open a terminal in this folder (right-click, "Open in terminal").
 2. Type   bash setup.sh   and press Enter. It unpacks the kit to your disk ({size:.0f} GB plus 5 GB free needed) and
    asks for your password once, for a few system packages (Ubuntu, Debian, Fedora, Arch, openSUSE, Void and their relatives).
 3. AI Kit opens by itself (later: from the app menu). A short tour starts; then try "Benchmark" on the left.

After that the stick is only a backup. Chat models on it: {model}.
What it had no room for (more models, songs, video) is one click each in Downloads. New versions: Updates. How it all works: README.md.
It comes as is, without any warranty: you use it at your own risk (DISCLAIMER.md).
"""


def git(*a: str) -> str:
    return subprocess.run(["git", "-C", str(KIT), *a], capture_output=True, text=True, check=True).stdout


def code_files() -> list[str]:
    """The kit's own files as they are now (also ones not committed yet)."""
    out = git("ls-files", "--cached", "--others", "--exclude-standard").splitlines()
    return sorted({f for f in out if (KIT / f).is_file() and not f.startswith(NOT_CODE)})


def closure(cat: dict, ids: set[str]) -> set[str]:
    """These downloads with the parts they need and their picture readers."""
    items = {d["id"]: d for d in cat["downloads"]}
    if gone := ids - items.keys():
        sys.exit(f"No such download: {', '.join(sorted(gone))}. There are: {', '.join(items)}")
    out, todo = set(), list(ids)
    while todo:
        i = todo.pop()
        if i not in out:
            out.add(i)
            todo += items[i].get("needs", []) + [w for w in items[i].get("with", []) if all(f.done() for f in files_for(items[w]))]
    return out


def model_files(cat: dict, want: set[str]) -> list[Path]:
    out = [Path(STRATA_PREPARED) / PACK_DIRS[i] for i in sorted(want & PACK_DIRS.keys())
           if (KIT / STRATA_PREPARED / PACK_DIRS[i]).exists()]
    for d in cat["downloads"]:
        if d["id"] not in want:
            continue
        for f in files_for(d):
            if not f.done():
                sys.exit(f"Not downloaded yet: {d['id']} ({f.dest.name}). Get it in Downloads, or leave it out.")
            out += [p.relative_to(KIT) for p in (f.dest, f.dest.with_name(f.dest.name + ".ok"), f.dest.with_name(f.dest.name + ".done"))
                    if p.exists()]
        out += [Path(ln["dest"]) for ln in d.get("links", [])]
    return out


def size_of(paths: list[Path]) -> int:
    """What rsync will write: skipped parts left out, hard links counted once."""
    skip, seen, total = [s.strip("/") for s in SKIP if "*" not in s], set(), 0

    def add(st: os.stat_result) -> None:
        nonlocal total
        if (st.st_dev, st.st_ino) not in seen:
            seen.add((st.st_dev, st.st_ino))
            total += st.st_blocks * 512
    for p in paths:
        q = KIT / p
        if q.is_symlink() or q.is_file():
            add(q.lstat())
            continue
        for root, dirs, files in os.walk(q):
            rel = os.path.relpath(root, KIT)
            dirs[:] = [d for d in dirs if d not in skip and os.path.join(rel, d) not in skip]
            for f in files:
                add(os.lstat(os.path.join(root, f)))
    return total


def stamps(stage: Path) -> list[str]:
    """Note for the stick which versions its program parts are, so that an update there renews only what changed.
    Only parts that really are what the kit's lists say; the others are returned."""
    odd = []
    uv = shutil.which("uv") or str(KIT / "bin" / "uv")
    for f in sorted((KIT / "docs/env-versions").glob("*.txt")):
        py = KIT / "envs" / f.stem / "bin" / "python"
        if not py.exists() or f"envs/{f.stem}" in SKIP:
            continue
        have = subprocess.run([uv, "pip", "freeze", "--no-cache", "--python", str(py)], capture_output=True, text=True).stdout
        def lines(t): return {ln.strip().lower() for ln in t.replace(str(KIT), "<KIT>").splitlines() if ln.strip() and not ln.startswith("#")}
        if lines(have) == lines(f.read_text()):
            (stage / "envs" / f.stem).mkdir(parents=True)
            (stage / "envs" / f.stem / ".built").write_text(hashlib.sha256(f.read_bytes()).hexdigest()[:16] + "\n")
        else:
            odd.append(f"envs/{f.stem}")
    want = next((ln.split()[-2].rstrip(";") for ln in (KIT / "tools/build.sh").read_text().splitlines()
                 if ln.startswith("if ! has apps/opencode/VERSION")), "").rstrip("];")
    oc = KIT / "apps/opencode/opencode"
    if oc.exists() and not (KIT / "apps/opencode/VERSION").exists():
        env = {k: v for k, v in os.environ.items() if not k.startswith("XDG_")} | {"HOME": str(stage)}
        got = subprocess.run([str(oc), "--version"], capture_output=True, text=True, env=env).stdout
        if want and want in got:
            (stage / "apps/opencode").mkdir(parents=True)
            (stage / "apps/opencode/VERSION").write_text(want + "\n")
        else:
            odd.append("apps/opencode")
    return odd


def personal(code: list[str]) -> list[str]:
    """Files for the stick that name you by e-mail or user@computer (models and Python packages are not looked through)."""
    who = {git("log", "-1", "--format=%ae").strip(), f"{getpass.getuser()}@{socket.gethostname()}"} - {""}
    where = [f for f in code] + [f for f in FOLDERS if f.startswith(("apps", "home")) and (KIT / f).exists()]
    cmd = ["grep", "-rlF", "--exclude-dir=__pycache__", *(x for w in sorted(who) for x in ("-e", w)), *where]
    out = subprocess.run(cmd, capture_output=True, text=True, cwd=KIT).stdout.splitlines()
    return [f for f in out if not any(f.startswith(x) or f"/{x}/" in f for x in SKIP)][:20]


def tar(paths: list, stage: Path | None = None) -> list[str]:
    """A tar of these paths of the kit (hard links kept, no user name), then the staging folder's files over them."""
    cmd = ["tar", "-c", "--owner=0", "--group=0", "--numeric-owner", "--sort=name", "--no-wildcards-match-slash"]
    cmd += [f"--exclude={x}" for x in SKIP if "/" not in x or x.startswith(".git")]
    cmd += ["--anchored"] + [f"--exclude={x}" for x in SKIP if "/" in x and not x.startswith(".git")]
    cmd += ["-C", str(KIT), *map(str, paths)]
    return cmd + (["-C", str(stage), "."] if stage else [])


def pack(name: str, cmd: list[str], dest: Path, squeeze: bool, expect: float) -> tuple[int, int, str]:
    """Run tar (through zstd) into dest/packed/NAME.000, .001, …; read everything back from the stick and compare.
    Gives (parts, bytes, SHA-256)."""
    t = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    z = subprocess.Popen(["zstd", "-q", "-c", "-T0", "-9", "--long=31"], stdin=t.stdout, stdout=subprocess.PIPE) if squeeze else t
    if squeeze:
        t.stdout.close()
    sha, total, parts, left, out, t0, shown = hashlib.sha256(), 0, [], 0, None, time.time(), 0.0
    while block := z.stdout.read(4 << 20):
        sha.update(block)
        total += len(block)
        while block:
            if left == 0:
                if out:
                    out.close()
                parts.append(dest / "packed" / f"{name}.{len(parts):03d}")
                out, left = parts[-1].open("wb"), PART
            out.write(block[:left])
            block, left = block[left:], left - min(left, len(block))
        if time.time() - shown > 2:
            shown = time.time()
            print(f"\r  {name}: {total / 1e9:.1f} of about {expect / 1e9:.0f} GB, {total / 1e6 / (shown - t0):.0f} MB/s   ", end="", flush=True)
    out.close()
    if z.wait() or t.wait():
        sys.exit(f"\nPacking the {name} failed.")
    print(f"\r  {name}: {total / 1e9:.1f} GB written in {(time.time() - t0) / 60:.0f} min; reading it back…", flush=True)
    back = hashlib.sha256()
    for part in parts:
        with part.open("rb") as f:
            os.fsync(f.fileno())
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)       # (from the stick itself, not from memory)
            while block := f.read(4 << 20):
                back.update(block)
    if back.digest() != sha.digest():
        sys.exit("The stick gives back other data than was written to it: it is broken, or smaller than it claims. Use another one.")
    return len(parts), total, sha.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("dest", type=Path)
    ap.add_argument("--with", dest="extra", nargs="*", default=[], help="download ids to add")
    ap.add_argument("--models", nargs="*", help="only these download ids")
    ap.add_argument("--fill", action="store_true", help="add the most useful other downloads that are here and fit")
    ap.add_argument("--size", type=float, help="use at most this many GB (default: all that is free there)")
    ap.add_argument("--only-size", action="store_true", help="show what would be copied, then stop")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    cat = json.loads((KIT / "catalog" / "catalog.json").read_text())
    items = {d["id"]: d for d in cat["downloads"]}
    dest = a.dest.absolute()
    if dest == KIT or KIT in dest.parents:
        sys.exit("Choose a folder outside the kit.")
    probe = dest
    while not probe.exists():
        probe = probe.parent
    free = shutil.disk_usage(probe).free + sum(f.stat().st_size for f in dest.glob("packed/*"))    # (an older pack is replaced)
    if a.only_size and a.size:                       # (what would fit on a stick of that size, wherever this runs)
        free = a.size * 1e9
    room = min(free, a.size * 1e9 if a.size else free) - 3e8
    code = code_files()
    base = sorted({Path(p) for p in code} | {Path(p) for p in FOLDERS if (KIT / p).exists()})
    programs = size_of(base)
    tools = {d["id"] for d in cat["downloads"] if d.get("on_usb")} | set(a.extra)
    for chat_set in [a.models] if a.models is not None else CHAT:
        want = closure(cat, set(chat_set) | (set() if a.models is not None else tools))
        models = size_of(model_files(cat, want))
        if programs * SQUEEZED + models < room and all(f.done() for i in chat_set for f in files_for(items[i])):
            break
    left_out = []
    for i in FILL if a.fill else []:
        if i in want or not all(f.done() for f in files_for(items[i])):
            continue
        more = size_of(model_files(cat, want | closure(cat, {i})))
        if programs * SQUEEZED + more < room:
            want, models = want | closure(cat, {i}), more
        else:
            left_out.append(items[i]["title"])
    size = programs * SQUEEZED + models
    print("Models: " + "; ".join(items[i]["title"] for i in items if i in want))
    if left_out:
        print("No room for: " + "; ".join(left_out))
    print(f"About {size / 1e9:.1f} GB on the stick (models {models / 1e9:.1f}, programs {programs * SQUEEZED / 1e9:.1f}), {(programs + models) / 1e9:.0f} GB once "
          f"set up → {dest}  ({free / 1e9:.1f} GB free there)")
    if a.only_size:
        return
    if size > room:
        sys.exit("Not enough space. Leave models out with --models, or use a bigger stick.")
    for tool in ("zstd", "tar"):
        if not shutil.which(tool):
            sys.exit(f"This needs {tool} (sudo apt install {tool}).")
    if found := personal(code):
        print("Your e-mail or computer name is in these files; look at them before giving the stick away:\n  " + "\n  ".join(found))
    dirty = bool(git("status", "--porcelain").strip())
    if dirty:
        print("Note: there are changes that are not committed. They go on the stick; commit and push them too, or the first update "
              "there takes them away again.")
    if not a.yes and input("Go? [y/N] ").strip().lower() != "y":
        return
    state = lambda: {f: (KIT / f).stat().st_mtime_ns for f in code_files()}  # noqa: E731
    before = state()
    (dest / "packed").mkdir(parents=True, exist_ok=True)
    for f in dest.glob("packed/*"):
        f.unlink()
    with tempfile.TemporaryDirectory() as t:
        stage = Path(t)
        (stage / ".kit-path").write_text(str(KIT) + "\n")   # setup.sh rewrites this path to wherever the user puts it
        commit, date = git("log", "-1", "--format=%H %cI").split()
        (stage / ".version.json").write_text(json.dumps({"commit": commit + ("+changes" if dirty else ""), "date": date, "files": code}))
        for d in ("outputs", "home", "bin"):
            (stage / d).mkdir()
        uv = KIT / "bin" / "uv" if (KIT / "bin" / "uv").exists() else Path(shutil.which("uv") or "")
        if uv.is_file() and not (KIT / "bin" / "uv").exists():      # Updates need it when a program part changes
            shutil.copy2(uv, stage / "bin" / "uv")
        if odd := stamps(stage):
            print("Not exactly the listed versions (an update will renew them): " + ", ".join(odd))
        p = pack("programs", tar(base, stage), dest, True, programs * SQUEEZED)
    if state() != before:
        sys.exit("The kit's own files changed while they were packed, so the copy would be half old and half new. Run this again and leave "
                 "the kit alone meanwhile (no update, no editing).")
    m = pack("models", tar(model_files(cat, want)), dest, False, models)
    (dest / "packed" / "LIST").write_text(f"programs {p[0]} {p[1]} {programs} {p[2]}\nmodels {m[0]} {m[1]} {models} {m[2]}\n")
    for f in ("setup.sh", "tools/system.sh", "sandbox/apparmor-ai-kit.in", "sandbox/70-ai-kit-boards.rules",
              "DISCLAIMER.md", "LICENSE"):      # what setup.sh needs before it unpacks, and what to read first
        (dest / f).parent.mkdir(exist_ok=True)
        shutil.copyfile(KIT / f, dest / f)
    chat = " and ".join(dict.fromkeys(x["title"] for x in cat["llms"] for v in x["variants"] if v["download"] in want)) or "none yet: get one in Downloads"
    (dest / "READ ME FIRST.txt").write_text(README.format(size=(programs + models) / 1e9, model=chat))
    subprocess.run(["sync", "-f", str(dest)])
    print(f"Done: {(p[1] + m[1]) / 1e9:.1f} GB, checked. The stick can be removed. On the other PC: open the stick and run  bash setup.sh")


if __name__ == "__main__":
    main()
