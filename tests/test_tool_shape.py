"""Tool shape (parametric extension) and library save (phase 14 task 2)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_shape_edits():
    from core.tool import load_tool
    from doc import tool_shape as ts

    ee = ts.set_type(load_tool("orbital_sander"), "bent")  # the sample tool is a spline (GitHub #8)
    assert ee.extension.type == "bent" and "L" in ts.free_keys(ee)
    e2 = ts.set_range(ee, "L", 0.1, 0.3)
    assert e2.extension.L == (0.1, 0.3) and 0.1 <= e2.extension.nominal.L <= 0.3
    with pytest.raises(ValueError):
        ts.set_range(ee, "L", 0.4, 0.2)
    with pytest.raises(ValueError):
        ts.set_range(ee, "x", 0.0, 0.1)  # not a bent tool's value
    e3 = ts.set_type(e2, "straight")
    assert e3.extension.theta_deg == (0.0, 0.0) and ts.free_keys(e3) == ["L"]
    e4 = ts.set_nominal(e3, "L", 5.0)
    assert e4.extension.nominal.L == pytest.approx(0.3)  # clipped into the range
    assert ts.set_radius(e4, 0.02).extension.radius == 0.02


def test_library_round_trip(tmp_path, monkeypatch):
    import core.tool as ct
    from doc import tool_shape as ts

    ee = ts.set_range(ts.set_type(ct.load_tool("orbital_sander"), "bent"), "L", 0.12, 0.2)
    monkeypatch.setattr(ct, "TOOLS_DIR", tmp_path)
    ct.save_tool(ee, "my_sander")
    assert ct.list_tools() == ["my_sander"]
    back = ct.load_tool("my_sander")
    assert back.extension.L == (0.12, 0.2) and back.name == "my_sander"


@pytest.mark.gui
def test_setup_tool_shape(qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    import core.tool as ct
    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        w.set_advanced(False)
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        sh = w.setup.tool_shape
        assert not sh.isHidden()  # the connector is shown in every mode (GitHub #8)
        w.set_advanced(True)
        assert not sh.isHidden()
        assert sh.table.rowCount() == len(sh.keys())
        n = w.undo_stack.count()
        assert sh.set_range("L", 100.0, 250.0)  # mm in the GUI
        assert w.doc.get("tool").extension.L == pytest.approx((0.1, 0.25))
        assert w.undo_stack.count() == n + 1
        assert not sh.set_range("L", 300.0, 200.0)
        assert w.undo_stack.count() == n + 1
        assert sh.set_type("straight") and w.doc.get("tool").extension.type == "straight"
        monkeypatch.setattr(ct, "TOOLS_DIR", tmp_path)
        monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("shop_tool", True))
        assert sh.save_to_library() and (tmp_path / "shop_tool.yaml").is_file()
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()
