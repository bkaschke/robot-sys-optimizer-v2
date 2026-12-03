"""Pass / dwell map of built paths (review round 2026-12-02; visual only).

The tool's footprint (doc.extras.Footprint: a disc, a scanner's field of view, a spray plume's
width at the gun's stand-off) is laid on the part at every process sample of the paths (the moves
along the surface, core.cycle_time "process"). A face of the part is under the footprint when its
centre lies inside it (in the TCP frame: within the disc's radius, or the rectangle, across the
tool's x and y), close to the TCP's plane (``DEPTH_M``) and facing the tool. Per face:

- **dwell**: the time it spends under the footprint, each move's time shared by its two samples;
- **passes**: how often it comes under the footprint, counting a new pass when it was not under
  the previous sample's footprint (or a run of process moves starts).

``upto(i)`` gives both up to sample ``i`` (playback paints as it plays), ``colors`` a heat map.
No Qt: the Paths panel drives it and the viewport paints the faces.
"""

from __future__ import annotations

import numpy as np

DEPTH_M = 0.05  # how far from the TCP's plane a face may be and still be painted
FACING = 0.2  # a face must face the tool: normal . (-tool z) above this


def _process_samples(samples) -> list[bool]:
    """Per sample: does it end or start a process move (a move along the surface)?"""
    from core.cycle_time import _kind

    flags = [False] * len(samples)
    for i in range(1, len(samples)):
        if _kind(samples[i - 1], samples[i]) == "process":
            flags[i - 1] = flags[i] = True
    return flags


def fine_mesh(doc, footprint, process: str = "custom"):
    """The part mesh subdivided so the footprint spans about 4 triangles (doc.coverage's cached
    subdivision, under its face cap): a coarse CAD mesh paints in useful detail."""
    from doc.coverage import _fine_mesh

    fp = footprint
    shape = fp.resolved(process)
    size = (
        min(fp.fov_w_m, fp.fov_d_m) if shape == "fov" else (fp.disc_d_m if shape == "disc" else fp.width_m())
    )
    return _fine_mesh(doc, max(size / 4, 0.004))


class ProcessMap:
    def __init__(self, mesh, samples, times, footprint, process: str = "custom"):
        """``mesh``: the part (part frame); ``samples`` / ``times``: built paths (PathPlan samples
        and their times, s)."""
        from scipy.spatial import cKDTree

        self.mesh = mesh
        self.centers = np.asarray(mesh.triangles_center, float)
        self.normals = np.asarray(mesh.face_normals, float)
        self.tree = cKDTree(self.centers)
        self.shape = footprint.resolved(process)
        fp = footprint
        if self.shape == "fov":
            self.half = (fp.fov_w_m / 2, fp.fov_d_m / 2)
            self.reach = float(np.hypot(*self.half))
        else:
            d = fp.disc_d_m if self.shape == "disc" else fp.width_m()
            self.half = (d / 2, d / 2)
            self.reach = d / 2
        self.samples = list(samples)
        n = len(self.samples)
        t = np.asarray(times, float) if len(times) == n else np.zeros(n)
        proc = _process_samples(self.samples)
        self.share = np.zeros(n)  # each sample's share of its process moves' time
        for i in range(1, n):
            if proc[i - 1] and proc[i] and self._kind(i) == "process":
                dt = max(0.0, t[i] - t[i - 1]) / 2
                self.share[i - 1] += dt
                self.share[i] += dt
        self.proc = proc
        self._cache: dict[int, np.ndarray] = {}

    def _kind(self, i: int) -> str:
        from core.cycle_time import _kind

        return _kind(self.samples[i - 1], self.samples[i])

    def covered(self, i: int) -> np.ndarray:
        """Face indices under the footprint at sample ``i`` (empty off the process moves)."""
        if i in self._cache:
            return self._cache[i]
        out = np.zeros(0, int)
        s = self.samples[i]
        if self.proc[i] and getattr(s, "T_part_tcp", None) is not None:
            T = np.asarray(s.T_part_tcp, float)
            o, R = T[:3, 3], T[:3, :3]
            idx = np.asarray(self.tree.query_ball_point(o, self.reach + DEPTH_M), int)
            if idx.size:
                local = (self.centers[idx] - o) @ R
                facing = self.normals[idx] @ (-R[:, 2]) > FACING
                near = np.abs(local[:, 2]) <= DEPTH_M
                if self.shape == "fov":
                    inside = (np.abs(local[:, 0]) <= self.half[0]) & (np.abs(local[:, 1]) <= self.half[1])
                else:
                    inside = np.hypot(local[:, 0], local[:, 1]) <= self.reach
                out = idx[facing & near & inside]
        self._cache[i] = out
        return out

    def upto(self, i: int) -> tuple[np.ndarray, np.ndarray]:
        """(passes, dwell s) per face from the start up to sample ``i``. Playing forward goes on
        from the last call (cheap per tick); going back starts over."""
        i = min(int(i), len(self.samples) - 1)
        st = getattr(self, "_state", None)
        if st is None or st[0] > i:
            nf = len(self.centers)
            st = [-1, np.zeros(nf, int), np.zeros(nf), np.zeros(0, int)]
        start, passes, dwell, prev = st
        for k in range(start + 1, i + 1):
            cur = self.covered(k)
            if not self.proc[k] or (k > 0 and self._kind(k) != "process"):
                prev = np.zeros(0, int)  # a new run of process moves: everything is a new pass
            new = np.setdiff1d(cur, prev, assume_unique=True) if prev.size else cur
            passes[new] += 1
            dwell[cur] += self.share[k]
            prev = cur
        self._state = [i, passes, dwell, prev]
        return passes.copy(), dwell.copy()

    @staticmethod
    def colors(values: np.ndarray, kind: str = "passes", top: float | None = None) -> np.ndarray:
        """A heat map (n, 3) uint8: grey where 0, then blue -> green -> yellow -> red up to
        ``top`` (the largest value by default; passes are capped at 4)."""
        v = np.asarray(values, float)
        hi = float(top) if top else (min(4.0, max(1.0, v.max())) if kind == "passes" else max(v.max(), 1e-9))
        x = np.clip(v / hi, 0.0, 1.0)
        stops = np.array([[0.20, 0.35, 0.95], [0.15, 0.80, 0.35], [0.98, 0.85, 0.15], [0.90, 0.15, 0.10]])
        pos = x * (len(stops) - 1)
        k = np.minimum(pos.astype(int), len(stops) - 2)
        f = (pos - k)[:, None]
        rgb = stops[k] * (1 - f) + stops[k + 1] * f
        rgb[v <= 0] = (0.62, 0.64, 0.68)
        return (rgb * 255).astype(np.uint8)
