"""The launcher's look: one light and one dark theme, the same on every desktop (Fusion style + colours)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFontDatabase, QGuiApplication, QPalette
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

RES = Path(__file__).parent / "res"

# fill, fill2: behind white text (buttons, the chosen page), from the logo's indigo to its violet. accent: the same family for text, links and lines.
LIGHT = dict(bg="#f5f5fb", surface="#ffffff", side="#ecebf6", border="#dedded", text="#1c1b2e", muted="#5e5d78",
             accent="#5546dd", accent_hover="#4638c4", accent_soft="#e9e6ff", accent_off="#bdb6f2", fill="#5a4be6", fill2="#7c4be8", fill_hover="#4c3dd2", fill2_hover="#6d3dd6",
             danger="#cf3b4c", danger_hover="#b52f3f", user="#e7e4ff", ai="#eeedf7", error="#fde6ea",
             on="#13733f", warn="#934c05", code="#eceaf6", chip="#e6e3f7", dark=False)
DARK = dict(bg="#0f1017", surface="#191b26", side="#14151f", border="#2c2e40", text="#eaeaf3", muted="#a0a2b8",
            accent="#a294ff", accent_hover="#b7acff", accent_soft="#2a2750", accent_off="#3b3670", fill="#6353ea", fill2="#8250e6", fill_hover="#6b5bef", fill2_hover="#8856ea",
            danger="#cb4155", danger_hover="#e76878", user="#2c2957", ai="#1c1e2b", error="#452029",
            on="#35c47c", warn="#f0a94a", code="#1f2130", chip="#2a2c40", dark=True)

C = dict(LIGHT)       # the colours in use; panels read this to draw chat bubbles


def system_prefers_dark() -> bool:
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:
        return False


def stylesheet(c: dict) -> str:
    arrow = "dark" if c["dark"] else "light"
    down, up = (RES / f"down-{arrow}.svg").as_posix(), (RES / f"up-{arrow}.svg").as_posix()
    tick = (RES / "check.svg").as_posix()
    close, close_hot = (RES / "close.svg").as_posix(), (RES / "close-hot.svg").as_posix()
    grad = f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {c['fill']}, stop:1 {c['fill2']})"
    grad_hot = f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {c['fill_hover']}, stop:1 {c['fill2_hover']})"
    return f"""
    QMainWindow, QDialog {{ background: {c['bg']}; }}
    QToolTip {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 6px;
               border-radius: 6px; }}

    /* side bar with the modes */
    #sidebar {{ background: {c['side']}; border-radius: 16px; }}
    #section {{ color: {c['muted']}; font-size: 10px; font-weight: 600; letter-spacing: 1.2px; padding: 10px 10px 3px 10px; }}
    QPushButton#modeButton {{ text-align: left; padding: 6px 10px; border-radius: 10px; border: none;
                              background: transparent; font-size: 12px; }}
    QPushButton#modeButton:hover {{ background: {c['accent_soft']}; }}
    QPushButton#modeButton:checked {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']}; }}
    QPushButton#modeButton[agent="true"] {{ border-radius: 14px; background: {c['surface']}; border: 1px solid {c['border']}; }}
    QPushButton#modeButton[agent="true"]:hover {{ border-color: {c['accent']}; }}
    QPushButton#modeButton[agent="true"]:checked {{ background: {grad}; color: white; border: none; }}

    #appTitle {{ font-size: 18px; font-weight: 700; letter-spacing: -0.3px; }}
    #header QPushButton {{ padding: 6px 10px; border: 1px solid transparent; background: transparent; color: {c['muted']}; font-weight: 500; }}
    #header QPushButton:hover {{ background: {c['accent_soft']}; color: {c['text']}; }}
    #header QPushButton[primary="true"] {{ background: {grad}; color: white; }}
    #backButton {{ border: none; background: transparent; color: {c['accent']}; font-weight: 600; padding: 2px 6px; }}
    #backButton:hover {{ background: {c['accent_soft']}; }}
    QPushButton#smallButton {{ padding: 2px 9px; border-radius: 8px; font-size: 11px; }}
    #chatTitle {{ font-weight: 600; color: {c['muted']}; }}
    #chatInput {{ border-radius: 16px; padding: 10px 12px; }}
    #chatView {{ border: none; background: {c['bg']}; padding: 4px 8px; }}
    #away {{ background: {c['accent_soft']}; color: {c['text']}; border-radius: 8px; padding: 7px 12px; }}
    #fitDetail {{ color: {c['text']}; }}
    #modeTitle {{ font-size: 21px; font-weight: 700; letter-spacing: -0.4px; }}
    #modeTip, #status, #note {{ color: {c['muted']}; }}

    /* cards */
    QGroupBox {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 12px;
                 margin-top: 16px; padding: 14px 12px 10px 12px; font-weight: 600; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 14px; top: 2px; padding: 0 4px; color: {c['muted']}; }}
    QGroupBox QLabel {{ font-weight: normal; }}
    #card {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 16px; }}
    #card QLabel {{ font-weight: normal; }}
    #advBox {{ background: {c['bg']}; border-radius: 12px; }}
    QToolButton#cardFold {{ font-size: 15px; padding: 0; color: {c['text']}; min-width: 26px; min-height: 26px;
                            border-radius: 13px; }}
    QToolButton#cardFold:hover {{ background: {c['accent_soft']}; }}
    QProgressBar#loadBar {{ max-height: 18px; font-size: 11px; color: {c['text']}; }}
    QProgressBar#loadBar::chunk {{ background: {c['fill']}; }}
    #chip {{ background: {c['chip']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    QToolButton#chipX {{ padding: 0 4px; border-radius: 8px; }}
    #resultPane {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 16px; }}
    /* the start page */
    #startCard {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 16px; text-align: left; padding: 0; }}
    #startCard:hover {{ border-color: {c['accent']}; background: {c['surface']}; }}
    #startCard QLabel {{ background: transparent; }}
    #startTitle {{ font-size: 24px; font-weight: 700; letter-spacing: -0.5px; }}
    #dlCard {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 14px; }}
    #dlBest {{ background: {c['accent_soft']}; border: 1px solid {c['accent_off']}; border-radius: 14px; }}
    #dlName {{ font-weight: 600; font-size: 13px; }}
    #dlInfo {{ color: {c['muted']}; font-size: 12px; }}
    QProgressBar#dlBar {{ background: {c['accent_soft']}; border: none; border-radius: 3px; }}
    QProgressBar#dlBar::chunk {{ background: {grad}; border-radius: 3px; }}
    #helpTitle {{ font-size: 20px; font-weight: 700; letter-spacing: -0.3px; }}
    #helpCard {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    #helpCard QTextBrowser {{ background: transparent; border: none; }}
    #startName {{ font-weight: 600; font-size: 14px; }}
    #startText, #startHint {{ color: {c['muted']}; }}
    #startHint {{ font-size: 12px; }}
    #sidebar QCheckBox {{ padding: 0; }}
    #sideLine {{ background: {c['border']}; margin: 0 10px; }}

    /* buttons */
    QPushButton {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 10px;
                   padding: 6px 13px; }}
    QPushButton:hover {{ border-color: {c['accent']}; background: {c['accent_soft']}; }}
    QPushButton:pressed {{ background: {c['border']}; }}
    QPushButton:disabled {{ color: {c['muted']}; background: {c['side']}; border-color: {c['border']}; }}
    QPushButton:checked {{ background: {c['accent_soft']}; border-color: {c['accent_soft']}; color: {c['accent']}; font-weight: 600; }}
    QPushButton:checked:hover {{ border-color: {c['accent']}; }}
    QPushButton[primary="true"] {{ background: {grad}; color: white; border: none; font-weight: 600;
                                   padding: 7px 18px; }}
    QPushButton[primary="true"]:hover {{ background: {grad_hot}; }}
    QPushButton[primary="true"]:disabled {{ background: {c['accent_off']}; color: {c['surface']}; }}
    QPushButton[danger="true"] {{ background: {c['danger']}; color: white; border: none; font-weight: 600;
                                  padding: 7px 18px; }}
    QPushButton[danger="true"]:hover {{ background: {c['danger_hover']}; }}
    QToolButton {{ border: 1px solid transparent; padding: 5px 9px; border-radius: 10px; }}
    QToolButton#menuButton, QToolButton[popupMode="2"] {{ border: 1px solid {c['border']}; background: {c['surface']}; }}
    QToolButton:hover {{ background: {c['accent_soft']}; }}
    QPushButton#segment {{ padding: 4px 14px; }}
    QPushButton#segment:checked {{ background: {c['accent_soft']}; color: {c['accent']}; border: 1px solid {c['accent']};
                                   font-weight: 600; }}
    QToolButton:checked {{ background: {c['accent_soft']}; color: {c['accent']}; border: 1px solid {c['accent']}; }}
    QToolButton::menu-indicator {{ image: url({down}); subcontrol-position: right center; right: 2px; }}
    QToolButton[popupMode="2"] {{ padding-right: 18px; }}
    QPushButton[tight="true"], QPushButton[primary="true"][tight="true"] {{ padding: 6px 7px; }}
    QToolButton[tight="true"] {{ padding: 5px 5px; }}
    QToolButton[popupMode="2"][tight="true"] {{ padding: 5px 15px 5px 5px; }}
    QMenu {{ background: {c['surface']}; border: 1px solid {c['border']}; padding: 5px; border-radius: 10px; }}
    QMenu::item {{ padding: 6px 18px; border-radius: 7px; }}
    QMenu::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
    QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 6px; }}
    QTabBar {{ qproperty-drawBase: 0; }}
    QTabBar::tab {{ background: transparent; border: none; padding: 5px 10px; margin-right: 2px; min-width: 64px; max-width: 220px; color: {c['muted']};
                    border-top-left-radius: 8px; border-top-right-radius: 8px; }}
    QTabBar::tab:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
    QTabBar::tab:hover:!selected {{ background: {c['side']}; }}
    QTabBar::close-button {{ image: url({close}); subcontrol-position: right; margin-left: 4px; }}
    QTabBar::close-button:hover {{ image: url({close_hot}); }}
    QSlider::groove:horizontal {{ height: 4px; background: {c['border']}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {c['fill']}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {c['fill']}; width: 14px; height: 14px; margin: -5px 0;
                                  border-radius: 7px; }}

    /* text fields and lists */
    QLineEdit, QPlainTextEdit, QTextBrowser, QComboBox, QSpinBox, QListWidget {{
        background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 5px 9px;
        selection-background-color: {c['fill']}; selection-color: white; }}
    QTextBrowser {{ padding: 8px 10px; }}
    QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {c['muted']}; border-radius: 5px;
                            background: {c['surface']}; }}
    QCheckBox::indicator:hover {{ border-color: {c['accent']}; }}
    QCheckBox::indicator:checked {{ background: {c['fill']}; border-color: {c['fill']}; image: url({tick}); }}
    QCheckBox::indicator:disabled {{ background: {c['side']}; border-color: {c['border']}; }}
    QCheckBox::indicator:checked:disabled {{ background: {c['accent_off']}; }}
    QRadioButton::indicator {{ width: 14px; height: 14px; border: 1px solid {c['muted']}; border-radius: 8px; background: {c['surface']}; }}
    QRadioButton::indicator:hover {{ border-color: {c['accent']}; }}
    QRadioButton::indicator:checked {{ width: 6px; height: 6px; border: 5px solid {c['fill']}; background: white; }}
    QRadioButton::indicator:disabled {{ border-color: {c['border']}; }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {c['accent']}; }}
    /* reached with the keyboard (Tab, F6, Ctrl+K): a clear outline; a mouse click shows none (keyboard.py) */
    QPushButton[kbfocus="true"], QToolButton[kbfocus="true"], QPushButton#modeButton[kbfocus="true"],
    QListWidget[kbfocus="true"], QTabBar[kbfocus="true"], QTextBrowser[kbfocus="true"] {{
        border: 2px solid {c['accent']}; }}
    QCheckBox[kbfocus="true"], QRadioButton[kbfocus="true"] {{ border: 2px solid {c['accent']}; border-radius: 6px; }}
    QPushButton#modeButton[agent="true"]:checked[kbfocus="true"], QPushButton[primary="true"][kbfocus="true"] {{
        border: 2px solid {c['text']}; }}
    QDialog#palette {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 10px; }}
    QDialog#palette QListWidget {{ border: none; }}
    QLineEdit:disabled, QComboBox:disabled {{ color: {c['muted']}; background: {c['side']}; }}
    QComboBox {{ padding-right: 24px; }}
    QComboBox::drop-down {{ border: none; width: 24px; }}
    QComboBox::down-arrow {{ image: url({down}); width: 12px; height: 12px; }}
    QComboBox QAbstractItemView {{ background: {c['surface']}; border: 1px solid {c['border']}; padding: 4px;
                                   selection-background-color: {c['accent_soft']}; selection-color: {c['text']}; }}
    QSpinBox {{ padding-right: 20px; }}
    QSpinBox::up-button, QSpinBox::down-button {{ border: none; width: 18px; background: transparent; }}
    QSpinBox::up-arrow {{ image: url({up}); width: 10px; height: 10px; }}
    QSpinBox::down-arrow {{ image: url({down}); width: 10px; height: 10px; }}
    QListWidget::item {{ border-radius: 8px; padding: 3px 6px; border: 2px solid transparent; }}
    QListWidget::item:selected {{ background: {c['accent_soft']}; color: {c['text']};
                                  border: 2px solid {c['accent']}; }}

    QTableView {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 10px;
                  gridline-color: {c['border']}; selection-background-color: {c['accent_soft']};
                  selection-color: {c['text']}; }}
    QHeaderView::section {{ background: {c['side']}; color: {c['muted']}; border: none;
                            border-bottom: 1px solid {c['border']}; padding: 6px; font-weight: 600; }}
    QProgressBar {{ background: {c['side']}; border: none; border-radius: 6px; text-align: center; color: {c['text']}; }}
    QProgressBar::chunk {{ background: {c['accent_soft']}; border-radius: 6px; }}
    QProgressBar#thinBar {{ max-height: 10px; color: transparent; }}
    QProgressBar#thinBar::chunk {{ background: {grad}; }}

    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle {{ background: {c['border']}; border-radius: 3px; min-height: 30px; min-width: 30px; }}
    QScrollBar::handle:hover {{ background: {c['muted']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QScrollArea {{ background: transparent; }}
    """


def is_dark() -> bool:
    return C.get("bg") == DARK["bg"]


_font = ""


def use_font(app) -> None:
    """The kit's own typeface (Inter, res/fonts), so that it looks the same on every distribution; the size stays the desktop's."""
    global _font
    if not _font:
        ids = [QFontDatabase.addApplicationFont(str(f)) for f in sorted((RES / "fonts").glob("*.ttf"))]
        _font = next((n for i in ids if i >= 0 for n in QFontDatabase.applicationFontFamilies(i)), "-")
    if _font != "-":
        f = app.font()
        f.setFamilies([_font, *[x for x in f.families() if x != _font]])
        app.setFont(f)


def apply(dark: bool) -> None:
    c = DARK if dark else LIGHT
    C.clear()
    C.update(c)
    app = QApplication.instance()
    app.setStyle("Fusion")
    use_font(app)
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Base, "surface"), (QPalette.AlternateBase, "side"),
                      (QPalette.Button, "surface"), (QPalette.ToolTipBase, "surface")):
        pal.setColor(role, QColor(c[key]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText, QPalette.ToolTipText):
        pal.setColor(role, QColor(c["text"]))
    pal.setColor(QPalette.PlaceholderText, QColor(c["muted"]))
    pal.setColor(QPalette.Highlight, QColor(c["fill"]))
    pal.setColor(QPalette.HighlightedText, QColor("white"))
    pal.setColor(QPalette.Link, QColor(c["accent"]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(c["muted"]))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(c))
    from . import icons
    icons.refresh()


def set_prop(w: QWidget, name: str, value) -> None:
    """Set a style property (primary / danger) and redraw the widget with it."""
    if w.property(name) == value:
        return
    w.setProperty(name, value)
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()
