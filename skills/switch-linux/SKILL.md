---
name: switch-linux
description: Choose, try or move to another Linux distribution - compare them for a use and a PC, carry programs and settings over, translate package lists, plan the installation and the way back.
---

# Choosing or changing a distribution

**Comparing**: first what matters to this person (hardware and drivers, how often things may break, how new, desktop, games, packages, who maintains it), then at most
five candidates in a table. Look up the current release, kernel, desktop version and end of support (endoflife.date/api/NAME.json); these change every few months.
An NVIDIA card: say how each one ships the driver, and whether the branch the card needs is there.

**Trying one**: a live USB stick, or a virtual machine; for a second system on a disk: its own partition, and the boot menu of the first system stays.

**Moving a package list** (never translate names from memory; check every one):
- One name in all distributions: `curl -s https://repology.org/api/v1/project/NAME` lists repo, binnames and version. It wants a pause of 1 second between requests.
- Fedora: `https://mdapi.fedoraproject.org/f44/pkg/NAME`; Arch: `https://archlinux.org/packages/search/json/?name=NAME`; AUR: `https://aur.archlinux.org/rpc/v5/info?arg[]=NAME`; Flathub:
  `https://flathub.org/api/v2/search` (POST `{"query":"NAME"}`).
- Do it with a script that writes a table: old name, new name, where it is from (own repository, third party such as RPM Fusion, Flathub, vendor, pip/cargo), checked yes/no.
- A driver branch in the old list (`nvidia-580xx`, `nvidia-470xx`) is there because the card needs it: install the same branch (Fedora: RPM Fusion's `akmod-nvidia-580xx`), never
  the newest one, which may have dropped that card.
- What has no match: the way its makers recommend there. Services, groups and defaults differ too (docker, firewalls, codecs, SELinux or AppArmor).
- The install script: one group of packages at a time, goes on after a name that fails and lists the failures at the end, asks before it adds a third-party repository.

**Moving yourself**: list what is really used (`pacman -Qe`, `apt-mark showmanual`, `dnf repoquery --userinstalled`, `flatpak list --app`), settings worth keeping (`~/.config`, not caches),
keys, browser profiles, `/etc` changes, crontabs, containers. A backup on another drive, **checked by opening something from it**, comes before any partitioning.

**Partitioning and boot**: the user does it, with your written steps for their real disks (`lsblk -f`). Name the disk by size and model, say which step cannot be undone, and how to get
back (live stick, `efibootmgr`, chroot and reinstall the boot loader).
