"""Reads web pages that need a real browser, for research (launcher/aikit/research.py): a hidden Chromium loads the
page and hands back its HTML; PDFs become text. It runs in the kit's sandbox (network only through the "No internet"
switch proxy, a throwaway profile) and has no model and no tools: whatever a page says, nothing here acts on it.

  POST /read {"urls": [...]}   -> {"pages": {url: {"html": "...", "url": final address, "status": n} | {"error": "..."}}}
  POST /pdf  (the file)        -> {"text": "..."}
  GET  /                       -> {"ok": true}"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "browser"))
from kit_browser import chromium_path, userns_ok  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
AT_ONCE = 3                     # pages loaded side by side
IDLE = 90                       # seconds without work until the hidden browser is closed (its memory is given back)
HEAVY = {"image", "media", "font"}
MAX_HTML = 4_000_000


class Reader:
    """One hidden Chromium, on its own event loop."""

    def __init__(self, proxy: str, ua: str) -> None:
        self.proxy, self.ua = proxy, ua
        self.loop = asyncio.new_event_loop()
        self.pw = self.browser = None
        self.used = time.time()
        self.busy = 0
        self.opening = asyncio.Lock()       # requests that come together wait for one browser (each opened its own, and all but one stayed)
        self.gate = asyncio.Semaphore(AT_ONCE)
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        asyncio.run_coroutine_threadsafe(self._tidy(), self.loop)

    async def _tidy(self) -> None:
        while True:
            await asyncio.sleep(10)
            if self.browser and not self.busy and time.time() - self.used > IDLE:
                b, self.browser = self.browser, None
                await b.close()

    async def _open(self):
        async with self.opening:
            return await self._start()

    async def _start(self):
        if self.browser is None or not self.browser.is_connected():
            from playwright.async_api import async_playwright
            if self.pw is None:
                self.pw = await async_playwright().start()
            # <-loopback>: 127.0.0.1 goes to the proxy too, where it is refused
            proxy = {"server": self.proxy, "bypass": "<-loopback>"} if self.proxy else None
            self.browser = await self.pw.chromium.launch(
                executable_path=chromium_path(), headless=True, proxy=proxy, chromium_sandbox=userns_ok(),
                args=["--mute-audio", "--disable-sync", "--no-first-run",
                      "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"])
        return self.browser

    async def _one(self, gate: asyncio.Semaphore, url: str) -> dict:
        async with gate:
            ctx = await self.browser.new_context(user_agent=self.ua, locale="en-US", accept_downloads=False,
                                                 viewport={"width": 1280, "height": 1600}, service_workers="block")
            try:
                page = await ctx.new_page()

                async def light(route) -> None:
                    if route.request.resource_type in HEAVY:
                        await route.abort()
                    else:
                        await route.continue_()
                await page.route("**/*", light)
                r = await page.goto(url, wait_until="domcontentloaded", timeout=12_000)
                last, still, t0 = -1, 0, time.time()
                while time.time() - t0 < 6 and still < 3:          # until the text stops growing
                    await asyncio.sleep(0.4)
                    n = await page.evaluate("() => (document.body ? document.body.innerText.length : 0)")
                    still = still + 1 if n == last and n > 200 else 0
                    last = n
                return {"html": (await page.content())[:MAX_HTML], "url": page.url, "status": r.status if r else 0}
            except Exception as e:  # noqa: BLE001 - one page that fails is not the others' problem
                return {"error": str(e).splitlines()[0][:200]}
            finally:
                await ctx.close()

    async def _all(self, urls: list[str]) -> dict:
        self.busy += 1
        try:
            await self._open()
            got = await asyncio.gather(*(self._one(self.gate, u) for u in urls))
            return dict(zip(urls, got))
        finally:
            self.busy -= 1
            self.used = time.time()

    def read(self, urls: list[str]) -> dict:
        urls = [u for u in urls if str(u).startswith(("http://", "https://"))][:12]
        return asyncio.run_coroutine_threadsafe(self._all(urls), self.loop).result(180)


def pdf_text() -> None:
    """The text of the PDF on stdin (its own process: a broken file can only end this one)."""
    ocr = Path(os.environ.get("AIKIT_DATA") or ROOT) / "envs" / "ocr"
    for d in sorted((ocr / "lib").glob("python3*/site-packages")) or [ocr / "Lib" / "site-packages"]:
        sys.path.append(str(d))
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(sys.stdin.buffer.read())
    out, size = [], 0
    for i in range(min(len(doc), 60)):
        t = doc[i].get_textpage().get_text_bounded()
        out.append(t)
        size += len(t)
        if size > 300_000:
            break
    sys.stdout.buffer.write("\n".join(out).encode("utf-8", "replace"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--proxy", default="")
    ap.add_argument("--ua", default="")
    ap.add_argument("--pdf", action="store_true")
    a = ap.parse_args()
    if a.pdf:
        return pdf_text()
    reader = Reader(a.proxy, a.ua)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *x) -> None:
            pass

        def reply(self, obj, code: int = 200) -> None:
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            self.reply({"ok": True, "name": "kit page reader"})

        def do_POST(self) -> None:
            data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            try:
                if self.path == "/read":
                    return self.reply({"pages": reader.read(json.loads(data).get("urls") or [])})
                if self.path == "/pdf":
                    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--pdf"], input=data,
                                       capture_output=True, timeout=60)
                    return self.reply({"text": p.stdout.decode("utf-8", "replace")})
            except Exception as e:  # noqa: BLE001
                return self.reply({"error": str(e)[:300]}, 500)
            self.reply({"error": "unknown"}, 404)

    print(f"kit page reader at http://127.0.0.1:{a.port}/", flush=True)
    ThreadingHTTPServer((os.environ.get("AIKIT_BIND", "127.0.0.1"), a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
