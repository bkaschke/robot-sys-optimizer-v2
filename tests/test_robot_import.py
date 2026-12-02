"""A robot from a URDF (phase 14 task 9)."""

import shutil
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "assets" / "robots" / "generic_6r"


def test_import_folder_and_zip(tmp_path):
    from doc.document import Document
    from doc.files import open_project
    from doc.plan import why_not
    from doc.robot_import import import_robot

    item = import_robot(SRC, tmp_path)
    assert item.urdf and Path(item.urdf).is_file() and item.name is None
    assert Path(item.urdf).is_relative_to(tmp_path / "assets" / "robots")
    d = open_project(ROOT / "examples" / "rail_long_part")
    d.set("robot", item.model_copy(update={"base_pose": d.get("robot").base_pose}))
    r = d.robot_model()
    assert r.nq == 6
    assert "analytic IK" in why_not(d)
    z = tmp_path / "arm.zip"
    with zipfile.ZipFile(z, "w") as f:
        for p in SRC.iterdir():
            f.write(p, f"arm/{p.name}")
    item2 = import_robot(z, tmp_path / "other")
    assert Path(item2.urdf).is_file()
    assert isinstance(d, Document)


def test_bad_source(tmp_path):
    from doc.robot_import import import_robot

    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError):
        import_robot(tmp_path / "empty", tmp_path / "out")
    with pytest.raises(ValueError):
        import_robot(tmp_path / "missing", tmp_path / "out")


@pytest.mark.gui
def test_setup_import_robot(qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    proj = tmp_path / "p"
    shutil.copytree(ROOT / "examples" / "rail_long_part", proj)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(proj)
        n = w.undo_stack.count()
        assert w.setup.import_robot(SRC)
        assert w.undo_stack.count() == n + 1
        r = w.doc.get("robot")
        assert r.urdf and r.name is None
        assert w.setup.robot.currentText().startswith("(URDF")
        assert w.doc.robot_model().nq == 6
        w.undo_stack.undo()
        assert w.doc.get("robot").name == "ur20"
    finally:
        w.undo_stack.setClean()
        w.close()
