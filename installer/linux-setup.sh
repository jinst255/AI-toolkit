#!/usr/bin/env bash
# AI Kit @VERSION@ for Linux, in one file: the kit's own files are packed at the end of this one (tools/make_linux_installer.py).
# Open a terminal where it was downloaded and type   bash @NAME@
#
#   bash @NAME@ [FOLDER]      (without a folder it asks; ~/ai-kit is suggested)
#     --yes        ask nothing (sudo may still want your password)
#     --unpack     only unpack the files, to look at them first. Then  bash FOLDER/setup.sh  sets it up
#     --help       this text
#
# It checks itself, puts the kit in the folder, and starts the kit's setup.sh there. Stopped halfway? Run it again: it goes on.
if [ -z "${BASH_VERSION:-}" ]; then exec bash "$0" "$@"; fi          # (started as  sh FILE)
set -euo pipefail
VERSION='@VERSION@' SKIP=@SKIP@ SUM=@SUM@ NEED=@NEED@
ME="$(readlink -f "$0")"; DEST=""; YES=0; UNPACK=0; WINDOW=0
for a in "$@"; do case "$a" in
  --yes) YES=1;; --unpack) UNPACK=1;; --window) WINDOW=1;;
  --help|-h) sed -n '2,/^# It checks/{s/^# \{0,1\}//;p}' "$ME"; exit 0;;
  -*) echo "Not known: $a   (--help shows what there is)"; exit 2;;
  *) DEST="$a";; esac; done

# Opened with a double click: there is no terminal to read and type in, so open one.
if ((!WINDOW && !YES && !UNPACK)) && [[ ! -t 0 || ! -t 1 ]] && [[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
  for t in "gnome-terminal --" "ptyxis --" "kgx --" "konsole -e" "xfce4-terminal -x" "mate-terminal -x" "tilix -e" "lxterminal -e" "kitty" "foot" "alacritty -e" "x-terminal-emulator -e" "xterm -e"; do
    command -v "${t%% *}" >/dev/null && exec $t bash "$ME" --window ${DEST:+"$DEST"}
  done
fi
DONE=0
finish() {
  ((DONE)) || printf '\nIt stopped before it was finished. What is there already is kept: run this file again and it goes on from there.\n'
  ((WINDOW)) && { read -rp $'\nPress Enter to close this window. ' _ || true; }
  return 0
}
stop() { printf '%s\n' "$@"; DONE=1; exit 1; }
trap finish EXIT
trap 'exit 130' INT TERM

printf '\n\033[1mAI Kit %s\033[0m\n' "$VERSION"
[[ $EUID != 0 || -z "${SUDO_USER:-}" ]] || stop "Start it without sudo: the kit belongs in your own folder. It asks for your password when it needs it."
[[ "$(uname -s) $(uname -m)" == "Linux x86_64" ]] || stop "This is for 64-bit Linux on a PC (x86_64); here is $(uname -s) $(uname -m)."
for x in tail tar gzip sha256sum; do command -v $x >/dev/null || stop "This needs the program $x. Install it, then run this again."; done
[[ "$(tail -n +$SKIP "$ME" | sha256sum | cut -d' ' -f1)" == "$SUM" ]] || stop "This file is damaged or not complete. Download it again."

if [[ -z "$DEST" ]]; then
  DEST="$HOME/ai-kit"
  if ((!YES && !UNPACK)); then
    cat <<TEXT

This puts AI Kit in one folder, gets the program parts from their official pages (25 to 35 GB on your disk; 10 minutes to an
hour, as fast as your line is), and adds "AI Kit" to your app menu. Once it asks for your password: for missing system packages,
a permission for the sandbox, and one for boards on a USB port. Chat and picture models come later, with a click in the app.

TEXT
    read -rp "Folder [$DEST]: " x || stop "Nothing was typed, so nothing was done. (--yes asks nothing.)"
    [[ -z "$x" ]] || DEST="${x/#\~\//$HOME/}"
  fi
fi
DEST="$(readlink -m -- "$DEST")"
[[ "$DEST" =~ ^[A-Za-z0-9/._+@-]+$ ]] || stop "Choose a folder without spaces or special characters in its name: some of the program parts cannot handle those. ($DEST)"
[[ "$DEST" != / && "$DEST" != "$(readlink -m -- "$HOME")" ]] || stop "Choose a folder of its own for the kit, for example $HOME/ai-kit."

OURS="$DEST/.unpacking"          # here until every file is in its place
if [[ -f "$DEST/launcher/aikit/app.py" && ! -e "$OURS" ]]; then
  there="$(sed -n 's/^## //p' "$DEST/CHANGES.md" 2>/dev/null | head -1)"
  echo "AI Kit ${there:-} is in $DEST already. Its files stay as they are (it updates itself, in the app)."
else
  if [[ -d "$DEST" && ! -e "$OURS" && -n "$(ls -A "$DEST" 2>/dev/null)" ]]; then
    stop "$DEST is not empty and has no AI Kit in it. Choose another folder, so that nothing of yours gets mixed up."; fi
  mkdir -p "$DEST" 2>/dev/null && [[ -w "$DEST" ]] || stop "$DEST cannot be written. Choose another folder."
  if ! ln -s x "$DEST/.link" 2>/dev/null; then rmdir "$DEST" 2>/dev/null || true
    stop "The disk with $DEST cannot hold Linux programs (it is probably formatted for Windows: NTFS, exFAT or FAT). Choose a folder on a Linux disk."; fi
  rm -f "$DEST/.link"
  free=$(( $(df -Pk "$DEST" | awk 'NR==2{print $4}') / 1000**2 ))
  ((UNPACK || free >= NEED)) || { rmdir "$DEST" 2>/dev/null || true; stop "There is $free GB free for $DEST. The program parts need up to $NEED GB, and models come on top."; }
  rm -rf "$OURS"; mkdir "$OURS"
  tail -n +$SKIP "$ME" | tar -xz --no-same-owner -C "$OURS"
  shopt -s dotglob
  for f in "$OURS"/*; do rm -rf "${DEST:?}/${f##*/}"; mv "$f" "$DEST/"; done
  shopt -u dotglob
  ((UNPACK)) || touch "$DEST/.building"
  rmdir "$OURS"
  echo "Unpacked to $DEST"
fi
((UNPACK)) && { DONE=1; echo "Set it up with   bash $DEST/setup.sh"; exit 0; }

# The program parts were begun and not finished (the connection broke, the PC was switched off): finish them first. setup.sh
# of 1.4 takes a kit whose first part is there for a whole one.
if [[ -e "$DEST/.building" && -d "$DEST/envs/launcher" ]]; then
  echo "Going on with the program parts."
  bash "$DEST/tools/build.sh"; rm -f "$DEST/.building"
fi
bash "$DEST/setup.sh"
rm -f "$DEST/.building"
DONE=1
echo "This setup file is not needed any more. To remove AI Kit one day: delete $DEST and ~/.local/share/applications/ai-kit.desktop"
exit 0
@END@
