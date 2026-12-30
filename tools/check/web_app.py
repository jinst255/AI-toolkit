"""Try a web page or app the Agent made, the way a person would, and report what went wrong (JSON on stdout).

    python web_app.py <index.html> <root folder> <screenshot.png> [watch|-] [steps.json]

Serves the root folder on 127.0.0.1 only, with the same headers as the kit's Wi-Fi share (so ES modules,
WebAssembly and fetch() behave as on the phone), and opens it in the kit's own Chromium (no internet: anything
not inside the root folder is blocked; a test pattern stands in for the camera and a tone for the microphone).
It waits for the page to settle, clicks the middle and presses a few keys (games often start that way), and
reports: JavaScript errors, files it asked for that are missing or outside the folder, blocked internet requests,
the title, what is visible (text, canvases, pictures), whether anything moves, how long the page froze (buttons
lag then), whether it fits a phone screen, and whether it can be installed as an app (manifest, icons, service
worker). Saves a screenshot. "watch" shows the browser window (slowed down) so the user can follow along.

With steps, the page is loaded again and used for real: [{"do": "click", "on": "Start"}, {"do": "upload", "on":
"#file", "text": "photo.jpg"}, {"do": "expect", "text": "Done"}, …]. Each step reports whether it worked; canvases
are looked at for a picture (an empty one is named), and a screenshot shows how it ended."""
from __future__ import annotations

import functools
import glob
import hashlib
import json
import os
import re
import struct
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[2]


def chromium() -> str | None:
    """The kit's Chromium (the one setup.sh's AppArmor rule names, so its own sandbox works)."""
    base = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", os.path.join(os.environ.get("AIKIT_DATA") or str(ROOT), "envs", "ms-playwright"))
    found = sorted(glob.glob(os.path.join(base, "chromium-*", "chrome-linux*", "chrome")) + glob.glob(os.path.join(base, "chromium-*", "chrome-win*", "chrome.exe")))
    return found[-1] if found else None


# The page routing below misses WebSockets and WebRTC (measured: both reached another computer). So the
# browser also gets a proxy that leads nowhere (the page's own server on 127.0.0.1 is reached directly),
# and WebRTC may only go through that proxy.
NO_NET = ["--proxy-server=http://127.0.0.1:9", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
          "--webrtc-ip-handling-policy=disable_non_proxied_udp", "--dns-prefetch-disable"]


FAKE_MEDIA = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"]
MIME = {".mjs": "text/javascript", ".js": "text/javascript", ".wasm": "application/wasm",
        ".webmanifest": "application/manifest+json", ".json": "application/json", ".onnx": "application/octet-stream",
        ".svg": "image/svg+xml"}
# measures how long the page blocks its main thread (taps and buttons wait that long)
LONGTASKS = """window.__lt = []; try { new PerformanceObserver(l => { for (const e of l.getEntries())
  window.__lt.push(e.duration); }).observe({type: 'longtask', buffered: true}); } catch (e) {}"""


def launch(pw, watch: bool = False):
    kw = dict(executable_path=chromium(), headless=not watch, args=NO_NET + FAKE_MEDIA,
              slow_mo=300 if watch else 0)
    try:
        return pw.chromium.launch(chromium_sandbox=True, **kw), True
    except Exception:  # noqa: BLE001 - no AppArmor rule yet: run without Chromium's sandbox (no internet anyway)
        return pw.chromium.launch(**kw), False


def png_size(p: Path) -> tuple[int, int] | None:
    try:
        b = p.read_bytes()[:24]
        return struct.unpack(">II", b[16:24]) if b[:8] == b"\x89PNG\r\n\x1a\n" else None
    except OSError:
        return None


def install_check(page_file: Path, root: Path) -> tuple[list[str], str | None]:
    """What stops the page from being installed as an app (Chrome's rules), and its service worker script."""
    html = page_file.read_text(errors="replace")
    sw = None
    for f in [page_file] + sorted(root.glob("*.js"))[:40]:
        m = re.search(r"serviceWorker\s*\.\s*register\s*\(\s*['\"`]([^'\"`]+)", f.read_text(errors="replace"))
        if m:
            sw = m.group(1)
            break
    m = re.search(r"<link[^>]+rel=[\"']?manifest[\"']?[^>]*>", html, re.I)
    if not m:
        return (["no <link rel=\"manifest\"> in the page"] if sw else []), sw
    href = re.search(r"href=[\"']?([^\"' >]+)", m.group(0))
    mf = (page_file.parent / href.group(1)).resolve() if href else None
    if not mf or not mf.is_file():
        return [f"the manifest {href.group(1) if href else ''} is missing"], sw
    try:
        j = json.loads(mf.read_text())
    except ValueError as e:
        return [f"the manifest is not valid JSON ({e})"], sw
    bad = []
    if not (j.get("name") or j.get("short_name")):
        bad.append("the manifest has no name")
    if j.get("display") not in ("standalone", "fullscreen", "minimal-ui", "window-controls-overlay"):
        bad.append("the manifest's display must be standalone, fullscreen or minimal-ui")
    if "start_url" not in j:
        bad.append("the manifest has no start_url")
    sizes = set()
    for ic in j.get("icons") or []:
        src = (mf.parent / str(ic.get("src", ""))).resolve()
        real = png_size(src) if src.suffix.lower() == ".png" else None
        if not src.is_file():
            bad.append(f"icon {ic.get('src')} is missing")
            continue
        for sz in str(ic.get("sizes", "")).split():
            if real and sz != f"{real[0]}x{real[1]}":
                bad.append(f"icon {ic.get('src')} says {sz} but is {real[0]}x{real[1]}")
            sizes.add(sz)
        if src.suffix.lower() == ".svg" or ic.get("sizes") == "any":
            sizes.update({"192x192", "512x512"})
    for need in ("192x192", "512x512"):
        if need not in sizes:
            bad.append(f"no {need} icon in the manifest")
    if not sw:
        bad.append("no service worker is registered (navigator.serviceWorker.register)")
    return bad, sw


# canvases: size on screen and whether anything is drawn (few different colours = empty)
CANVASES = """() => [...document.querySelectorAll('canvas')].map((c, i) => { const r = c.getBoundingClientRect();
  return {i, name: c.id ? '#' + c.id : c.className ? '.' + String(c.className).split(' ')[0] : 'canvas ' + (i + 1),
          size: c.width + 'x' + c.height, shown: r.width > 4 && r.height > 4 && getComputedStyle(c).visibility !== 'hidden'}; })"""
# bars of a chart given as "height: 41%" in a box without a height of its own: they are there, 0 pixels high, and nobody sees them
FLAT = r"""() => { const out = [];
  for (const e of document.querySelectorAll('[style]')) {
    for (const side of ['height', 'width']) {
      const m = e.style[side].match(/^([\d.]+)%$/); if (!m || !(+m[1] > 0)) continue;
      const c = getComputedStyle(e), r = e.getBoundingClientRect(), up = e.parentElement && e.parentElement.getClientRects().length;
      const bg = c.backgroundImage !== 'none' || !/^(transparent|rgba\(.*, 0\))$/.test(c.backgroundColor);
      if (up && bg && c.display !== 'none' && c.visibility !== 'hidden' && r[side] < 1)
        out.push({side, set: m[0], near: (e.innerText || e.parentElement.innerText || '').trim().split('\n')[0].slice(0, 30)});
    } }
  return out; }"""
COLOURS = """async (src) => { const im = new Image(); im.src = src; await im.decode(); const c = document.createElement('canvas');
  c.width = c.height = 48; const x = c.getContext('2d'); x.drawImage(im, 0, 0, 48, 48); const d = x.getImageData(0, 0, 48, 48).data;
  const s = new Set(); for (let i = 0; i < d.length; i += 4) s.add((d[i] >> 4) + ',' + (d[i+1] >> 4) + ',' + (d[i+2] >> 4)); return s.size; }"""
SAMPLE = """<body style='margin:0;background:linear-gradient(#7db8e8,#dfeefc 55%,#5c8a4a 55%,#2f5a27)'><div style='position:absolute;
left:90px;top:170px;width:170px;height:190px;border-radius:50% 50% 12px 12px;background:#b5562f;box-shadow:18px 22px 30px #0007'></div>
<div style='position:absolute;left:350px;top:110px;width:190px;height:260px;background:#ddd6c4;box-shadow:24px 20px 40px #0008'></div>
<div style='position:absolute;left:400px;top:160px;width:50px;height:70px;background:#38536b'></div></body>"""


def flat_boxes(page) -> str:
    """Coloured boxes with a size in % that came out 0 pixels big: what to tell about them ("" when fine)."""
    try:
        got = page.evaluate(FLAT)
    except Exception:  # noqa: BLE001
        return ""
    if len(got) < 2:                                  # (one alone may be a progress bar)
        return ""
    side = got[0]["side"]
    return (f"{len(got)} coloured boxes cannot be seen: they are set to {side}: {got[0]['set']} (and so on) but come out 0 pixels {'high' if side == 'height' else 'wide'}"
            + (f", e.g. at \u201c{got[0]['near']}\u201d" if got[0]["near"] else "") + f". A {side} in % needs a parent with a {side} of its own: give them in px instead")


def canvases(page, helper) -> list[dict]:
    """Each visible canvas and how many different colours it shows (1-2: nothing is drawn)."""
    import base64
    out = []
    for c in page.evaluate(CANVASES)[:8]:
        if c["shown"]:
            try:
                png = page.locator("canvas").nth(c["i"]).screenshot(timeout=4000)
                c["colours"] = helper.evaluate(COLOURS, "data:image/png;base64," + base64.b64encode(png).decode())
            except Exception:  # noqa: BLE001
                c["colours"] = None
        out.append(c)
    return out


def find(page, what: str):
    """The element a step means: a CSS selector, or the words on it."""
    what = str(what).strip()
    if re.match(r"^[#.\[]|^(input|button|canvas|video|select|textarea|a|img)([#.\[:]|$)", what):
        return page.locator(what).first
    for loc in (page.get_by_role("button", name=what), page.get_by_label(what), page.get_by_placeholder(what),
                page.get_by_role("link", name=what), page.get_by_text(what)):
        if loc.count():
            return loc.first
    raise LookupError(f"nothing on the page is called “{what}”")


def try_steps(page, helper, steps: list, root: Path, shot: Path) -> list[dict]:
    """Use the page as told; stop at the first step that cannot be done (later ones would only confuse)."""
    out = []
    for n, st in enumerate(steps[:20], 1):
        do, on, text = str(st.get("do", "")).lower(), st.get("on") or "", st.get("text")
        r = {"n": n, "step": f"{do} {on or ''} {text if text is not None else ''}".strip(), "ok": True, "note": ""}
        try:
            if do == "click":
                find(page, on).click(timeout=5000)
            elif do == "type":
                find(page, on or "input").fill(str(text or ""), timeout=5000)
            elif do == "press":
                page.keyboard.press(str(text or on))
            elif do == "select":
                find(page, on or "select").select_option(label=str(text), timeout=5000)
            elif do == "drag":
                b = find(page, on or "canvas").bounding_box()
                page.mouse.move(b["x"] + b["width"] * .3, b["y"] + b["height"] * .5)
                page.mouse.down()
                page.mouse.move(b["x"] + b["width"] * .7, b["y"] + b["height"] * .5, steps=12)
                page.mouse.up()
            elif do == "upload":
                f = (root / str(text)).resolve() if text and str(text) != "sample" else None
                if f is not None and (root not in f.parents or not f.is_file()):
                    raise LookupError(f"{text} is not a file in the app's folder (leave text out for a sample photo)")
                data = str(f) if f else {"name": "sample.png", "mimeType": "image/png", "buffer": SAMPLE_PNG[0]}
                box = page.locator(on).first if on and re.match(r"^[#.\[]|^input", on) else page.locator("input[type=file]").first
                if page.locator("input[type=file]").count():
                    box.set_input_files(data, timeout=5000)
                else:                              # the page makes its file box when the button is clicked
                    with page.expect_file_chooser(timeout=5000) as fc:
                        find(page, on).click(timeout=5000)
                    fc.value.set_files(data)
            elif do == "wait":
                page.wait_for_timeout(min(60, float(text or on or 2)) * 1000)
            elif do == "expect":                   # words that must appear (up to 20 s)
                want = str(text or on)
                try:
                    page.wait_for_function("w => document.body.innerText.toLowerCase().includes(w.toLowerCase())", arg=want, timeout=20000)
                except Exception:  # noqa: BLE001
                    r["ok"], r["note"] = False, "these words did not appear within 20 seconds; the page says: " + \
                        " ".join(page.inner_text("body").split())[:300]
            elif do == "gone":                     # words that must go away (a "Loading…")
                page.wait_for_function("w => !document.body.innerText.toLowerCase().includes(w.toLowerCase())", arg=str(text or on), timeout=20000)
            elif do == "drawn":                    # a canvas or picture that must show something (up to 20 s)
                loc, colours = find(page, on or "canvas"), 0
                import base64
                for _ in range(20):
                    png = loc.screenshot(timeout=5000)
                    colours = helper.evaluate(COLOURS, "data:image/png;base64," + base64.b64encode(png).decode())
                    if colours > 4:
                        break
                    page.wait_for_timeout(1000)
                r["ok"] = colours > 4
                r["note"] = f"{colours} different colours" + ("" if colours > 4 else ": it is empty or one flat colour")
            else:
                r["ok"], r["note"] = False, "unknown step (use click, type, press, select, drag, upload, wait, expect, gone or drawn)"
            page.wait_for_timeout(250)
        except Exception as e:  # noqa: BLE001
            r["ok"], r["note"] = False, str(e).split("\n")[0][:250]
        out.append(r)
        if not r["ok"]:
            break
    try:
        page.screenshot(path=str(shot))
    except Exception:  # noqa: BLE001
        pass
    return out


SAMPLE_PNG: list[bytes] = [b""]


def main() -> None:
    page_file, root, shot = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3]
    watch = sys.argv[4:5] == ["watch"]
    steps = json.loads(Path(sys.argv[5]).read_text()) if len(sys.argv) > 5 else []
    from playwright.sync_api import sync_playwright
    rep = {"errors": [], "console_errors": [], "missing": [], "outside_folder": [], "internet_blocked": [],
           "warnings": []}

    class Quiet(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map, **MIME}

        def log_message(self, *_a) -> None:
            pass

        def end_headers(self) -> None:      # as the kit's Wi-Fi share sends them
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "credentialless")
            super().end_headers()

        def do_GET(self) -> None:
            if self.path.split("?")[0].endswith("/__sw_probe.html"):      # an empty page that only registers the worker
                body = b"<!doctype html><title>probe</title>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{srv.server_address[1]}"

    def route(r):
        u = urlparse(r.request.url)
        if u.scheme in ("data", "blob", "about"):
            return r.continue_()
        if r.request.url.startswith(origin + "/") and u.path.endswith("/__sw_probe.html"):
            return r.continue_()
        if r.request.url.startswith(origin + "/"):
            p = (root / unquote(u.path).lstrip("/")).resolve()
            if p != root and root not in p.parents:
                rep["outside_folder"].append(str(p))
                return r.abort()
            if not p.exists():
                rep["missing"].append(str(p.relative_to(root)))
                return r.abort()
            return r.continue_()
        if u.scheme == "file":
            rep["outside_folder"].append(unquote(u.path))
            return r.abort()
        rep["internet_blocked"].append(r.request.url[:200])
        return r.abort()

    install_bad, sw = install_check(page_file, root)
    rel = page_file.relative_to(root).as_posix()
    with sync_playwright() as pw:
        b, rep["sandboxed"] = launch(pw, watch)
        ctx = b.new_context(viewport={"width": 1280, "height": 800}, service_workers="block")
        ctx.grant_permissions(["camera", "microphone"], origin=origin)
        ctx.add_init_script(LONGTASKS)
        ctx.route("**/*", route)
        page = ctx.new_page()
        page.on("websocket", lambda ws: ws.url.split("/")[2] != origin.split("/")[2] and
                rep["internet_blocked"].append(ws.url[:200]))
        page.on("pageerror", lambda e: rep["errors"].append(str(e)[:400]))
        page.on("console", lambda m: m.type in ("error", "warning") and
                (rep["console_errors"] if m.type == "error" else rep["warnings"]).append(m.text[:300]))
        try:
            page.goto(f"{origin}/{rel}", wait_until="load", timeout=30000)
        except Exception as e:  # noqa: BLE001
            rep["errors"].append(f"did not load: {str(e)[:300]}")
        page.wait_for_timeout(1500)
        try:                 # loading counts as starting up; what follows is what a user feels when tapping
            page.evaluate("window.__lt = []")
        except Exception:  # noqa: BLE001
            pass
        before = hashlib.md5(page.screenshot()).hexdigest()
        try:
            page.mouse.click(640, 400)
            for k in ("Enter", " ", "ArrowRight", "ArrowUp", "ArrowLeft"):
                page.keyboard.press(k)
                page.wait_for_timeout(150)
        except Exception as e:  # noqa: BLE001
            rep["errors"].append(f"while clicking and pressing keys: {str(e)[:200]}")
        page.wait_for_timeout(3000 if watch else 1500)
        page.screenshot(path=shot)
        after = hashlib.md5(Path(shot).read_bytes()).hexdigest()
        rep["title"] = page.title()
        rep["seen"] = page.evaluate("""() => ({
            text: document.body ? document.body.innerText.trim().slice(0, 600) : '',
            canvases: [...document.querySelectorAll('canvas')].map(c => c.width + 'x' + c.height),
            pictures: document.images.length,
            broken_pictures: [...document.images].filter(i => i.complete && i.naturalWidth === 0).map(i => i.getAttribute('src')),
            sounds: document.querySelectorAll('audio').length,
            blank: !document.body || (document.body.innerText.trim() === '' && !document.querySelector('canvas,img,svg,video')),
        })""")
        rep["changes_after_input"] = before != after
        rep["flat"] = flat_boxes(page)
        try:
            lt = page.evaluate("window.__lt || []")
            rep["froze_ms"], rep["longest_freeze_ms"] = round(sum(lt)), round(max(lt, default=0))
        except Exception:  # noqa: BLE001
            pass
        helper = ctx.new_page()          # (counts colours; the page itself may forbid it)
        try:
            rep["canvases"] = canvases(page, helper)
            page.bring_to_front()
        except Exception:  # noqa: BLE001
            rep["canvases"] = []
        try:                 # a phone's width: does it fit?
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(2500 if watch else 600)
            w = page.evaluate("Math.max(document.documentElement.scrollWidth, document.body ? document.body.scrollWidth : 0)")
            rep["phone_too_wide"] = w if w > 392 else 0
            page.screenshot(path=str(Path(shot).with_name(Path(shot).stem + "-phone.png")))
        except Exception:  # noqa: BLE001
            pass
        if steps:            # used for real, from a fresh start
            try:
                helper.set_viewport_size({"width": 640, "height": 420})
                helper.set_content(SAMPLE)
                SAMPLE_PNG[0] = helper.screenshot()
                page.set_viewport_size({"width": 1280, "height": 800})
                page.goto(f"{origin}/{rel}", wait_until="load", timeout=30000)
                page.bring_to_front()
                page.wait_for_timeout(1200)
                rep["tried"] = try_steps(page, helper, steps, root, Path(shot).with_name(Path(shot).stem + "-try.png"))
                rep["canvases"] = canvases(page, helper)
            except Exception as e:  # noqa: BLE001
                rep["tried"] = [{"n": 0, "step": "open the page again", "ok": False, "note": str(e)[:250]}]
        if watch:
            page.wait_for_timeout(8000)
        ctx.close()
        if sw:               # can the service worker start? (on its own page: the app does not load again)
            c2 = b.new_context(service_workers="allow")
            c2.route("**/*", route)
            p2 = c2.new_page()
            try:
                p2.goto(f"{origin}/{os.path.dirname(rel) + '/' if os.path.dirname(rel) else ''}__sw_probe.html")
                rep["service_worker"] = p2.evaluate("""async (u) => { try {
                    await navigator.serviceWorker.register(u);
                    const r = await Promise.race([navigator.serviceWorker.ready.then(() => 'starts'),
                        new Promise(ok => setTimeout(() => ok('did not start within 8 seconds'), 8000))]);
                    return r; } catch (e) { return 'fails: ' + String(e).slice(0, 300); } }""", sw)
            except Exception as e:  # noqa: BLE001
                rep["service_worker"] = f"could not be tried ({str(e)[:150]})"
            c2.close()
        rep["install_problems"] = install_bad
        b.close()
    srv.shutdown()
    for k in ("missing", "outside_folder", "internet_blocked"):
        rep[k] = sorted(set(rep[k]))[:30]
    print(json.dumps(rep))


if __name__ == "__main__":
    main()
