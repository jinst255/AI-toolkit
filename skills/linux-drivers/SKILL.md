---
name: linux-drivers
description: Build, port, fix or write a Linux driver or kernel module (graphics, Wi-Fi, USB, sound…), or build part of Mesa. Use for "this driver does not build on my kernel", "bring this old driver back", "write a driver for…".
think: yes
---

# Linux drivers and kernel modules

Never load an untested module on the user's real system. Build it here, try it with **vmtest** (a small virtual machine with the same kernel), and only then
offer the steps for the real one.

1. **Know the target**: `uname -r`; headers in `/lib/modules/$(uname -r)/build` (missing: the user installs linux-headers / kernel-devel). Which device: `lspci -nnk`
   (vendor:device ID, driver in use), `modinfo NAME` (the IDs a driver claims).
2. **Get the newest source first**: somebody may have done it. Look for a maintained fork, the distribution's patches (AUR `PKGBUILD`, Debian `debian/patches`), and whether the
   driver is in the kernel already. `git clone --depth 1`; read its log for "kernel 6.x".
3. Change the files with edit_file, one or two lines at a time (not `sed`: its `&` and `/` ruin C code). **Never write a patch by hand**: `make-patch FOLDER > NAME.patch` compares
   with the files as you got them.
   **Build and collect all errors at once**: `make -k -C /lib/modules/$(uname -r)/build M=$PWD modules 2>&1 | grep -E 'error|warning: impl' | sort | uniq -c`. Fix them in
   groups.
4. **An interface that changed**: read the kernel's own headers, they are the truth: `grep -rn "NAME" /lib/modules/$(uname -r)/build/include/`. Gone from there: search the
   web for "kernel NAME removed" to learn the new way. Common ones:
   | Old | Now (since) |
   |---|---|
   | `ioremap_nocache` | `ioremap` (5.6) |
   | `access_ok(type, p, n)` | `access_ok(p, n)` (5.0) |
   | `do_gettimeofday`, `struct timeval` | `ktime_get_real_ts64`, `timespec64` (5.0/5.6) |
   | `init_timer`, `.data`/`.function` | `timer_setup(&x->t, fn, 0)`, `void fn(struct timer_list *t)`, first line `struct foo *x = timer_container_of(x, t, t_member);` (4.15; it was called `from_timer` before 6.16) |
   | `del_timer`, `del_timer_sync` | `timer_delete`, `timer_delete_sync` (gone in 6.15) |
   | `proc_create(…, &file_operations)` | `static const struct proc_ops p = { .proc_open = …, .proc_read = seq_read, .proc_write = …, .proc_lseek = seq_lseek, .proc_release = single_release };` (5.6; no `.owner`) |
   | `class_create(THIS_MODULE, "x")` | `class_create("x")` (6.4) |
   | `pci_set_dma_mask`, `pci_alloc_consistent` | `dma_set_mask_and_coherent`, `dma_alloc_coherent` (5.18) |
   | platform `.remove` returning int | returns void (6.11) |
   | `PDE_DATA(inode)` | `pde_data(inode)` (5.17) |
   | `do_gettimeofday(&tv)` in detail | `struct timespec64 ts; ktime_get_real_ts64(&ts);` then `ts.tv_sec`; for a time that has passed better `ktime_get_seconds()` |
   | `strlcpy` | `strscpy` (6.8) |
   | `get_user_pages(…, vmas)` | without `vmas` (6.5) |
   | `EXTRA_CFLAGS` | `ccflags-y` (6.15) |
   | `asm/unaligned.h` | `linux/unaligned.h` (6.12) |
   | `MODULE_IMPORT_NS(X)` | `MODULE_IMPORT_NS("X")` (6.13) |
   Must it still build on older kernels: `#if LINUX_VERSION_CODE >= KERNEL_VERSION(6,4,0)`.
   Understand what the old call did before replacing it. An unused cast that only silences the compiler is not a fix.
   A small report file: `static int NAME_show(struct seq_file *m, void *v) {… return 0; }`, then `DEFINE_SHOW_ATTRIBUTE(NAME);` (with the semicolon), then
   `debugfs_create_file("report", 0444, dir, data, &NAME_fops);`, and `debugfs_remove_recursive(dir)` at the end.
   **Registers**: a register's number and the meaning of its bits come from a source you opened, never from memory: `/lib/modules/$(uname -r)/build/include/video/*.h` and
   `include/uapi` (old Radeon: `radeon.h`, Rage 128: `aty128.h`), the kernel's driver for that chip (`drivers/gpu/drm/*/`, `drivers/video/fbdev/`), or the data sheet. Put the
   source beside each `#define`. A register that reads 0 or 0xffffffff: first suspect the number, the BAR and a card that is not enabled (`pci_enable_device`), not the hardware or the emulator.
5. **Try it**: `vmtest NAME.ko --device DEVICE --run 'COMMANDS that use it'`. `vmtest --devices` lists the emulated cards: `edu` (made for learning), `ati-vga`, `cirrus-vga`,
   `bochs-display`, `e1000`, `sb16`… A card that is not emulated: loading, unloading and the error paths can still be tried; say clearly what
   only the real card can show. Use every part, and wrong input as well: too long, empty, garbage, twice at the same time, unload while in use. vmtest names a kernel bug by itself: fix it, never hide it.
6. **Also**: `scripts/checkpatch.pl` style is nice to have; `make W=1` and `sparse` find real mistakes.
7. **Hand over**: the patch files, a `dkms.conf` (so that it is rebuilt with each new kernel), and a short INSTALL.md: install, load (`sudo modprobe`), check (`dmesg`), undo
   (`sudo dkms remove`, blacklist file). A graphics driver can leave the screen black: write down first how to get back in (boot menu → older
   kernel or `nomodeset`, or `modprobe.blacklist=NAME` at the kernel line, or SSH from another computer). Secure Boot on (`mokutil --sb-state`): the module must be signed.

**Mesa** (OpenGL and Vulkan in user space) needs no kernel module and no root: `meson setup build -Dgallium-drivers=r600 -Dvulkan-drivers= -Dbuildtype=debugoptimized`, only the
driver concerned (then it takes minutes). What it needs and is not here: `get-tools bison flex libdrm expat xorg-libx11 xorg-libxext xorg-libxfixes xorg-libxshmfence libxcb elfutils`, `pip install meson ninja mako pyyaml packaging`.
Start with `-Dplatforms= -Dglx=disabled -Degl=disabled -Dgbm=disabled -Dllvm=disabled` when it only has to compile, then only the driver: `ninja -C build src/gallium/drivers/r600/libr600.a` (half a minute). Try it without installing: `meson devenv -C build glxinfo -B`, or `LIBGL_DRIVERS_PATH`/`VK_DRIVER_FILES`. Drivers for old Radeons are in
`src/gallium/drivers/r300` and `r600`, for old NVIDIA cards in `src/gallium/drivers/nouveau` and `src/nouveau`.

Big source trees: clone shallow, search with `rg -n` or `git grep -n`, read only the part around a hit, and write each finding (file:line, what it does) into the result file at once:
memory is short. First get a build of the untouched source going, then change it. Builds: `-j$(nproc)`, timeout 3600.
