"""GitHub #10: delete the part (right-click Part, or Delete on its row) with everything made on it;
one undo step brings it all back."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.gui
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def win(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    assert w.open_folder(ROOT / "examples" / "rail_long_part")
    yield w
    w.undo_stack.setClean()
    w.close()


def test_delete_part_and_undo(win, qtbot):
    from PySide6.QtCore import Qt

    doc = win.doc
    robot, tool, axis = doc.get("robot"), doc.get("tool"), doc.get("axis")
    n = len(doc.get("targets").points)
    assert n and any(a.text() == "Delete part..." for a in win.tree.context_actions("part"))
    win.tree.select("part")
    qtbot.keyClick(win.tree, Qt.Key.Key_Delete)
    assert doc.get("part") is None and not doc.get("targets").points and not doc.get("targets").groups
    assert doc.get("results") == [] and doc.get("features") == {}
    assert (doc.get("robot"), doc.get("tool"), doc.get("axis")) == (robot, tool, axis)  # kept
    assert "Delete part" in win.undo_stack.undoText()
    assert win.mover.item is None  # no handle left on a part that is gone
    win.undo_stack.undo()
    assert doc.get("part") is not None and len(doc.get("targets").points) == n
    assert not win.delete_part(confirm=False) or doc.get("part") is None


def test_delete_part_refused_without_a_part(win):
    win.delete_part(confirm=False)
    assert not win.delete_part(confirm=False)
