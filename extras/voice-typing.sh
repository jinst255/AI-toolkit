#!/usr/bin/env bash
# Voice typing (Vocalinux): talk, and the words are typed wherever your cursor is, in any program.
# It is its own app, separate from the AI Kit. This installs it from the copy on this USB with its
# official installer (it may ask for your password to add a few system packages, e.g. GTK and PortAudio).
# Afterwards, start "Vocalinux" from the app menu; toggle dictation with its shortcut (double-tap Ctrl).
# Remove it again with: apps/vocalinux/uninstall.sh
set -euo pipefail
KIT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$KIT/apps/vocalinux"
echo "Installing Vocalinux (voice typing) with its own installer. Options: ./install.sh --help"
exec ./install.sh "$@"
