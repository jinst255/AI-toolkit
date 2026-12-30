"""tools/hardware/vmtest: a good kernel module passes in the virtual machine, one with a bug is caught. Needs qemu and the kernel's headers; skipped without."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

if os.name == "nt":
    print("SKIP: Linux kernel modules")
    sys.exit(0)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from env import KIT, SCRATCH, done, ok  # noqa: E402

build = Path(f"/lib/modules/{os.uname().release}/build")
if not (build / "Makefile").exists() or not shutil.which("qemu-system-x86_64") or not shutil.which("make"):
    ok("skipped: no qemu or kernel headers here", True)
    done()
    sys.exit()
CODE = """#include <linux/module.h>
static int __init a(void) { pr_info("NAME: hello\\n"); BODY return 0; }
static void __exit b(void) { pr_info("NAME: bye\\n"); }
module_init(a); module_exit(b); MODULE_LICENSE("GPL");
"""
d = SCRATCH / "mod"
d.mkdir()
for name, body in (("good", ""), ("bad", "*(volatile int *)8 = 1;")):
    (d / f"{name}.c").write_text(CODE.replace("NAME", name).replace("BODY", body))
(d / "Makefile").write_text("obj-m := good.o bad.o\n")
r = subprocess.run(["make", "-C", str(build), f"M={d}", "modules"], capture_output=True, text=True)
ok("both modules build", r.returncode == 0)
env = {**os.environ, "TOOLCHAINS": str(KIT / "home/toolchains")}
run = lambda *a: subprocess.run([sys.executable, str(KIT / "tools/hardware/vmtest"), *a], capture_output=True, text=True, env=env, timeout=90)  # noqa: E731
r = run(str(d / "good.ko"), "--run", "echo in the machine")
ok("the good one passes, loaded and unloaded", r.returncode == 0 and "good: hello" in r.stdout and "good: bye" in r.stdout and "in the machine" in r.stdout)
r = run(str(d / "bad.ko"))
ok("the bug is caught", r.returncode == 2 and "NULL pointer" in r.stdout)
r = run(str(d / "nothing.ko"))
ok("a missing file: says so", r.returncode not in (0, 2))
done()
