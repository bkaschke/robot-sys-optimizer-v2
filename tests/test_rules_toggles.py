"""Rule-based planner with a choice of rules (user, 2026-12-02)."""

from pathlib import Path
from types import SimpleNamespace as Ns

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _plan(k, flips=0, unreached=()):
    sol = Ns(stations=[Ns(carrier={})] * k, unreached=list(unreached), zones=[Ns(wrap_jumps=flips)])
    return sol, {}


def test_switched_off_rule_does_not_fail_a_plan():
    from opt.rules_plan import plan_rules

    def run_k(k, exclude):
        return _plan(k, flips=1)  # every plan has a wrist flip (rule 5)

    assert not plan_rules(run_k, "Fewest stations", 3).passed
    r = plan_rules(run_k, "Fewest stations", 3, rules={1, 2, 3, 4, 6})
    assert r.passed and len(r.best[0].stations) == 1


def test_rule_one_off_accepts_unreached_points():
    from opt.rules_plan import plan_rules

    def run_k(k, exclude):
        return _plan(k, unreached=[7] if k < 3 else [])

    assert len(plan_rules(run_k, "Fewest stations", 3).best[0].stations) == 3
    assert len(plan_rules(run_k, "Fewest stations", 3, rules={2, 3, 4, 5, 6}).best[0].stations) == 1


def test_request_keeps_the_reach_rules():
    from doc.plan import ALWAYS_RULES, rules_of

    assert ALWAYS_RULES == (2, 3, 4)
    assert rules_of((1, 6)) == {1, 2, 3, 4, 6}


def test_rules_plan_without_rule_five():
    from doc.files import open_project
    from doc.plan import PlanRequest, plan

    d = open_project(ROOT / "examples" / "rail_long_part")
    out = plan(d, PlanRequest(preset="rules", max_stations=3, rules=(1, 2, 3, 4, 6)))
    assert out.plans
    sol, _ = out.plans[0]
    assert sol.planner.startswith("rules")
    assert not any(v.startswith("rule 5") for v in sol.violations)


def test_labels():
    from doc.plan import LABELS

    assert LABELS["thorough"].startswith("Cost based")
    assert LABELS["quick"].startswith("Quick (cost based")
    assert LABELS["rules"].startswith("Rule based")


@pytest.mark.parametrize("bad", [(0,), (7,)])
def test_unknown_rule(bad):
    from doc.plan import rules_of

    with pytest.raises(ValueError):
        rules_of(bad)


def test_goal_names_match_the_planner():
    """The doc's goal names were not the planner's: 'fewest groups' silently ran 'fewest stations'."""
    from doc.plan import RULES_OBJECTIVES
    from opt.rules_plan import OBJECTIVES

    assert tuple(RULES_OBJECTIVES) == tuple(OBJECTIVES)
