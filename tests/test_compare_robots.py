"""Compare robots on the open project (phase 13 task 3)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_compare_robots_on_the_project():
    from doc.compare import compare_robots

    from doc.files import open_project

    d = open_project(ROOT / "examples" / "rail_long_part")
    before = d.get("robot")
    rows = compare_robots(d, ["ur10e", "ur20", "no_such_robot"], preset="quick")
    assert [r.robot for r in rows[:2]] == ["ur10e", "ur20"] or {r.robot for r in rows[:2]} == {
        "ur10e",
        "ur20",
    }
    ok = [r for r in rows if not r.error]
    assert len(ok) == 2 and all(r.total == 25 and r.stations >= 1 and r.plans for r in ok)
    bad = [r for r in rows if r.error]
    assert len(bad) == 1 and bad[0].robot == "no_such_robot"
    assert rows[-1].error  # failures last, the rest best first
    assert ok == sorted(ok, key=lambda r: (-r.reached, r.cost))
    assert d.get("robot") == before  # the project is not changed


@pytest.mark.gui
def test_compare_panel_use_robot(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        c = w.study.compare
        c.check(["ur10e"])
        assert c.run(block=True)
        assert c.table.rowCount() == 1 and c.table.item(0, 0).text() == "ur10e"
        n = w.undo_stack.count()
        assert c.use_row(0)
        assert w.doc.get("robot").name == "ur10e" and w.undo_stack.count() == n + 1
        assert w.doc.get("results")  # its plans come with it
        w.undo_stack.undo()
        assert w.doc.get("robot").name == "ur20"
    finally:
        w.undo_stack.setClean()
        w.close()
