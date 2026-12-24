#!/usr/bin/env bash
# Voice typing (Vocalinux): talk, and the words are typed wherever your cursor is, in any program.
# It is its own app, separate from the AI Kit. This installs it with its official installer (it may ask for your
# password to add a few system packages, e.g. GTK and PortAudio), from the copy on the USB stick, or else from its official page.
# Afterwards, start "Vocalinux" from the app menu; toggle dictation with its shortcut (double-tap Ctrl).
# Remove it again with: apps/vocalinux/uninstall.sh
set -euo pipefail
KIT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$KIT/apps/vocalinux"
if [[ ! -f "$APP/install.sh" ]]; then             # a copy from GitHub: get the tested version (0.19.0)
  echo "Getting Vocalinux 0.19.0 from github.com/VocaHQ/vocalinux"
  git init -q "$APP"
  git -C "$APP" fetch -q --depth 1 https://github.com/VocaHQ/vocalinux.git d69dbcf6d7f4d9dc6d5fa3d0b4efe7b72705b6eb
  git -C "$APP" checkout -q FETCH_HEAD
fi
cd "$APP"
echo "Installing Vocalinux (voice typing) with its own installer. Options: ./install.sh --help"
exec ./install.sh "$@"
