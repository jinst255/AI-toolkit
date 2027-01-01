"""How a task looks in the chat: its plan, what it did step by step, and what it made (charts and pictures
drawn in the text, sounds playable, files openable)."""
from __future__ import annotations

import html
import os
import re
import time
import urllib.parse
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QImageReader, QPainter

from .. import theme
from ..widgets import RoundedView

DRAWINGS = (".svg", ".svgz")
PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp") + DRAWINGS
SOUNDS = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".opus")
VIDEOS = (".mp4", ".webm", ".mkv")
PAGES = (".html", ".htm", ".mmd", ".mermaid")      # drawn once by the web view, shown as a picture (snapshots.py)
MAX_W, MAX_H = 1100, 620                           # a chart in the conversation is never bigger than this
SCHEME = "chatpic"
QR_H = 260                                         # big enough for a phone's camera


def took(seconds: float) -> str:
    s = int(seconds)
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    return f"{s // 3600} h {s % 3600 // 60:02d} min"


def button(href: str, label: str, color: str = "", tip: str = "") -> str:
    """A small button in the text (widgets.RoundedView rounds it)."""
    c = theme.C
    return (f"<a href='{html.escape(href, quote=True)}' style='text-decoration:none'" + (f" title='{tip}'" if tip else "") +
            f"><span style='background-color:{RoundedView.bubble(c['chip'], RoundedView.PILL)};color:{color or c['accent']};font-weight:600;"
            f"font-size:medium'>&nbsp;&nbsp;{label}&nbsp;&nbsp;</span></a>")


# ---------------------------------------------------------------------- pictures in the text
_sizes: dict[tuple, QSize] = {}


def _stamp(p: Path) -> int:
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return 0


def natural_size(p: Path) -> QSize:
    """The picture's own size (0 x 0: it cannot be read)."""
    key = (str(p), _stamp(p))
    if key not in _sizes:
        if len(_sizes) > 2000:
            _sizes.clear()
        if p.suffix.lower() in DRAWINGS:
            from PySide6.QtSvg import QSvgRenderer
            r = QSvgRenderer(str(p))
            _sizes[key] = r.defaultSize() if r.isValid() else QSize(0, 0)
        else:
            s = QImageReader(str(p)).size()
            _sizes[key] = s if s.isValid() else QSize(0, 0)
    return _sizes[key]


def shown_width(p: Path, avail: int) -> int:
    """How wide to draw it: a chart fills the column (it can be redrawn at any size), a photo is never blown up."""
    s = natural_size(p)
    if s.isEmpty():
        return 0
    w = min(avail, MAX_W)
    if p.suffix.lower() in DRAWINGS:
        w = min(w, max(s.width(), 160) if s.width() <= 200 else w)      # (an icon stays an icon)
    else:
        w = min(w, s.width())
    tall = QR_H if re.search(r"(^|[-_ ])qr([-_ .]|$)", p.name.lower()) else MAX_H
    return max(16, int(min(w, tall * s.width() / s.height())))


def load_picture(p: Path, w: int) -> QImage:
    """The picture drawn exactly w pixels wide: charts stay sharp, big photos take little memory."""
    s = natural_size(p)
    if s.isEmpty():
        return QImage()
    size = QSize(w, max(1, round(w * s.height() / s.width())))
    if p.suffix.lower() in DRAWINGS:
        from PySide6.QtSvg import QSvgRenderer
        img = QImage(size, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        pt = QPainter(img)
        pt.setRenderHint(QPainter.Antialiasing)
        QSvgRenderer(str(p)).render(pt, QRectF(0, 0, size.width(), size.height()))
        pt.end()
    else:
        img = QImage(str(p))
        if img.isNull():
            return img
        if img.width() > size.width():
            img = img.scaled(size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return _readable(img)


def _readable(img: QImage) -> QImage:
    """A chart with a see-through background and dark text cannot be read on the dark theme (nor a light one on
    the light theme): give it a plain background then."""
    if not img.hasAlphaChannel():
        return img
    small = img.scaled(48, 48, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_ARGB32)
    clear, light, n = 0, 0.0, 0
    for y in range(48):
        for x in range(48):
            q = QColor.fromRgba(small.pixel(x, y))
            if q.alpha() < 40:
                clear += 1
            else:
                light += q.lightnessF()
                n += 1
    if clear < 48 * 48 * 0.15 or not n:
        return img
    light /= n
    if (light < 0.45) if theme.C["dark"] else (light > 0.75):
        out = QImage(img.size(), QImage.Format_ARGB32_Premultiplied)
        out.setDevicePixelRatio(img.devicePixelRatio())
        out.fill(QColor("#ffffff" if theme.C["dark"] else "#1d2129"))
        pt = QPainter(out)
        pt.drawImage(0, 0, img)
        pt.end()
        return out
    return img


def picture_html(p: Path, w: int, link: Path | None = None) -> str:
    """The picture, w wide; a click opens it (or `link`) in the results panel. The address carries the width, so it
    is drawn at that size and not stretched, and the file's time, so a chart that is made again is drawn again.
    (Qt drops a "?w=…" from file:// addresses, so they have their own kind: see picture_of.)"""
    path = p.absolute().as_posix()                 # (C:/... on Windows: it needs a / before it, too)
    return (f"<a href='open:{html.escape(str(link or p), quote=True)}'>"
            f"<img src='{SCHEME}:///{w}/{_stamp(p)}{'' if path.startswith('/') else '/'}{urllib.parse.quote(path)}' width='{w}'></a>")


def picture_of(url) -> tuple[Path, int] | None:
    """(file, width) of an address made by picture_html; None for any other. It must not raise: Qt would ask for the picture
    again and again until the window crashes."""
    if url.scheme() != SCHEME:
        return None
    parts = url.path(url.ComponentFormattingOption.FullyDecoded).split("/", 3)
    if len(parts) != 4 or not parts[1].isdigit():
        return None
    drive = os.name == "nt" and re.match(r"[A-Za-z]:/", parts[3])
    return Path(parts[3] if drive else "/" + parts[3]), int(parts[1])


# ---------------------------------------------------------------------- files
def chip(href: str, icon: str, name: str) -> str:
    """A file as a small tinted chip."""
    c = theme.C
    return (f"<a href='{href}' style='text-decoration:none;color:{c['text']}'>"
            f"<span style='background-color:{RoundedView.bubble(c['chip'], RoundedView.PILL)}'>&nbsp;{icon}&nbsp;{html.escape(name)}&nbsp;</span></a>")


def file_html(ws: Path, rel: str) -> str:
    """A result file as a chip that opens in the results panel."""
    p = ws / rel
    e = html.escape
    suf = p.suffix.lower()
    if not p.exists():
        return f"<span style='color:{theme.C['muted']}'>{e(rel)} (renamed or removed)</span>"
    href = e(str(p), quote=True)
    if suf in SOUNDS:
        return chip(f"play:{href}", "▶", rel)
    icon = "🎬" if suf in VIDEOS else "🖼" if suf in PICTURES else "📊" if suf in (".mmd", ".mermaid") else \
        "🌐" if suf in (".html", ".htm") else "📄"
    return chip(f"open:{href}", icon, rel)


def _unique(ws: Path, files: list[str]) -> list[str]:
    """One entry per file: a picture copied into an app's folder is the same file (a hard link), shown once."""
    seen, out = set(), []
    for f in files:
        try:
            st = (ws / f).stat()
            key = (st.st_dev, st.st_ino)
        except OSError:
            key = f
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out


def files_html(ws: Path, files: list[str], avail: int = 640, made: dict | None = None, skip: set = frozenset(),
               snapshot=None) -> str:
    """What a task made. Charts are drawn in the conversation, big enough to read; several generated pictures
    (made: file -> how it was made) sit two by two; the rest are chips. skip: files the answer shows already.
    snapshot(path): a picture of a web page or diagram, None while there is none."""
    files = _unique(ws, files)
    if not files:
        return ""
    c = theme.C
    big: list[tuple[str, Path]] = []
    grid: list[str] = []
    rest: list[str] = []
    for f in files:
        p = ws / f
        suf = p.suffix.lower()
        if suf in PICTURES and p.exists() and not natural_size(p).isEmpty():
            if p.resolve() not in skip:
                if f in (made or {}):
                    grid.append(f)
                else:
                    big.append((f, p))
            continue
        shot = snapshot(p) if snapshot and suf in PAGES and p.exists() else None
        if shot:
            big.append((f, shot))
        rest.append(f)                     # (a page keeps its chip: that is what opens the live one)
    if len(grid) == 1:
        big.insert(0, (grid[0], ws / grid[0]))
        grid = []
    grid = [f for f, p in big[8:] if p == ws / f] + grid
    out = ""
    for f, p in big[:8]:
        w = shown_width(p, avail)
        out += (f"<p style='margin:12px 0 0 0'>{picture_html(p, w, ws / f)}</p>"
                f"<p style='margin:0 0 6px 0;font-size:small;color:{c['muted']}'>{html.escape(f)}</p>")
    if grid:
        half = min(avail, MAX_W) // 2 - 10
        cells = [f"<td valign='top'>{picture_html(ws / f, shown_width(ws / f, half))}"
                 f"<br><span style='font-size:small;color:{c['muted']}'>{html.escape(f)}</span></td>" for f in grid]
        out += "<table cellspacing='6'>" + "".join(
            "<tr>" + "".join(cells[i:i + 2]) + "</tr>" for i in range(0, len(cells), 2)) + "</table>"
    if rest:
        out += "<p style='line-height:180%'>" + " &nbsp; ".join(file_html(ws, f) for f in rest) + "</p>"
    return out


# ---------------------------------------------------------------------- the plan
def plan_html(plan: list[dict]) -> str:
    if not plan:
        return ""
    c = theme.C
    e = html.escape
    mark = {"done": ("✓", c["on"]), "doing": ("●", c["accent"]), "skipped": ("–", c["muted"])}
    done = sum(s["status"] in ("done", "skipped") for s in plan)
    rows = []
    for s in plan:
        sign, col = mark.get(s["status"], ("○", c["muted"]))
        note = f"<br><span style='color:{c['muted']};font-size:small'>{e(s['note'])}</span>" if s.get("note") else ""
        style = f"color:{c['muted']}" if s["status"] in ("done", "skipped") else \
            "font-weight:600" if s["status"] == "doing" else ""
        rows.append(f"<tr><td valign='top' width='22' style='color:{col}'><b>{sign}</b></td>"
                    f"<td valign='top' style='{style}'>{e(s['step'])}{note}</td></tr>")
    return (f"<p style='margin:12px 0 2px 0'><b>Plan</b> <span style='color:{c['muted']}'>· {done} of "
            f"{len(plan)} done</span></p><table cellspacing='0' cellpadding='3'>" + "".join(rows) + "</table>")


# ---------------------------------------------------------------------- the steps
HIDDEN = ("update_plan", "finish")          # the plan has its own list, and "finished" is the state of the task
DONE_WORD = {"research": "Researched", "browse_web": "Browsed the web", "make_picture": "Made a picture",
             "make_video": "Made a video", "make_song": "Made a song", "speak": "Read aloud", "look_at": "Looked at"}
SAYS = ("check_app", "make_zip", "share_on_wifi", "combine_media")      # their first line of result is worth a line


def _icon_and_text(text: str) -> tuple[str, str]:
    """describe() lines start with an emoji: split it off for its own column."""
    head, _, rest = text.partition(" ")
    if head and not head[0].isalnum() and rest:
        return head, rest
    return "•", text


def count(log: list[dict]) -> int:
    """The steps a person would count: what the tools did, without the plan's own upkeep."""
    return sum(1 for x in log if x["kind"] == "tool" and x.get("name") not in HIDDEN)


def last_step(log: list[dict]) -> str:
    x = next((x for x in reversed(log) if x["kind"] == "tool" and x.get("name") not in HIDDEN), None)
    if not x:
        return ""
    icon, verb, what, _f = _words(x)
    return f"{icon} {html.escape((verb + ' ' + what).strip()[:90])}"


def _plain(text: str) -> str:
    """The model's words on one line, without markdown signs."""
    return re.sub(r"(\*\*|__|`)", "", re.sub(r"^#+\s*", "", " ".join(text.split())))


def _words(x: dict) -> tuple[str, str, str, str]:
    """(icon, what was done, to what, the file it was done to) of one tool use."""
    icon, text = _icon_and_text(x["text"])
    name = x.get("name")
    if name == "run_command":
        if x.get("about"):
            return icon, x["about"], "", ""
        text = re.sub(r"^cd\s+\S+\s*(&&|;)\s*", "", text)
        # (older logs kept only the start of the command, which was the folder)
        return (icon, "Ran a command", "", "") if re.match(r"^cd\s+\S*…?$", text) else (icon, "Ran", text, "")
    if name in ("write_file", "edit_file", "read_file"):
        verb, _, f = text.partition(" ")
        if text.startswith("Added to "):
            verb, f = "Added to", text[9:]
        return icon, verb, "", f
    if name in DONE_WORD and ": " in text:
        verb, _, what = text.partition(": ")
        if name == "look_at":
            return icon, verb, "", ""
        return icon, DONE_WORD[name], what, ""
    if ": " in text:
        verb, _, what = text.partition(": ")
        return icon, verb, what, ""
    return icon, text, "", ""


def _result(x: dict) -> str:
    """What the tool said back, without the wrapping meant for the model."""
    r = (x.get("result") or "").strip()
    r = re.sub(r"^\[The text below comes from the internet[^\]]*\]\s*", "", r)
    return re.sub(r"^exit code 0\n?", "", r).strip()


def _detail(xs: list[dict]) -> str:
    """What a click on a step shows: the whole request, and the start of the result."""
    x = xs[0]
    if x.get("name") == "edit_file":
        return "\n".join(_result(y) for y in xs)
    parts = [x["detail"]] if x.get("detail") else []
    if x.get("name") not in ("write_file", "read_file", "list_files"):
        icon, text = _icon_and_text(x["text"])
        if not parts and len(text) > 80 and not text.startswith("cd "):
            parts.append(text)
        for y in xs:
            r = _result(y)
            if r:
                parts.append(r + (" …" if len(y.get("result") or "") >= 600 else ""))
    return "\n\n".join(parts)[:3000]


def _problem(x: dict) -> tuple[str, bool]:
    """(a short note when a step did not go well, is it an error)."""
    r = (x.get("result") or "").strip()
    if not x.get("ok", True):
        why = " ".join(r.removeprefix("Error:").split())
        return f"did not work: {why[:110]}{'…' if len(why) > 110 else ''}", True
    m = re.match(r"exit code (-?\d+)( \([^)]*\))?", r)
    if m and m.group(1) != "0":
        return f"ended with an error (exit code {m.group(1)}{m.group(2) or ''})", False
    return "", False


def steps_html(log: list[dict], ws: Path, last: int | None = None, tid: str = "", opened: set = frozenset(),
               avail: int = 640) -> str:
    """What the Agent did. The model's own words are the headings, and what it did for each is listed under them;
    the same thing done several times in a row is one line. A click on a line shows the whole request and the
    result (opened: the lines that are open, as "task:time"). last: only the newest lines (the live view)."""
    c = theme.C
    e = html.escape
    rows: list[tuple[str, list[dict]]] = []
    for x in log:
        k = x["kind"]
        if k == "tool" and x.get("name") not in HIDDEN:
            if rows and rows[-1][0] == "tool" and rows[-1][1][0]["text"] == x["text"] and \
                    rows[-1][1][0].get("ok", True) == x.get("ok", True) and \
                    (x.get("name") != "run_command" or _words(x)[1] == "Ran a command"):
                rows[-1][1].append(x)
            else:
                rows.append(("tool", [x]))
        elif k in ("assistant", "user", "info", "error") and x["text"].strip():
            rows.append((k, [x]))
    if not rows:
        return ""
    total = len(rows)
    if last is not None and total > last:
        rows = rows[-last:]

    def key(x: dict) -> str:
        return f"{tid}:{x['t']}"

    def fold(x: dict, inner: str, can: bool) -> str:
        """The line as a click target with a small arrow, when there is more to see."""
        if not can or not tid:
            return inner
        return (f"<a href='step:{key(x)}' style='text-decoration:none;color:{c['text']}'>{inner}"
                f"<span style='color:{c['muted']};font-size:large'>&nbsp;{'▾' if key(x) in opened else '▸'}</span></a>")

    def box(text: str) -> str:
        return (f"<table width='100%' cellspacing='0' cellpadding='9' bgcolor='{RoundedView.bubble(c['code'])}' style='margin:4px 0 6px 0'>"
                f"<tr><td style='font-size:small;white-space:pre-wrap'>{e(text)}</td></tr></table>")

    out = []
    if total > len(rows):
        out.append(f"<tr><td></td><td colspan='2'>"
                   f"<a href='steps:{tid}' style='color:{c['accent']}'>▸ {total - len(rows)} earlier</a></td></tr>")
    rewind_shown: set = set()
    for i, (kind, xs) in enumerate(rows):
        x = xs[0]
        when = time.strftime("%H:%M", time.localtime(x["t"]))
        right = f"<span style='color:{c['muted']};font-size:small'>{when}</span>"
        if kind == "assistant":
            t = _plain(x["text"])
            long = len(t) > 180
            body = fold(x, f"<b>{e(t[:180].rstrip())}{'…' if long else ''}</b>", long)
            if long and key(x) in opened:
                body += box(x["text"].strip())
            pad = "14px" if i else "4px"
            out.append(f"<tr><td colspan='2' style='padding-top:{pad}'>{body}</td>"
                       f"<td valign='top' align='right' width='92' style='padding-top:{pad}'>{right}</td></tr>")
            continue
        icon, detail = "", ""
        if kind == "tool":
            icon, verb, what, f = _words(x)
            secs = sum(y.get("seconds") or 0 for y in xs)
            line = e(verb)
            if what:
                what = what if len(what) <= 78 else what[:76].rstrip(" .…") + "…"
                line += f" <span style='color:{c['muted']}'>{e(what)}</span>"
            detail = _detail(xs)
            body = fold(x, line, bool(detail) and not f)
            if f:                                    # the file's name opens the file; the arrow opens the details
                href = e(str(ws / f), quote=True)
                body = (f"{line} " + (f"<a href='open:{href}' style='color:{c['accent']}'>{e(f)}</a>"
                                      if (ws / f).exists() else e(f)))
                if detail:
                    body += fold(x, "", True)
            if len(xs) > 1:
                body += f" <span style='color:{c['muted']}'>× {len(xs)}</span>"
            note, bad = _problem(xs[-1])
            if note:
                body += f"<br><span style='font-size:small;color:{c['danger'] if bad else c['muted']}'>{e(note)}</span>"
            elif x.get("name") in SAYS and _result(x):
                body += (f"<br><span style='font-size:small;color:{c['muted']}'>"
                         f"{e(_result(x).splitlines()[0][:160])}</span>")
            made = [g for y in xs for g in y.get("files") or [] if g != f]
            pics = [g for g in made if Path(g).suffix.lower() in PICTURES and (ws / g).exists()]
            if pics:
                w = min(300, avail // 2)
                body += "<br>" + " &nbsp;".join(picture_html(ws / g, shown_width(ws / g, w)) for g in pics[:6])
            other = [g for g in made if g not in pics]
            if other:
                body += "<br>" + " &nbsp;".join(file_html(ws, g) for g in other[:8])
            if secs >= 5:
                right = f"<span style='color:{c['muted']};font-size:small'>{took(secs)}</span>"
            else:
                right = ""
            ck = x.get("ckpt")
            if tid and ck is not None and ck not in rewind_shown:
                rewind_shown.add(ck)                 # (one link per step of the model; it may use several tools)
                right += (f"&nbsp;&nbsp;<a href='rewind:{tid}:{ck}' style='color:{c['muted']}' title='Rewind: go back to "
                          "just before this step, the conversation and the files'>↶</a>")
        elif kind == "user":
            icon, body = "🙋", f"<b>You:</b> {e(x['text'][:300])}"
        elif x["text"].startswith("Fresh-eyes review found"):
            icon, detail = "🔍", x["text"].partition(":")[2].strip()
            body = fold(x, "A second look at the work found things to fix", True)
        else:
            t = x["text"]
            icon, detail = ("⚠️", t) if kind == "error" else ("ℹ️", t)
            col = c["danger"] if kind == "error" else c["muted"]
            body = fold(x, f"<span style='color:{col}'>{e(t[:180])}{'…' if len(t) > 180 else ''}</span>", len(t) > 180)
        if detail and key(x) in opened:
            body += box(detail)
        out.append(f"<tr><td valign='top' width='26'>{icon}</td><td valign='top'>{body}</td>"
                   f"<td valign='top' align='right' width='92'>{right}</td></tr>")
    return ("<p style='margin:14px 0 2px 0'><b>Steps</b></p>"
            "<table width='100%' cellspacing='0' cellpadding='3'>" + "".join(out) + "</table>")
