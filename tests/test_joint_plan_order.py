"""Joint-move edges are checked middle first (bisection order): a blocked edge is rejected after
few collision checks; the answer is the same (phase 17: path build time on mobile_lift)."""

import numpy as np


def test_blocked_middle_found_first():
    from core.joint_plan import _edge_ok

    calls = []

    def collides(q):
        calls.append(float(q[0]))
        return abs(q[0] - 0.5) < 1e-9

    assert not _edge_ok(collides, np.zeros(1), np.ones(1), 1 / 64, False)
    assert len(calls) == 1


def test_same_answer_and_every_sample_when_clear():
    from core.joint_plan import _edge_ok

    for end in (False, True):
        seen = []
        assert _edge_ok(
            lambda q, s=seen: s.append(round(float(q[0]), 9)) or False, np.zeros(1), np.ones(1), 0.1, end
        )
        n = 10
        want = {round(i / n, 9) for i in range(1, n + 1 if end else n)}
        assert set(seen) == want and len(seen) == len(want)
    hits = {0.3}
    assert not _edge_ok(lambda q: round(float(q[0]), 9) in hits, np.zeros(1), np.ones(1), 0.1, False)
