"""Joint configuration preference per project (review round 2026-12-02): shoulder, elbow and wrist
each Any / Preferred (a cost: the preferred branch wins when it is feasible) / Required (a rule: other
branches are not used; such points are unreached with reason "config")."""

from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


def _checker(d):
    from core.robot import Robot
    from doc.plan import build_checker, sites

    return build_checker(d, Robot(d.robot_model().spec), sites(d))


def _labels(d, res):
    from core.configs import config_label
    from core.ik import make_ik

    ik = make_ik(d.robot_model())
    return [config_label(ik, r.q) for r in res if r.q is not None]


def test_saved_and_a_plan_input(tmp_path):
    from doc.extras import ConfigRule, JointPreference
    from doc.files import open_project, save_project

    d = open_project(ROOT / "examples" / "rail_long_part")
    assert d.get("joint_pref") == JointPreference()
    keys = [s.key for s in d.get("results")]
    before = {k: d.out_of_date(k) for k in keys}
    jp = JointPreference(elbow=ConfigRule(sign="-", mode="required"))
    d.set("joint_pref", jp)
    assert d.joint_pref_settings() == (("E", "-", "required"),)
    for k in keys:
        assert "joint_pref" in d.out_of_date(k) or before[k] == ["v1"]
    save_project(d, tmp_path / "p")
    assert open_project(tmp_path / "p").get("joint_pref") == jp
    with pytest.raises(ValueError):
        ConfigRule(mode="sometimes")


def test_required_and_preferred():
    from doc.extras import ConfigRule, JointPreference
    from doc.files import open_project

    d = open_project(ROOT / "examples" / "rail_long_part")
    tg = d.get("targets")
    pts = tg.points[::6]
    groups = {g.name: g for g in tg.groups}

    def run():
        ch = _checker(d)
        return [ch.check_point(p.id, np.asarray(p.p), np.asarray(p.n), groups[p.group]) for p in pts]

    free = run()
    labs = _labels(d, free)
    assert labs
    elbows = [lab[lab.index("E") + 1] for lab in labs]
    other = "-" if elbows.count("+") >= elbows.count("-") else "+"  # the less used elbow
    d.set("joint_pref", JointPreference(elbow=ConfigRule(sign=other, mode="required")))
    req = run()
    assert all(lab[lab.index("E") + 1] == other for lab in _labels(d, req))
    gone = [r for r, f in zip(req, free, strict=True) if r.q is None and f.q is not None]
    assert all(r.reason == "config" for r in gone)
    d.set("joint_pref", JointPreference(elbow=ConfigRule(sign=other, mode="preferred")))
    pref = run()
    assert sum(r.q is not None for r in pref) == sum(r.q is not None for r in free)  # nothing lost
    n_other = lambda res: sum(lab[lab.index("E") + 1] == other for lab in _labels(d, res))  # noqa: E731
    assert n_other(pref) >= n_other(req) and n_other(pref) > n_other(free)


@pytest.mark.gui
def test_plan_panel_box(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        box = w.plan.joint_pref
        box.set_choice("elbow", "Require \u2212")
        assert w.doc.joint_pref_settings() == (("E", "-", "required"),)
        w.undo_stack.undo()
        assert w.doc.joint_pref_settings() == ()
        assert box.combos["elbow"].currentText() == "Any"
        w.undo_stack.redo()
        assert box.combos["elbow"].currentText() == "Require \u2212"
    finally:
        w.undo_stack.setClean()
        w.close()


@pytest.mark.slow
def test_mobile_lift_required_one_configuration_per_stop():
    """The review's stutter: mobile_lift's quick plan used 7 arm configurations at its stop (6
    reconfigurations in the paths). Required on all three factors: one per stop, none unreached."""
    from collections import Counter

    from doc.extras import ConfigRule, JointPreference
    from doc.files import open_project
    from doc.paths import PathSettings, build_paths
    from doc.plan import PlanRequest, plan

    d = open_project(ROOT / "examples" / "mobile_lift")
    d.set(
        "joint_pref",
        JointPreference(
            shoulder=ConfigRule(sign="-", mode="required"),
            elbow=ConfigRule(sign="+", mode="required"),
            wrist=ConfigRule(sign="+", mode="required"),
        ),
    )
    sol, res = plan(d, PlanRequest(preset="quick")).plans[0]
    assert not sol.unreached
    per: dict[int, Counter] = {}
    labs = _labels(d, [res[pid] for pid in sol.assignment])
    for (_pid, st), lab in zip(sol.assignment.items(), labs, strict=True):
        per.setdefault(st, Counter())[lab] += 1
    assert all(len(c) == 1 for c in per.values()), per
    out = build_paths(d, sol, res, PathSettings())
    assert out.plan.counts()["reconfigure"] == 0
