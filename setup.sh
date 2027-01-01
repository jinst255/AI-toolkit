#!/usr/bin/env bash
# AI Kit: set up from the USB stick or a GitHub clone, then open it.     bash setup.sh [FOLDER]   (stick: default ~/ai-kit)
#
# 1. installs the system packages that are missing (asks for your password once): apt, dnf, pacman, zypper or xbps
# 2. lets the sandbox work (an AppArmor rule for bubblewrap and the kit's Chromium), and lets you use boards on a USB port
# 3. stick: checks and unpacks the kit to your disk, and points its Python environments at the new folder;
#    clone, or unpacked by AI-Kit-Setup-….run (installer/linux-setup.sh): builds them in place (tools/build.sh)
# 4. adds "AI Kit" to the app menu and opens it (NO_START=1: not)
set -euo pipefail
SRC="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
PACKED=0; [[ -f "$SRC/packed/LIST" ]] && PACKED=1        # a stick made by tools/make_usb.py
CLONE=0; ((PACKED)) || [[ -d "$SRC/envs/launcher" && ! -e "$SRC/.building" ]] || CLONE=1        # no ready-made environments (or not all: .building): a GitHub clone
DEST="$(readlink -m "${1:-$( ((CLONE)) && echo "$SRC" || echo "$HOME/ai-kit")}")"
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }

echo "AI Kit comes as is, without any warranty: you use it at your own risk (DISCLAIMER.md). Ctrl+C stops this setup."
source "$SRC/tools/system.sh"          # which distribution, which packages

say "Checks"
check_system                            # 64-bit, glibc; stops with the reason when the kit cannot run here
GPU=0; AMD=0
if command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader; then GPU=1; fi
for d in /sys/class/drm/card[0-9]*/device; do       # AMD cards (amdgpu driver): used through Vulkan
  [[ "$(cat "$d/vendor" 2>/dev/null)" == 0x1002 && -e "$d/mem_info_vram_total" ]] || continue
  echo "AMD graphics card, $(( $(cat "$d/mem_info_vram_total") / 1024**3 )) GB"; GPU=1; AMD=1
done
((GPU)) || echo "No graphics card is ready to use: everything still works on the processor, just slower."
driver_advice

say "System packages"
((AMD)) && ((CLONE)) && export NEED_AMD_BUILD=1       # to build acestep.cpp (songs on AMD cards)
install_missing

say "Sandbox permission (AppArmor)"
# Ubuntu 23.10+ stops programs from making the private "rooms" (user namespaces) a sandbox needs,
# unless AppArmor names them. This names exactly three programs: bubblewrap, the kit's own Chromium and
# the results panel's web view (Qt WebEngine).
if [[ -d /etc/apparmor.d ]] && [[ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null)" == 1 ]]; then
  if sed "s#@KIT@#$DEST#" "$SRC/sandbox/apparmor-ai-kit.in" | as_root tee /etc/apparmor.d/ai-kit >/dev/null &&
    as_root apparmor_parser -r /etc/apparmor.d/ai-kit; then echo "Added /etc/apparmor.d/ai-kit."
  else echo "It could not be set. The kit starts, but its sandbox is weaker until this works: run setup.sh again."; fi
else echo "Not needed on this system."; fi

say "Boards on a USB port (Arduino, ESP32, Pico…)"
# whoever sits at this computer may open the serial port of a plugged-in board, without being in a special group
if [[ -d /etc/udev/rules.d ]] && ! cmp -s "$SRC/sandbox/70-ai-kit-boards.rules" /etc/udev/rules.d/70-ai-kit-boards.rules; then
  if as_root cp "$SRC/sandbox/70-ai-kit-boards.rules" /etc/udev/rules.d/; then
    as_root udevadm control --reload 2>/dev/null || true; echo "Allowed. (A board that is plugged in now: unplug it and plug it in again.)"
  else echo "Skipped."; fi
else echo "All there."; fi

if ((CLONE)); then
  [[ "$SRC" == "$DEST" || -f "$DEST/tools/build.sh" ]] || if [[ -d "$SRC/.git" ]]; then git clone -q "$SRC" "$DEST"; else mkdir -p "$DEST"; cp -a "$SRC/." "$DEST/"; fi
  say "Build from official sources (tools/build.sh)"
  touch "$DEST/.building"                 # (stopped halfway: the next run goes on here)
  bash "$DEST/tools/build.sh"
  rm -f "$DEST/.building"
fi

say "Copy the kit to $DEST"
unpack() {                                  # NAME: check and unpack packed/NAME.* (skipped when that was done before)
  local parts bytes raw sum got stamp="$DEST/.unpacked-$1" t; t="$(mktemp)"
  read -r _ parts bytes raw sum < <(grep "^$1 " "$SRC/packed/LIST")
  [[ "$(cat "$stamp" 2>/dev/null)" == "$sum" ]] && { echo "The $1 are there already."; return; }
  echo "The $1: $((bytes/1000**3)) GB to read, $((raw/1000**3)) GB on your disk"
  local plain=(cat); [[ "$1" == programs ]] && plain=(zstd -dcq --long=31)
  if cat "$SRC/packed/$1".[0-9]* | dd bs=4M iflag=fullblock status=progress | tee >(sha256sum | cut -d' ' -f1 >"$t.sum"; mv "$t.sum" "$t.done") \
      | "${plain[@]}" | tar -x -C "$DEST"; then
    until [[ -f "$t.done" ]]; do sleep 0.2; done; got="$(cat "$t.done")"
  else got=broken; fi
  rm -f "$t" "$t.done"
  [[ "$got" == "$sum" ]] || { echo "The $1 on the stick are damaged (or it was pulled out). Run this again; if it stays, make the stick again."; exit 1; }
  echo "$sum" > "$stamp"
}
if ((PACKED)); then
  [[ "$DEST/" != "$SRC/"* ]] || { echo "Choose a folder on your disk, not on the stick."; exit 1; }
  mkdir -p "$DEST"; need=$((5*1000**3))
  while read -r name _ _ raw sum; do [[ "$(cat "$DEST/.unpacked-$name" 2>/dev/null)" == "$sum" ]] || need=$((need+raw)); done < "$SRC/packed/LIST"
  (( $(df -B1 --output=avail "$DEST" | tail -1) > need )) || { echo "Not enough space in $DEST: $((need/1000**3)) GB free needed."; exit 1; }
  unpack programs; unpack models
elif ((!CLONE)) && [[ "$SRC" != "$DEST" ]]; then
  need=$(du -sb --exclude=outputs "$SRC" | cut -f1); free=$(df -B1 --output=avail "$(dirname "$DEST")" | tail -1)
  (( free > need + 20*1024**3 )) || { echo "Not enough space: need $((need/1024**3+20)) GB free."; exit 1; }
  mkdir -p "$DEST"
  rsync -aH --info=progress2 --exclude=/outputs "$SRC/" "$DEST/"   # -H: keep hard links (no double copies)
fi

say "Point the environments at the new folder"
OLD="$(cat "$DEST/.kit-path" 2>/dev/null || echo "$SRC")"
if [[ "$OLD" != "$DEST" ]]; then
  { grep -rIlZ --exclude-dir=__pycache__ -F "$OLD" "$DEST"/{envs,engines,apps,home} 2>/dev/null || true; } \
    | xargs -0 -r sed -i "s#$OLD#$DEST#g"
  find "$DEST" -type l -lname "$OLD/*" | while read -r l; do t="$(readlink "$l")"; ln -sfn "$DEST${t#"$OLD"}" "$l"; done
  echo "$DEST" > "$DEST/.kit-path"
fi

say "App menu"
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/ai-kit.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=AI Kit
Comment=Local AI: chat, code, research, pictures, video, music, voices
Exec="$DEST/start.sh"
Icon=$DEST/launcher/icon.svg
StartupWMClass=ai-kit
Terminal=false
Categories=Utility;
EOF
say "Sandbox check"
if bwrap --ro-bind / / --unshare-net true 2>/dev/null; then echo "Full sandbox (bubblewrap) works."
else echo "Bubblewrap cannot start here, so the kit falls back to a weaker sandbox. Keep \"Run commands\" off"
     echo "unless you trust the job. To fix it: install bubblewrap, and on Ubuntu 23.10+ run this script again"
     echo "and allow the AppArmor rule (it names only bubblewrap and the kit's own browsers)."; fi

say "Done"
echo "\"AI Kit\" is in the app menu now (or run: $DEST/start.sh)."
if [[ -z "${NO_START:-}" && -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then
  echo "Opening it…"
  setsid -f "$DEST/start.sh" >/dev/null 2>&1 </dev/null
fi
