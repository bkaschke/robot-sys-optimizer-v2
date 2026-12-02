"""Collision geometry per body (phase 14 task 13)."""

import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_setting_saved_and_used(tmp_path):
    from core.robot import Robot
    from doc.extras import BodyGeom, CollisionGeometry
    from doc.files import open_project, save_project
    from doc.plan import build_checker, collision_config, sites

    proj = tmp_path / "p"
    shutil.copytree(ROOT / "examples" / "rail_long_part", proj)
    d = open_project(proj)
    assert d.get("collision") == CollisionGeometry()
    g = CollisionGeometry(bodies={"robot": BodyGeom(mode="hull"), "tool": BodyGeom(mode="reduce", faces=800)})
    d.set("collision", g)
    cfg = collision_config(d)
    assert cfg.geom["robot"].mode == "hull" and cfg.geom["tool"].faces == 800
    ch = build_checker(d, Robot(d.robot_model().spec), sites(d))
    assert ch.scene.config.geom["robot"].mode == "hull"
    save_project(d, proj)
    assert open_project(proj).get("collision") == g
    with pytest.raises(ValueError):
        BodyGeom(mode="nonsense")


def test_tool_optimizer_uses_project_geometry(monkeypatch):
    import opt.tool_geometry as tg
    from core import collision_config as cc
    from doc.extras import BodyGeom, CollisionGeometry
    from doc.files import open_project
    from doc.tool_opt import optimize_tool

    d = open_project(ROOT / "examples" / "rail_long_part")
    d.set("collision", CollisionGeometry(bodies={"tool": BodyGeom(mode="hull")}))
    seen = {}

    class StopRunError(Exception):
        pass

    def fake(*a, **k):
        seen["geom"] = dict(cc.current().geom)
        raise StopRunError

    monkeypatch.setattr(tg, "optimize_tool", fake)
    with pytest.raises(StopRunError):
        optimize_tool(d)
    assert seen["geom"]["tool"].mode == "hull"
    assert "tool" not in cc.current().geom  # restored afterwards


@pytest.mark.gui
def test_tree_menu_sets_geometry(qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        w.set_advanced(False)
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        names = [a.text() for a in w.tree.context_actions("robot")]
        assert not any("Collision" in n for n in names)
        w.set_advanced(True)
        acts = w.tree.context_actions("robot")
        menu = next(a for a in acts if a.text().startswith("Collision geometry"))
        hull = next(a for a in menu.menu().actions() if a.data() == "hull")
        n = w.undo_stack.count()
        hull.trigger()
        assert w.doc.get("collision").bodies["robot"].mode == "hull"
        assert w.undo_stack.count() == n + 1
        w.undo_stack.undo()
        assert "robot" not in w.doc.get("collision").bodies
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()
