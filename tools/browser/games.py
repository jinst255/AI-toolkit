"""Games and other things that go on by themselves: several timed moves in one step, and a clock that stands still
while the model thinks.

A model needs seconds for each turn; a game does not wait for it. The page's clock (animation frames, timers, the time it
reads) is therefore stopped between two turns and runs at its normal speed while the moves are made. The game sees no jump
in time. The page itself is not changed: no score, no position, nothing a player could not do with keys and a mouse."""
from __future__ import annotations

import json
import os
import re
import time
from urllib.parse import urlsplit

MOST_MOVES = 30
MOST_SECONDS = 60
GAME = re.compile(r"\b(games?|play|playing|high ?score|level \d+)\b", re.I)

CLOCK_JS = r"""() => {
  if (window.__kitClock) return;
  const now = performance.now.bind(performance), raf = window.requestAnimationFrame.bind(window), RealDate = Date;
  const setT = window.setTimeout.bind(window), setI = window.setInterval.bind(window);
  const caf = window.cancelAnimationFrame.bind(window), clrT = window.clearTimeout.bind(window), clrI = window.clearInterval.bind(window);
  let off = 0, at = null, waiting = [], ids = 1e9; const gone = new Set(), frames = new Map();
  const time = () => (at === null ? now() : at) - off;
  const base = RealDate.now() - now();
  Object.defineProperty(performance, 'now', {value: time, configurable: true, writable: true});
  window.Date = new Proxy(RealDate, {
    construct: (T, a) => a.length ? Reflect.construct(T, a) : new T(base + time()),
    apply: () => new RealDate(base + time()).toString(),
    get: (T, k) => k === 'now' ? () => Math.round(base + time()) : Reflect.get(T, k)});
  window.requestAnimationFrame = f => {
    const id = ++ids;
    const run = () => { frames.delete(id); if (at !== null) waiting.push([id, run]); else if (!gone.delete(id)) f(time()); };
    frames.set(id, raf(run)); return id; };
  window.cancelAnimationFrame = id => { if (frames.has(id)) { caf(frames.get(id)); frames.delete(id); } else if (id > 1e9) gone.add(id); else caf(id); };
  const call = (f, a) => typeof f === 'function' ? f(...a) : (0, eval)(f);
  window.setTimeout = (f, ms, ...a) => {
    const id = ++ids;
    const run = () => { frames.delete(id); if (at !== null) waiting.push([id, run]); else if (!gone.delete(id)) call(f, a); };
    frames.set(id, setT(run, ms)); return id; };
  window.clearTimeout = window.clearInterval = id => {
    if (frames.has(id)) { clrT(frames.get(id)); clrI(frames.get(id)); frames.delete(id); } else if (id > 1e9) gone.add(id); else { clrT(id); clrI(id); } };
  window.setInterval = (f, ms, ...a) => { const id = ++ids; frames.set(id, setI(() => { if (at === null) call(f, a); }, ms)); return id; };
  window.__kitClock = {
    stop: () => { if (at === null) at = now(); },
    go: () => { if (at === null) return; off += now() - at; at = null; const w = waiting; waiting = []; for (const [, r] of w) raf(r); }};
}"""

PLAY = {"type": "function", "function": {
    "name": "play", "description": "For a game, or anything else that moves by itself: makes up to 30 timed moves one after the other, "
    "then shows a picture. Keys can be held down. The game stands still while you think, so there is no hurry: plan from the "
    "picture, then give a whole series of moves.",
    "parameters": {"type": "object", "properties": {
        "moves": {"type": "array", "items": {"type": "object", "properties": {
            "keys": {"type": "array", "items": {"type": "string"}, "description": "held down together, e.g. [\"ArrowDown\"] or [\"ArrowUp\", \"ArrowLeft\"]; "
                     "also \"Space\", \"Enter\", \"a\""},
            "click": {"type": "string", "description": "instead of keys: what to click, in words, e.g. \"the red SELL button\""},
            "seconds": {"type": "number", "description": "how long the keys or the mouse button stay down (0.05 for a tap); without keys: "
                        "just let the game run this long"}}}},
        "repeat": {"type": "integer", "description": "do the whole series this many times (1 to 10)"},
        "found": {"type": "string", "description": "what you learned about the game and must not forget: the controls, how far one second of a key "
                  "goes, where shops are, your goal now, fuel or lives left"}}, "required": ["moves"]}}}

HOW = """
- A GAME: read its instructions or controls first. Use play, not press_key. Begin with one short move at a time and compare the
  pictures, to learn how far one second of each key goes; keep that in "found". Then give longer series. Look at fuel, health, time and
  money in every picture and turn back in time. When a move does nothing twice, something is in the way: try another. Walk into
  buildings and up to things with the keys; click only buttons and menus. Do not stop while there is time: keep going for the goal."""


def size_of(page) -> dict:
    """How big the page is on the screen (the user's own Chrome has the size the user gave it)."""
    if page.viewport_size:
        return page.viewport_size
    try:
        w, h = page.evaluate("() => [innerWidth, innerHeight]")
        return {"width": w, "height": h}
    except Exception:  # noqa: BLE001
        return {"width": 1180, "height": 800}


def frames(page) -> list:
    return [f for f in page.frames if not f.is_detached()][:12]


BOARD_JS = """() => {
  let best = null, size = 0;
  const all = (root) => { for (const e of root.querySelectorAll('canvas, embed, object, ruffle-player, ruffle-embed, ruffle-object')) {
      const r = e.getBoundingClientRect(), s = Math.min(r.width, innerWidth) * Math.min(r.height, innerHeight);
      if (s > size) { size = s; best = e; } } };
  all(document);
  return [best, size]; }"""


def board(page):
    """The game on the page: (its frame, its drawing area, size in pixels), or None."""
    best = None
    for f in frames(page):
        try:
            size = f.evaluate(f"() => ({BOARD_JS})()[1]")
            if size > (best[1] if best else 0):
                best = (f, size)
        except Exception:  # noqa: BLE001
            pass
    if best is None or best[1] < 90_000:           # (300 x 300)
        return None
    return best[0], best[0].evaluate_handle(f"() => ({BOARD_JS})()[0]").as_element(), best[1]


def take_keyboard(page) -> None:
    """Keys go to what was clicked last, for example the page's Fullscreen button: give them to the game. (Without a click: that would be a move.)"""
    try:
        f, e, _ = board(page) or (None, None, 0)
        if e is not None and not f.evaluate("e => document.hasFocus() && (document.activeElement === e || e.contains(document.activeElement))", e):
            f.evaluate("e => { if (!e.hasAttribute('tabindex')) e.setAttribute('tabindex', '0'); e.focus({preventScroll: true}); }", e)
    except Exception:  # noqa: BLE001 - then the keys go where they went before
        pass


def clock(page, what: str) -> None:
    """what: "stop" or "go". A frame that cannot be reached just keeps running."""
    for f in frames(page):
        try:
            if what == "stop":
                f.evaluate(CLOCK_JS)
            f.evaluate(f"() => window.__kitClock && window.__kitClock.{what}()")
        except Exception:  # noqa: BLE001
            pass


def awake(page) -> None:
    """Until the game draws again after it stood still. On Windows that takes a third of a second and more in a frame: a short press would be over
    before the game looks at its keys."""
    try:
        (board(page) or (page,))[0].evaluate("() => new Promise(r => { requestAnimationFrame(r); setTimeout(r, 1500); })")
    except Exception:  # noqa: BLE001
        pass


def hold_from_start(page) -> None:
    """Timers a game set before its first move cannot be held. When the same game is opened again in this tab, its clock is there first."""
    hosts = sorted({urlsplit(f.url).hostname or "" for f in frames(page)} - {""})
    page.add_init_script(f"if ({json.dumps(hosts)}.includes(location.hostname)) ({CLOCK_JS})();")


def place(x, y=None) -> tuple[float, float] | None:
    """Where to click, however the model wrote it: 345 and 586, [345, 586] in one of them, or "345, y=586"."""
    got = []
    for v in (x, y):
        if isinstance(v, (int, float)):
            got.append([float(v)])
        elif v is not None:
            got.append([float(n) for n in re.findall(r"\d+(?:\.\d+)?", str(v))])
    one = next((g for g in got if len(g) in (2, 4)), None)
    if one:                                    # (4: the corners of a box; its middle)
        return (one[0], one[1]) if len(one) == 2 else ((one[0] + one[2]) / 2, (one[1] + one[3]) / 2)
    return (got[0][0], got[1][0]) if len(got) == 2 and got[0] and got[1] else None


def tidy(moves, repeat) -> list[tuple[list[str], tuple | None, float]]:
    """What the model wrote, as (keys, place, seconds): never longer than a minute altogether."""
    out, total = [], 0.0
    for m in (moves if isinstance(moves, list) else [moves])[:MOST_MOVES]:
        if not isinstance(m, dict):
            continue
        keys = m.get("keys") or m.get("key") or []
        keys = [keys] if isinstance(keys, str) else [str(k) for k in keys]
        keys = [{"up": "ArrowUp", "down": "ArrowDown", "left": "ArrowLeft", "right": "ArrowRight", " ": "Space",
                 "space": "Space", "spacebar": "Space", "enter": "Enter"}.get(k.lower(), k) for k in keys][:4]
        at = place(m.get("x"), m.get("y"))
        try:
            secs = max(0.03, min(10.0, float(m.get("seconds") or (0.08 if keys or at else 0.5))))
        except (TypeError, ValueError):
            secs = 0.1
        out.append((keys, at, secs))
    if not out:
        raise RuntimeError("play needs moves, e.g. [{\"keys\": [\"ArrowDown\"], \"seconds\": 1}]")
    done = []
    for move in out * max(1, min(10, int(repeat or 1))):
        if total + move[2] > MOST_SECONDS:
            break
        total += move[2]
        done.append(move)
    return done


def play(page, moves: list, stopped, allowed) -> int:
    """Makes the moves in real time. stopped(): the user pressed Stop. allowed(x, y): may this place be clicked? (raises if not)"""
    if any(keys for keys, _, _ in moves):
        take_keyboard(page)
    clock(page, "go")
    if os.name == "nt":
        awake(page)
    n = 0
    try:
        for keys, at, secs in moves:
            if stopped() or page.is_closed():
                break
            if at:
                size = size_of(page)
                x, y = (max(0, min(1000, v)) * size[s] / 1000 for v, s in zip(at, ("width", "height")))
                allowed(x, y)
                page.mouse.move(x, y)
                page.mouse.down()
            for k in keys:
                page.keyboard.down(k)
            end = time.time() + secs
            while (left := end - time.time()) > 0 and not stopped():
                time.sleep(min(left, 0.1))
            for k in reversed(keys):
                page.keyboard.up(k)
            if at:
                page.mouse.up()
            n += 1
        time.sleep(0.12)
    finally:
        if not page.is_closed():
            clock(page, "stop")
    return n
