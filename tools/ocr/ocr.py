"""Read the text in pictures, scans and PDFs, offline, on the CPU (RapidOCR: PP-OCR models on ONNX Runtime).

    ocr.py FILE [--pages 1-3,5] [--careful] [--text-only] [--json] [--threads N]

PDF pages that already contain text are read directly (exact, instant); scanned pages are rendered and OCR'd.
Prints the text page by page ("## Page N"), lines in reading order. --json adds each line's box and confidence.
--careful reads with GLM-OCR 0.9B (optional download) through the kit's llama.cpp: slower, but keeps table
columns and layout; on the graphics card when 2.5 GB is free, else on the CPU. --text-only skips OCR."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DATA = Path(os.environ.get("AIKIT_DATA") or Path(__file__).resolve().parents[2])      # models and engines (on Linux: the kit's own folder)
LLAMA = "llama-mtmd-cli.exe" if os.name == "nt" else "llama-mtmd-cli"
GLM = DATA / "models" / "ocr" / "glm-ocr"

PICTURES = {".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".pbm", ".pgm", ".ppm",
            ".heic", ".heif", ".avif"}
MAX_PAGES = 200


def page_list(spec: str | None, n: int) -> list[int]:
    if not spec:
        return list(range(min(n, MAX_PAGES)))
    out = []
    for part in spec.split(","):
        a, _, b = part.strip().partition("-")
        lo, hi = int(a), int(b or a)
        out += [i - 1 for i in range(lo, hi + 1) if 1 <= i <= n]
    return out[:MAX_PAGES]


def lines_in_order(boxes, texts, scores) -> list[dict]:
    """RapidOCR gives text pieces with boxes; put pieces on the same line together, top to bottom."""
    items = []
    for b, t, s in zip(boxes, texts, scores):
        xs, ys = [p[0] for p in b], [p[1] for p in b]
        items.append({"text": t, "conf": round(float(s), 3), "box": [min(xs), min(ys), max(xs), max(ys)]})
    items.sort(key=lambda i: (i["box"][1] + i["box"][3]) / 2)
    rows: list[list[dict]] = []
    for it in items:
        h = it["box"][3] - it["box"][1]
        mid = (it["box"][1] + it["box"][3]) / 2
        if rows:
            last = rows[-1]
            lmid = sum((i["box"][1] + i["box"][3]) / 2 for i in last) / len(last)
            if abs(mid - lmid) < 0.5 * h:
                last.append(it)
                continue
        rows.append([it])
    out = []
    for r in rows:
        r.sort(key=lambda i: i["box"][0])
        text = ""
        for i, it in enumerate(r):
            if i:   # a wide gap between pieces (columns, table cells) becomes a tab
                gap = it["box"][0] - r[i - 1]["box"][2]
                text += "\t" if gap > 2.5 * (it["box"][3] - it["box"][1]) else " "
            text += it["text"]
        out.append({"text": text, "conf": round(min(i["conf"] for i in r), 3),
                    "box": [round(min(i["box"][0] for i in r)), round(min(i["box"][1] for i in r)),
                            round(max(i["box"][2] for i in r)), round(max(i["box"][3] for i in r))]})
    return out


class Reader:
    def __init__(self, threads: int) -> None:
        from rapidocr import RapidOCR
        self.engine = RapidOCR(params={"Global.log_level": "error",
                                       "EngineConfig.onnxruntime.intra_op_num_threads": threads})

    def image(self, img) -> list[dict]:
        r = self.engine(img)
        if r is None or r.txts is None or not len(r.txts):
            return []
        return lines_in_order(r.boxes.tolist(), list(r.txts), list(r.scores))


class Careful:
    """GLM-OCR through llama.cpp's multimodal command line, one page at a time."""

    def __init__(self, threads: int) -> None:
        self.model, self.proj = GLM / "GLM-OCR-Q8_0.gguf", GLM / "mmproj-GLM-OCR-Q8_0.gguf"
        if not (self.model.is_file() and self.proj.is_file()):
            raise SystemExit("Careful reading needs GLM-OCR: get it in Downloads (1.4 GB).")
        self.threads, self.device = threads, "cpu"
        try:
            free = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                                  capture_output=True, text=True, timeout=10).stdout.split()
            if free and max(int(x) for x in free) >= 2500 and (DATA / "engines/llama.cpp/cuda" / LLAMA).exists():
                self.device = "cuda"
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass

    def image(self, img) -> list[dict]:
        from PIL import Image
        im = Image.fromarray(img) if not hasattr(img, "save") else img
        if max(im.size) > 2000:                        # more pixels only cost time
            im.thumbnail((2000, 2000))
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "page.png"
            im.save(f)
            cmd = [str(DATA / "engines/llama.cpp" / self.device / LLAMA), "-m", str(self.model),
                   "--mmproj", str(self.proj), "--image", str(f), "-p", "Text Recognition:", "--temp", "0",
                   "-n", "4096", "-c", "8192", "-t", str(self.threads)] + (["-ngl", "99"] if self.device == "cuda" else [])
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        if r.returncode != 0:
            raise SystemExit("GLM-OCR failed: " + r.stderr.strip()[-400:])
        return [{"text": t, "conf": 1.0, "box": []} for t in r.stdout.strip().splitlines()]


def load_picture(path: Path):
    from PIL import Image, ImageOps
    if path.suffix.lower() in {".heic", ".heif", ".avif"}:
        try:
            import pillow_heif
            pillow_heif.register_heif_opener()
        except ImportError:
            pass
    frames = []
    with Image.open(path) as im:
        for i in range(getattr(im, "n_frames", 1)):     # multi-page TIFF scans
            im.seek(i)
            frames.append(ImageOps.exif_transpose(im.convert("RGB")))
            if len(frames) >= MAX_PAGES or path.suffix.lower() == ".gif":
                break
    return frames


def run(path: Path, pages: str | None, threads: int, careful: bool = False, text_only: bool = False) -> dict:
    import numpy as np
    t0 = time.time()
    out, reader = [], None
    make = (lambda: Careful(threads)) if careful else (lambda: Reader(threads))
    if path.suffix.lower() == ".pdf":
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(path))
        total = len(pdf)
        for i in page_list(pages, total):
            page = pdf[i]
            text = page.get_textpage().get_text_range().strip()
            if len(text) > 40 or text_only:                 # a digital page: its own text is exact
                out.append({"page": i + 1, "method": "text layer", "text": text, "lines": []})
                continue
            reader = reader or make()
            img = page.render(scale=200 / 72).to_pil().convert("RGB")
            lines = reader.image(np.array(img))
            out.append({"page": i + 1, "method": reader_name(reader), "text": "\n".join(l["text"] for l in lines),
                        "lines": lines})
    elif path.suffix.lower() in PICTURES:
        if text_only:
            raise SystemExit("A picture has no text layer: read it with OCR.")
        frames = load_picture(path)
        total = len(frames)
        reader = make()
        for i in page_list(pages, total):
            lines = reader.image(np.array(frames[i]))
            out.append({"page": i + 1, "method": reader_name(reader), "text": "\n".join(l["text"] for l in lines),
                        "lines": lines})
    else:
        raise SystemExit(f"Can't read text from {path.suffix or 'this'} files: give a picture or a PDF.")
    confs = [l["conf"] for p in out for l in p["lines"]]
    return {"file": str(path), "pages_total": total, "pages": out, "seconds": round(time.time() - t0, 1),
            "low_confidence_lines": sum(c < 0.8 for c in confs)}


def reader_name(r) -> str:
    return f"GLM-OCR ({'graphics card' if r.device == 'cuda' else 'CPU'})" if isinstance(r, Careful) else "OCR"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("file")
    ap.add_argument("--pages")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--careful", action="store_true")
    ap.add_argument("--text-only", action="store_true")
    ap.add_argument("--threads", type=int, default=max(1, min(6, (os.cpu_count() or 4) // 2)))
    a = ap.parse_args()
    path = Path(a.file).expanduser()
    if not path.is_file():
        raise SystemExit(f"No such file: {path}")
    res = run(path, a.pages, a.threads, a.careful, a.text_only)
    if a.json:
        json.dump(res, sys.stdout, ensure_ascii=False)
        return
    for p in res["pages"]:
        if res["pages_total"] > 1:
            print(f"## Page {p['page']} ({p['method']})")
        print(p["text"] or "(no text found)")
        print()


if __name__ == "__main__":
    main()
