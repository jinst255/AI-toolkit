"""AI Kit: launcher package."""
import os
from pathlib import Path

from . import plat

KIT = Path(__file__).resolve().parents[2]        # the kit's own code
DATA = plat.data_root(KIT)                       # models, settings, results, program parts (on Linux: the kit folder as well)
OUTPUTS = DATA / "outputs"

# Everything the kit starts keeps its settings and caches inside the kit's own folder, never in the user's.
plat.setup_env(KIT, DATA)

# The user's own home folder (HOME points into the kit): where file pickers start, and what a tool may never get whole
REAL_HOME = Path(os.environ.get("REAL_HOME") or Path("~").expanduser())


def env_python(name: str) -> Path:
    """The Python of one of the kit's environments (envs/<name>)."""
    return plat.env_python(DATA / "envs" / name)


# Fixed, unusual local ports (in Landlock fallback mode an allowed port is allowed on every host,
# so the kit avoids common ones like 8080).
PORTS = {
    "llm": 47080,        # model server (Strata or llama.cpp), OpenAI-compatible
    "reader": 47081,     # optional 2nd model server for the research page reader
    "proxy": 47128,      # the "No internet" switch proxy
    "opencode": 47773,   # OpenCode client <-> its own server (inside the sandbox only)
    "comfy": 47188,      # ComfyUI (pictures, video, music)
    "comfy2": 47191,     # ... more of it, each on a graphics card of its own (several pictures at the same time)
    "comfy3": 47192,
    "comfy4": 47193,
    "speech": 47190,     # Kokoro / Chatterbox worker
    "searxng": 47888,    # SearXNG search
    "pages": 47771,      # research's hidden page reader (tools/research/page_reader.py)
    "chrome": 47772,     # the gate to the user's own Chrome (chrome_gate.py); closed until they connect it
    "browser": 47770,    # the kit browser agent (tools/browser/kit_browser.py)
}
