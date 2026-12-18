---
name: fix-my-computer
description: Find out why something on this computer does not work (mouse, keyboard, sound, screen, crashes, a program, network, slow) and fix it. Needs "Work on my computer".
---

# Fix a problem on this computer

Order: **see it → find the cause → smallest fix → check → tell**. Never change something to see what happens.

1. computer_report for the area (input, crashes, graphics, sound, network, storage, apps) and `overview`.
2. Look closer with computer_command. Match what you find with the time the user says it happened.
   - **Crashes of the desktop**: `journalctl -b -1 -e -p 3`, `coredumpctl info PROGRAM` for the program that crashed. Look
     for one cause that repeats: "Out of memory" (what was using it), `NVRM: Xid` or `amdgpu … reset` (graphics driver
     or card), the same extension, widget or plasmoid in each trace, a full disk (`df -h`).
     "Memory cgroup out of memory" = one program reached its own limit, not the whole PC. The programs `strata`, `llama-server` and
     `python … aikit` are the AI Kit, answering you now: their memory is not why something crashed on another day. Check that
     the time and the program fit what the user says (a desktop crash names plasmashell, kwin, gnome-shell, Xorg or the card).
     Too little swap: add a second swap file next to the old one; never switch off a swap file that is in use.
   - **A mouse button or key**: is the device in the list at all? If not, it is not connected: unplugged, its receiver
     out, switched off or an empty battery (`journalctl -k | grep -i disconnect` says when). No setting repairs that: say
     so and stop. Is it the hardware? Ask the user (ask_user) to try the mouse on another computer or another mouse here,
     once. Then `xinput list`, `xinput get-button-map ID` (a 0 in it = that button is off; 3 2 1 = left and right
     swapped), `~/.Xmodmap`, `~/.config/kcminputrc`, GNOME's `org.gnome.desktop.peripherals.mouse`, programs that grab the
     mouse (the input report lists them; read the settings of each one it finds). To see whether presses arrive at all
     (X11): tell the user to click a few times, then `timeout 10 xinput test ID`, once: without somebody clicking it shows
     nothing and proves nothing. Clicks arrive = settings or a program; none = hardware or driver. On Wayland, xinput
     shows only stand-ins: use `/proc/bus/input/devices` and the desktop's settings.
   - **No sound**: `wpctl status` (which output has the *, is it muted), then the services
     `systemctl --user status pipewire wireplumber`.
   - **A program does not start**: start it from a command with `timeout 10 PROGRAM` and read what it prints; Flatpak: `flatpak run`.
   - **Slow**: `ps aux --sort=-%cpu | head`, `ps aux --sort=-%mem | head`, `free -h`, drive errors in the storage report.
3. Name the cause with the line that proves it. A wrong setting was set by something: find it (a start-up entry, a script, a
   program), or it comes back at the next login, and the repair is only half done. Not sure: say which two or three causes are left and what would tell them
   apart. Research the exact error text when it is unknown to you (with the distribution's name and version).
4. Fix: the program's own setting first, then a user file, a package, and only last a system file. One change, with why and
   undo. An update that broke something: going back to the version before is a fix; say so.
5. Check the same thing that showed the problem. A fix that needs a restart or a login: say that it is not confirmed yet.
6. A worn switch, a dying drive (SMART or I/O errors) or bad memory cannot be fixed by settings: say so plainly. For a dying
   drive the first step is a backup.
