"""Reach study results (review round 2026-12-02): a plan's summary, per stop and per point rows,
joint series of its built paths and a CSV of the point rows. Used by the Results dock and the
Quote metrics."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

import numpy as np

from doc.colors import REASON_LABELS

COLUMNS = (
    "id",
    "group",
    "stop",
    "status",
    "why",
    "config",
    "clearance_mm",
    "limit_margin_deg",
    "manipulability",
)


@dataclass
class Summary:
    stops: int
    points: int
    reached: int
    unreached: int
    reach_pct: float
    configs_by_stop: list[list[str]] = field(default_factory=list)
    config_changes: int = 0  # extra arm configurations over all stops (each one costs a joint move)
    min_clearance_mm: float = float("inf")
    min_manip: float = 0.0
    min_limit_deg: float = 0.0
    cycle: dict | None = None  # seconds by part (process, approach, joint, carrier, settle, total)
    cycle_source: str = ""  # "simulated" (built paths) | "estimated" | ""


def _labeller(doc):
    """config label of a joint pose (core.configs), or None without a robot."""
    r = doc.robot_model()
    if r is None:
        return None
    from core.configs import config_label
    from core.ik import make_ik

    ik = make_ik(r)
    return lambda q: config_label(ik, np.asarray(q, float))


def _configs(doc, sol, res) -> dict[int, str]:
    """point id -> arm configuration label of its reached pose."""
    label = None
    out = {}
    for pid in sol.assignment:
        r = (res or {}).get(int(pid))
        if r is None or getattr(r, "q", None) is None or r.status == "unreachable":
            continue
        c = getattr(r, "config", "") or ""
        if not c:
            label = label or _labeller(doc)
            c = label(r.q) if label is not None else ""
        out[int(pid)] = c
    return out


def summary(doc, sol, res, cycle: dict | None = None, cycle_source: str = "") -> Summary:
    """The plan ``sol`` (``res``: point id -> PointResult) in numbers; ``cycle`` from built paths
    (simulated) or an estimate."""
    pts = doc.get("targets").points
    unreached = {int(i) for i in sol.unreached} | {p.id for p in pts if p.id not in sol.assignment}
    n = len(pts)
    reached = n - len(unreached & {p.id for p in pts})
    cfg = _configs(doc, sol, res)
    by_stop: list[list[str]] = [[] for _ in sol.stations]
    for pid, c in cfg.items():
        s = int(sol.assignment[pid])
        if 0 <= s < len(by_stop) and c and c not in by_stop[s]:
            by_stop[s].append(c)
    ok = [r for pid, r in (res or {}).items() if pid in cfg]
    clear = [r.clearance for r in ok if np.isfinite(r.clearance)]
    return Summary(
        stops=len(sol.stations),
        points=n,
        reached=reached,
        unreached=n - reached,
        reach_pct=100.0 * reached / n if n else 0.0,
        configs_by_stop=by_stop,
        config_changes=sum(max(0, len(c) - 1) for c in by_stop),
        min_clearance_mm=1000 * min(clear) if clear else float("inf"),
        min_manip=min((r.manipulability for r in ok), default=0.0),
        min_limit_deg=min((r.limit_margin_deg for r in ok), default=0.0),
        cycle=dict(cycle) if cycle else None,
        cycle_source=cycle_source if cycle else "",
    )


def point_rows(doc, sol, res) -> list[dict]:
    """One row per target point (COLUMNS); stop is 1-based, "" when not reached."""
    cfg = _configs(doc, sol, res)
    rows = []
    for p in doc.get("targets").points:
        r = (res or {}).get(p.id)
        s = sol.assignment.get(p.id)
        reached = s is not None and p.id in cfg
        status = r.status if r is not None and reached else "unreachable"
        reason = "" if reached else (getattr(r, "reason", "") or "not assigned")
        rows.append(
            {
                "id": p.id,
                "group": p.group,
                "stop": int(s) + 1 if reached else "",
                "status": status,
                "why": REASON_LABELS.get(reason, reason),
                "config": cfg.get(p.id, ""),
                "clearance_mm": round(1000 * r.clearance, 1) if reached and np.isfinite(r.clearance) else "",
                "limit_margin_deg": round(r.limit_margin_deg, 1) if reached else "",
                "manipulability": round(r.manipulability, 4) if reached else "",
            }
        )
    return rows


def stop_rows(doc, sol, res, times: dict[int, float] | None = None) -> list[dict]:
    """One row per stop: points, arm configurations, carrier values, time (built paths)."""
    rows = point_rows(doc, sol, res)
    out = []
    for i, st in enumerate(sol.stations):
        mine = [r for r in rows if r["stop"] == i + 1]
        out.append(
            {
                "stop": i + 1,
                "points": len(mine),
                "configs": sorted({r["config"] for r in mine if r["config"]}),
                "carrier": ", ".join(f"{k} {v:.3f}" for k, v in (st.carrier or {}).items()),
                "time_s": None if times is None else times.get(i),
            }
        )
    return out


def rows_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]) if rows else list(COLUMNS), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def joint_series(out) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(times s, joints deg (n, j), joint speeds deg/s) of built paths ``out`` (samples with joints)."""
    S, T = out.plan.samples, out.times
    keep = [i for i, s in enumerate(S) if s.q is not None and i < len(T)]
    t = np.array([T[i] for i in keep], float)
    q = np.degrees(np.array([np.asarray(S[i].q, float) for i in keep]))
    if len(t) < 2:
        return t, q, np.zeros_like(q)
    vel = np.gradient(q, t, axis=0, edge_order=1) if np.all(np.diff(t) > 0) else _safe_grad(q, t)
    return t, q, vel


def _safe_grad(q: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Speeds where samples may share a time stamp (a held pose): differences over positive steps."""
    v = np.zeros_like(q)
    for i in range(1, len(t)):
        dt = t[i] - t[i - 1]
        if dt > 1e-9:
            v[i] = (q[i] - q[i - 1]) / dt
    return v


def stop_times(out) -> dict[int, float]:
    """Seconds spent at each stop (0-based) along built paths ``out``."""
    S, T = out.plan.samples, out.times
    acc: dict[int, float] = {}
    for i in range(1, min(len(S), len(T))):
        acc[S[i].station] = acc.get(S[i].station, 0.0) + max(0.0, T[i] - T[i - 1])
    return acc
