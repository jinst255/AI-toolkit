#!/usr/bin/env bash
# AI Kit: set up from the USB stick or a GitHub clone.     bash setup.sh [FOLDER]   (stick: default ~/ai-kit)
#
# 1. installs a few system packages (asks for your password once)
# 2. lets the sandbox work (an AppArmor rule for bubblewrap and the kit's Chromium)
# 3. stick: checks and unpacks the kit to your disk, and points its Python environments at the new folder;
#    clone: builds them in place (tools/build.sh)
# 4. adds "AI Kit" to the app menu
set -euo pipefail
SRC="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
PACKED=0; [[ -f "$SRC/packed/LIST" ]] && PACKED=1        # a stick made by tools/make_usb.py
CLONE=0; ((PACKED)) || [[ -d "$SRC/envs/launcher" ]] || CLONE=1        # no ready-made environments: a GitHub clone
DEST="$(readlink -m "${1:-$( ((CLONE)) && echo "$SRC" || echo "$HOME/ai-kit")}")"
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }

say "Checks"
[[ "$(uname -m)" == x86_64 ]] || { echo "Needs a 64-bit PC (x86_64)."; exit 1; }
command -v apt-get >/dev/null || { echo "This script expects Ubuntu, Mint, Pop!_OS or Debian (apt)."; exit 1; }
GPU=0; AMD=0
if command -v nvidia-smi >/dev/null; then nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader; GPU=1; fi
for d in /sys/class/drm/card[0-9]*/device; do       # AMD cards (amdgpu driver): used through Vulkan
  [[ "$(cat "$d/vendor" 2>/dev/null)" == 0x1002 && -e "$d/mem_info_vram_total" ]] || continue
  echo "AMD graphics card, $(( $(cat "$d/mem_info_vram_total") / 1024**3 )) GB"; GPU=1; AMD=1
done
((GPU)) || echo "No graphics card driver found: everything still works on the processor, just slower."

say "System packages"
PKGS=(bubblewrap zstd rsync curl git ffmpeg pipewire-bin libvulkan1 mesa-vulkan-drivers python3-venv python3-gi python3-gi-cairo gir1.2-gtk-3.0
      gir1.2-ibus-1.0 gir1.2-ayatanaappindicator3-0.1 libportaudio2 xdotool wtype xclip wl-clipboard)
((AMD)) && ((CLONE)) && PKGS+=(cmake g++ glslc libvulkan-dev)   # to build acestep.cpp (songs on AMD cards)
MISSING=(); for p in "${PKGS[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || MISSING+=("$p"); done
if ((${#MISSING[@]})); then
  echo "Installing: ${MISSING[*]}"
  sudo apt-get update -qq && sudo apt-get install -y "${MISSING[@]}"
else echo "All there."; fi

say "Sandbox permission (AppArmor)"
# Ubuntu 23.10+ stops programs from making the private "rooms" (user namespaces) a sandbox needs,
# unless AppArmor names them. This names exactly three programs: bubblewrap, the kit's own Chromium and
# the results panel's web view (Qt WebEngine).
if [[ -d /etc/apparmor.d ]] && [[ "$(cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null)" == 1 ]]; then
  sed "s#@KIT@#$DEST#" "$SRC/sandbox/apparmor-ai-kit.in" | sudo tee /etc/apparmor.d/ai-kit >/dev/null
  sudo apparmor_parser -r /etc/apparmor.d/ai-kit && echo "Added /etc/apparmor.d/ai-kit."
else echo "Not needed on this system."; fi

if ((CLONE)); then
  [[ "$SRC" == "$DEST" ]] || { git clone -q "$SRC" "$DEST"; }
  say "Build from official sources (tools/build.sh)"
  bash "$DEST/tools/build.sh"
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

echo "Done. Open \"AI Kit\" from the app menu, or run: $DEST/start.sh"
