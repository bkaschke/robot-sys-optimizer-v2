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


def score(surface_held_pct: float, stopped_s: float, total_s: float, reconfigurations: int) -> float:
    """Smoothness score 0-100 (review round 2026-12-02): the share of the surface moved at the
    process speed x the share of the cycle something moves x 0.9 per arm reconfiguration."""
    moving = 1.0 - (stopped_s / total_s if total_s > 0 else 0.0)
    s = 100.0 * (surface_held_pct / 100.0) * max(0.0, moving) * 0.9 ** max(0, int(reconfigurations))
    return float(min(100.0, max(0.0, s)))


def smoothness(doc, out) -> dict:
    """How smoothly built paths ``out`` move (review round 2026-12-02): peak joint speed (deg/s,
    per sample step) and its share of that joint's limit (the cycle joint speed or the robot's,
    the lower), the 99th percentile of joint jerk (deg/s^3, finite differences: a spike-robust
    peak), arm reconfigurations, time stopped (nothing moves: settling, waiting), the share of the
    surface moved at the process speed and its dips, and ``score``."""
    from doc.cycle import cycle_settings
    from doc.paths import surface_speed

    S, T = out.plan.samples, out.times
    t, q, _ = joint_series(out)
    cs = cycle_settings(doc)
    total = float(out.cycle.get("total", T[-1] if T else 0.0))
    peak = pct = jerk = 0.0
    if len(t) > 1:
        dt = np.diff(t)
        ok = dt > 1e-9
        v = np.zeros((len(dt), q.shape[1]))
        v[ok] = np.diff(q, axis=0)[ok] / dt[ok, None]
        i, j = np.unravel_index(int(np.argmax(np.abs(v))), v.shape)
        peak = float(abs(v[i, j]))
        lim = np.degrees(cs.joint_speed)
        r = doc.robot_model()
        if r is not None:
            vl = np.asarray(r.model.velocityLimit, float)
            if j < len(vl) and vl[j] > 0:
                lim = min(lim, float(np.degrees(vl[j])))
        pct = 100.0 * peak / lim if lim > 0 else 0.0
        tm = 0.5 * (t[1:] + t[:-1])[ok]
        vv = v[ok]
        if len(vv) > 2:
            a = np.diff(vv, axis=0) / np.maximum(np.diff(tm), 1e-3)[:, None]
            jj = np.abs(np.diff(a, axis=0)) / np.maximum(np.diff(tm)[1:], 1e-3)[:, None]
            jerk = float(np.percentile(jj.max(axis=1), 99)) if len(jj) else 0.0
    stopped = float(out.cycle.get("settle", 0.0))  # the carrier settles / localises: nothing moves
    for k in range(1, min(len(S), len(T))):  # within a stop, samples where neither arm nor carrier move
        a, b = S[k - 1], S[k]
        if a.station != b.station or a.q is None or b.q is None or b.kind == "carrier":
            continue
        if (a.carrier or {}) == (b.carrier or {}) and np.max(
            np.abs(np.asarray(a.q) - np.asarray(b.q))
        ) < 1e-6:
            stopped += max(0.0, float(T[k] - T[k - 1]))
    sp = surface_speed(doc, out)
    reconf = int(out.plan.counts().get("reconfigure", 0))
    held = 100.0 * sp["held"]
    return {
        "peak_speed_deg_s": peak,
        "peak_speed_pct": pct,
        "peak_jerk_deg_s3": jerk,
        "reconfigurations": reconf,
        "stopped_s": min(stopped, total) if total > 0 else stopped,
        "surface_held_pct": held,
        "surface_dips": int(sp["dips"]),
        "score": score(held, stopped, total, reconf),
    }
