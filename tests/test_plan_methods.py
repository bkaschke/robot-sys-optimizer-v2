"""The Optimizer list: settings shown per method, rule choice, tool design from the list
(user, 2026-12-02)."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.gui
def test_optimizer_list(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow
    from doc import tool_shape as ts
    from doc.tool_opt import ToolOptRequest

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        w.set_advanced(True)
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        p = w.plan
        keys = [p.preset.itemData(i) for i in range(p.preset.count())]
        assert keys == ["quick", "thorough", "rules", "check", "tool_keep", "tool_joint"]

        def pick(k):
            p.preset.setCurrentIndex(p.preset.findData(k))

        pick("thorough")
        assert p.costs_btn.isVisibleTo(w) and p.adv_holder.isVisibleTo(w)
        assert not p.rules_box.isVisibleTo(w) and not p.tool_opt.isVisibleTo(w)
        pick("rules")
        assert p.rules_box.isVisibleTo(w)
        assert not p.costs_btn.isVisibleTo(w) and not p.costs_box.isVisibleTo(w)
        assert not p.adv_holder.isVisibleTo(w)
        assert not p.rule_checks[3].isEnabled() and p.rule_checks[5].isEnabled()
        p.rule_checks[5].setChecked(False)
        p.rules_goal.setCurrentText("Fewest groups")
        req = p.request()
        assert req.rules == (1, 2, 3, 4, 6) and req.rules_objective == "Fewest groups"
        pick("check")
        assert not p.costs_btn.isVisibleTo(w) and not p.max_stations.isVisibleTo(w)
        pick("tool_keep")
        assert p.tool_opt.isVisibleTo(w) and p.costs_btn.isVisibleTo(w)
        assert p.run_btn.text() == "Optimize tool" and not p.tool_opt.btn.isVisibleTo(w)
        assert not p.run(block=True)  # no plan yet: tool only needs its stops
        assert "run a station plan first" in p.status.text()

        ee = ts.set_type(w.doc.get("tool"), "straight")
        w.doc.set("tool", ts.set_range(ee, "L", 0.05, 0.4))
        pick("quick")
        assert p.run(block=True)
        sol = w.doc.get("results")[0]
        pick("tool_keep")
        small = ToolOptRequest(L_tol_mm=40, coarse_samples=3, shape_evals=2)
        monkeypatch.setattr(p.tool_opt, "request", lambda: small)
        assert p.run(block=True)
        r = p.tool_opt.result
        assert r.designs and "keeping" in r.message
        stops = [dict(s.carrier) for s in sol.stations]
        assert all([dict(s.carrier) for s in d.solution.stations] == stops for d in r.designs)
        pick("tool_joint")
        assert p.max_stations.isVisibleTo(w)
    finally:
        w.set_advanced(False)
        w.undo_stack.setClean()
        w.close()
