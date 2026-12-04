"""Plan panel (design phase 5): run, results as one undo step, stations coloured."""

from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.gui
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def win(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Ok)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    assert w.open_folder(ROOT / "examples" / "rail_long_part")
    yield w
    w.undo_stack.setClean()
    w.close()


def test_quick_plan_results_and_colours(win):
    from core.edge_check import spacing_of
    from doc.colors import neighbours

    p = win.plan
    p.preset.setCurrentIndex(p.preset.findData("quick"))
    n0 = len(win.doc.get("results"))
    assert p.run(block=True)
    sols = win.doc.get("results")
    assert sols and p.table.rowCount() == len(sols)
    assert not win.doc.out_of_date(sols[0].key)
    tips = [it.toolTip(0) for k, it in win.tree._items.items() if k.startswith("study")]
    assert tips and all(t == "Up to date." for t in tips), tips  # the tree is redrawn after recording
    colors = p.show_plan(0)
    assert len(colors) == len(sols[0].stations)
    pts = {q.id: np.array(q.p) for q in win.doc.get("targets").points}
    for i, j in neighbours(sols[0], pts, spacing_of(np.array(list(pts.values())))):
        assert colors[i] != colors[j]
    assert len(win.view.actors["targets"]) >= len(set(colors))
    win.undo_stack.undo()
    assert len(win.doc.get("results")) == n0


def test_edge_check_note(win):
    p = win.plan
    p.preset.setCurrentIndex(p.preset.findData("quick"))
    p.edge.setChecked(True)
    assert p.run(block=True)
    assert "edge gaps" in win.doc.get("results")[0].breakdown


def test_missing_input(win):
    win.new_document()
    assert not win.plan.run(block=True)
    assert "robot" in win.hint.text().lower()


def test_max_stations_kept(win):
    """GitHub #12: Max stations stays as set when costs change, tabs switch or the panel refreshes."""
    p = win.plan
    p.max_stations.setValue(14)
    assert win.doc.get("optimizer").max_stations == 14  # saved with the project
    p.set_weight(next(iter(win.doc.get("optimizer").weights.model_dump())), 3.0)
    p.refresh()
    win.docks["Results"].raise_()
    win.docks["Plan"].raise_()
    assert p.max_stations.value() == 14
    win.undo_stack.undo()  # the cost
    win.undo_stack.undo()  # the max stations
    assert win.doc.get("optimizer").max_stations == 4 and p.max_stations.value() == 4
