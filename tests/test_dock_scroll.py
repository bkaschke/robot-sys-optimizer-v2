"""Every panel scrolls when taller than its dock; dock tabs on top (user, 2026-12-02: settings cut
off in Advanced mode and full screen; tabs out of reach under the Paths panel)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.gui
def test_panels_scroll_and_tabs_on_top(qtbot, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox, QScrollArea, QTabWidget

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.resize(1100, 520)
    w.show()
    try:
        w.set_advanced(True)
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        assert w.tabPosition(Qt.DockWidgetArea.RightDockWidgetArea) == QTabWidget.TabPosition.North
        for name, panel in (("Setup", w.setup), ("Plan", w.plan), ("Paths", w.paths), ("Quote", w.quote)):
            area = w.docks[name].widget()
            assert isinstance(area, QScrollArea), name
            assert area.widget() is panel
        w.docks["Setup"].raise_()
        qtbot.wait(50)
        bar = w.docks["Setup"].widget().verticalScrollBar()
        assert bar.maximum() > 0  # taller than the dock: reachable by scrolling
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()
