"""Feedback from the real controller (design 7.9): a reach test program per station (move to each
target the plan gives it), a result CSV the controller run fills in (format in
``docs/FEEDBACK_CSV.md``), and a re-plan that keeps every station still fine and plans the refused
targets again."""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from core.schema import Solution, Targets
from doc.extras import Feedback, FeedbackRow

COLUMNS = ("station", "target", "reached", "reason", "j1", "j2", "j3", "j4", "j5", "j6")
TEMPLATE = "reach_test_template.csv"


def reach_test(doc, sol, results: dict, fmt: str, folder: Path) -> list[Path]:
    """One program per station (``rso_reach_s<k>``) visiting the targets assigned to it with the
    planned joints, and ``reach_test_template.csv`` (one row per station and target, ``reached``
    empty). Stations are numbered from 1 in the files."""
    from core.export import station_pose
    from core.path_types import PathPlan, PathSample, StationPath
    from core.robot import Robot
    from core.robot_program import FORMATS, program

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    robot = Robot(doc.robot_model().spec)
    tm = doc.tool_model()
    T_wp = doc.T_world_part()
    T_pw = np.linalg.inv(T_wp)
    tcp0 = doc.get("tool").tcps[0].name
    out, rows = [], []
    for k, st in enumerate(sol.stations):
        T_base = station_pose(doc.get("axis"), st, doc.T_world_base())
        samples = []
        for pid in sorted(p for p, s in sol.assignment.items() if s == k):
            r = results.get(pid) if results else None
            if r is None or r.q is None:
                continue
            tcp = r.tcp or tcp0
            T_wt = T_base @ robot.fk(r.q) @ tm.T_flange_tcp(tcp, sol.tool_values)
            samples.append(PathSample(k, None, pid, pid, 0.0, T_pw @ T_wt, tcp, np.asarray(r.q, float)))
            rows.append({"station": k + 1, "target": pid, "reached": "", "reason": ""})
        if not samples:
            continue
        plan = PathPlan([StationPath(k, T_base, dict(st.carrier), samples)], 0.0)
        T_ft = tm.T_flange_tcp(samples[0].tcp, sol.tool_values)
        path = folder / f"rso_reach_s{k + 1}{FORMATS[fmt]}"
        path.write_text(program(fmt, plan, T_ft, T_wp, None, name=f"rso_reach_s{k + 1}"), encoding="utf-8")
        out.append(path)
    tpl = folder / TEMPLATE
    with tpl.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, restval="")
        w.writeheader()
        w.writerows(rows)
    out.append(tpl)
    return out


def read_feedback(path: Path, doc, sol) -> tuple[Feedback, list[str]]:
    """The controller's result file -> (Feedback, problems). Rows with an empty ``reached`` are not
    tested; rows naming a station or target the plan does not have are left out and listed."""
    ids = {p.id for p in doc.get("targets").points}
    n = len(sol.stations)
    rows, problems = [], []
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        for i, r in enumerate(csv.DictReader(f), start=2):
            try:
                st, pid = int(r["station"]), int(r["target"])
                reached = (r.get("reached") or "").strip()
            except (KeyError, TypeError, ValueError):
                problems.append(f"line {i}: needs station, target and reached")
                continue
            if not reached:
                continue
            if not 1 <= st <= n or pid not in ids:
                problems.append(f"line {i}: station {st} / target {pid} is not in this plan")
                continue
            if reached not in ("0", "1"):
                problems.append(f"line {i}: reached must be 1 or 0, not {reached!r}")
                continue
            qs = [r.get(f"j{j}") for j in range(1, 7)]
            q = [float(v) for v in qs] if all(v not in (None, "") for v in qs) else None
            rows.append(
                FeedbackRow(
                    station=st - 1, target=pid, reached=reached == "1", reason=r.get("reason") or "", q=q
                )
            )
    return Feedback(rows=rows, source=Path(path).name, plan=sol.key), problems


def disagreements(sol, fb: Feedback) -> list[FeedbackRow]:
    """Rows where the controller and the plan disagree (refused although planned there, or reached
    from a station the plan did not give the target to while it is unreached)."""
    out = []
    for r in fb.rows:
        planned = sol.assignment.get(r.target) == r.station
        if planned and not r.reached or r.reached and r.target in sol.unreached:
            out.append(r)
    return out


def replan_with_feedback(doc, sol, results: dict, fb: Feedback, req, progress=None, cancelled=None):
    """(new Solution, point results). Stations are kept; targets the controller refused leave their
    station and are planned again on their own (new stations appended); unreached targets the
    controller reached join that station."""
    from doc.plan import plan

    refused = {(r.station, r.target) for r in fb.rows if not r.reached}
    assignment = {p: s for p, s in sol.assignment.items() if (s, p) not in refused}
    for r in fb.rows:
        if r.reached and r.target in sol.unreached and r.station < len(sol.stations):
            assignment[r.target] = r.station
    orphans = sorted(p for p, s in sol.assignment.items() if (s, p) in refused)
    unreached = [p for p in sol.unreached if p not in assignment]
    stations = list(sol.stations)
    res = dict(results or {})
    cost = sol.cost
    if orphans:
        t = doc.get("targets")
        keep = {p.group for p in t.points if p.id in orphans}
        sub_t = Targets(
            groups=[g for g in t.groups if g.name in keep], points=[p for p in t.points if p.id in orphans]
        )
        from doc.document import Document

        sub = Document(
            doc.project.model_copy(update={"targets": sub_t, "results": []}),
            doc.folder,
            None,
            {},
            doc.get("system"),
        )
        out = plan(sub, req, progress, cancelled)
        if out.plans:
            s2, r2 = out.plans[0]
            base = len(stations)
            stations += list(s2.stations)
            assignment.update({p: base + s for p, s in s2.assignment.items()})
            unreached += [p for p in s2.unreached if p not in assignment]
            res.update(r2)
            cost += s2.cost
        else:
            unreached += orphans
    n = len(doc.get("targets").points)
    new = Solution(
        label=f"Feedback re-plan: {len(stations)} stations: {len(assignment)}/{n} reached",
        stations=stations,
        assignment=assignment,
        unreached=sorted(set(unreached)),
        cost=cost,
        breakdown={**sol.breakdown, "controller refusals": float(len(orphans))},
        tool_values=sol.tool_values,
        planner="feedback",
        provenance={**sol.provenance, "feedback": fb.source},
    )
    if not orphans and not any(r.reached and r.target in sol.unreached for r in fb.rows):
        new = sol.model_copy(update={"provenance": {**sol.provenance, "feedback": fb.source}})
    return new, res
