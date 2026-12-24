"""Stands in for /bin/sh, /bin/bash, ... inside a sandbox. Runs the real shell only while the
launcher's "Can't run commands" switch is off. The switch is a file the launcher rewrites live:
/run/aikit/switches/commands contains "allow" or "block"."""
import os
import signal
import sys

name = os.path.basename(sys.argv[0])
try:
    state = open("/run/aikit/switches/commands").read().strip()
except OSError:
    state = "block"
if state != "allow":
    sys.stderr.write("Running commands is switched off in the AI Kit launcher "
                     "(switch 'Can't run commands' off to allow it).\n")
    sys.exit(126)
signal.signal(signal.SIGPIPE, signal.SIG_DFL)       # (Python ignores it, and programs would inherit that)
os.execv(f"/run/aikit/real/{name}", [name] + sys.argv[1:])
