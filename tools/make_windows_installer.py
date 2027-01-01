"""Make the Windows installer: AI-Kit-Setup-VERSION.exe (for the kit's makers; on Windows).

    python -X utf8 tools/make_windows_installer.py [--work FOLDER] [--out FOLDER] [--allow-changes]

With the kit's own window Python (envs/launcher) or any Python 3.12 that has PySide6 (it draws the icon). It gathers the files
that git knows (what is committed, and nothing else), the window's own Python from its pinned list, and "AI Kit.exe", compiled
from installer/AIKit.cs with the C# compiler that is part of Windows. Inno Setup (pinned, checked) packs them. Models and
program parts are not in it. The result is not signed with a certificate: Windows SmartScreen says so when it is opened."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_windows as B  # noqa: E402

KIT = B.KIT
MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<assembly manifestVersion="1.0" xmlns="urn:schemas-microsoft-com:asm.v1">
  <assemblyIdentity version="1.0.0.0" name="jinst255.AIKit"/>
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges>
    <requestedExecutionLevel level="asInvoker" uiAccess="false"/></requestedPrivileges></security></trustInfo>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1"><application>
    <supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/></application></compatibility>
  <application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>
    <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware></windowsSettings></application>
</assembly>
"""


def git(*a: str) -> str:
    r = subprocess.run(["git", "-C", str(KIT), *a], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise B.BuildError(f"git {a[0]}: {r.stderr.strip()}")
    return r.stdout


def version() -> str:
    m = re.search(r"^## (\d+(?:\.\d+)*)", (KIT / "CHANGES.md").read_text(encoding="utf-8"), re.M)
    if not m:
        raise B.BuildError("CHANGES.md has no version heading")
    return m[1]


def icon(to: Path) -> None:
    """launcher/icon.svg as an .ico with every size Windows shows."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    svg, pics = QSvgRenderer(str(KIT / "launcher" / "icon.svg")), []
    for n in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        im = QImage(n, n, QImage.Format_ARGB32)
        im.fill(Qt.transparent)
        p = QPainter(im)
        svg.render(p)
        p.end()
        b = QBuffer()
        b.open(QIODevice.WriteOnly)
        im.save(b, "PNG")
        pics.append((n, bytes(b.data())))
    del app
    head, body, at = b"\0\0\1\0" + len(pics).to_bytes(2, "little"), b"", 6 + 16 * len(pics)
    for n, png in pics:
        head += bytes([n % 256, n % 256, 0, 0, 1, 0, 32, 0]) + len(png).to_bytes(4, "little") + (at + len(body)).to_bytes(4, "little")
        body += png
    to.write_bytes(head + body)


def stub(work: Path, to: Path, ver: str) -> None:
    csc = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    (work / "app.manifest").write_text(MANIFEST, encoding="utf-8")
    parts = (ver.split(".") + ["0"] * 4)[:4]
    (work / "version.cs").write_text(f'[assembly: System.Reflection.AssemblyVersion("{".".join(parts)}")]\n'
                                     f'[assembly: System.Reflection.AssemblyFileVersion("{".".join(parts)}")]\n', encoding="utf-8")
    r = subprocess.run([str(csc), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/warnaserror+", f"/out:{to}", f"/win32icon:{work / 'ai-kit.ico'}",
                        f"/win32manifest:{work / 'app.manifest'}", "/r:System.Windows.Forms.dll", str(KIT / "installer" / "AIKit.cs"), str(work / "version.cs")],
                       capture_output=True, text=True, errors="replace")
    if r.returncode or not to.is_file():
        raise B.BuildError("AI Kit.exe could not be compiled:\n" + r.stdout[-2000:] + r.stderr[-500:])


def inno(b: B.Build) -> Path:
    """Inno Setup in a folder of its own (its "portable" mode: nothing is registered in Windows)."""
    home = b.data / "inno-setup"
    exe, mark = home / "ISCC.exe", home / "kit-version"
    if not exe.is_file() or not mark.is_file() or mark.read_text() != B.FILES["inno"]["version"]:
        setup = B.fetch("inno", b.dl)
        B.say("-- Inno Setup")
        subprocess.run([str(setup), "/PORTABLE=1", "/CURRENTUSER", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOICONS", f"/DIR={home}"], check=True, timeout=300)
        mark.write_text(B.FILES["inno"]["version"])
    return exe


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", type=Path, default=KIT / "dist" / "work")
    ap.add_argument("--out", type=Path, default=KIT / "dist")
    ap.add_argument("--allow-changes", action="store_true", help="also when files are changed and not committed (for trying things)")
    a = ap.parse_args()
    work, out = a.work.resolve(), a.out.resolve()
    if git("status", "--porcelain").strip() and not a.allow_changes:
        raise B.BuildError("There are changes that are not committed. Commit them first (or --allow-changes, for a try).")
    ver, files = version(), [f for f in git("ls-files", "-z").split("\0") if f]
    stage = work / "stage"
    B.say(f"== AI Kit {ver}: {len(files)} files")
    keep = work / "runtime-of"                             # (the window's Python is made anew only when its list changed)
    want = B.sha256(B.REQS / "launcher.txt") + B.FILES["python"]["sha256"] + B.sha256(KIT / "sandbox" / "sitecustomize.py")
    for p in stage.iterdir() if stage.is_dir() else []:
        if p.name != "runtime":
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    for f in files:
        (stage / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(KIT / f, stage / f)
    songs = KIT / "dist" / "acestep.cpp"                    # (songs on AMD cards: a program that has no releases)
    if not (songs / "VERSION").is_file() or (songs / "VERSION").read_text().strip() != B.ACESTEP:
        import build_acestep_windows
        build_acestep_windows.build(B.data_folder() / "home" / "ab", songs)
    shutil.copytree(songs, stage / "parts" / "acestep.cpp")
    commit, date = git("log", "-1", "--format=%H %cI").split()
    (stage / ".version.json").write_text(json.dumps({"commit": commit, "date": date, "files": sorted(files)}), encoding="utf-8")
    (stage / "data-folder.txt").write_text(".\n", encoding="utf-8")          # (everything in one folder, as on Linux)
    b = B.Build(work / "build")
    if not (stage / "runtime" / "python.exe").is_file() or not keep.is_file() or keep.read_text() != want:
        b.env("launcher", stage / "runtime")
        keep.write_text(want)
    for junk in list((stage / "runtime").rglob("__pycache__")):
        shutil.rmtree(junk, ignore_errors=True)
    B.say("-- AI Kit.exe")
    icon(work / "ai-kit.ico")
    stub(work, stage / "AI Kit.exe", ver)
    iscc = inno(b)
    B.say("-- packing (some minutes)")
    out.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([str(iscc), "/Q", f"/DVersion={ver}", f"/DStage={stage}", f"/DOut={out}", f"/DIcon={work / 'ai-kit.ico'}", str(KIT / "installer" / "ai-kit.iss")],
                       capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise B.BuildError("Inno Setup stopped:\n" + (r.stdout + r.stderr)[-2000:])
    exe = out / f"AI-Kit-Setup-{ver}.exe"
    digest = B.sha256(exe)
    (out / (exe.name + ".sha256")).write_text(f"{digest}  {exe.name}\n", encoding="ascii", newline="\n")
    B.say(f"{exe}  ({exe.stat().st_size / 2**20:.0f} MB)\nSHA-256 {digest}")


if __name__ == "__main__":
    try:
        main()
    except B.BuildError as e:
        sys.exit(str(e))
