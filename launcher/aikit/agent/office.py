"""Files other programs make, for the Agent: the text of a spreadsheet, slides or a Jupyter notebook, and a page to print from a
notebook, Markdown, CSV or text. (The files are data: nothing in them is run.)"""
from __future__ import annotations

import csv
import html
import io
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

MOST = 400_000          # characters of one file


def text(p: Path) -> str:
    return {".ipynb": _notebook, ".pptx": _slides}.get(p.suffix.lower(), _sheets)(p)[:MOST]


def _sheets(p: Path) -> str:
    import openpyxl
    values = openpyxl.load_workbook(p, read_only=True, data_only=True)      # what the cells show
    formulas = openpyxl.load_workbook(p, read_only=True)
    out, size = [], 0
    for name in values.sheetnames:
        rows, found = [], []
        for r, (row, how) in enumerate(zip(values[name].iter_rows(), formulas[name].iter_rows()), 1):
            cells = ["" if c.value is None else str(c.value) for c in row]
            for c, f in zip(row, how):
                if isinstance(f.value, str) and f.value.startswith("=") and len(found) < 60:
                    found.append(f"{f.coordinate}: {f.value}" + ("" if c.value is not None else " (never calculated)"))
            if any(cells):
                rows.append(f"{r}\t" + "\t".join(cells).rstrip("\t"))
                size += len(rows[-1])
            if size > MOST:
                break
        out.append(f"# Sheet: {name} (row number, then the cells from A)\n" + "\n".join(rows) +
                   ("\nFormulas: " + "; ".join(found) if found else ""))
    return "\n\n".join(out)


def _slides(p: Path) -> str:
    from lxml import etree
    safe = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    out = []
    with zipfile.ZipFile(p) as z:
        number = lambda n: int(re.search(r"(\d+)\.xml$", n)[1])  # noqa: E731
        names = z.namelist()
        for n in sorted((x for x in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", x)), key=number):
            def lines(part: str) -> list[str]:
                if z.getinfo(part).file_size > 20_000_000:
                    return ["(too large to read)"]
                root = etree.fromstring(z.read(part), safe)
                return [t for q in root.iter(a + "p") if (t := "".join(x.text or "" for x in q.iter(a + "t")).strip())]
            out.append(f"# Slide {number(n)}\n" + "\n".join(lines(n)))
            notes = f"ppt/notesSlides/notesSlide{number(n)}.xml"
            if notes in names:
                out[-1] += "\nNotes: " + " ".join(lines(notes))
    return "\n\n".join(out)


def _cells(p: Path) -> list[dict]:
    j = json.loads(p.read_text(errors="replace"))
    return [c for c in j.get("cells") or [] if isinstance(c, dict)]


def _join(x) -> str:
    return "".join(x) if isinstance(x, list) else str(x or "")


ANSI = re.compile(r"\x1b\[[0-9;]*m")


def _notebook(p: Path) -> str:
    out = []
    for i, c in enumerate(_cells(p), 1):
        kind = c.get("cell_type", "code")
        ran = f", run {c.get('execution_count')}" if c.get("execution_count") else ", never run" if kind == "code" else ""
        s = f"# %%{' [markdown]' if kind == 'markdown' else ''} (cell {i}{ran})\n{_join(c.get('source'))}"
        for o in c.get("outputs") or []:
            data = o.get("data") or {}
            t = _join(o.get("text")) or _join(data.get("text/markdown")) or _join(data.get("text/plain")) or \
                ANSI.sub("", "\n".join(o.get("traceback") or []))
            if any(k.startswith("image/") for k in data):
                t += " [a picture]"
            s += f"\n-> {t.strip()[:3000]}" if t.strip() else ""
        out.append(s)
    return "\n\n".join(out)


# ---------------------------------------------------------------- pages to print
STYLE = """body{font:11pt/1.45 'DejaVu Sans',Arial,sans-serif;color:#111;margin:0}pre{font:9pt/1.35 'DejaVu Sans Mono',monospace;white-space:pre-wrap;
overflow-wrap:anywhere;margin:6px 0;padding:8px;background:#f5f5f5;border:1px solid #ddd;border-radius:4px}pre.out{background:#fff;border:0;border-left:3px solid #ccc;border-radius:0}
code{font:9.5pt 'DejaVu Sans Mono',monospace;background:#f3f3f3}pre code{background:none;font-size:inherit}table{border-collapse:collapse;margin:8px 0}th,td{border:1px solid #bbb;
padding:3px 8px;text-align:left;vertical-align:top}th{background:#eee}tr,img{break-inside:avoid}img{max-width:100%}h1,h2,h3{line-height:1.25;break-after:avoid}
blockquote{margin:6px 0;padding-left:12px;border-left:3px solid #ccc;color:#444}.n{color:#777;font-size:8.5pt;margin-top:12px}"""


def html_of(p: Path) -> str:
    """The file as a page. ValueError when it is a kind that cannot be printed this way."""
    suf = p.suffix.lower()
    if suf == ".ipynb":
        body = _notebook_html(p)
    elif suf in (".md", ".markdown"):
        body = markdown(p.read_text(errors="replace"))
    elif suf in (".csv", ".tsv"):
        rows = list(csv.reader(io.StringIO(p.read_text(errors="replace")), delimiter="\t" if suf == ".tsv" else ","))[:5000]
        body = "<table>" + "".join("<tr>" + "".join(f"<{t}>{html.escape(x)}</{t}>" for x in r) + "</tr>"
                                   for i, r in enumerate(rows) for t in ("td" if i else "th",)) + "</table>"
    elif suf in (".txt", ".py", ".js", ".json", ".css", ".c", ".cpp", ".h", ".java", ".r", ".sql", ".sh", ".log", ".tex", ".yml", ".yaml"):
        body = f"<pre>{html.escape(p.read_text(errors='replace')[:MOST])}</pre>"
    else:
        raise ValueError(f"{p.name}: this makes PDFs from .html, .md, .ipynb, .csv, .txt and code files")
    return f"<!doctype html><meta charset='utf-8'><title>{html.escape(p.stem)}</title><style>{STYLE}</style><body>{body}</body>"


def _notebook_html(p: Path) -> str:
    out = []
    for c in _cells(p):
        src = _join(c.get("source"))
        if c.get("cell_type") == "markdown":
            out.append(markdown(src))
            continue
        if src.strip():
            out.append(f"<div class='n'>In [{c.get('execution_count') or ' '}]</div><pre>{html.escape(src)}</pre>" if c.get("cell_type") == "code"
                       else f"<pre>{html.escape(src)}</pre>")
        for o in c.get("outputs") or []:
            data = o.get("data") or {}
            if pic := next((k for k in ("image/png", "image/jpeg") if data.get(k)), None):
                out.append(f"<img src='data:{pic};base64,{re.sub(r'[^A-Za-z0-9+/=]', '', _join(data[pic]))}'>")
            elif data.get("image/svg+xml"):
                import base64
                out.append(f"<img src='data:image/svg+xml;base64,{base64.b64encode(_join(data['image/svg+xml']).encode()).decode()}'>")
            elif data.get("text/markdown"):          # (a conclusion the code wrote, with its own numbers in it)
                out.append(markdown(_join(data["text/markdown"])))
            elif "<table" in _join(data.get("text/html")):
                out.append(_table(_join(data["text/html"])))
            else:
                t = _join(o.get("text")) or _join(data.get("text/plain")) or ANSI.sub("", "\n".join(o.get("traceback") or []))
                out.append(f"<pre class='out'>{html.escape(t)}</pre>" if t.strip() else "")
    return "\n".join(out)


# A notebook as plain text, one "# %%" line before each code cell and "# %% [markdown]" before each text cell: a small model writes
# and edits that without mistakes, while the file itself (JSON, every line quoted) took it minutes and often came out broken.
CELL = re.compile(r"^#[ \t]*%%[ \t]*(\[?(?:markdown|md)\b\]?)?.*$", re.M | re.I)


def cells_text(p: Path) -> str:
    return "\n\n".join(f"# %%{' [markdown]' if c.get('cell_type') == 'markdown' else ''}\n{_join(c.get('source'))}" for c in _cells(p))


def write_cells(p: Path, text: str) -> int:
    """Makes the notebook from its plain text. What was run before stays, up to the first cell whose code changed."""
    old = {}
    if p.is_file():
        try:
            old = json.loads(p.read_text(errors="replace"))
        except ValueError:
            pass
    ran = [c for c in old.get("cells") or [] if isinstance(c, dict) and c.get("cell_type") == "code"]
    marks, cells, same = list(CELL.finditer(text)), [], True
    if marks and text[:marks[0].start()].strip():                # (text before the first mark)
        cells.append({"cell_type": "code", "source": text[:marks[0].start()].strip()})
    for i, m in enumerate(marks):
        src = text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip("\n").rstrip()
        if m[1]:
            lines = [x for x in src.splitlines() if x.strip()]
            if lines and all(x.startswith("# ") or x.strip() == "#" for x in lines) and (len(lines) > 1 or lines[0].startswith("# #")):
                src = re.sub(r"^# ?", "", src, flags=re.M)      # (text written as comments, as some editors save it)
        if src.strip():
            cells.append({"cell_type": "markdown" if m[1] else "code", "source": src})
    n = 0
    for i, c in enumerate(cells):
        c.update(id=f"cell-{i + 1}", metadata={})
        if c["cell_type"] == "code":
            was = ran[n] if n < len(ran) else {}
            n += 1
            same = same and _join(was.get("source")).strip() == c["source"].strip()
            c.update(outputs=was.get("outputs") or [] if same else [], execution_count=was.get("execution_count") if same else None)
        c["source"] = c["source"].splitlines(keepends=True)
    meta = old.get("metadata") or {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                   "language_info": {"name": "python"}}
    p.write_text(json.dumps({"cells": cells, "metadata": meta, "nbformat": 4, "nbformat_minor": 5}, indent=1, ensure_ascii=False))
    return len(cells)


def pictures(p: Path) -> list[tuple[str, bytes]]:
    """The charts a notebook drew: their kind (png, jpeg) and bytes."""
    import base64
    out = []
    for c in _cells(p):
        for o in c.get("outputs") or []:
            for kind in ("png", "jpeg"):
                if d := (o.get("data") or {}).get(f"image/{kind}"):
                    out.append((kind, base64.b64decode(_join(d))))
                    break
    return out


def _table(t: str) -> str:
    """A data frame's table: its rows and cells, without anything else that may be in it."""
    t = re.sub(r"(?is)<(style|script)\b.*?</\1>", "", t)
    return re.sub(r"<(/?)(\w+)([^>]*)>", lambda m: f"<{m[1]}{m[2]}{''.join(re.findall(r'''\s(?:row|col)span=['"]?\d+['"]?''', m[3]))}>"
                  if m[2].lower() in ("table", "thead", "tbody", "tr", "th", "td", "p", "br", "b") else "", t)


def _inline(t: str) -> str:
    kept: list[str] = []

    def keep(s: str) -> str:
        kept.append(s)
        return f"\0{len(kept) - 1}\0"
    t = re.sub(r"(`+)(.+?)\1", lambda m: keep(f"<code>{html.escape(m[2].strip())}</code>"), t)
    t = html.escape(t, quote=False)
    link = lambda u: html.escape(u, quote=True) if re.match(r"(https?:|mailto:|#|data:image/|[^:]*$)", u) else "#"  # noqa: E731
    t = re.sub(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?[^)]*\)", lambda m: keep(f"<img alt='{html.escape(m[1], quote=True)}' src='{link(m[2])}'>"), t)
    t = re.sub(r"\[([^\]]+)\]\(\s*<?([^)\s>]+)>?[^)]*\)", lambda m: keep(f"<a href='{link(m[2])}'>") + m[1] + "</a>", t)
    t = re.sub(r"(?<![\w*])\*\*(?=\S)(.+?)(?<=\S)\*\*|(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)", lambda m: f"<b>{m[1] or m[2]}</b>", t)
    t = re.sub(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?!\w)|(?<!\w)_(?=\S)([^_]+?)(?<=\S)_(?!\w)", lambda m: f"<i>{m[1] or m[2]}</i>", t)
    t = re.sub(r"~~(?=\S)(.+?)~~", r"<s>\1</s>", t)
    t = re.sub(r"&lt;(/?(?:br|sub|sup|b|i|u))\s*/?&gt;", r"<\1>", t)
    return re.sub(r"\0(\d+)\0", lambda m: kept[int(m[1])], t)


def markdown(md: str) -> str:
    """Markdown as HTML: headings, lists, tables, code, quotes, links and pictures."""
    out: list[str] = []
    lines, i = md.replace("\r\n", "\n").split("\n"), 0
    item = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)")
    while i < len(lines):
        s = lines[i]
        if m := re.match(r"^\s*(```+|~~~+)", s):
            j = next((k for k in range(i + 1, len(lines)) if lines[k].strip().startswith(m[1])), len(lines))
            out.append(f"<pre><code>{html.escape(chr(10).join(lines[i + 1:j]))}</code></pre>")
            i = j + 1
        elif not s.strip():
            i += 1
        elif m := re.match(r"^(#{1,6})\s+(.*?)\s*#*$", s):
            out.append(f"<h{len(m[1])}>{_inline(m[2])}</h{len(m[1])}>")
            i += 1
        elif re.match(r"^\s*([-*_])(\s*\1){2,}\s*$", s):
            out.append("<hr>")
            i += 1
        elif "|" in s and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$", lines[i + 1]) and "-" in lines[i + 1]:
            cells = lambda x: [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", x.strip().removeprefix("|").removesuffix("|"))]  # noqa: E731
            rows = ["<tr>" + "".join(f"<th>{_inline(c)}</th>" for c in cells(s)) + "</tr>"]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in cells(lines[i])) + "</tr>")
                i += 1
            out.append("<table>" + "".join(rows) + "</table>")
        elif s.lstrip().startswith(">"):
            j = i
            while j < len(lines) and lines[j].lstrip().startswith(">"):
                j += 1
            out.append("<blockquote>" + markdown("\n".join(re.sub(r"^\s*> ?", "", x) for x in lines[i:j])) + "</blockquote>")
            i = j
        elif item.match(s):
            open_: list[tuple[int, str]] = []
            while i < len(lines):
                m = item.match(lines[i])
                if not m:
                    if not lines[i].strip() and i + 1 < len(lines) and item.match(lines[i + 1]):
                        i += 1
                        continue
                    if lines[i].strip() and re.match(r"\s", lines[i]):       # (goes on with the item above)
                        out.append(" " + _inline(lines[i].strip()))
                        i += 1
                        continue
                    break
                deep, tag = len(m[1].expandtabs(4)), "ul" if m[2] in "-*+" else "ol"
                while open_ and open_[-1][0] > deep:
                    out.append(f"</li></{open_.pop()[1]}>")
                if not open_ or open_[-1][0] < deep:
                    start = int(re.match(r"\d+", m[2])[0]) if tag == "ol" else 1
                    out.append(f"<{tag}" + (f" start={start}" if start != 1 else "") + ">")
                    open_.append((deep, tag))
                else:
                    out.append("</li>")
                box = re.sub(r"^\[([ xX])\]\s", lambda b: "☑ " if b[1].strip() else "☐ ", m[3])
                out.append(f"<li>{_inline(box)}")
                i += 1
            while open_:
                out.append(f"</li></{open_.pop()[1]}>")
        elif re.match(r"^    \S", s):
            j = i
            while j < len(lines) and (lines[j].startswith("    ") or not lines[j].strip()):
                j += 1
            out.append(f"<pre><code>{html.escape(chr(10).join(x[4:] for x in lines[i:j]).rstrip())}</code></pre>")
            i = j
        else:
            j = i + 1
            while j < len(lines) and lines[j].strip() and not re.match(r"^\s*(#{1,6}\s|```|~~~|>|[-*+]\s|\d+[.)]\s)", lines[j]):
                j += 1
            out.append("<p>" + "<br>".join(_inline(x.strip()) if x.endswith("  ") else _inline(x.strip()) + "\n" for x in lines[i:j])
                       .replace("\n<br>", " ") + "</p>")
            i = j
    return "\n".join(out)


# ---------------------------------------------------------------- Word and Excel files
def to_docx(p: Path, dst: Path) -> None:
    """Markdown, a notebook or text as a Word document (headings, lists, tables, code, links and pictures)."""
    import docx
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt
    from lxml import html as LH
    tree = LH.document_fromstring(html_of(p)).find("body")
    d = docx.Document()
    d.styles["Normal"].font.name, d.styles["Normal"].font.size = "Calibri", Pt(11)

    def words(par, e, how=()) -> None:
        def add(t: str | None, how) -> None:
            t = re.sub(r"\s+", " ", t or "")
            if not t:
                return
            r = par.add_run(t)
            r.bold, r.italic, r.font.strike = "b" in how or None, "i" in how or None, "s" in how or None
            r.font.subscript, r.font.superscript = "sub" in how or None, "sup" in how or None
            if "code" in how:
                r.font.name = "Consolas"
        add(e.text, how)
        for c in e:
            if c.tag == "br":
                par.add_run().add_break()
            elif c.tag == "img":
                picture(par, c.get("src") or "")
            elif c.tag == "a" and re.match(r"https?:|mailto:", c.get("href") or ""):
                before = len(par.runs)
                words(par, c, how)
                link = OxmlElement("w:hyperlink")
                link.set(qn("r:id"), par.part.relate_to(c.get("href"), "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", True))
                for r in par.runs[before:]:
                    r.font.underline = True
                    r.font.color.rgb = docx.shared.RGBColor(0x05, 0x63, 0xC1)
                    link.append(r._r)
                par._p.append(link)
            elif c.tag in ("ul", "ol", "table", "pre"):
                pass                                 # (a block: handled by its caller)
            else:
                words(par, c, (*how, c.tag))
            add(c.tail, how)

    def picture(par, src: str) -> None:
        try:
            if src.startswith("data:"):
                import base64
                data = io.BytesIO(base64.b64decode(src.partition(",")[2]))
            else:
                f = (p.parent / src).resolve()
                if p.parent.resolve() not in f.parents:
                    return
                data = str(f)
            pic = par.add_run().add_picture(data)
            if pic.width > Inches(6):
                pic.height, pic.width = int(pic.height * Inches(6) / pic.width), Inches(6)
        except Exception:  # noqa: BLE001 - a missing picture, or a kind Word cannot hold (SVG)
            par.add_run(f"[picture: {src[:60] if not src.startswith('data:') else 'could not be put in'}]")

    def block(e, deep: int = 0, quote: bool = False) -> None:
        tag = e.tag
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            words(d.add_heading(level=min(int(tag[1]), 4)), e)
        elif tag in ("ul", "ol"):
            style = ("List Number" if tag == "ol" else "List Bullet") + (f" {min(deep + 1, 3)}" if deep else "")
            if tag == "ol":                          # (a new list starts at 1 again)
                num = d.part.numbering_part.element
                base = d.styles[style].element.pPr.numPr.numId.val
                abstract = next(n.abstractNumId.val for n in num.num_lst if n.numId == base)
                new = num.add_num(abstract)
                new.add_lvlOverride(0).add_startOverride(int(e.get("start") or 1))
            for li in e:
                par = d.add_paragraph(style=style)
                if tag == "ol":
                    par._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = new.numId
                words(par, li)
                for c in li:
                    if c.tag in ("ul", "ol"):
                        block(c, deep + 1)
        elif tag == "table":
            rows = list(e.iter("tr"))
            wide = max((len(r) for r in rows), default=0)
            if not wide:
                return
            t = d.add_table(rows=0, cols=wide, style="Table Grid")
            for r in rows:
                cells = t.add_row().cells
                for x, c in zip(cells, r):
                    words(x.paragraphs[0], c, ("b",) if c.tag == "th" else ())
            d.add_paragraph()
        elif tag == "pre":
            r = d.add_paragraph().add_run("".join(e.itertext()).rstrip())
            r.font.name, r.font.size = "Consolas", Pt(9)
        elif tag == "blockquote":
            for c in e:
                block(c, deep, True)
        elif tag == "hr":
            d.add_paragraph("―" * 20)
        elif tag == "img":
            picture(d.add_paragraph(), e.get("src") or "")
        elif tag in ("p", "div"):
            words(d.add_paragraph(style="Quote" if quote else None), e)
    for e in tree:
        block(e)
    d.save(str(dst))


SAFE_FORMULA = re.compile(r"=(?:\b(?:SUM|AVERAGE|MIN|MAX|COUNT|COUNTA|COUNTIF|SUMIF|SUMPRODUCT|IF|ROUND|MEDIAN|ABS|AND|OR)\(|\$?[A-Z]{1,3}\$?\d+|"
                          r"[\d.,;:+\-*/()<>=^%& ]|\"[^\"]*\")+$")


def to_xlsx(p: Path, dst: Path) -> None:
    """A CSV as an Excel file: numbers as numbers, the first row fixed and bold. Plain formulas stay formulas; any other text
    that begins with = stays text (a list from the web could hold one that calls out)."""
    import openpyxl
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    ws, widths = wb.active, {}
    ws.title = re.sub(r"[\[\]:*?/\\]", " ", p.stem)[:31] or "Sheet"
    for y, row in enumerate(csv.reader(io.StringIO(p.read_text(errors="replace")), delimiter="\t" if p.suffix.lower() == ".tsv" else ","), 1):
        for x, v in enumerate(row, 1):
            c = ws.cell(y, x)
            t = v.strip()
            if re.fullmatch(r"-?(0|[1-9]\d{0,14})(\.\d+)?", t):
                c.value = float(t) if "." in t else int(t)
            elif SAFE_FORMULA.fullmatch(t):
                c.value = t
            else:
                c.value = v
                c.data_type = "s"
            widths[x] = min(60, max(widths.get(x, 8), len(v) + 2))
            if y == 1:
                c.font = Font(bold=True)
    for x, w in widths.items():
        ws.column_dimensions[get_column_letter(x)].width = w
    ws.freeze_panes = "A2"
    wb.save(str(dst))


def edit_docx(p: Path, old: str, new: str, every: bool) -> int:
    """Replace words inside the paragraphs of a Word file; everything around them keeps its look. The number of places."""
    import docx
    d = docx.Document(str(p))

    def paragraphs(box):
        yield from box.paragraphs
        for t in box.tables:
            for row in t.rows:
                for c in row.cells:
                    yield from paragraphs(c)
    boxes = [d] + [x for s in d.sections for x in (s.header, s.footer)]
    seen, hits = set(), []
    for par in (q for b in boxes for q in paragraphs(b)):
        if par._p in seen:                           # (joined cells come more than once)
            continue
        seen.add(par._p)
        text = "".join(r.text for r in par.runs)
        hits += [(par, i.start()) for i in re.finditer(re.escape(old), text)]
    if not hits or len(hits) > 1 and not every:
        return len(hits)
    for par, at in reversed(hits):
        end, pos, put = at + len(old), 0, False
        for r in par.runs:
            t = r.text
            a, b = max(at - pos, 0), min(end - pos, len(t))
            if a < b:
                r.text = t[:a] + ("" if put else new) + t[b:]
                put = True
            pos += len(t)
    d.save(str(p))
    return len(hits)


def csv_facts(p: Path) -> str:
    """What a table file holds, in a line for each column: to check it, or to know it without reading all of it."""
    with p.open(newline="", errors="replace") as f:
        rows = list(csv.reader(f, delimiter="\t" if p.suffix.lower() == ".tsv" else ","))
    if len(rows) < 2:
        return ""
    head, body = rows[0], [r for r in rows[1:] if r]
    out = [f"[{len(body):,} rows below the first line, {len(head)} columns" +
           (f"; {n} rows have another number of cells" if (n := sum(len(r) != len(head) for r in body)) else "") + "]"]
    for i, name in enumerate(head[:40]):
        v = [r[i].strip() for r in body if i < len(r)]
        full = [x for x in v if x]
        nums = [float(x) for x in full if re.fullmatch(r"-?\d+(\.\d+)?([eE][+-]?\d+)?", x)]
        kinds = len(set(full))
        out.append(f"- {name.strip() or '(no name)'}: " + (f"{len(v) - len(full)} empty, " if len(full) < len(v) else "") + (
            f"numbers {min(nums):g} to {max(nums):g}" if nums and len(nums) == len(full) else
            f"{len(nums)} numbers and {len(full) - len(nums)} texts" if nums else "text") + f", {kinds:,} different" +
            (" (" + ", ".join(sorted(set(full))[:8])[:120] + ")" if kinds <= 8 else "") +
            (f", {sum(x < 0 for x in nums)} below 0" if nums and 0 < sum(x < 0 for x in nums) <= len(nums) / 20 else ""))
        # the faults people leave in tables: said here, because a model asked to clean a table looked for some and missed others
        words: dict[str, Counter] = {}
        for x in full if not nums and kinds <= 2000 else []:
            words.setdefault(" ".join(x.lower().split()), Counter())[x] += 1
        if odd := [w for w in words.values() if len(w) > 1]:
            out[-1] += "; the same word written differently: " + "; ".join(" / ".join(f"{x} ({n})" for x, n in w.most_common(4)) for w in odd[:4])
    twice = [(r, n) for r, n in Counter(tuple(r) for r in body).items() if n > 1]
    if 0 < len(twice) <= max(5, len(body) / 20):
        out.append(f"- {sum(n - 1 for _, n in twice)} rows repeat another row exactly, e.g. {', '.join(twice[0][0])[:120]} (a copy by mistake, or really twice?)")
    money = [h for h in head if re.search(r"amount|price|cost|total|pay|sales|revenue|takings|spend", h, re.I) and not re.search(r"[$€£]|usd|eur|gbp", h, re.I)]
    if money and not re.search(r"[$€£]", str(body[:50])):
        out.append(f"- the file does not say in which currency {money[0].strip()} is: do not name one")
    return "\n".join(out)
