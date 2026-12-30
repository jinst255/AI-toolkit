"""Put into the Pythons that run in the kit's Windows sandbox (tools/build_windows.py copies it into their Lib folder).

Since 3.12.4, os.mkdir(path, 0o700) on Windows makes a folder that only the user may open, not the sandbox the program runs in:
it is refused, and tempfile tries again for ever. In the sandbox the folder around it says who may open it."""
import os

if os.name == "nt" and os.environ.get("AIKIT_BOX"):
    _mkdir = os.mkdir

    def mkdir(path, mode=0o777, *, dir_fd=None):
        return _mkdir(path, 0o777 if mode == 0o700 else mode, dir_fd=dir_fd)

    os.mkdir = mkdir
    try:
        import nt
        nt.mkdir = mkdir
    except ImportError:
        pass
