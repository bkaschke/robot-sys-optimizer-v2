"""User-frame CSV per stop (phase 14 task 12)."""

import csv
import io
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def planned():
    from doc.files import open_project
    from doc.plan import PlanRequest, plan

    d = open_project(ROOT / "examples" / "rail_long_part")
    sol, res = plan(d, PlanRequest(preset="quick")).plans[0]
    return d, sol, res


def test_rows_match_stop_poses(planned):
    from core.export import station_pose
    from doc.paths import user_frames_csv

    d, sol, _ = planned
    text, conv = user_frames_csv(d, sol)
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) == len(sol.stations)
    for st, r in zip(sol.stations, rows, strict=True):
        T = np.linalg.inv(station_pose(d.get("axis"), st, d.T_world_base())) @ d.T_world_part()
        assert float(r["x_mm"]) == pytest.approx(T[0, 3] * 1000, abs=1e-3)
        assert float(r["z_mm"]) == pytest.approx(T[2, 3] * 1000, abs=1e-3)
        assert float(r["r33"]) == pytest.approx(T[2, 2], abs=1e-5)
    assert conv == d.robot_model().spec.frame_convention


@pytest.mark.gui
def test_paths_panel_export(qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        assert w.paths.export_user_frames(tmp_path) is None  # no plan yet
        p = w.plan
        p.preset.setCurrentIndex(p.preset.findData("quick"))
        assert p.run(block=True)
        out = w.paths.export_user_frames(tmp_path)
        assert out is not None and out.name == "userframes.csv"
        n = len(out.read_text(encoding="utf-8").strip().splitlines())
        assert n == 1 + len(w.doc.get("results")[0].stations)
    finally:
        w.undo_stack.setClean()
        w.close()
