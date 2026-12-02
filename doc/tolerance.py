"""Tolerance Monte Carlo of a plan (phase 14; v1 Results ▸ Tolerance): how often each planned point
is still reached when the part sits off by up to ``part_mm`` / ``part_deg`` and each stop by up to
``station_mm`` (random samples, opt.tolerance)."""

from __future__ import annotations

from collections.abc import Callable


def tolerance_of(
    doc,
    sol,
    results: dict,
    settings=None,
    progress: Callable[[str, float], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
    workers: int = 1,
):
    """opt.tolerance.ToleranceResult of plan ``sol`` (``results``: its nominal PointResults)."""
    from core.export import station_pose
    from core.robot import Robot
    from doc.plan import build_checker, sites, world_targets
    from opt.tolerance import ToleranceSettings, tolerance_check

    st = settings or ToleranceSettings()
    say = progress or (lambda m, f: None)
    checker = build_checker(doc, Robot(doc.robot_model().spec), sites(doc), workers, say)
    T_stops = [station_pose(doc.get("axis"), s, doc.T_world_base()) for s in sol.stations]
    r = tolerance_check(
        checker,
        world_targets(doc),
        sol,
        results,
        T_stops,
        st,
        pool=checker.pool,
        progress=say,
        cancelled=cancelled,
    )
    r.key = sol.key
    return r


def summary(r, worst: int = 5) -> str:
    """One paragraph: how often every planned point held, and the weakest points."""
    if not r.points:
        return "No planned point to test."
    pts = sorted(r.points.values(), key=lambda p: p.rate)
    weak = [p for p in pts if p.rate < 1.0][:worst]
    s = r.settings
    out = (
        f"{s.samples} samples (part ±{s.part_mm:g} mm / ±{s.part_deg:g}°, stops ±{s.station_mm:g} mm): "
        f"every planned point reached in {r.all_reached * 100:.0f} % of them."
    )
    if weak:
        out += " Weakest: " + ", ".join(
            f"#{p.pid} {p.rate * 100:.0f} %"
            + (f" (fails at {p.fail_mm:.1f} mm)" if p.fail_mm is not None else "")
            for p in weak
        )
    else:
        out += " No point was lost in any sample."
    return out
