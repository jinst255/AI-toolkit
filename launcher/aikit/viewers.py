"""Viewers for the results panel: everything an Agent task makes, or a file you open, shown right in the app.

Web pages and apps (a folder with index.html), Mermaid diagrams and 3D models (GLB/GLTF) run in a locked-down
web view: no internet, no files outside the app's own folder, nothing kept after the app closes. Each app is
served from a private kit:// address, so ES modules and fetch() work as they would on a web server.
PDFs page by page, pictures with zoom, tables (CSV, TSV, Excel), JSON as a tree, Word documents, ZIP contents,
code with colours. Anything else gets a big "Open" button for the computer's own app."""
from __future__ import annotations

import csv
import html
import io
import json
import mimetypes
import os
import zipfile
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt, QUrl, Signal
from PySide6.QtGui import (QColor, QFont, QImageReader, QPainter, QPixmap, QSyntaxHighlighter, QTextCharFormat,
                           QWheelEvent)
from PySide6.QtWidgets import (QComboBox, QDialog, QFrame, QGraphicsPixmapItem, QGraphicsScene, QGraphicsView,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem,
                               QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QCheckBox)

from . import theme

RES_WEB = Path(__file__).resolve().parent / "res" / "web"
SCHEME = b"kit"

PICTURE = {".png", ".jpg", ".jpeg", ".jfif", ".webp", ".bmp", ".gif", ".tif", ".tiff", ".ico", ".pbm", ".pgm",
           ".ppm", ".xbm", ".xpm", ".tga", ".svg", ".svgz"}
SOUND = {".mp3", ".wav", ".flac", ".ogg", ".oga", ".m4a", ".opus", ".aac"}
VIDEO = {".mp4", ".webm", ".mkv", ".mov", ".m4v", ".avi"}
WEB = {".html", ".htm"}
DIAGRAM = {".mmd", ".mermaid"}
MODEL3D = {".glb", ".gltf"}
TABLE = {".csv", ".tsv", ".xlsx", ".xlsm"}
TREE = {".json", ".geojson", ".ipynb"}
MARKDOWN = {".md", ".markdown"}
TEXT = {".txt", ".log", ".srt", ".vtt", ".lrc", ".ini", ".cfg", ".conf", ".env", ".jsonl", ".rst", ".tex", ".csv"}
CODE = {".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".css", ".scss", ".xml", ".yaml", ".yml",
        ".toml", ".sh", ".bash", ".zsh", ".c", ".h", ".cpp", ".hpp", ".cc", ".java", ".kt", ".rs", ".go", ".rb",
        ".php", ".lua", ".sql", ".cs", ".swift", ".r", ".jl", ".dart", ".glsl", ".frag", ".vert", ".gd", ".bat",
        ".ps1", ".makefile", ".dockerfile", ".vue", ".svelte"}
NAMED_CODE = {"makefile", "dockerfile", "cmakelists.txt", "license", "readme", "requirements.txt"}
ICON = {"picture": "🖼", "sound": "🎵", "video": "🎬", "web": "🌐", "diagram": "📊", "model3d": "🧊", "pdf": "📕",
        "table": "▦", "tree": "🧾", "markdown": "📝", "text": "📄", "code": "💻", "docx": "📘", "zip": "🗜",
        "other": "📦"}
NOISE_DIRS = {"__pycache__", ".git", "node_modules", ".venv", "venv", "site-packages", ".mypy_cache", ".pytest_cache",
              ".ruff_cache", ".cache", ".idea", ".vscode", ".tox", ".next", ".checks", "dist-packages", ".gradle"}
NOISE_SUFFIXES = {".pyc", ".pyo", ".o", ".obj", ".class", ".so", ".dll", ".dylib", ".a", ".lib", ".part", ".tmp",
                  ".swp", ".ok"}


def kind_of(p: Path) -> str:
    s = p.suffix.lower()
    if p.is_dir():
        return "web" if (p / "index.html").is_file() else "other"
    for kind, exts in (("picture", PICTURE), ("sound", SOUND), ("video", VIDEO), ("web", WEB),
                       ("diagram", DIAGRAM), ("model3d", MODEL3D), ("table", TABLE - {".csv"}), ("tree", TREE),
                       ("markdown", MARKDOWN), ("code", CODE)):
        if s in exts:
            return kind
    if s == ".csv":
        return "table"
    if s == ".pdf":
        return "pdf"
    if s == ".docx":
        return "docx"
    if s == ".zip":
        return "zip"
    if s in TEXT or not s or p.name.lower() in NAMED_CODE:
        return "text" if p.name.lower() not in NAMED_CODE else "code"
    if s in {".heic", ".heif", ".avif"} and s[1:].encode() in QImageReader.supportedImageFormats():
        return "picture"
    try:                                        # an unknown name that is really text
        head = p.read_bytes()[:2048]
        if head and b"\0" not in head:
            head.decode("utf-8")
            return "text"
    except (OSError, UnicodeDecodeError):
        pass
    return "other"


def is_noise(rel: Path) -> bool:
    """Files nobody opens on purpose: caches, libraries, compiled files, hidden folders."""
    return rel.suffix.lower() in NOISE_SUFFIXES or any(
        part in NOISE_DIRS or part.endswith((".dist-info", ".egg-info")) or (part.startswith(".") and part != ".")
        for part in rel.parts)


def human_size(n: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


# ---------------------------------------------------------------- pictures
class ZoomPicture(QGraphicsView):
    """A picture that fits the space; the wheel zooms (at the pointer), drag to move, double-click to fit."""

    def __init__(self) -> None:
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.item: QGraphicsPixmapItem | None = None
        self.svg = None
        self.fit = True
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setFrameShape(QFrame.NoFrame)
        self.setToolTip("Scroll to zoom, drag to move, double-click to fit.")

    def set(self, path: str | None) -> None:
        self.scene().clear()
        self.item = self.svg = None
        self.resetTransform()
        if not path:
            return
        if path.lower().endswith((".svg", ".svgz")):
            from PySide6.QtSvgWidgets import QGraphicsSvgItem
            self.svg = QGraphicsSvgItem(path)
            self.scene().addItem(self.svg)
        else:
            r = QImageReader(path)
            r.setAutoTransform(True)              # photos taken sideways
            img = r.read()
            self.item = self.scene().addPixmap(QPixmap.fromImage(img))
            self.item.setTransformationMode(Qt.SmoothTransformation)
        self.scene().setSceneRect(self.scene().itemsBoundingRect())
        self.fit = True
        self._fit()

    def _fit(self) -> None:
        if self.fit and not self.scene().sceneRect().isEmpty():
            r = self.scene().sceneRect()
            self.resetTransform()
            if r.width() > self.viewport().width() or r.height() > self.viewport().height():
                self.fitInView(r, Qt.KeepAspectRatio)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit()

    def wheelEvent(self, e: QWheelEvent) -> None:
        f = 1.2 if e.angleDelta().y() > 0 else 1 / 1.2
        self.fit = False
        self.scale(f, f)

    def mouseDoubleClickEvent(self, _e) -> None:
        self.fit = True
        self._fit()


# ---------------------------------------------------------------- PDF
class PdfViewer(QWidget):
    def __init__(self) -> None:
        super().__init__()
        from PySide6.QtPdf import QPdfDocument
        from PySide6.QtPdfWidgets import QPdfView
        self.doc = QPdfDocument(self)
        self.view = QPdfView(self)
        self.view.setDocument(self.doc)
        self.view.setPageMode(QPdfView.PageMode.MultiPage)
        self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        self.page = QLabel()
        self.page.setObjectName("note")
        b_out, b_in, b_fit = QToolButton(text="−"), QToolButton(text="+"), QToolButton(text="Fit width")
        b_out.setToolTip("Smaller")
        b_in.setToolTip("Bigger")
        b_out.clicked.connect(lambda: self.zoom(1 / 1.25))
        b_in.clicked.connect(lambda: self.zoom(1.25))
        b_fit.clicked.connect(lambda: self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth))
        bar.addWidget(self.page)
        bar.addStretch(1)
        for b in (b_out, b_in, b_fit):
            bar.addWidget(b)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(bar)
        lay.addWidget(self.view, 1)
        self.view.pageNavigator().currentPageChanged.connect(self._page)

    def zoom(self, f: float) -> None:
        from PySide6.QtPdfWidgets import QPdfView
        z = self.view.zoomFactor() if self.view.zoomMode() == QPdfView.ZoomMode.Custom else \
            self.view.width() / max(1.0, self.doc.pagePointSize(0).width() * 1.4)
        self.view.setZoomMode(QPdfView.ZoomMode.Custom)
        self.view.setZoomFactor(max(0.1, min(8.0, z * f)))

    def load(self, path: str) -> str:
        self.doc.close()
        self.doc.load(path)
        self._page(0)
        if self.doc.status() != self.doc.Status.Ready:
            return "This PDF could not be opened (damaged, or locked with a password)."
        return ""

    def _page(self, i: int) -> None:
        self.page.setText(f"Page {i + 1} of {self.doc.pageCount()}" if self.doc.pageCount() else "")

    def text(self) -> str:
        return "\n\n".join(self.doc.getAllText(i).text() for i in range(min(self.doc.pageCount(), 300)))


# ---------------------------------------------------------------- web: apps, diagrams, 3D
_web_ok: bool | None = None


def register_scheme() -> None:
    """Must run before the QApplication is made (app.py does it when it is imported)."""
    global _web_ok
    web_no_net_flags()
    try:
        import PySide6.QtWebEngineWidgets as _we  # must be imported before the app starts
        assert _we
        from PySide6.QtWebEngineCore import QWebEngineUrlScheme
        s = QWebEngineUrlScheme(SCHEME)
        s.setSyntax(QWebEngineUrlScheme.Syntax.Host)
        s.setFlags(QWebEngineUrlScheme.Flag.SecureScheme | QWebEngineUrlScheme.Flag.CorsEnabled |
                   QWebEngineUrlScheme.Flag.FetchApiAllowed)
        QWebEngineUrlScheme.registerScheme(s)
        _web_ok = True
    except Exception:  # noqa: BLE001 - no web engine: web files get the "Open" card instead
        _web_ok = False


def web_available() -> bool:
    return bool(_web_ok)


def web_no_net_flags() -> None:
    """The preview's request filter misses WebRTC (measured: its packets reached another computer). Chromium
    flags make WebRTC go only through a proxy that leads nowhere (the kit:// pages need no network). Qt reads
    them once, so register_scheme() sets them before the app starts."""
    flags = ("--proxy-server=http://127.0.0.1:9 --force-webrtc-ip-handling-policy=disable_non_proxied_udp "
             "--webrtc-ip-handling-policy=disable_non_proxied_udp --dns-prefetch-disable")
    old = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if "webrtc-ip-handling-policy" not in old:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (old + " " + flags).strip()


class WebViewer(QWidget):
    """One web view. Hosts: kit://app/… is the app's folder, kit://lib/… the kit's own scripts."""
    errors_changed = Signal(list)

    def __init__(self) -> None:
        super().__init__()
        from PySide6.QtWebEngineCore import (QWebEnginePage, QWebEngineProfile, QWebEngineSettings,
                                             QWebEngineUrlRequestInterceptor, QWebEngineUrlSchemeHandler)
        from PySide6.QtWebEngineWidgets import QWebEngineView
        viewer = self
        self.root: Path | None = None
        self.extra_html = ""                  # a generated page (diagram, 3D) served as kit://app/__view__.html
        self.errors: list[str] = []

        class Handler(QWebEngineUrlSchemeHandler):
            def requestStarted(self, job) -> None:
                url = job.requestUrl()
                host, rel = url.host(), url.path().lstrip("/")
                if host == "app" and rel == "__view__.html":
                    data, mime = viewer.extra_html.encode(), "text/html"
                else:
                    base = RES_WEB if host == "lib" else viewer.root
                    if base is None:
                        return job.fail(job.Error.UrlNotFound)
                    p = (base / rel).resolve()
                    if p != base and base.resolve() not in p.parents:
                        return job.fail(job.Error.RequestDenied)
                    if p.is_dir():
                        p = p / "index.html"
                    if not p.is_file():
                        viewer._error(f"Missing file: {rel}")
                        return job.fail(job.Error.UrlNotFound)
                    data = p.read_bytes()
                    mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
                    if p.suffix.lower() in (".js", ".mjs"):
                        mime = "text/javascript"
                buf = QBuffer(job)
                buf.setData(QByteArray(data))
                buf.open(QIODevice.ReadOnly)
                job.reply(mime.encode(), buf)

        class Guard(QWebEngineUrlRequestInterceptor):
            def interceptRequest(self, info) -> None:
                if info.requestUrl().scheme() not in ("kit", "data", "blob", "about"):
                    viewer._error(f"Blocked (no internet in the preview): {info.requestUrl().toString()[:120]}")
                    info.block(True)

        class Page(QWebEnginePage):
            def javaScriptConsoleMessage(self, level, msg, line, source) -> None:
                if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
                    where = QUrl(source).path().lstrip("/")
                    viewer._error(f"{msg}" + (f" ({where}:{line})" if where else ""))

            def acceptNavigationRequest(self, url, nav_type, main_frame) -> bool:
                if url.scheme() in ("kit", "data", "about", "blob"):
                    return True
                if nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked and \
                        url.scheme() in ("http", "https"):
                    from PySide6.QtGui import QDesktopServices
                    QDesktopServices.openUrl(url)     # a link you clicked: your own browser
                return False

            def createWindow(self, _type):
                return None                           # no pop-up windows

        self.profile = QWebEngineProfile(self)        # no name: nothing is kept on the disk
        self.handler, self.guard = Handler(self), Guard(self)
        self.profile.installUrlSchemeHandler(SCHEME, self.handler)
        self.profile.setUrlRequestInterceptor(self.guard)
        self.page = Page(self.profile, self)
        self.profile.setParent(self.page)             # freed after its page, never before (Qt crashes otherwise)
        s = self.page.settings()
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
        s.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view)

    def _error(self, text: str) -> None:
        if text not in self.errors and len(self.errors) < 50:
            self.errors.append(text)
            self.errors_changed.emit(list(self.errors))

    def _go(self, root: Path, rel: str) -> None:
        self.root = root.resolve()
        self.errors = []
        self.errors_changed.emit([])
        self.page.setUrl(QUrl(f"kit://app/{rel}"))

    def show_page(self, page: Path, root: Path) -> None:
        """An HTML file; root = the folder it may use (its app folder)."""
        self._go(root, page.resolve().relative_to(root.resolve()).as_posix())

    def reload(self) -> None:
        self.errors = []
        self.errors_changed.emit([])
        self.page.triggerAction(self.page.WebAction.ReloadAndBypassCache)

    def _wrap(self, root: Path, body: str) -> None:
        c = theme.C
        self.extra_html = (f"<!doctype html><html><head><meta charset='utf-8'><style>html,body{{margin:0;height:100%;"
                           f"background:{c['bg']};color:{c['text']};font-family:sans-serif}}#err{{color:#e5534b;"
                           f"white-space:pre-wrap;padding:12px}}</style></head><body>{body}</body></html>")
        self._go(root, "__view__.html")

    def show_diagram(self, path: Path) -> None:
        src = html.escape(path.read_text(errors="replace"))
        dark = "dark" if theme.is_dark() else "default"
        self._wrap(path.parent, f"<div style='padding:16px'><pre class='mermaid'>{src}</pre></div><div id='err'></div>"
                   "<script src='kit://lib/mermaid.min.js'></script><script>"
                   f"mermaid.initialize({{startOnLoad:false,theme:'{dark}',securityLevel:'strict'}});"
                   "mermaid.run().catch(e=>{document.getElementById('err').textContent='This diagram has a mistake: '"
                   "+e.message;console.error('Mermaid: '+e.message)});</script>")

    def show_model(self, path: Path) -> None:
        name = html.escape(path.name)
        self._wrap(path.parent, "<script src='kit://lib/model-viewer.min.js'></script>"
                   f"<model-viewer src='kit://app/{name}' camera-controls auto-rotate shadow-intensity='1' "
                   "touch-action='pan-y' style='width:100%;height:100%'></model-viewer>")

    def stop(self) -> None:
        self.page.setUrl(QUrl("about:blank"))         # stops sounds and games


# ---------------------------------------------------------------- tables, trees, documents, ZIPs
class TableViewer(QWidget):
    MAX_ROWS = 20000

    def __init__(self) -> None:
        super().__init__()
        self.sheet = QComboBox()
        self.sheet.setToolTip("Sheet")
        self.info = QLabel()
        self.info.setObjectName("note")
        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.setSortingEnabled(True)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.sheet)
        bar.addWidget(self.info, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(bar)
        lay.addWidget(self.table, 1)
        self.sheets: dict[str, list[list[str]]] = {}
        self.sheet.currentTextChanged.connect(lambda n: n in self.sheets and self._fill(self.sheets[n]))

    def load(self, path: Path) -> str:
        self.sheets = {}
        try:
            if path.suffix.lower() in (".xlsx", ".xlsm"):
                import openpyxl
                wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
                for ws in wb.worksheets:
                    rows = []
                    for r in ws.iter_rows(values_only=True):
                        rows.append(["" if v is None else str(v) for v in r])
                        if len(rows) > self.MAX_ROWS:
                            break
                    self.sheets[ws.title] = rows
            else:
                raw = path.read_text(errors="replace")
                try:
                    dialect = csv.Sniffer().sniff(raw[:20000], delimiters=",;\t|")
                except csv.Error:
                    dialect = csv.excel_tab if path.suffix.lower() == ".tsv" else csv.excel
                rows = []
                for r in csv.reader(io.StringIO(raw), dialect):
                    rows.append(r)
                    if len(rows) > self.MAX_ROWS:
                        break
                self.sheets[path.name] = rows
        except Exception as e:  # noqa: BLE001
            return f"Could not read this table: {e}"
        self.sheet.blockSignals(True)
        self.sheet.clear()
        self.sheet.addItems(list(self.sheets))
        self.sheet.blockSignals(False)
        self.sheet.setVisible(len(self.sheets) > 1)
        if self.sheets:
            self._fill(next(iter(self.sheets.values())))
        return ""

    def _fill(self, rows: list[list[str]]) -> None:
        self.table.setSortingEnabled(False)
        self.table.clear()
        head, body = (rows[0], rows[1:]) if rows else ([], [])
        cols = max((len(r) for r in rows), default=0)
        self.table.setColumnCount(cols)
        self.table.setRowCount(len(body))
        self.table.setHorizontalHeaderLabels(head + [""] * (cols - len(head)))
        for i, r in enumerate(body):
            for j, v in enumerate(r):
                it = QTableWidgetItem()
                try:
                    it.setData(Qt.DisplayRole, float(v) if v.strip() and v.strip().replace(".", "", 1)
                               .lstrip("-").isdigit() else v)
                except ValueError:
                    it.setData(Qt.DisplayRole, v)
                self.table.setItem(i, j, it)
        self.table.resizeColumnsToContents()
        for j in range(cols):
            self.table.setColumnWidth(j, min(self.table.columnWidth(j), 320))
        self.table.setSortingEnabled(True)
        more = " (only the first 20,000 shown)" if len(rows) > self.MAX_ROWS else ""
        self.info.setText(f"{len(body):,} rows × {cols} columns{more} · click a heading to sort")


class JsonTree(QTreeWidget):
    MAX_CHILDREN = 1000

    def __init__(self) -> None:
        super().__init__()
        self.setHeaderLabels(["Key", "Value"])
        self.setAlternatingRowColors(True)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.itemExpanded.connect(self._expand)

    def load(self, path: Path) -> str:
        self.clear()
        try:
            data = json.loads(path.read_text(errors="replace"))
        except (OSError, ValueError) as e:
            return f"This is not valid JSON: {e}"
        top = QTreeWidgetItem(self, [path.name, self._summary(data)])
        top.setData(0, Qt.UserRole, data)
        self._kids(top)
        top.setExpanded(True)
        return ""

    @staticmethod
    def _summary(v) -> str:
        if isinstance(v, dict):
            return f"{{ {len(v)} keys }}"
        if isinstance(v, list):
            return f"[ {len(v)} items ]"
        return json.dumps(v, ensure_ascii=False)[:500]

    def _kids(self, item: QTreeWidgetItem) -> None:
        v = item.data(0, Qt.UserRole)
        pairs = list(v.items()) if isinstance(v, dict) else list(enumerate(v)) if isinstance(v, list) else []
        for k, x in pairs[:self.MAX_CHILDREN]:
            c = QTreeWidgetItem(item, [str(k), self._summary(x)])
            if isinstance(x, (dict, list)) and x:
                c.setData(0, Qt.UserRole, x)
                c.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        if len(pairs) > self.MAX_CHILDREN:
            QTreeWidgetItem(item, ["…", f"{len(pairs) - self.MAX_CHILDREN:,} more not shown"])
        item.setData(1, Qt.UserRole, True)

    def _expand(self, item: QTreeWidgetItem) -> None:
        if not item.data(1, Qt.UserRole) and item.data(0, Qt.UserRole) is not None:
            self._kids(item)


def docx_html(path: Path) -> str:
    """A Word document as simple HTML (headings, paragraphs, bold/italic, lists and tables)."""
    import docx
    d = docx.Document(str(path))
    out = []
    body = d.element.body
    paras = {p._p: p for p in d.paragraphs}
    tables = {t._tbl: t for t in d.tables}
    for el in body.iterchildren():
        if el in paras:
            p = paras[el]
            runs = "".join((f"<b>{html.escape(r.text)}</b>" if r.bold else f"<i>{html.escape(r.text)}</i>"
                            if r.italic else html.escape(r.text)) for r in p.runs)
            style = (p.style.name or "").lower() if p.style is not None else ""
            if style.startswith("heading") or style == "title":
                n = 1 if style == "title" else min(6, int(style.split()[-1]) if style.split()[-1].isdigit() else 2)
                out.append(f"<h{n}>{runs}</h{n}>")
            elif "list" in style:
                out.append(f"<ul><li>{runs}</li></ul>")
            else:
                out.append(f"<p>{runs or '&nbsp;'}</p>")
        elif el in tables:
            rows = "".join("<tr>" + "".join(f"<td>{html.escape(c.text)}</td>" for c in r.cells) + "</tr>"
                           for r in tables[el].rows)
            out.append(f"<table border='1' cellspacing='0' cellpadding='4'>{rows}</table>")
    return "".join(out) or "<p>(empty document)</p>"


class ZipViewer(QWidget):
    extract = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.info = QLabel()
        self.info.setObjectName("note")
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Inside the ZIP", "Size"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.ex_b = QPushButton("Unpack to a folder")
        self.ex_b.setToolTip("Unpacks next to the ZIP, into a folder of the same name, and shows it here.")
        self.ex_b.clicked.connect(self.extract.emit)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.info, 1)
        bar.addWidget(self.ex_b)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(bar)
        lay.addWidget(self.tree, 1)

    def load(self, path: Path) -> str:
        self.tree.clear()
        try:
            with zipfile.ZipFile(path) as z:
                infos = z.infolist()
        except (OSError, zipfile.BadZipFile) as e:
            return f"This ZIP could not be opened: {e}"
        nodes: dict[str, QTreeWidgetItem] = {}
        for i in infos[:5000]:
            parts = i.filename.rstrip("/").split("/")
            parent = None
            for d in range(len(parts) - 1):
                key = "/".join(parts[:d + 1])
                if key not in nodes:
                    nodes[key] = QTreeWidgetItem(parent or self.tree, [f"📁 {parts[d]}", ""])
                parent = nodes[key]
            if not i.is_dir():
                QTreeWidgetItem(parent or self.tree, [f"{ICON[kind_of(Path(parts[-1]))]} {parts[-1]}",
                                                      human_size(i.file_size)])
        total = sum(i.file_size for i in infos)
        self.info.setText(f"{sum(not i.is_dir() for i in infos):,} files, {human_size(total)} unpacked")
        if len(nodes) < 30:
            self.tree.expandAll()
        return ""


def safe_extract(zip_path: Path) -> Path:
    """Unpack next to the ZIP; names that would land outside the folder are skipped."""
    dest = zip_path.with_suffix("")
    n = 1
    while dest.exists():
        n += 1
        dest = zip_path.with_name(f"{zip_path.stem}-{n}")
    dest.mkdir()
    root = dest.resolve()
    with zipfile.ZipFile(zip_path) as z:
        for i in z.infolist():
            target = (dest / i.filename).resolve()
            if target != root and root not in target.parents:
                continue
            if i.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as src, open(target, "wb") as out:
                    out.write(src.read())
    return dest


# ---------------------------------------------------------------- code colours
class CodeColours(QSyntaxHighlighter):
    """Colours code with Pygments, line by line (the text stays editable)."""

    def __init__(self, doc) -> None:
        super().__init__(doc)
        self.lexer = None
        self.formats: dict = {}

    def set_file(self, path: Path | None) -> None:
        from pygments.lexers import get_lexer_for_filename
        from pygments.styles import get_style_by_name
        from pygments.util import ClassNotFound
        self.lexer = None
        if path is not None:
            try:
                self.lexer = get_lexer_for_filename(path.name, stripnl=False, ensurenl=False)
            except ClassNotFound:
                self.lexer = None
        style = get_style_by_name("monokai" if theme.is_dark() else "friendly")
        self.formats = {}
        for tok, st in style:
            f = QTextCharFormat()
            if st["color"]:
                f.setForeground(QColor("#" + st["color"]))
            if st["bold"]:
                f.setFontWeight(QFont.Bold)
            if st["italic"]:
                f.setFontItalic(True)
            self.formats[tok] = f
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        if not self.lexer or len(text) > 3000:
            return
        i = 0
        for tok, val in self.lexer.get_tokens(text):
            t = tok
            while t not in self.formats and t.parent is not None:
                t = t.parent
            f = self.formats.get(t)
            if f is not None and f.foreground().color().isValid() and (f.foreground().style() != Qt.NoBrush or
                                                                       f.fontWeight() == QFont.Bold):
                self.setFormat(i, len(val), f)
            i += len(val)


# ---------------------------------------------------------------- anything else
class OpenCard(QWidget):
    """For a file the app does not show: what it is, and big buttons to open it with the computer's app."""
    open_it = Signal()
    show_it = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignCenter)
        f = self.icon.font()
        f.setPointSizeF(f.pointSizeF() * 3.5)
        self.icon.setFont(f)
        self.name = QLabel()
        self.name.setAlignment(Qt.AlignCenter)
        self.name.setWordWrap(True)
        self.name.setObjectName("chatTitle")
        self.what = QLabel()
        self.what.setAlignment(Qt.AlignCenter)
        self.what.setWordWrap(True)
        self.what.setObjectName("note")
        self.open_b = QPushButton("Open")
        self.open_b.setProperty("primary", True)
        self.open_b.setToolTip("Open it with the computer's own app for this kind of file.")
        self.show_b = QPushButton("Show in folder")
        self.open_b.clicked.connect(self.open_it.emit)
        self.show_b.clicked.connect(self.show_it.emit)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.open_b)
        row.addWidget(self.show_b)
        row.addStretch(1)
        lay = QVBoxLayout(self)
        lay.addStretch(1)
        for w in (self.icon, self.name, self.what):
            lay.addWidget(w)
        lay.addSpacing(10)
        lay.addLayout(row)
        lay.addStretch(2)

    def set(self, p: Path, why: str = "") -> None:
        self.icon.setText(ICON.get(kind_of(p) if p.exists() else "other", "📦"))
        self.name.setText(p.name)
        if not p.exists():
            self.what.setText("This file was renamed or removed.")
        else:
            size = human_size(p.stat().st_size) if p.is_file() else "folder"
            self.what.setText(f"{(p.suffix[1:].upper() + ' file') if p.suffix else 'File'} · {size}\n\n" +
                              (why or "The kit can't show this kind of file itself; Open uses the computer's app."))
        self.open_b.setVisible(p.exists())
        self.show_b.setVisible(p.exists())


# ---------------------------------------------------------------- the "Open a file" picker
class QuickOpen(QDialog):
    """Pick a file from this conversation's folder, newest first. Caches, libraries and hidden folders are left
    out of the list until you search (they come after the others, greyed) or tick the box."""
    LIMIT = 20000

    def __init__(self, parent, folder: Path | None, current: Path | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Open a file")
        self.resize(640, 520)
        self.folder = folder
        self.chosen: Path | None = None
        self.search = QLineEdit()
        self.search.setPlaceholderText("Type to find a file by name or folder…")
        self.search.setClearButtonEnabled(True)
        self.list = QListWidget()
        self.list.setUniformItemSizes(True)
        self.all_cb = QCheckBox("Show caches, libraries and hidden files too")
        self.hidden_note = QLabel()
        self.hidden_note.setObjectName("note")
        self.browse_b = QPushButton("Another file on this computer…")
        self.open_b = QPushButton("Open")
        self.open_b.setProperty("primary", True)
        cancel = QPushButton("Cancel")
        lay = QVBoxLayout(self)
        lay.addWidget(self.search)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.hidden_note)
        lay.addWidget(self.all_cb)
        row = QHBoxLayout()
        row.addWidget(self.browse_b)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(self.open_b)
        lay.addLayout(row)
        self.files, self.noise = self._scan()
        self.search.textChanged.connect(self.refill)
        self.all_cb.toggled.connect(self.refill)
        self.list.itemActivated.connect(lambda _i: self.accept_current())
        self.open_b.clicked.connect(self.accept_current)
        cancel.clicked.connect(self.reject)
        self.browse_b.clicked.connect(self.browse)
        self.search.returnPressed.connect(self.accept_current)
        self.refill()
        if current is not None:
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.UserRole) == str(current):
                    self.list.setCurrentRow(i)
                    break
        self.search.setFocus()

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key_Down, Qt.Key_Up) and self.search.hasFocus():
            r = self.list.currentRow() + (1 if e.key() == Qt.Key_Down else -1)
            self.list.setCurrentRow(max(0, min(self.list.count() - 1, r)))
            return
        super().keyPressEvent(e)

    def _scan(self) -> tuple[list[tuple[Path, float]], list[tuple[Path, float]]]:
        files, noise = [], []
        if not self.folder or not self.folder.is_dir():
            return files, noise
        n = 0
        for d, dirs, names in os.walk(self.folder):
            for name in names:
                p = Path(d) / name
                try:
                    t = p.stat().st_mtime
                except OSError:
                    continue
                (noise if is_noise(p.relative_to(self.folder)) else files).append((p, t))
                n += 1
            if n > self.LIMIT:
                break
        files.sort(key=lambda x: -x[1])
        noise.sort(key=lambda x: str(x[0]))
        return files, noise

    def refill(self) -> None:
        q = self.search.text().strip().lower()
        words = q.split()
        match = lambda p: all(w in p.relative_to(self.folder).as_posix().lower() for w in words)  # noqa: E731
        shown = [x for x in self.files if match(x[0])]
        # hidden ones show when asked for: the box, or any search (after the others, greyed)
        asked = self.all_cb.isChecked() or bool(words)
        hidden = [x for x in self.noise if match(x[0])]
        if asked:
            shown += hidden
        self.list.clear()
        import time as _t
        now = _t.time()
        for p, t in shown[:2000]:
            rel = p.relative_to(self.folder)
            age = now - t
            when = ("just now" if age < 90 else f"{age / 60:.0f} min ago" if age < 3600 else
                    f"{age / 3600:.0f} h ago" if age < 86400 else _t.strftime("%d %b", _t.localtime(t)))
            it = QListWidgetItem(f"{ICON[kind_of(p)]}  {rel.as_posix()}    ·  {human_size(p.stat().st_size)}  ·  {when}")
            it.setData(Qt.UserRole, str(p))
            if is_noise(rel):
                it.setForeground(QColor(theme.C["muted"]))
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)
        n_hidden = len(hidden) if not asked else 0
        self.hidden_note.setText(f"{n_hidden:,} more files are hidden: Python caches, libraries, hidden folders."
                                 if n_hidden else ("Nothing here yet." if not shown else ""))
        self.hidden_note.setVisible(bool(self.hidden_note.text()))

    def accept_current(self) -> None:
        it = self.list.currentItem()
        if it:
            self.chosen = Path(it.data(Qt.UserRole))
            self.accept()

    def browse(self) -> None:
        from PySide6.QtWidgets import QFileDialog
        f, _ = QFileDialog.getOpenFileName(self, "Open a file", str(self.folder or Path.home()))
        if f:
            self.chosen = Path(f)
            self.accept()


# ---------------------------------------------------------------- read the text (OCR)
class OcrDialog(QDialog):
    """The text in a picture or PDF, read by tools/ocr/ocr.py in the kit's OCR environment."""
    add_to_chat = Signal(str)

    def __init__(self, parent, path: Path, careful_ok: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Text in {path.name}")
        self.resize(640, 560)
        self.path, self.careful_ok = path, careful_ok
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setPlaceholderText("Reading…")
        self.note = QLabel()
        self.note.setObjectName("note")
        self.note.setWordWrap(True)
        self.careful_b = QPushButton("Read carefully (keeps tables)")
        self.careful_b.setToolTip("GLM-OCR: slower, better for tables, forms and receipts." if careful_ok else
                                  "Needs GLM-OCR (1.4 GB): get it in Downloads.")
        self.careful_b.setEnabled(careful_ok)
        copy_b = QPushButton("Copy")
        chat_b = QPushButton("Add to chat")
        chat_b.setProperty("primary", True)
        close_b = QPushButton("Close")
        row = QHBoxLayout()
        row.addWidget(self.careful_b)
        row.addStretch(1)
        row.addWidget(copy_b)
        row.addWidget(chat_b)
        row.addWidget(close_b)
        lay = QVBoxLayout(self)
        lay.addWidget(self.text, 1)
        lay.addWidget(self.note)
        lay.addLayout(row)
        from PySide6.QtWidgets import QApplication
        copy_b.clicked.connect(lambda: QApplication.clipboard().setText(self.text.toPlainText()))
        chat_b.clicked.connect(lambda: (self.add_to_chat.emit(self.text.toPlainText()), self.accept()))
        close_b.clicked.connect(self.accept)
        self.careful_b.clicked.connect(lambda: self.run(True))
        self.proc = None
        self.run(False)

    def run(self, careful: bool) -> None:
        from PySide6.QtCore import QProcess
        from . import KIT, env_python
        if self.proc and self.proc.state() != QProcess.NotRunning:
            return
        self.text.clear()
        self.note.setText("Reading carefully (on the CPU this takes up to a minute or two a page)…" if careful
                          else "Reading…")
        self.careful_b.setEnabled(False)
        self.proc = QProcess(self)
        self.proc.finished.connect(lambda code, _s: self._done(code, careful))
        self.proc.start(str(env_python("ocr")), [str(KIT / "tools/ocr/ocr.py"), str(self.path)] +
                        (["--careful"] if careful else []))

    def _done(self, code: int, careful: bool) -> None:
        out = bytes(self.proc.readAllStandardOutput()).decode(errors="replace").strip()
        err = bytes(self.proc.readAllStandardError()).decode(errors="replace").strip()
        self.text.setPlainText(out if code == 0 else "")
        self.note.setText(("Read carefully with GLM-OCR." if careful else
                           "Read on the CPU. Columns that sit close together may run together: try Read carefully.")
                          if code == 0 else f"Could not read it: {err[-300:] or 'unknown error'}")
        self.careful_b.setEnabled(not careful and self.careful_ok)

    def done(self, r: int) -> None:
        if self.proc:
            self.proc.kill()
        super().done(r)

