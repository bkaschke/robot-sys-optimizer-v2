"""Real cell panel (design 7.7-7.9): changer plans, controller feedback, station markers."""

import csv
from pathlib import Path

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
    yield w
    w.undo_stack.setClean()
    w.close()


def _split(win):
    from app.undo import QtCommand
    from core.schema import Targets
    from doc.commands import SetItem

    t = win.doc.get("targets")
    g = t.groups[0]
    groups = [g.model_copy(update={"name": "left"}), g.model_copy(update={"name": "right"})]
    pts = [p.model_copy(update={"group": "left" if p.p[0] < 0 else "right"}) for p in t.points]
    win.undo_stack.push(QtCommand(SetItem(win.doc, "targets", Targets(groups=groups, points=pts), "split")))


def test_changer_plan(win, tmp_path):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    _split(win)
    rc = win.real
    rc.refresh()
    assert rc.set_changer(["scanner"], {"left": "orbital_sander", "right": "scanner"}, change_s=20)
    assert win.doc.get("changer").tools == ["scanner"]
    win.plan.preset.setCurrentIndex(win.plan.preset.findData("quick"))
    assert win.plan.run(block=True)  # the Plan button plans with the changer when it lists tools
    sols = win.doc.get("results")
    assert [s.provenance.get("tool") for s in sols] == ["orbital_sander", "scanner"]
    assert "change" in win.hint.text().lower()
    # the scanner part's paths and program use the scanner
    win.plan.table.selectRow(1)
    assert win.paths.build(block=True)
    assert win.paths.out_doc.get("tool").name == "scanner"
    assert win.paths.out is not None  # not dropped as 'other targets'
    prog = win.paths.export_program(tmp_path)
    from doc.changer import with_tool

    T = with_tool(win.doc, "scanner").tool_model().T_flange_tcp(win.paths.out.plan.samples[0].tcp)
    assert f"{T[2, 3]:.6f}"[:5] in prog.read_text(encoding="utf-8")


def test_feedback_replan(win, tmp_path):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    win.plan.preset.setCurrentIndex(win.plan.preset.findData("quick"))
    assert win.plan.run(block=True)
    rc = win.real
    files = rc.export_reach_test(tmp_path)
    assert files and any(f.suffix == ".csv" for f in files)
    sol = win.doc.get("results")[0]
    refuse = sorted(p for p, s in sol.assignment.items() if s == 0)[:2]
    with open(tmp_path / "res.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["station", "target", "reached", "reason"])
        w.writerows([(1, p, 0, "limit") for p in refuse])
    assert rc.import_feedback(tmp_path / "res.csv")
    assert len(win.doc.get("feedback").rows) == 2 and "2" in rc.fb_info.text()
    assert rc.replan()
    new = win.doc.get("results")[0]
    assert new.planner == "feedback" and all(new.assignment.get(p) != 0 for p in refuse)
    win.undo_stack.undo()
    assert win.doc.get("results")[0].key == sol.key


def test_markers_export(win, tmp_path):
    assert win.open_folder(ROOT / "examples" / "mobile_amr")
    win.plan.preset.setCurrentIndex(win.plan.preset.findData("quick"))
    assert win.plan.run(block=True)
    rc = win.real
    rc.kind.setCurrentIndex(rc.kind.findData("aruco_4x4_50"))
    files = rc.export_markers(tmp_path)
    n = len(win.doc.get("results")[0].stations)
    assert len([f for f in files if f.suffix == ".pdf"]) == n
    assert (tmp_path / "marker_poses.csv").is_file() and (tmp_path / "marker_layout.svg").is_file()
    assert win.doc.get("markers").kind == "aruco_4x4_50"
