"""Station colours (design phase 5): each stop's targets in one colour, and two stops whose areas
touch never in the same one (greedy graph colouring; more mutually touching stops than colours
reuse the palette in order)."""

from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

PALETTE = ("#0090ff", "#e5484d", "#30a46c", "#8e4ec6", "#12a594", "#d6409f", "#ffc53d", "#3e63dd")
UNREACHED = "#ff00ff"  # magenta: no stop reaches it (user, 2026-12-02: grey did not stand out)
REASON_COLORS = {  # Advanced mode: why (core.feasibility.STAGES, the first check none passed)
    "no_ik": "#ff00ff",  # out of reach: magenta
    "joint_limits": "#ff7a00",  # orange
    "config": "#ffd400",  # yellow: only arm configurations the project rules out
    "singular": "#00e5ff",  # cyan
    "collision": "#ff1a1a",  # red
}
REASON_LABELS = {
    "no_ik": "out of reach",
    "joint_limits": "joint limit",
    "config": "arm configuration not allowed",
    "singular": "singularity",
    "collision": "collision",
}


def unreached_color(reason: str, by_reason: bool) -> str:
    """The colour of an unreached point: magenta, or by ``reason`` when ``by_reason``."""
    return REASON_COLORS.get(reason, UNREACHED) if by_reason else UNREACHED


def stop_points(sol, P_by_id: dict[int, np.ndarray]) -> list[np.ndarray]:
    k = len(sol.stations)
    pts: list[list] = [[] for _ in range(k)]
    for pid, s in sol.assignment.items():
        if int(pid) in P_by_id and 0 <= s < k:
            pts[s].append(P_by_id[int(pid)])
    return [np.array(p, float).reshape(-1, 3) for p in pts]


def neighbours(sol, P_by_id: dict[int, np.ndarray], spacing: float) -> set[tuple[int, int]]:
    """Pairs (i, j), i < j, of stops with a point of one within 1.5 spacings of a point of the other."""
    pts = stop_points(sol, P_by_id)
    trees = [cKDTree(p) if len(p) else None for p in pts]
    out = set()
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            if trees[i] is None or trees[j] is None:
                continue
            d, _ = trees[j].query(pts[i], k=1)
            if np.min(d) <= 1.5 * spacing:
                out.add((i, j))
    return out


def station_colors(sol, P_by_id: dict[int, np.ndarray], spacing: float) -> list[str]:
    """One colour per stop; neighbouring stops differ (while the palette lasts)."""
    k = len(sol.stations)
    adj: dict[int, set[int]] = {i: set() for i in range(k)}
    for i, j in neighbours(sol, P_by_id, spacing):
        adj[i].add(j)
        adj[j].add(i)
    idx: dict[int, int] = {}
    for s in sorted(range(k), key=lambda i: (-len(adj[i]), i)):
        used = {idx[n] for n in adj[s] if n in idx}
        c = 0
        while c in used:
            c += 1
        idx[s] = c
    return [PALETTE[idx[i] % len(PALETTE)] for i in range(k)]
