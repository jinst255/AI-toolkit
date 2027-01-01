"""Run by the uninstaller: take the kit's sandboxes (AppContainer profiles) out of Windows, and the rights they were given on
folders of the user. Files are never deleted here."""
import sys
import winreg
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
sys.path[0] = str(KIT / "launcher")
MINE = "jinst255.aikit."
KNOWN = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppContainer\Mappings"


def boxes() -> list[str]:
    out, i = [], 0
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KNOWN) as k:
            while True:
                try:
                    sid = winreg.EnumKey(k, i)
                except OSError:
                    return out
                i += 1
                try:
                    with winreg.OpenKey(k, sid) as one:
                        name = str(winreg.QueryValueEx(one, "Moniker")[0])
                except OSError:
                    continue
                if name.lower().startswith(MINE):
                    out.append(name)
    except OSError:
        return out


def main() -> None:
    from aikit import DATA
    from aikit.plat import appcontainer as ac
    journal = DATA / "home" / "run" / "folder-rights.json"
    if journal.exists():
        ac.Grants(journal).take_back()
    ac.forget_boxes(boxes())


if __name__ == "__main__":
    main()
