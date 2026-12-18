# Sourced by every kit script. Keeps all programs, settings and caches inside the kit folder,
# so nothing touches the real ~/.config, ~/.cache or the system Python/Node.
export KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export REAL_HOME="${REAL_HOME:-$HOME}"
export HOME="$KIT/home"
export XDG_CONFIG_HOME="$HOME/.config" XDG_DATA_HOME="$HOME/.local/share"
export XDG_CACHE_HOME="$HOME/.cache" XDG_STATE_HOME="$HOME/.local/state"
export TMPDIR="$HOME/tmp"
mkdir -p "$TMPDIR"

# Tools that live in the kit
export UV_PYTHON_INSTALL_DIR="$KIT/envs/python" UV_CACHE_DIR="$HOME/.cache/uv"
export PLAYWRIGHT_BROWSERS_PATH="$KIT/envs/ms-playwright"
export npm_config_prefix="$KIT/envs/npm-global" npm_config_cache="$HOME/.cache/npm"
export HF_HOME="$HOME/.cache/huggingface"
export PATH="$KIT/bin:$KIT/envs/node/bin:$KIT/engines/llama.cpp/current:$PATH"
export STRATA_DATA_DIR="$KIT/models/strata"

# No telemetry, no update nags, no cloud
export DO_NOT_TRACK=1 ANONYMIZED_TELEMETRY=false BROWSER_USE_TELEMETRY=false BROWSER_USE_NO_UPDATE_CHECK=1
export OPENCODE_DISABLE_AUTOUPDATE=1 OPENCODE_DISABLE_SHARE=1 HF_HUB_DISABLE_TELEMETRY=1
export GRADIO_ANALYTICS_ENABLED=False DISABLE_TELEMETRY=1

# The local model server the tools talk to (the launcher starts it)
export LLM_BASE_URL="http://127.0.0.1:47080/v1" LLM_API_KEY="local"
