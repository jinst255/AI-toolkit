"""Is a PDF's text cut off at the edge of its pages? Prints one line: {"pages": n, "cut": [page numbers], "example": "the words"}.

    python -I pdf_fit.py <file.pdf>
    python -I pdf_fit.py <file.pdf> <folder> <how many>      (saves the first pages as pictures, page-1.png …, and prints the same)"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> None:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(sys.argv[1])
    cut, example = [], ""
    if len(sys.argv) > 3:
        for i in range(min(len(doc), int(sys.argv[3]))):
            w, h = doc[i].get_size()
            doc[i].render(scale=min(2.0, 1300 / max(w, h, 1))).to_pil().save(Path(sys.argv[2]) / f"page-{i + 1}.png")
    for i in range(min(len(doc), 60)):
        page = doc[i]
        left, bottom, right, top = page.get_mediabox()
        text = page.get_textpage()
        out = 0
        for k in range(min(text.count_chars(), 20_000)):
            if not text.get_text_range(k, 1).strip():
                continue
            a, b, c, d = text.get_charbox(k)
            if c > right + 1 or a < left - 1:
                out += 1
                example = example or " ".join(text.get_text_range(max(0, k - 60), 80).split())
        if out > 2:
            cut.append(i + 1)
    print(json.dumps({"pages": len(doc), "cut": cut, "example": example if cut else ""}))


if __name__ == "__main__":
    main()
