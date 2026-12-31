"""Writes OpenCode's config for the kit: local model only, no sharing, no updates, and the mode (Auto, Manual, Plan).
Whatever the mode, the sandbox keeps it in the project folder and the Run commands switch can block commands entirely."""
import json
import urllib.request

from . import DATA, PORTS

CFG = DATA / "home" / ".config" / "opencode" / "opencode.json"


def served_model_id() -> str:
    with urllib.request.urlopen(f"http://127.0.0.1:{PORTS['llm']}/v1/models", timeout=10) as r:
        return json.load(r)["data"][0]["id"]


def write(title: str, context: int, mode: str = "auto", commands: bool = True, at: str = "127.0.0.1") -> None:
    """at: where the model server is, seen from inside its sandbox."""
    ask = "ask" if mode == "manual" else "allow"
    mid = served_model_id()
    url = f"http://{at}:{PORTS['llm']}/v1"
    cfg = {
        "$schema": "https://opencode.ai/config.json",
        "provider": {"local": {
            "npm": "@ai-sdk/openai-compatible", "name": "AI Kit (this computer)",
            "options": {"baseURL": url, "apiKey": "local", "includeUsage": True},
            "models": {mid: {"name": title, "tool_call": True, "reasoning": True,
                             "limit": {"context": context, "output": min(16384, context // 4)}}}}},
        "model": f"local/{mid}", "small_model": f"local/{mid}",
        "enabled_providers": ["local"],
        "share": "disabled", "autoupdate": False,
        "default_agent": "plan" if mode == "plan" else "build",
        # edits and commands stay inside the project folder (the sandbox enforces it too)
        "permission": {"edit": ask, "bash": ask if commands else "deny", "webfetch": ask, "websearch": "deny",
                       "external_directory": "deny"},
    }
    CFG.parent.mkdir(parents=True, exist_ok=True)
    CFG.write_text(json.dumps(cfg, indent=2))
