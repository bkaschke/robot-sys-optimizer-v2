"""Cost weights in the Plan panel (user, 2026-12-02)."""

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


def test_weights_edit_undo_reset(win):
    from core.schema import Weights

    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    p = win.plan
    assert set(p.costs) == set(Weights.model_fields)
    assert all(p.costs[k].toolTip() for k in p.costs)
    p.preset.setCurrentIndex(p.preset.findData("quick"))
    assert p.run(block=True)
    sol = win.doc.get("results")[0]
    assert not win.doc.out_of_date(win.doc.study_key(sol))
    n = win.undo_stack.count()
    assert p.set_weight("stations", 20.0)
    assert win.doc.get("optimizer").weights.stations == 20.0
    assert win.undo_stack.count() == n + 1
    assert p.costs["stations"].value() == 20.0
    assert win.doc.out_of_date(win.doc.study_key(sol))
    win.undo_stack.undo()
    assert win.doc.get("optimizer").weights.stations == Weights().stations
    assert p.costs["stations"].value() == Weights().stations
    p.set_weight("travel", 3.0)
    p.reset_weights()
    assert win.doc.get("optimizer").weights == Weights()
