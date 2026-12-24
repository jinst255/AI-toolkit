"""The line icons (Lucide, ISC licence: res/icons), drawn in the colours of the look in use, and the coloured tile of each tool."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel

from . import theme

DIR = Path(__file__).parent / "res" / "icons"
# each tool: its icon and its colour (on light, on dark)
TOOL = {"chat": ("sparkles", "#6d4aed", "#a594ff"), "code": ("code-xml", "#0f8f86", "#3fd0c3"), "research": ("search", "#2f6fe4", "#74a7ff"),
        "browser": ("compass", "#0a86a8", "#4fc6e6"), "read": ("scan-text", "#b86e00", "#f2b04a"), "image": ("image", "#d13c86", "#ff86bd"),
        "video": ("clapperboard", "#8447d6", "#c295ff"), "music": ("music", "#d9552b", "#ff9a73"), "speak": ("volume-2", "#1c9254", "#58d492"),
        "clone": ("mic", "#4a5fd9", "#93a3ff")}
# the Agent's tools (agent/tools.py GROUP_INFO) -> whose icon they carry
GROUP = {"pictures": "image", "video": "video", "music": "music", "voice": "speak", "clone": "clone", "research": "research", "browse": "browser", "read": "read"}
OTHER = {"files": ("file-text", "#5f6b85", "#a9b3cb"), "commands": ("square-terminal", "#5f6b85", "#a9b3cb")}


@lru_cache(maxsize=None)
def _svg(name: str) -> str:
    return (DIR / f"{name}.svg").read_text()


@lru_cache(maxsize=600)
def pixmap(name: str, color: str, size: int = 16, dpr: float = 2.0) -> QPixmap:
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(_svg(name).replace("currentColor", color).encode())).render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, role: str = "text") -> QIcon:
    """role: a colour of the theme, or a colour itself."""
    c = theme.C
    i = QIcon(pixmap(name, c.get(role, role), 18))
    i.addPixmap(pixmap(name, c["muted"], 18), QIcon.Disabled)
    return i


def _spaced(i: QIcon, size: int) -> QIcon:
    """The icon with some room on its right: a styled button puts its text directly beside it."""
    out = QIcon()
    for mode in (QIcon.Normal, QIcon.Disabled):
        pm = QPixmap((size + 6) * 2, size * 2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        src = i.pixmap(QSize(36, 36), 1.0, mode)
        p.drawPixmap(QRectF(0, 0, size * 2, size * 2), src, QRectF(src.rect()))
        p.end()
        pm.setDevicePixelRatio(2)
        out.addPixmap(pm, mode)
    return out


def put(w, name: str, role: str = "text", size: int = 16, pad: bool | None = None):
    """An icon on a button, a tick box or a menu entry. It follows the light and the dark look."""
    w.setProperty("icon_name", name)
    w.setProperty("icon_role", role)
    pad = bool(w.text()) and hasattr(w, "setIconSize") if pad is None else pad
    w.setProperty("icon_size", size if pad else 0)
    if hasattr(w, "setIconSize"):
        w.setIconSize(QSize(size + 6 if pad else size, size))
    from PySide6.QtWidgets import QToolButton
    if isinstance(w, QToolButton) and w.text():
        w.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    w.setIcon(_spaced(icon(name, role), size) if pad else icon(name, role))
    return w


def label(name: str, role: str = "muted", size: int = 16) -> QLabel:
    """An icon by itself."""
    w = QLabel()
    w.setProperty("icon_name", name)
    w.setProperty("icon_role", role)
    w.setProperty("icon_size", size)
    w.setPixmap(pixmap(name, theme.C.get(role, role), size))
    return w


def tool_color(mid: str) -> tuple[str, str]:
    """(icon, colour) of a tool page or of one of the Agent's tools."""
    name, light, dark = TOOL.get(GROUP.get(mid, mid)) or OTHER.get(mid) or TOOL["chat"]
    return name, dark if theme.C["dark"] else light


def put_tool(cb: QCheckBox, group: str) -> None:
    name, col = tool_color(group)
    cb.setProperty("icon_tool", group)
    cb.setIconSize(QSize(16, 16))
    cb.setIcon(icon(name, col))


def tile(mid: str, size: int = 40, dpr: float = 2.0) -> QPixmap:
    """A rounded square in the tool's colour with its icon: beside a page's title and on the start page."""
    name, col = tool_color(mid)
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    r = QRectF(0, 0, size, size)
    if mid == "chat":                             # the Agent carries the colours of the logo
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(theme.C["fill"]))
        g.setColorAt(1, QColor(theme.C["fill2"]))
        p.setBrush(g)
        col = "#ffffff"
    else:
        soft = QColor(col)
        soft.setAlphaF(0.20 if theme.C["dark"] else 0.13)
        p.setBrush(soft)
    p.drawRoundedRect(r, size * 0.28, size * 0.28)
    k = round(size * 0.54)
    p.drawPixmap(QRectF((size - k) / 2, (size - k) / 2, k, k), pixmap(name, col, k, dpr), QRectF(0, 0, k * dpr, k * dpr))
    p.end()
    return pm


def refresh() -> None:
    """After changing between light and dark: every icon in its new colour."""
    from PySide6.QtGui import QAction
    for w in QApplication.allWidgets():
        n = w.property("icon_name")
        if n and isinstance(w, QLabel):
            role = w.property("icon_role")
            w.setPixmap(pixmap(n, theme.C.get(role, role), w.property("icon_size")))
        elif n:
            i, size = icon(n, w.property("icon_role")), w.property("icon_size")
            w.setIcon(_spaced(i, size) if size else i)
        elif g := w.property("icon_tool"):
            name, col = tool_color(g)
            w.setIcon(icon(name, col))
        for a in w.actions():
            if isinstance(a, QAction) and (n := a.property("icon_name")):
                a.setIcon(icon(n, a.property("icon_role")))
