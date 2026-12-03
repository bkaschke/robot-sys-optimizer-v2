"""Study panel (design 7.5): set up, run (fake runner), sortable table, open a run, export."""

import json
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


def _fake(monkeypatch):
    """Each run: a copy of the rail example with a made-up row (reached = 10 - index)."""
    import shutil

    from doc import study as st

    def fake(spec_d, run_d, folder):
        shutil.copytree(ROOT / "examples" / "rail_long_part", folder, dirs_exist_ok=True)
        k = run_d["index"]
        row = {**run_d, "stations": 1 + k, "reached": 10 - k, "total": 10, "cycle_s": 5.0 * k, "cost": 1.0}
        row.update(seconds=0.1, warnings="", error="")
        (Path(folder) / st.RUN_FILE).write_text(json.dumps(row), encoding="utf-8")
        return row

    monkeypatch.setattr(st, "_run_job", fake)


def test_study_table_and_open(win, tmp_path, monkeypatch):
    _fake(monkeypatch)
    sp = win.study
    sp.add_parts(sorted((ROOT / "assets" / "parts" / "mandrels").glob("*.stl")))
    assert sp.parts.count() == 4
    sp.set_choice(tools=["orbital_sander", "scanner"], axes=["rail", "gantry"])
    assert sp.spec().tools == ["orbital_sander", "scanner"] and len(sp.spec().axes) == 2
    assert "16 runs" in sp.count.text()
    sp.workers.setValue(1)
    assert sp.run(tmp_path / "study", block=True)
    assert sp.table.rowCount() == 16
    sp.table.sortItems(sp.column("reached"))  # ascending: the last run (index 15) first
    key = sp.row_key(0)
    assert key.startswith("015_")
    assert sp.open_run(0)
    assert win.doc.folder == tmp_path / "study" / "runs" / key
    out = sp.export_csv(tmp_path / "t.csv")
    assert len(out.read_text(encoding="utf-8").splitlines()) == 17


def test_refuses_empty_and_reopens(win, tmp_path, monkeypatch):
    _fake(monkeypatch)
    sp = win.study
    assert not sp.run(tmp_path / "s", block=True)  # no parts
    assert "part" in win.hint.text().lower()
    sp.add_parts([ROOT / "assets" / "parts" / "mandrels" / "spar.stl"])
    sp.set_choice(tools=["orbital_sander"], axes=["rail"])
    assert sp.run(tmp_path / "s", block=True)
    sp.table.setRowCount(0)
    assert sp.open_study(tmp_path / "s")
    assert sp.table.rowCount() == 1 and sp.parts.count() == 1
