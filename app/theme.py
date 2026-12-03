"""Light / dark mode (user, 2026-12-02): the Qt palette of the whole app and the 3D view's
background and floor, saved per user (``app.graphics.store()``, key ``ui/dark``)."""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QStyleFactory

KEY = "ui/dark"
VIEW = {  # background bottom, top, floor grid
    False: ("#f4f6f8", "#c9d3df", "#9aa6b4"),
    True: ("#1b1e22", "#363d47", "#5d6773"),
}
_light: dict = {}


def saved_dark() -> bool:
    from app.graphics import store

    return str(store().value(KEY, "true")).lower() in ("1", "true")  # dark unless turned off


def save_dark(on: bool) -> None:
    from app.graphics import store

    s = store()
    s.setValue(KEY, bool(on))
    s.sync()


def dark_palette() -> QPalette:
    p = QPalette()
    c = {
        QPalette.ColorRole.Window: "#2b2f35",
        QPalette.ColorRole.WindowText: "#e6e8eb",
        QPalette.ColorRole.Base: "#1f2227",
        QPalette.ColorRole.AlternateBase: "#2b2f35",
        QPalette.ColorRole.ToolTipBase: "#3a3f46",
        QPalette.ColorRole.ToolTipText: "#e6e8eb",
        QPalette.ColorRole.Text: "#e6e8eb",
        QPalette.ColorRole.Button: "#353a41",
        QPalette.ColorRole.ButtonText: "#e6e8eb",
        QPalette.ColorRole.BrightText: "#ff6b6b",
        QPalette.ColorRole.Link: "#5aa9ff",
        QPalette.ColorRole.Highlight: "#2f7fd8",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.PlaceholderText: "#8b929b",
    }
    for role, col in c.items():
        p.setColor(role, QColor(col))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor("#7b828b"))
    return p


def apply(dark: bool, view=None) -> None:
    """Switch the app (palette, style) and ``view`` (an app.viewport.Viewport) to dark / light."""
    app = QApplication.instance()
    if app is not None:
        if not _light:
            _light["style"] = app.style().name()
            _light["palette"] = QPalette(app.palette())
        if dark:
            app.setStyle(QStyleFactory.create("Fusion"))
            app.setPalette(dark_palette())
        else:
            app.setStyle(QStyleFactory.create(_light["style"]))
            app.setPalette(_light["palette"])
    if view is not None:
        view.set_colors(*VIEW[bool(dark)])
