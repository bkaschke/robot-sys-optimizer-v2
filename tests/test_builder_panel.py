"""Builder panel (design phase 9): make a package, preview it, save it, use it in the project."""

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


def test_make_rail_and_use_it(win, tmp_path):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    b = win.builder
    b.set_kind("rail")
    b.name.setText("my_rail")
    b.add_shape("box")
    b.set_dims(0, (6000, 400, 200))
    b.set_stage(0, "fixed")
    b.add_shape("box")
    b.set_dims(1, (600, 600, 100))
    b.set_position(1, (0, 0, 200))
    assert [p.name for p in b.b.pkg.parts] == ["box", "box_2"]
    assert len(b.preview) == 2
    b.set_travel_mm(x=(-2500, 2500))
    assert b.b.pkg.x == (-2.5, 2.5)
    urdf = b.save(tmp_path / "pkg")
    assert urdf.is_file() and "axis_x" in urdf.read_text(encoding="utf-8")
    n = win.undo_stack.count()
    assert b.use(tmp_path / "used")
    assert win.undo_stack.count() == n + 1
    axis = win.doc.get("axis")
    assert axis.carrier == "rail" and {x.name for x in axis.bodies} == {"box", "box_2"}
    win.undo_stack.undo()
    assert win.doc.get("axis").carrier == "rail" and "box_2" not in {
        x.name for x in win.doc.get("axis").bodies
    }


def test_tool_and_refusal(win, tmp_path):
    assert win.open_folder(ROOT / "examples" / "rail_long_part")
    b = win.builder
    b.set_kind("rail")
    n = win.undo_stack.count()
    assert not b.use(tmp_path / "bad")  # no parts
    assert "part" in win.hint.text().lower() and win.undo_stack.count() == n
    b.set_kind("tool")
    b.name.setText("probe")
    b.add_shape("cylinder")
    b.set_dims(0, (40, 200))
    b.set_tcp_position(0, (0, 0, 250))
    assert b.use(tmp_path / "tool")
    t = win.doc.get("tool")
    assert t.name == "probe" and abs(t.tcps[0].T_head_tcp.xyz[2] - 0.25) < 1e-9


def test_mobile_preset_and_workspace(win):
    b = win.builder
    b.set_kind("mobile")
    b.add_vertical_stage()
    assert [p.name for p in b.b.pkg.parts] == ["chassis", "mast", "lift_plate"]
    assert len(b.preview) == 3
    win.workspaces.setCurrentIndex(3)  # Builder
    assert not win.docks["Builder"].visibleRegion().isEmpty()
