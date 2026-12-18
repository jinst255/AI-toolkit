"""Mouse and keyboard only: use a page without running anything in it.

The normal way (kit_browser.py) puts numbers on the page's buttons with a small script. Here nothing touches the page:
what is on it comes from the browser's accessibility tree (what a screen reader gets: every control with its label, and
whether it is ticked), and every action is a real mouse click, wheel turn or key press at the control's place."""
from __future__ import annotations

import re
import time

BOXES = {"textbox", "searchbox", "spinbutton"}
CONTROLS = BOXES | {"button", "link", "radio", "checkbox", "combobox", "listbox", "tab", "menuitem", "switch", "slider",
                    "menuitemcheckbox", "menuitemradio", "option", "treeitem"}
BREAKS = {"paragraph", "heading", "listitem", "row", "group", "radiogroup", "form", "main", "article", "region", "table",
          "LayoutTableRow", "Section", "generic", "figure", "blockquote"}
PART = 9000                 # characters of the page shown at once
MAX_NODES = 12_000


DRAWN = re.compile(r"^[○●◯◉◎☐☑☒✓✔]\s*")        # a round button that the page draws itself


def _val(x) -> str:
    v = (x or {}).get("value")
    return "" if v is None else re.sub(r"\s+", " ", str(v)).strip()


class Hands:
    def __init__(self, browser) -> None:
        self.b = browser
        self.nodes: dict[int, dict] = {}          # number -> where the control is
        self.sessions: dict = {}
        self.parts: list[str] = []
        self.title = ""

    # ------------------------------------------------------------ reading
    def _session(self, target):
        """The debugging connection of a page, or of a frame that has a process of its own."""
        s = self.sessions.get(target)
        if s is None:
            s = self.sessions[target] = self.b.ctx.new_cdp_session(target)
        return s

    def _trees(self, page):
        """(session, nodes, frame) of the page and of the frames in it that hold something."""
        main = self._session(page)
        yield main, main.send("Accessibility.getFullAXTree")["nodes"], None
        for f in page.frames[1:9]:
            if not f.url.startswith("http"):
                continue
            try:
                s = self._session(f)               # (only a frame of another site has its own; the others raise)
                yield s, s.send("Accessibility.getFullAXTree")["nodes"], f
            except Exception:  # noqa: BLE001
                self.sessions.pop(f, None)
                try:
                    fid = self._frame_id(main, f)
                    if fid:
                        yield main, main.send("Accessibility.getFullAXTree", {"frameId": fid})["nodes"], None
                except Exception:  # noqa: BLE001 - it is loading, or gone
                    pass

    @staticmethod
    def _frame_id(session, frame) -> str:
        def walk(t):
            if t["frame"].get("url", "").split("#")[0] == frame.url.split("#")[0]:
                return t["frame"]["id"]
            return next((x for c in t.get("childFrames", []) if (x := walk(c))), "")
        return walk(session.send("Page.getFrameTree")["frameTree"])

    def read(self, page) -> str:
        """The page as lines, in reading order: its text, and its controls as [n] radio "4/13" (chosen)."""
        self.nodes, n, lines, self.title = {}, 0, [], ""
        for session, nodes, frame in self._trees(page):
            by = {x["nodeId"]: x for x in nodes[:MAX_NODES]}
            if not by:
                continue
            root = nodes[0]
            if frame is None and not self.title:
                self.title = _val(root.get("name"))
            else:
                lines.append("(in a frame of the page:)")
            stack, cur, last = [(root["nodeId"], False)], "", ""

            def flush() -> None:
                nonlocal cur
                t, cur = DRAWN.sub("", cur.strip()), ""
                if t and t != last:                # (the words of a control are not said twice)
                    lines.append(t)

            while stack:
                nid, closing = stack.pop()
                if closing:
                    flush()
                    continue
                x = by.get(nid)
                if x is None:
                    continue
                role, name = _val(x.get("role")), _val(x.get("name"))
                kids = [(k, False) for k in reversed(x.get("childIds") or [])]
                if x.get("ignored"):
                    stack += kids
                    continue
                if role in CONTROLS and x.get("backendDOMNodeId"):
                    props = {p["name"]: p["value"].get("value") for p in x.get("properties") or []}
                    name = DRAWN.sub("", name)
                    flush()
                    if lines and lines[-1] == name:           # (its label, just before it)
                        lines.pop()
                    n += 1
                    self.nodes[n] = {"s": session, "id": x["backendDOMNodeId"], "role": role, "name": name, "frame": frame,
                                     "up": self._ups(by, x), "protected": "protected" in str(props.get("settable", ""))}
                    s = f'[{n}] {role} "{name[:160]}"'
                    v = _val(x.get("value"))
                    if role in BOXES | {"combobox", "slider", "listbox"}:
                        hint = str(props.get("placeholder") or "") or _val(x.get("description"))
                        s += f' = "{v[:200]}"' if v else f" (empty, hint: {hint[:80]})" if hint and hint != name else " (empty)"
                    if props.get("checked") in ("true", True):
                        s += " (chosen)"
                    if props.get("selected") is True:
                        s += " (selected)"
                    if props.get("disabled"):
                        s += " (disabled)"
                    if props.get("required"):
                        s += " (required)"
                    if role == "link" and props.get("url"):
                        self.nodes[n]["url"] = props["url"]
                        u = str(props["url"])
                        self.b.addresses.add(self.b.same(u))
                        if len(u) > 150:                       # (never a cut address that looks whole)
                            self.b.long[self.b.same(u)] = u
                        s += f" -> {u}" if len(u) <= 200 else f" -> {u[:160]}… (long: click it instead of typing it)"
                    lines.append(s)
                    last = name
                    if role in ("combobox", "listbox"):       # a drop-down: its options are listed with it
                        opts = self._options(by, x)
                        if opts:
                            lines[-1] += " options: " + " | ".join(opts[:30])
                    continue
                if role == "StaticText":
                    if name and name != last:
                        cur += (" " if cur else "") + name
                    continue
                if role == "image" and name:
                    cur += f" (picture: {name[:120]})"
                    continue
                if role == "math" and name:            # (a formula is read as one thing)
                    cur += f" {name}"
                    continue
                if role in ("cell", "gridcell", "columnheader", "rowheader") and cur:
                    cur += " |"
                if role in BREAKS:
                    flush()
                    stack.append((nid, True))
                stack += kids
            flush()
        self.parts, cur = [], ""
        for x in lines:
            if len(cur) + len(x) > PART and cur:
                self.parts.append(cur)
                cur = ""
            cur += x + "\n"
        self.parts.append(cur)
        return "\n".join(lines)

    @staticmethod
    def _ups(by: dict, x: dict) -> list[int]:
        """The controls around it: a hidden round button is clicked on its label."""
        out = []
        for _ in range(4):
            x = by.get(x.get("parentId"))
            if x is None:
                break
            if x.get("backendDOMNodeId"):
                out.append(x["backendDOMNodeId"])
        return out

    @staticmethod
    def _options(by: dict, x: dict) -> list[str]:
        out, todo = [], list(x.get("childIds") or [])
        while todo and len(out) < 60:
            y = by.get(todo.pop(0))
            if y is None:
                continue
            if _val(y.get("role")) in ("option", "menuitem"):
                out.append(_val(y.get("name"))[:60])
            else:
                todo = list(y.get("childIds") or []) + todo
        return out

    # ------------------------------------------------------------ mouse and keyboard
    def node(self, n: int) -> dict:
        x = self.nodes.get(int(n))
        if x is None:
            raise RuntimeError(f"there is no element [{n}] now: look at the latest list")
        return x

    def _box(self, x: dict):
        """Where it is on the screen: (left, top, width, height), or None when it has no place of its own."""
        for i, nid in enumerate([x["id"], *x["up"]]):
            try:
                quads = x["s"].send("DOM.getContentQuads", {"backendNodeId": nid})["quads"]
            except Exception:  # noqa: BLE001
                continue
            for q in quads:
                w, h = max(q[0::2]) - min(q[0::2]), max(q[1::2]) - min(q[1::2])
                if w >= 4 and h >= 4 and (i == 0 or w * h < 90_000):
                    left, top = min(q[0::2]), min(q[1::2])
                    if x["frame"] is not None:
                        try:
                            fb = x["frame"].frame_element().bounding_box()
                            left, top = left + fb["x"], top + fb["y"]
                        except Exception:  # noqa: BLE001
                            pass
                    return left, top, w, h
        return None

    def place(self, n: int, page) -> tuple[float, float]:
        """Turn the wheel until it is in view; the middle of it (the left end of a long line)."""
        x = self.node(n)
        size = page.viewport_size
        if not size:                               # (the user's own Chrome: the size they gave the window)
            v = self._session(page).send("Page.getLayoutMetrics")["cssVisualViewport"]
            size = {"width": v["clientWidth"], "height": v["clientHeight"]}
        before = None
        for turn in range(14):
            b = self._box(x)
            if b is None:
                break
            left, top, w, h = b
            y = top + min(h, 60) / 2
            if 60 <= y <= size["height"] - 60:
                return left + min(w / 2, 120), y
            if before is not None and abs(before - top) < 1:      # the page does not move: a list inside it does
                try:
                    x["s"].send("DOM.scrollIntoViewIfNeeded", {"backendNodeId": x["id"]})
                except Exception:  # noqa: BLE001
                    break
            before = top
            page.mouse.move(size["width"] / 2, size["height"] / 2)
            page.mouse.wheel(0, max(-1600, min(1600, y - size["height"] / 2)))
            time.sleep(0.35)
        raise RuntimeError(f"[{n}] could not be brought into view")

    def click(self, n: int, page, times: int = 1) -> None:
        x, y = self.place(n, page)
        page.mouse.move(x, y, steps=6)
        time.sleep(0.08)
        page.mouse.click(x, y, click_count=times)
        time.sleep(0.25)

    def type(self, n: int, text: str, page) -> None:
        self.click(n, page)
        page.keyboard.press("Control+A")
        page.keyboard.press("Delete")
        page.keyboard.type(text, delay=25)
        time.sleep(0.2)

    def choose(self, n: int, option: str, page) -> None:
        """A drop-down: focus it, then type the option's words, as a person would."""
        self.click(n, page)
        page.keyboard.type(option, delay=25)
        page.keyboard.press("Enter")
        time.sleep(0.3)

    def is_password(self, n: int) -> bool:
        x = self.node(n)
        try:
            a = x["s"].send("DOM.describeNode", {"backendNodeId": x["id"]})["node"].get("attributes") or []
            return dict(zip(a[0::2], a[1::2])).get("type", "").lower() == "password"
        except Exception:  # noqa: BLE001
            return False

    def picture(self, page) -> bytes:
        import base64
        r = self._session(page).send("Page.captureScreenshot", {"format": "jpeg", "quality": 60})
        return base64.b64decode(r["data"])

    def at(self, x: float, y: float, page) -> str:
        """The name of the control at a place, for the "ask before Submit" check."""
        best, size = "", 1e9
        for v in self.nodes.values():
            b = self._box(v)
            if b and b[0] <= x <= b[0] + b[2] and b[1] <= y <= b[1] + b[3] and b[2] * b[3] < size:
                best, size = v["name"], b[2] * b[3]
        return best
