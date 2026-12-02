"""Changer, feedback and marker items (design 7.7-7.9): kept beside the project, validated,
saved, and the changer / feedback are inputs of plans."""

from pathlib import Path

import pytest

from doc.extras import ChangerSettings, Feedback, FeedbackRow, MarkerSettings
from doc.files import open_project, save_project

EX = Path(__file__).resolve().parents[1] / "examples"


def test_defaults_and_validation():
    doc = open_project(EX / "rail_long_part")
    assert doc.get("changer") == ChangerSettings()
    assert doc.get("feedback").rows == []
    assert doc.get("markers").kind == "apriltag_36h11"
    with pytest.raises(ValueError):
        doc.set("changer", {"change_s": -1})
    with pytest.raises(ValueError):
        doc.validate({"markers": {"size_mm": 0}})


def test_round_trip(tmp_path):
    doc = open_project(EX / "rail_long_part")
    doc.set("changer", ChangerSettings(tools=["scanner"], change_s=20, rack_xyz=(1, 2, 0)))
    doc.set("feedback", Feedback(rows=[FeedbackRow(station=0, target=3, reached=False, reason="limit")]))
    doc.set("markers", MarkerSettings(kind="aruco_4x4_50", size_mm=100))
    save_project(doc, tmp_path / "p")
    d2 = open_project(tmp_path / "p")
    assert d2.get("changer").tools == ["scanner"] and d2.get("changer").rack_xyz == (1, 2, 0)
    assert d2.get("feedback").rows[0].reason == "limit"
    assert d2.get("markers").size_mm == 100


def test_changer_is_a_plan_input():
    from core.schema import Solution, Station

    doc = open_project(EX / "rail_long_part")
    sol = Solution(label="x", stations=[Station(xyz=(0, 0, 0))])
    doc.record_study(sol)
    assert doc.out_of_date(sol.key) == []
    doc.set("markers", MarkerSettings(size_mm=90))
    assert doc.out_of_date(sol.key) == []  # markers do not change a plan
    doc.set("changer", ChangerSettings(tools=["scanner"]))
    assert doc.out_of_date(sol.key) == ["changer"]
