"""Tasks: the chat model uses the kit's tools by itself (pictures, video, music, speech, research,
browsing, files, commands) and works through a whole job, saving its progress as it goes."""
from .loop import Agent, describe
from .store import Task, recent, unfinished

__all__ = ["Agent", "Task", "describe", "recent", "unfinished"]
