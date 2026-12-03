"""Plans in the model tree (review round 2026-12-02): the plan list and the show-on-part overlays
live in the tree; overlays only while a plan exists; right-click a plan to build its paths or
delete it."""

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
    assert w.open_folder(ROOT / "examples" / "rail_long_part")
    w.doc.set("results", [])
    yield w
    w.set_advanced(False)
    w.undo_stack.setClean()
    w.close()


def _actions(tree, item_id):
    return {a.text(): a for a in tree.context_actions(item_id)}


def test_plans_and_overlays_in_tree(win):
    t, p = win.tree, win.plan
    assert t._items["studies"].text(0).startswith("Plans")
    assert "overlay/cov" not in t._items
    assert not p.show_group.isVisibleTo(win)  # moved out of the Plan panel
    p.preset.setCurrentIndex(p.preset.findData("quick"))
    assert p.run(block=True)
    sols = win.doc.get("results")
    assert sols
    for k in ("overlay/cov", "overlay/markers", "overlay/ghosts"):
        assert k in t._items
    assert "overlay/envelope" not in t._items
    win.set_advanced(True)
    assert "overlay/envelope" in t._items and "overlay/base_map" in t._items

    t.set_checked("overlay/markers", True)
    assert p.show_markers.isChecked()
    p.show_cov.setChecked(True)
    assert t._items["overlay/cov"].checkState(0).value == 2  # Checked
    p.show_cov.setChecked(False)
    t.set_checked("overlay/markers", False)
    assert not p.show_markers.isChecked()

    acts = _actions(t, "overlay/cov")
    by = [k for k in acts if k.startswith("Colour by: ")]
    assert len(by) == p.score_by.count()
    acts[by[1]].trigger()
    assert p.score_by.currentIndex() == 1


def test_plan_actions(win):
    t, p = win.tree, win.plan
    p.preset.setCurrentIndex(p.preset.findData("quick"))
    assert p.run(block=True)
    n = len(win.doc.get("results"))
    key = win.doc.get("results")[-1].key
    t.select(f"study/{key}")
    assert {i.row() for i in p.table.selectedItems()} == {n - 1}
    acts = _actions(t, f"study/{key}")
    assert "Build paths" in acts and "Delete plan" in acts
    acts["Delete plan"].trigger()
    assert len(win.doc.get("results")) == n - 1
    win.undo_stack.undo()
    assert len(win.doc.get("results")) == n
