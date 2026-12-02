"""Start page and the first-quote walkthrough (design 7.2, 7.4)."""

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
    w.undo_stack.setClean()
    w.close()


def test_start_page_lists_and_opens(win):
    from app.start_page import StartPage

    sp = StartPage(win)
    names = [sp.list.item(i).data(256) for i in range(sp.list.count())]
    assert any(n.name == "mandrel_spar" for n in names) and any(n.name == "rail_long_part" for n in names)
    i = next(i for i, n in enumerate(names) if n.name == "mandrel_spar")
    assert "Spar" in sp.list.item(i).text()
    sp.list.setCurrentRow(i)
    assert sp.open_selected()
    assert win.doc.folder.name == "mandrel_spar" and win.is_example


def test_start_page_without_examples(win, tmp_path):
    from app.start_page import StartPage

    sp = StartPage(win, tmp_path / "nothing")
    assert sp.list.count() == 0 and not sp.list.isVisible()
    assert sp.new_btn.isEnabled() and sp.open_btn.isEnabled()
    assert sp.new_project() and win.doc is not None and win.doc.project.part is None


def test_show_at_start_setting(win):
    from app.start_page import StartPage, show_at_start

    sp = StartPage(win)
    sp.show_box.setChecked(False)
    assert not show_at_start()
    sp.show_box.setChecked(True)
    assert show_at_start()


def test_walkthrough(win, monkeypatch):
    win.new_document()
    win.walk.set_on(True)
    assert win.walk.target is win.quote.step_widget("part")
    assert "Part" in win.hint.text()
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    assert win.walk.target is win.quote.step_widget("run")
    from doc.plan import PlanRequest, plan

    sol = plan(win.doc, PlanRequest(preset="quick")).plans[0][0]
    from app.undo import QtCommand
    from doc.commands import SetItem

    win.undo_stack.push(QtCommand(SetItem(win.doc, "results", [sol], "plan")))
    assert win.walk.target is win.quote.step_widget("report")
    win.quote.reported = True
    win.quote.refresh()
    assert win.walk.target is None and "complete" in win.hint.text().lower()
    win.walk.set_on(False)
    assert win.walk.target is None
    assert win.quote.step_widget("report").styleSheet() == ""
