"""The main window (design 7.1, phase 2 'done when'): a v1 example opens, edits undo, the tree shows
out-of-date studies; a broken project leaves the open one; examples are never overwritten."""

import json
import shutil
from pathlib import Path

import pytest

from core.schema import Solution, Station

pytestmark = pytest.mark.gui

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "rail_long_part"


@pytest.fixture
def win(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Ok)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    assert w.open_folder(EX)
    yield w
    w.undo_stack.setClean()
    w.close()


def _texts(tree):
    return [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]


def _study_items(win):
    tree = win.tree
    top = next(
        tree.topLevelItem(i)
        for i in range(tree.topLevelItemCount())
        if tree.topLevelItem(i).text(0).startswith("Plans")
    )
    kids = [top.child(i) for i in range(top.childCount())]
    return [c for c in kids if str(c.data(0, 256)).startswith("study/")]  # not the overlays row


def test_tree_items(win):
    texts = _texts(win.tree)
    for want in ("Part", "Targets", "Robot", "Plans"):
        assert any(t.startswith(want) for t in texts), (want, texts)


def test_edit_and_undo(win):
    win.tree.select("part")
    x0 = win.doc.get("part").pose.xyz[0]
    spin = win.props.fields["x"]
    spin.setValue(spin.value() + 100.0)  # mm
    assert win.doc.get("part").pose.xyz[0] == pytest.approx(x0 + 0.1)
    assert not win.undo_stack.isClean()
    win.undo_stack.undo()
    assert win.doc.get("part").pose.xyz[0] == pytest.approx(x0)
    assert spin.value() == pytest.approx(x0 * 1000)


def test_out_of_date_studies(win):
    doc = win.doc
    sol = Solution(label="Plan A", id="a", stations=[Station(xyz=(0, 0, 0))])
    doc.project.results.append(sol)
    win.tree.rebuild()
    (item,) = _study_items(win)
    assert "re-run" in item.toolTip(0)  # from v1: no recorded inputs
    doc.record_study(sol)
    win.tree.rebuild()
    assert "Out of date" not in _study_items(win)[0].toolTip(0)
    # an input that does not clear plans marks them out of date
    from app.undo import QtCommand
    from doc.commands import SetItem

    opt = doc.get("optimizer")
    win.undo_stack.push(QtCommand(SetItem(doc, "optimizer", opt.model_copy(update={"max_stations": 9}), "x")))
    assert "optimizer" in _study_items(win)[0].toolTip(0)
    win.undo_stack.undo()
    assert "Out of date" not in _study_items(win)[0].toolTip(0)
    # moving the part clears the plans (GitHub #6); undo brings them back
    win.tree.select("part")
    win.props.fields["x"].setValue(win.props.fields["x"].value() + 50.0)
    assert _study_items(win) == []
    win.undo_stack.undo()
    assert "Out of date" not in _study_items(win)[0].toolTip(0)


def test_broken_project_keeps_document(win, tmp_path):
    bad = tmp_path / "bad"
    bad.mkdir()
    data = json.loads((EX / "project.json").read_text(encoding="utf-8"))
    data["part"]["mesh"] = "assets/nothing.stl"
    (bad / "project.json").write_text(json.dumps(data), encoding="utf-8")
    doc = win.doc
    assert not win.open_folder(bad)
    assert win.doc is doc


def test_example_is_never_overwritten(win, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    assert win.is_example
    before = (EX / "project.json").read_bytes()
    dest = tmp_path / "copy"
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(dest))
    win.tree.select("part")
    win.props.fields["x"].setValue(win.props.fields["x"].value() + 10.0)
    assert win.save()  # Save on an example is Save as
    assert (EX / "project.json").read_bytes() == before
    assert (dest / "project.json").exists() and win.doc.folder == dest
    assert not win.is_example and win.undo_stack.isClean()
    shutil.rmtree(dest)


def test_hide_from_tree(win):
    win.tree.set_checked("robot", False)
    assert not any(a.GetVisibility() for a in win.view.actors["robot"])


def test_unsaved_changes_prompt(win, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    win.tree.select("part")
    win.props.fields["x"].setValue(win.props.fields["x"].value() + 10.0)
    doc = win.doc
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Cancel)
    assert not win.open_folder(ROOT / "examples" / "gantry_overhead")
    assert win.doc is doc  # Cancel keeps the edited project open
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    assert win.open_folder(ROOT / "examples" / "gantry_overhead")
    assert win.doc is not doc and win.undo_stack.isClean()
