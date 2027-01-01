"""What differs between operating systems, in one place: linux.py and windows.py have the same functions (tests/auto/test_plat.py
compares them), and the rest of the kit asks here instead of looking at the system itself. A Mac version would be a mac.py.

Imported before anything else of the kit, so: standard library only, and nothing from the kit at the top of these files."""
import sys

if sys.platform == "win32":
    from . import windows as here
elif sys.platform.startswith("linux"):
    from . import linux as here
else:
    raise SystemExit(f"AI Kit does not run on this system yet ({sys.platform}).")

WINDOWS = here.NAME == "Windows"


def __getattr__(name: str):
    return getattr(here, name)
