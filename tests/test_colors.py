"""Station colours: neighbouring stops never alike (design phase 5)."""

import numpy as np

from core.schema import Solution, Station
from doc.colors import PALETTE, neighbours, station_colors


def _sol(k, assignment):
    return Solution(stations=[Station(xyz=(i, 0, 0)) for i in range(k)], assignment=assignment)


def test_chain():
    # 5 stops along x, 4 points each, 0.1 m apart: stop i touches i + 1 only
    P, a = {}, {}
    for s in range(5):
        for j in range(4):
            pid = s * 4 + j
            P[pid] = np.array([0.1 * pid, 0.0, 0.0])
            a[pid] = s
    sol = _sol(5, a)
    assert neighbours(sol, P, 0.1) == {(0, 1), (1, 2), (2, 3), (3, 4)}
    c = station_colors(sol, P, 0.1)
    assert all(c[i] != c[i + 1] for i in range(4))


def test_more_touching_stops_than_colours():
    P = {i: np.array([0.01 * i, 0.0, 0.0]) for i in range(9)}
    sol = _sol(9, {i: i for i in range(9)})
    c = station_colors(sol, P, 1.0)
    assert len(c) == 9 and set(c) == set(PALETTE)  # all used, then reused in order


def test_unassigned_stop():
    sol = _sol(2, {0: 0})
    assert len(station_colors(sol, {0: np.zeros(3)}, 0.1)) == 2
