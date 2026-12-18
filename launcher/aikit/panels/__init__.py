"""The working area of each mode (what you see under the settings). One module per kind of page."""
from .base import Panel, Worker
from .chat import ChatPanel
from .make import MediaPanel
from .music import MusicPanel
from .read_page import ReadPanel
from .research_page import ResearchPanel
from .speech import SpeechPanel
from .tools import BrowserPanel, CodePanel

__all__ = ["Panel", "Worker", "PANELS"]

PANELS = {"chat": ChatPanel, "code": CodePanel, "browser": BrowserPanel, "research": ResearchPanel,
          "read": ReadPanel, "image": MediaPanel, "video": MediaPanel, "music": MusicPanel, "speak": SpeechPanel, "clone": SpeechPanel}
