"""Put into the Pythons that run in the kit's Windows sandbox (tools/build_windows.py copies it into their Lib folder). Three things
Python does are not allowed in an AppContainer as they are, and have an allowed form:
* since 3.12.4, os.mkdir(path, 0o700) makes a folder that only the user may open, not the sandbox the program runs in: it is
  refused, and tempfile tries again for ever. In the sandbox the folder around it says who may open it.
* a temporary file in a folder it may not write to: Python on Windows takes the refusal for a name that is in use and tries two
  thousand million others. After a hundred it gives up here, and the program goes on to its next folder (numba's cache, for one).
* pipes between programs (asyncio, multiprocessing) have to be named \\\\.\\pipe\\LOCAL\\…: a corner of their own for each sandbox."""
import os

if os.name == "nt" and os.environ.get("AIKIT_BOX"):
    import _winapi
    import nt
    import tempfile

    _mkdir, _pipe, _open = os.mkdir, _winapi.CreateNamedPipe, _winapi.CreateFile

    def mkdir(path, mode=0o777, *, dir_fd=None):
        return _mkdir(path, 0o777 if mode == 0o700 else mode, dir_fd=dir_fd)

    def _local(name):
        p = "\\\\.\\pipe\\"
        return p + "LOCAL\\" + name[len(p):] if isinstance(name, str) and name.startswith(p) and not name.startswith((p + "LOCAL\\", p + "aikit-")) else name

    os.mkdir = nt.mkdir = mkdir
    tempfile.TMP_MAX = 100
    _winapi.CreateNamedPipe = lambda name, *a: _pipe(_local(name), *a)
    _winapi.CreateFile = lambda name, *a: _open(_local(name), *a)
