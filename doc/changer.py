"""Plans with a tool changer (design 7.7): the robot may change between the project's tool and the
changer's tools. Target groups are given to tools (a group's allowed tools, else the tool that
reaches most of its points), each tool's groups are planned with the one planner, and every change
adds its time plus the carrier's trip to the tool rack and back to the cost and the cycle time."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from core.process import PRESETS
from core.schema import Targets
from doc.document import Document
from doc.plan import PlanRequest, plan
from doc.quote import apply_process


@dataclass
class ChangerOutcome:
    parts: list = field(default_factory=list)  # [(tool name, Solution, point results)] in tool order
    assignment: dict[str, str] = field(default_factory=dict)  # group -> tool
    changes: int = 0
    change_time_s: float = 0.0
    cost: float = 0.0
    cycle_s: float | None = None
    status: str = ""


def tools_of(doc) -> list[str]:
    """The project's tool, then the changer's (each once)."""
    first = doc.get("tool").name if doc.get("tool") is not None else None
    return list(dict.fromkeys([t for t in (first, *doc.get("changer").tools) if t]))


def with_tool(doc, tool_name: str, groups: list[str] | None = None) -> Document:
    """A copy of ``doc`` with end effector ``tool_name`` and only the target groups ``groups``
    (all when None). Group TCP choices the other tool does not have are cleared (any TCP)."""
    from core.tool import load_tool

    ee = doc.get("tool") if doc.get("tool") is not None and doc.get("tool").name == tool_name else None
    ee = ee or load_tool(tool_name)
    known = {t.name for t in ee.tcps}
    t = doc.get("targets")
    keep = set(groups) if groups is not None else {g.name for g in t.groups}
    tg = Targets(
        groups=[
            g.model_copy(update={"tcps": [c for c in g.tcps if c in known]})
            for g in t.groups
            if g.name in keep
        ],
        points=[p for p in t.points if p.group in keep],
    )
    own = doc.get("tool")
    if own is not None and ee.process != own.process and ee.process in PRESETS:
        for g in tg.groups:  # the other tool's process: its standoff / tilt (a scanner keeps its range)
            tg = apply_process(tg, g.name, ee.process)
    project = doc.project.model_copy(update={"end_effector": ee, "targets": tg, "results": []})
    feats = {k: v for k, v in doc.get("features").items() if k in keep}
    return Document(project, doc.folder, None, feats, doc.get("system"))


def _assign(doc, tools: list[str], req: PlanRequest, say, cancelled) -> dict[str, str]:
    groups = [g.name for g in doc.get("targets").groups]
    allowed = doc.get("changer").allowed
    out = {g: allowed[g][0] for g in groups if allowed.get(g) and len(allowed[g]) == 1}
    open_ = [g for g in groups if g not in out]
    if not open_:
        return out
    by_group = {p.id: p.group for p in doc.get("targets").points}
    reach: dict[str, dict[str, int]] = {}
    for k, tool in enumerate(tools):
        say(f"trying {tool} on all groups", k / max(len(tools), 1))
        res = plan(with_tool(doc, tool, open_), PlanRequest(preset="quick", max_stations=req.max_stations))
        n = dict.fromkeys(open_, 0)
        if res.plans:
            for pid in res.plans[0][0].assignment:
                n[by_group[int(pid)]] += 1
        reach[tool] = n
        if cancelled():
            break
    for g in open_:
        cand = [t for t in tools if t in reach and (not allowed.get(g) or t in allowed[g])] or tools[:1]
        out[g] = max(cand, key=lambda t: (reach.get(t, {}).get(g, 0), -tools.index(t)))
    return out


def _trip_s(doc, a, b) -> float:
    """Carrier time from stop ``a`` to the rack and on to stop ``b`` (0 for a static base)."""
    from core.cycle_time import trapezoid
    from doc.cycle import cycle_settings

    if doc.get("axis").mode != "movable":
        return 0.0
    cs = cycle_settings(doc)
    rack = np.array(doc.get("changer").rack_xyz[:2], float)
    d1 = float(np.linalg.norm(np.array(a.xyz[:2]) - rack))
    d2 = float(np.linalg.norm(rack - np.array(b.xyz[:2])))
    return trapezoid(d1, cs.carrier_speed, cs.carrier_acc) + trapezoid(d2, cs.carrier_speed, cs.carrier_acc)


def plan_with_changer(doc, req: PlanRequest, progress=None, cancelled=None) -> ChangerOutcome:
    """The changer plan. With one tool it is the ordinary plan (no changes)."""
    say = progress or (lambda m, f: None)
    is_cancelled = cancelled or (lambda: False)
    tools = tools_of(doc)
    if len(tools) <= 1:
        out = plan(doc, req, progress, cancelled)
        if not out.plans:
            return ChangerOutcome(status=out.status)
        sol, res = out.plans[0]
        return ChangerOutcome([(tools[0], sol, res)], {}, 0, 0.0, sol.cost, sol.cycle_s, out.status)
    assignment = _assign(doc, tools, req, say, is_cancelled)
    parts = []
    for tool in tools:
        groups = [g for g, t in assignment.items() if t == tool]
        if not groups or is_cancelled():
            continue
        say(f"planning {tool} ({', '.join(groups)})", 0.5)
        out = plan(with_tool(doc, tool, groups), req)
        if out.plans:
            sol, res = out.plans[0]
            sol = sol.model_copy(
                update={"label": f"[{tool}] {sol.label}", "provenance": {**sol.provenance, "tool": tool}}
            )
            parts.append((tool, sol, res))
    if not parts:
        return ChangerOutcome(assignment=assignment, status="No plan found.")
    changes = len(parts) - 1
    s = doc.get("changer")
    change = sum(
        s.change_s + _trip_s(doc, parts[k][1].stations[-1], parts[k + 1][1].stations[0])
        for k in range(changes)
    )
    cycles = [p[1].cycle_s for p in parts]
    cycle = None if any(c is None for c in cycles) else float(sum(cycles)) + change
    if cycle is None and changes:
        cycle = float(sum(c or 0.0 for c in cycles)) + change
    cost = float(sum(p[1].cost for p in parts))
    status = f"{len(parts)} tools, {changes} change(s) ({change:.0f} s)"
    return ChangerOutcome(parts, assignment, changes, float(change), cost, cycle, status)
