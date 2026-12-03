"""Startup chooser and Quote mode (review round 2026-12-02): the start page asks Quick quote or
Engineering, then a project or example opens in that layout. Quote mode = the Quote steps, the 3D
view and the Results summary; *Open in engineering mode* switches the layout in place."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.gui
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def win(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    yield w
    w.set_mode("engineering")
    w.undo_stack.setClean()
    w.close()


def _shown(w):
    return {t for t, d in w.docks.items() if d.isVisible()}


def test_chooser_then_quote_layout_then_engineering(win):
    from app.start_page import StartPage

    w = win
    w.set_advanced(True, save=False)
    page = StartPage(w)
    assert page.quote_btn.text().startswith("Quick quote") and page.eng_btn.text().startswith("Engineering")
    page.quote_btn.setChecked(True)
    page.list.setCurrentRow(
        [page.list.item(i).text().split(":")[0] for i in range(page.list.count())].index("rail_long_part")
    )
    assert page.open_selected()
    assert w.mode == "quote"
    assert _shown(w) == {"Quote", "Results"}
    tabs = w.results.tabs
    assert tabs.isTabVisible(0) and not any(tabs.isTabVisible(i) for i in range(1, tabs.count()))
    assert not w.advanced  # stripped down
    w.resize(1500, 950)
    w.set_mode("quote")
    assert w.docks["Quote"].width() >= min(w.quote.sizeHint().width(), 700)  # the steps fit
    btn = w.quote.engineering_btn
    assert btn.isVisibleTo(w.quote)
    btn.click()
    assert w.mode == "engineering"
    assert {"Model", "Plan", "Paths", "Quote", "Results", "Setup"} <= _shown(w)
    assert all(tabs.isTabVisible(i) for i in range(tabs.count()))
    assert w.advanced  # as it was before Quote mode
    assert not btn.isVisibleTo(w.quote)
    assert w.mode_action.isChecked() is False  # View > Quick quote mode
    w.mode_action.trigger()
    assert w.mode == "quote"


def test_mode_remembered(win):
    from app.main_window import MainWindow
    from app.start_page import StartPage

    win.set_mode("quote")
    w2 = MainWindow()
    try:
        assert StartPage(w2).quote_btn.isChecked()  # the chooser offers the last mode first
    finally:
        w2.close()
