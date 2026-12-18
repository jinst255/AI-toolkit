"""Turn ComfyUI workflows (what people share: the drawing with boxes and wires) into the form its API runs.

    python convert_workflow.py http://127.0.0.1:PORT out.json workflow.json [more.json …]

ComfyUI's own page does the work, in the kit's Chromium without internet, so groups in groups, switched-off boxes and new
kinds of inputs come out exactly as when you press Run there. out.json: {file: {"graph": …, "missing": [node types this
ComfyUI does not have]} or {"error": …}}. An untrusted workflow stays data: it is only loaded and written out, never run."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "check"))
from web_app import launch  # noqa: E402

CONVERT = """async (wf) => {
  const app = window.app;
  await app.loadGraphData(wf, true, false);
  await new Promise(r => setTimeout(r, 60));
  const p = await app.graphToPrompt();
  return p.output;
}"""


def main() -> None:
    from playwright.sync_api import sync_playwright
    base, out, files = sys.argv[1], Path(sys.argv[2]), sys.argv[3:]
    results: dict = {}
    with sync_playwright() as pw:
        browser, _closed = launch(pw)
        page = browser.new_page()
        page.route("**/*", lambda r: r.continue_() if r.request.url.startswith((base, "data:", "blob:")) else r.abort())
        page.on("dialog", lambda d: d.dismiss())
        page.goto(base, wait_until="domcontentloaded", timeout=120_000)
        page.wait_for_function("() => window.app && window.app.graph && window.LiteGraph && "
                               "Object.keys(window.LiteGraph.registered_node_types).length > 200", timeout=120_000)
        page.wait_for_timeout(500)
        known = set(page.evaluate("async () => Object.keys(await (await fetch('/object_info')).json())"))
        for f in files:
            try:
                wf = json.loads(Path(f).read_text())
                if "nodes" not in wf and all(isinstance(v, dict) and "class_type" in v for v in wf.values()):
                    graph = wf                                   # (it is in the API's form already)
                else:
                    graph = page.evaluate(CONVERT, wf)
                missing = sorted({v.get("class_type") or "?" for v in graph.values()} - known)
                results[f] = {"graph": graph, "missing": missing}
            except Exception as e:  # noqa: BLE001 - one bad file does not stop the others
                results[f] = {"error": str(e).splitlines()[0][:300]}
        browser.close()
    out.write_text(json.dumps(results))


if __name__ == "__main__":
    main()
