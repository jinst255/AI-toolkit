#!/usr/bin/env bash
# Start the AI Kit launcher.
KIT="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
source "$KIT/env.sh"
cd "$KIT/launcher" || exit 1
# After an update: if the new version did not manage to open its window last time, put the old one back.
U="$KIT/home/update"
if [ -f "$U/pending" ]; then
    if [ -f "$U/tried" ] && [ -f "$U/previous/launcher/aikit/update.py" ]; then
        cp "$U/previous/launcher/aikit/update.py" "$U/undo.py" && AIKIT_UPDATE_KIT="$KIT" python3 "$U/undo.py" rollback
        exec "$KIT/start.sh" "$@"
    fi
    touch "$U/tried"
fi
PY=("$KIT/envs/launcher/bin/python" -m aikit.app "$@")
# Run in a systemd scope of its own that is not stopped when the system kills one process in it for lack of
# memory (the default stops the whole group, so a model server running out of RAM closed the window too).
if [ -z "$AIKIT_SCOPED" ] && command -v systemd-run >/dev/null &&
   systemd-run --user --scope --quiet -p OOMPolicy=continue true 2>/dev/null; then
    export AIKIT_SCOPED=1
    exec systemd-run --user --scope --quiet -p OOMPolicy=continue --unit="ai-kit-$$" -- "${PY[@]}"
fi
exec "${PY[@]}"
