"""Print a web page to a PDF with the kit's own Chromium, without internet.

    python to_pdf.py <page.html> <folder> <out.pdf> [Letter|A4] [pages]      (prints the number of pages, the size it was printed at, and on the next line what cannot be seen)

[pages]: print it smaller, down to 65 %, when that makes it fit on so many pages.

The page may use the pictures, styles and scripts of the folder and nothing else. It is served as if it stood in that folder,
so a page the kit made from a notebook finds its pictures."""
from __future__ import annotations

import functools
import re
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from web_app import MIME, flat_boxes, launch


def main() -> None:
    page_file, root, out = (Path(x).resolve() for x in sys.argv[1:4])
    paper = sys.argv[4] if len(sys.argv) > 4 else "A4"
    want = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    from playwright.sync_api import sync_playwright

    class Quiet(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map, **MIME}

        def log_message(self, *_a) -> None:
            pass

        def do_GET(self) -> None:
            if self.path == "/__print.html":
                body = page_file.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html" if b"charset" in body[:3000] else "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            super().do_GET()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{srv.server_address[1]}"

    def route(r) -> None:
        u = urlparse(r.request.url)
        p = (root / unquote(u.path).lstrip("/")).resolve()
        ok = u.scheme in ("data", "blob", "about") or r.request.url.startswith(origin + "/") and (p == root or root in p.parents)
        r.continue_() if ok else r.abort()

    with sync_playwright() as pw:
        b, _ = launch(pw)
        ctx = b.new_context(viewport={"width": 1000, "height": 1300}, service_workers="block")
        ctx.route("**/*", route)
        page = ctx.new_page()
        page.goto(origin + "/__print.html", wait_until="load", timeout=60_000)
        page.wait_for_timeout(700)                  # (charts that a script draws)

        def pdf(scale: float) -> int:
            page.pdf(path=str(out), format=paper, print_background=True, prefer_css_page_size=True, scale=scale,
                     margin={k: "15mm" for k in ("top", "bottom", "left", "right")})
            return len(re.findall(rb"/Type\s*/Page\b(?!s)", out.read_bytes()))

        flat = flat_boxes(page)
        n, used = pdf(1), 1.0
        if want and n > want:
            for scale in (0.94, 0.88, 0.82, 0.76, 0.7, 0.65):
                if (got := pdf(scale)) <= want:
                    n, used = got, scale
                    break
            else:
                pdf(1)
        b.close()
    print(n, used)
    print(flat)


if __name__ == "__main__":
    main()
