"""Colour by score (phase 14; spec §8 "one colour-by-score view", v1 Targets ▸ Colour part by and
Optimize ▸ Base placement).

* Part: each point of the shown plan scored (clearance, manipulability, joint-limit margin,
  tolerance reach rate); each triangle takes its nearest point's score (within 1.5 spacings, as the
  coverage view), red = poor to green = good.
* Base placement: every floor position around the targets scored by how many targets a robot
  standing there could reach (reachability map vote, no collisions), best marked.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np

# key -> (label, unit, lo, hi): scores are clipped to lo..hi for the colours
SCORES = {
    "clearance": ("Clearance", "mm", 0.0, 50.0),
    "manipulability": ("Manipulability", "% of max", 0.0, 100.0),
    "limit": ("Joint-limit margin", "°", 0.0, 30.0),
    "tolerance": ("Tolerance reach rate", "%", 0.0, 100.0),
}
UNSCORED = (200, 200, 200)


def colour(f: float) -> tuple[int, int, int]:
    """0 -> red, 0.5 -> yellow, 1 -> green."""
    f = min(1.0, max(0.0, float(f)))
    if f < 0.5:
        return (220, int(40 + 2 * f * 180), 40)
    return (int(220 - 2 * (f - 0.5) * 180), 220, 40)


def point_scores(results: dict, what: str, tolerance=None) -> dict[int, float]:
    """{point id: score} of a plan's PointResults (``tolerance``: a ToleranceResult for "tolerance")."""
    if what == "tolerance":
        return {int(p): 100.0 * t.rate for p, t in tolerance.points.items()} if tolerance is not None else {}
    ok = {
        int(p): r
        for p, r in (results or {}).items()
        if getattr(r, "status", "") != "unreachable" and getattr(r, "q", None) is not None
    }
    if what == "clearance":
        return {p: (r.clearance * 1000 if math.isfinite(r.clearance) else 1e9) for p, r in ok.items()}
    if what == "limit":
        return {p: float(r.limit_margin_deg) for p, r in ok.items()}
    if what == "manipulability":
        top = max((float(r.manipulability) for r in ok.values()), default=0.0) or 1.0
        return {p: 100.0 * float(r.manipulability) / top for p, r in ok.items()}
    raise ValueError(f"unknown score {what!r}")


def part_colors(doc, scores: dict[int, float], what: str):
    """(mesh in the part frame, (n_faces, 3) uint8): each triangle in its nearest point's score
    colour (within 1.5 target spacings, facing the same way); grey where no point scores it."""
    from scipy.spatial import cKDTree

    from doc.coverage import FACING, _fine_mesh, _spacing, _unit

    sp = _spacing(doc)
    mesh = _fine_mesh(doc, sp / 3)
    rgb = np.tile(np.array(UNSCORED, np.uint8), (len(mesh.faces), 1))
    by_id = {p.id: p for p in doc.get("targets").points}
    ids = [i for i in scores if i in by_id]
    if not ids:
        return mesh, rgb
    P = np.array([by_id[i].p for i in ids], float)
    N = _unit([by_id[i].n for i in ids])
    _, _, lo, hi = SCORES[what]
    val = np.array([(min(max(scores[i], lo), hi) - lo) / (hi - lo) for i in ids])
    d, j = cKDTree(P).query(mesh.triangles_center, k=1, distance_upper_bound=1.5 * sp)
    hit = np.isfinite(d)
    jj = j[hit]
    facing = np.einsum("ij,ij->i", mesh.face_normals[hit], N[jj]) > FACING
    idx = np.flatnonzero(hit)[facing]
    rgb[idx] = np.array([colour(v) for v in val[jj[facing]]], np.uint8)
    return mesh, rgb


def base_votes(
    doc,
    step_m: float = 0.1,
    half_m: float | None = None,
    progress: Callable[[str, float], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
):
    """opt.reachability.VoteGrid around the targets: how many targets a base at each floor position
    could reach (map estimate, collisions ignored), at the robot's current base height."""
    from core import targets as tg
    from core.robot import Robot
    from doc.plan import why_not
    from opt.reachability import map_for_tcps, vote_bases

    reason = why_not(doc)
    if reason:
        raise ValueError(reason)
    say = progress or (lambda m, f: None)
    ee = doc.get("tool")
    say("loading reachability map (first time per tool length: ~1 min)", 0.0)
    rmap = map_for_tcps(
        Robot(doc.robot_model().spec),
        doc.tool_model(),
        [c.name for c in ee.tcps],
        cancelled=cancelled,
        any_offset=ee.extension.type in ("pose", "bent2"),
    )
    t = doc.get("targets")
    _, P, N, G = tg.as_arrays(t)
    Tp = doc.T_world_part()
    Pw, Nw = P @ Tp[:3, :3].T + Tp[:3, 3], N @ Tp[:3, :3].T
    tilt = {g.name: g.tilt_deg for g in t.groups}
    cones = np.array([tilt.get(g, 0.0) for g in G])
    lo, hi = Pw[:, :2].min(axis=0), Pw[:, :2].max(axis=0)
    c = (lo + hi) / 2
    half = float(half_m) if half_m else float(max(hi - lo) / 2 + 1.5)
    xs = np.arange(c[0] - half, c[0] + half + 1e-9, step_m)
    ys = np.arange(c[1] - half, c[1] + half + 1e-9, step_m)
    Tb = doc.T_world_base()
    say("scoring base positions", 0.8)
    return vote_bases(rmap, Pw, Nw, cones, xs, ys, Tb[2, 3], Tb[:3, :3])


def vote_rgba(v, n_targets: int) -> np.ndarray:
    """(ny, nx, 4) uint8: partial coverage in red..yellow, full coverage by quality yellow..green,
    transparent where nothing is reached."""
    full = v.coverage >= n_targets - 1e-6
    frac = v.coverage / max(1, n_targets)
    qmax = float(v.quality[full].max()) if full.any() else 1.0
    val = np.where(full, 0.5 + 0.5 * v.quality / max(qmax, 1e-9), 0.5 * frac)
    rgba = np.zeros(v.score.shape + (4,), np.uint8)
    for k, f in np.ndenumerate(val):
        rgba[k][:3] = colour(f)
    rgba[..., 3] = np.where(v.coverage > 0, 170, 0)
    return rgba


def vote_text(v, n_targets: int) -> str:
    bx, by = v.best()
    k = np.unravel_index(np.argmax(v.score), v.score.shape)
    return (
        f"Best base position: x {bx * 1000:.0f} mm, y {by * 1000:.0f} mm, reaching about "
        f"{v.coverage[k]:.0f} of {n_targets} targets (map estimate, collisions not checked)."
    )
