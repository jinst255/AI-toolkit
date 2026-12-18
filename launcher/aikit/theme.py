"""The launcher's look: one light and one dark theme, the same on every desktop (Fusion style + colours)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

RES = Path(__file__).parent / "res"

LIGHT = dict(bg="#f3f5f9", surface="#ffffff", side="#e9edf4", border="#d9dee7", text="#1d2433", muted="#5b6475",
             accent="#2563eb", accent_hover="#1d4ed8", accent_soft="#e3ebff", accent_off="#a8bdf0",
             danger="#d14343", danger_hover="#b83636", user="#e3ebff", ai="#f1f3f7", error="#fde8e8",
             on="#1f9d55", warn="#b45309", code="#eef1f6", chip="#e6ebf3", dark=False)
DARK = dict(bg="#14171d", surface="#1d2129", side="#191c23", border="#2f3541", text="#e6e9ef", muted="#9aa3b2",
            accent="#4f8cff", accent_hover="#6a9dff", accent_soft="#22304d", accent_off="#2c3d61",
            danger="#e05d5d", danger_hover="#ea7373", user="#22304d", ai="#232833", error="#4a2328",
            on="#2fbf71", warn="#f0a43a", code="#262b35", chip="#2a303c", dark=True)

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
    return f"""
    QMainWindow, QDialog {{ background: {c['bg']}; }}
    QToolTip {{ background: {c['surface']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 6px;
               border-radius: 6px; }}

    /* side bar with the modes */
    #sidebar {{ background: {c['side']}; border-radius: 14px; }}
    #section {{ color: {c['muted']}; font-size: 11px; font-weight: 700; letter-spacing: 1px; padding: 10px 10px 2px 10px; }}
    QPushButton#modeButton {{ text-align: left; padding: 6px 10px; border-radius: 10px; border: none;
                              background: transparent; font-size: 13px; }}
    QPushButton#modeButton:hover {{ background: {c['accent_soft']}; }}
    QPushButton#modeButton:checked {{ background: {c['accent']}; color: white; }}

    #appTitle {{ font-size: 18px; font-weight: 800; }}
    #header QPushButton {{ padding: 5px 12px; }}
    #backButton {{ border: none; background: transparent; color: {c['accent']}; font-weight: 600; padding: 2px 6px; }}
    #backButton:hover {{ background: {c['accent_soft']}; }}
    QPushButton#smallButton {{ padding: 1px 8px; border-radius: 6px; font-size: 11px; }}
    #chatTitle {{ font-weight: 600; color: {c['muted']}; }}
    #chatInput {{ border-radius: 12px; padding: 8px 10px; }}
    #chatView {{ border: none; background: {c['bg']}; padding: 4px 8px; }}
    #away {{ background: {c['accent_soft']}; color: {c['text']}; border-radius: 8px; padding: 7px 12px; }}
    #fitDetail {{ color: {c['text']}; }}
    #modeTitle {{ font-size: 22px; font-weight: 700; }}
    #modeTip, #status, #note {{ color: {c['muted']}; }}

    /* cards */
    QGroupBox {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 12px;
                 margin-top: 16px; padding: 14px 12px 10px 12px; font-weight: 600; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 14px; top: 2px; padding: 0 4px; color: {c['muted']}; }}
    QGroupBox QLabel {{ font-weight: normal; }}
    #card {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    #card QLabel {{ font-weight: normal; }}
    #advBox {{ background: {c['side']}; border-radius: 8px; }}
    QToolButton#cardFold {{ font-size: 15px; padding: 0; color: {c['text']}; min-width: 26px; min-height: 26px;
                            border-radius: 13px; }}
    QToolButton#cardFold:hover {{ background: {c['accent_soft']}; }}
    QProgressBar#loadBar {{ max-height: 18px; font-size: 11px; color: {c['text']}; }}
    QProgressBar#loadBar::chunk {{ background: {c['accent']}; }}
    #chip {{ background: {c['chip']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    QToolButton#chipX {{ padding: 0 4px; border-radius: 8px; }}
    #resultPane {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    #sidebar QCheckBox {{ padding: 0; }}
    #sideLine {{ background: {c['border']}; margin: 0 10px; }}

    /* buttons */
    QPushButton {{ background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 8px;
                   padding: 6px 14px; }}
    QPushButton:hover {{ border-color: {c['accent']}; background: {c['accent_soft']}; }}
    QPushButton:pressed {{ background: {c['border']}; }}
    QPushButton:disabled {{ color: {c['muted']}; background: {c['side']}; border-color: {c['border']}; }}
    QPushButton[primary="true"] {{ background: {c['accent']}; color: white; border: none; font-weight: 600;
                                   padding: 7px 18px; }}
    QPushButton[primary="true"]:hover {{ background: {c['accent_hover']}; }}
    QPushButton[primary="true"]:disabled {{ background: {c['accent_off']}; color: {c['surface']}; }}
    QPushButton[danger="true"] {{ background: {c['danger']}; color: white; border: none; font-weight: 600;
                                  padding: 7px 18px; }}
    QPushButton[danger="true"]:hover {{ background: {c['danger_hover']}; }}
    QToolButton {{ border: 1px solid transparent; padding: 4px 8px; border-radius: 8px; }}
    QToolButton#menuButton, QToolButton[popupMode="2"] {{ border: 1px solid {c['border']}; background: {c['surface']}; }}
    QToolButton:hover {{ background: {c['accent_soft']}; }}
    QPushButton#segment {{ padding: 4px 14px; }}
    QPushButton#segment:checked {{ background: {c['accent_soft']}; color: {c['accent']}; border: 1px solid {c['accent']};
                                   font-weight: 600; }}
    QToolButton:checked {{ background: {c['accent_soft']}; color: {c['accent']}; border: 1px solid {c['accent']}; }}
    QToolButton::menu-indicator {{ image: url({down}); subcontrol-position: right center; right: 2px; }}
    QToolButton[popupMode="2"] {{ padding-right: 18px; }}
    QMenu {{ background: {c['surface']}; border: 1px solid {c['border']}; padding: 4px; border-radius: 8px; }}
    QMenu::item {{ padding: 5px 18px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
    QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 6px; }}
    QTabBar::tab {{ background: transparent; border: none; padding: 5px 10px; margin-right: 2px; min-width: 64px; max-width: 220px; color: {c['muted']};
                    border-top-left-radius: 8px; border-top-right-radius: 8px; }}
    QTabBar::tab:selected {{ background: {c['accent_soft']}; color: {c['text']}; }}
    QTabBar::tab:hover:!selected {{ background: {c['side']}; }}
    QTabBar::close-button {{ image: url({close}); subcontrol-position: right; margin-left: 4px; }}
    QTabBar::close-button:hover {{ image: url({close_hot}); }}
    QSlider::groove:horizontal {{ height: 4px; background: {c['border']}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {c['accent']}; width: 12px; height: 12px; margin: -4px 0;
                                  border-radius: 6px; }}

    /* text fields and lists */
    QLineEdit, QPlainTextEdit, QTextBrowser, QComboBox, QSpinBox, QListWidget {{
        background: {c['surface']}; border: 1px solid {c['border']}; border-radius: 8px; padding: 5px 8px;
        selection-background-color: {c['accent']}; selection-color: white; }}
    QTextBrowser {{ padding: 8px 10px; }}
    QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {c['muted']}; border-radius: 4px;
                            background: {c['surface']}; }}
    QCheckBox::indicator:hover {{ border-color: {c['accent']}; }}
    QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; image: url({tick}); }}
    QCheckBox::indicator:disabled {{ background: {c['side']}; border-color: {c['border']}; }}
    QCheckBox::indicator:checked:disabled {{ background: {c['accent_off']}; }}
    QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {c['accent']}; }}
    /* reached with the keyboard (Tab, F6, Ctrl+K): a clear outline; a mouse click shows none (keyboard.py) */
    QPushButton[kbfocus="true"], QToolButton[kbfocus="true"], QPushButton#modeButton[kbfocus="true"],
    QListWidget[kbfocus="true"], QTabBar[kbfocus="true"], QTextBrowser[kbfocus="true"] {{
        border: 2px solid {c['accent']}; }}
    QCheckBox[kbfocus="true"], QRadioButton[kbfocus="true"] {{ border: 2px solid {c['accent']}; border-radius: 6px; }}
    QPushButton#modeButton:checked[kbfocus="true"], QPushButton[primary="true"][kbfocus="true"] {{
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
    QListWidget::item {{ border-radius: 6px; padding: 3px 6px; border: 2px solid transparent; }}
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
    QProgressBar#thinBar::chunk {{ background: {c['accent']}; }}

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


def apply(dark: bool) -> None:
    c = DARK if dark else LIGHT
    C.clear()
    C.update(c)
    app = QApplication.instance()
    app.setStyle("Fusion")
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Base, "surface"), (QPalette.AlternateBase, "side"),
                      (QPalette.Button, "surface"), (QPalette.ToolTipBase, "surface")):
        pal.setColor(role, QColor(c[key]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText, QPalette.ToolTipText):
        pal.setColor(role, QColor(c["text"]))
    pal.setColor(QPalette.PlaceholderText, QColor(c["muted"]))
    pal.setColor(QPalette.Highlight, QColor(c["accent"]))
    pal.setColor(QPalette.HighlightedText, QColor("white"))
    pal.setColor(QPalette.Link, QColor(c["accent"]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        pal.setColor(QPalette.Disabled, role, QColor(c["muted"]))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet(c))


def set_prop(w: QWidget, name: str, value) -> None:
    """Set a style property (primary / danger) and redraw the widget with it."""
    if w.property(name) == value:
        return
    w.setProperty(name, value)
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()
