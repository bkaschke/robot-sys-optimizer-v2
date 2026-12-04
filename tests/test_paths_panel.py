"""Paths & Programs panel (design phase 7): build, playback, program export, cycle table."""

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


def test_build_play_export(win, tmp_path):
    p = win.paths
    assert not p.build(block=True)
    assert "planner" in win.hint.text().lower()
    win.plan.preset.setCurrentIndex(win.plan.preset.findData("quick"))
    assert win.plan.run(block=True)
    assert p.build(block=True)
    n = len(p.out.plan.samples)
    assert p.slider.maximum() == n - 1 and p.path_view.actors
    k = next(i for i, s in enumerate(p.out.plan.samples) if s.q is not None and i > n // 2)
    p.go_to(k)
    assert np.allclose(win.view.q, p.out.plan.samples[k].q)
    assert p.table.rowCount() == len(p.out.plan.stations) + 1
    prog = p.export_program(tmp_path)
    assert prog is not None and prog.name == "rso_path.script"
    csv = p.export_csv(tmp_path)
    assert csv is not None and csv.read_text(encoding="utf-8").startswith("stop,")
    # changing the targets drops the paths
    t = win.doc.get("targets")
    from app.undo import QtCommand
    from doc.commands import SetItem

    win.undo_stack.push(
        QtCommand(SetItem(win.doc, "targets", t.model_copy(update={"points": t.points[:-1]}), "x"))
    )
    assert p.out is None and p.table.rowCount() == 0 and not p.path_view.actors


def test_collision_checker_ready_after_build(win, monkeypatch):
    """Phase 17: the playback collision checker is made with the paths (in the build job), not
    the first time playback reaches a collision (a pause of seconds mid-playback)."""
    import app.paths_panel as pp

    real = pp.build_paths

    def with_collision(*a, **k):
        out = real(*a, **k)
        out.plan.samples[len(out.plan.samples) // 2].issue = "collision"
        return out

    monkeypatch.setattr(pp, "build_paths", with_collision)
    win.plan.preset.setCurrentIndex(win.plan.preset.findData("quick"))
    assert win.plan.run(block=True)
    p = win.paths
    assert p.build(block=True)
    assert p._chk is not None


def test_hide_paths_from_tree(win):
    """GitHub #7: a "Paths" tree row (tick box, Show / Hide) once paths are built; saved in the view
    settings, undoable."""
    p = win.paths
    assert "paths" not in win.tree._items
    win.plan.preset.setCurrentIndex(win.plan.preset.findData("quick"))
    assert win.plan.run(block=True) and p.build(block=True)
    assert "paths" in win.tree._items
    win.tree.set_checked("paths", False)
    assert not win.doc.get("view").show_paths
    assert p.path_view.actors and not any(a.GetVisibility() for a in p.path_view.actors)
    win.undo_stack.undo()
    assert win.doc.get("view").show_paths and all(a.GetVisibility() for a in p.path_view.actors)
    win.undo_stack.redo()
    p.go_to(1)
    p._draw_path()  # drawn again: stays hidden
    assert not any(a.GetVisibility() for a in p.path_view.actors)
    p.clear()
    assert "paths" not in win.tree._items
