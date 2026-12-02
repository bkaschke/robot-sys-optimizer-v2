"""Coverage on the part (user, 2026-12-02): which stop works each piece of the surface.

Two sources, both display only:

* ``from_paths``: the stripe the tool sweeps along its process path (the TCP's scan width, else the
  target spacing) around each surface sample, in the colour of the sample's stop.
* ``from_targets``: before paths exist, each triangle takes the stop of its nearest assigned target
  (within 1.5 target spacings).

A stop reaching its area in more than one arm configuration gets one shade of its colour per
configuration (``shade`` 0, 1, ...). Triangles facing away from the target / tool are not painted, so
a thin part's back face stays clear. The part mesh is subdivided (cached) so a stripe is drawn
with at least ~4 triangles across.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import trimesh
from scipy.spatial import cKDTree

MAX_FACES = 400_000  # subdivision cap (display only)
FACING = 0.2  # min cos between a triangle normal and the target normal to paint it
_SUB: dict = {}


@dataclass
class Coverage:
    mesh: trimesh.Trimesh  # part frame, subdivided
    stop: np.ndarray  # per face: stop index, -1 = not covered
    shade: np.ndarray  # per face: arm configuration index within the stop

    def stops(self) -> set[int]:
        return {int(s) for s in np.unique(self.stop) if s >= 0}


def _spacing(doc) -> float:
    from core.edge_check import spacing_of

    pts = doc.get("targets").points
    P = np.array([p.p for p in pts], float).reshape(-1, 3)
    return float(spacing_of(P)) if len(P) > 1 else 0.05


def _fine_mesh(doc, max_edge: float) -> trimesh.Trimesh:
    """The part mesh subdivided to ``max_edge`` (enlarged to stay under MAX_FACES); cached."""
    m = doc.part_mesh()
    L = np.asarray(m.edges_unique_length)[np.asarray(m.faces_unique_edges)].max(axis=1)

    def count(e: float) -> float:  # subdivide_to_size halves edges: 4 faces per level
        return float(np.sum(4.0 ** np.ceil(np.log2(np.maximum(L / e, 1.0)))))

    while count(max_edge) > MAX_FACES:
        max_edge *= 1.25
    key = (id(m), len(m.faces), tuple(np.round(m.bounds, 6).ravel()), round(max_edge, 6))
    hit = _SUB.get(key)
    if hit is not None:
        return hit
    if float(np.max(m.edges_unique_length)) > max_edge:
        V, F = trimesh.remesh.subdivide_to_size(m.vertices, m.faces, max_edge, max_iter=12)
        fine = trimesh.Trimesh(V, F, process=False)
    else:
        fine = trimesh.Trimesh(m.vertices.copy(), m.faces.copy(), process=False)
    _SUB.clear()
    _SUB[key] = fine
    return fine


def _shade_of(configs: dict[int, list[str]], stop: int, config: str) -> int:
    lst = configs.setdefault(stop, [])
    if config not in lst:
        lst.append(config)
    return lst.index(config)


def _paint(mesh, P, N, stop, shade, radius) -> Coverage:
    """Each triangle within ``radius`` of a sample point P (normal N, facing) takes its stop."""
    n_f = len(mesh.faces)
    out_stop = np.full(n_f, -1, int)
    out_shade = np.zeros(n_f, int)
    if len(P) == 0:
        return Coverage(mesh, out_stop, out_shade)
    C = mesh.triangles_center
    d, j = cKDTree(P).query(C, k=1, distance_upper_bound=radius)
    hit = np.isfinite(d)
    jj = j[hit]
    facing = np.einsum("ij,ij->i", mesh.face_normals[hit], N[jj]) > FACING
    idx = np.flatnonzero(hit)[facing]
    out_stop[idx] = stop[jj[facing]]
    out_shade[idx] = shade[jj[facing]]
    return Coverage(mesh, out_stop, out_shade)


def from_targets(doc, sol, res: dict | None = None) -> Coverage:
    """Nearest assigned target within 1.5 spacings; shade by its arm configuration (``res``:
    point id -> PointResult, None: one shade per stop)."""
    sp = _spacing(doc)
    mesh = _fine_mesh(doc, sp / 3)
    by_id = {p.id: p for p in doc.get("targets").points}
    configs: dict[int, list[str]] = {}
    P, N, S, H = [], [], [], []
    for pid, s in sol.assignment.items():
        p = by_id.get(int(pid))
        if p is None or not 0 <= s < len(sol.stations):
            continue
        r = (res or {}).get(int(pid))
        if r is not None and getattr(r, "status", "") == "unreachable":
            continue
        P.append(p.p)
        N.append(p.n)
        S.append(int(s))
        H.append(_shade_of(configs, int(s), getattr(r, "config", "") or ""))
    return _paint(
        mesh, np.array(P, float).reshape(-1, 3), _unit(N), np.array(S, int), np.array(H, int), 1.5 * sp
    )


def stripe_width(doc, out=None) -> float:
    """The tool's stripe (m): the scan width of the TCP the path uses, else the target spacing."""
    ee = doc.get("tool")
    used = {s.tcp for s in out.plan.samples} if out is not None else set()
    widths = [
        t.scan_width_mm / 1000.0
        for t in (ee.tcps if ee is not None else [])
        if t.scan_width_mm and (not used or t.name in used)
    ]
    return float(max(widths)) if widths else _spacing(doc)


def from_paths(doc, out, configs: dict | None = None, width_m: float | None = None) -> Coverage:
    """The stripe swept by the process samples of a built path (``out``: doc.paths.PathOutcome).
    ``configs``: point id -> arm configuration label (shades); None: one shade per stop."""
    w = float(width_m) if width_m else stripe_width(doc, out)
    mesh = _fine_mesh(doc, w / 4)
    by_id = {p.id: p for p in doc.get("targets").points}
    shades: dict[int, list[str]] = {}
    P, N, S, H = [], [], [], []
    step = w / 4
    for x in out.plan.samples:
        if x.kind or x.a not in by_id or x.b not in by_id:
            continue
        pa, pb = by_id[x.a], by_id[x.b]
        a, b = np.array(pa.p, float), np.array(pb.p, float)
        cfg = (configs or {}).get(int(x.b), "")
        h = _shade_of(shades, int(x.station), cfg)
        n = np.array(pa.n, float) + np.array(pb.n, float)
        # densify the segment so the stripe has no gaps between coarse samples
        k = max(1, int(np.ceil(np.linalg.norm(b - a) / step)))
        for t in np.linspace(0.0, 1.0, k + 1):
            P.append(a + (b - a) * t)
            N.append(n)
            S.append(int(x.station))
            H.append(h)
    P = np.array(P, float).reshape(-1, 3)
    if len(P):
        P, keep = np.unique(np.round(P, 6), axis=0, return_index=True)
        N, S, H = [N[i] for i in keep], [S[i] for i in keep], [H[i] for i in keep]
    return _paint(mesh, P, _unit(N), np.array(S, int), np.array(H, int), w / 2)


def _unit(N) -> np.ndarray:
    N = np.array(N, float).reshape(-1, 3)
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)


def shade_rgb(hex_color: str, k: int) -> np.ndarray:
    """Shade ``k`` of a stop colour: 0 itself, then alternately darker / lighter."""
    c = np.array([int(hex_color.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4)], float)
    if k <= 0:
        return c
    f = min(0.25 * ((k + 1) // 2), 0.75)
    return c * (1 - f) if k % 2 else c + (255 - c) * f


def face_colors(cov: Coverage, stop_colors: list[str], base: str = "#d9d9d9") -> np.ndarray:
    """(n_faces, 3) uint8: covered faces in their stop shade, the rest ``base``."""
    out = np.tile(shade_rgb(base, 0), (len(cov.stop), 1))
    for s in cov.stops():
        if s >= len(stop_colors):
            continue
        m = cov.stop == s
        for k in np.unique(cov.shade[m]):
            out[m & (cov.shade == k)] = shade_rgb(stop_colors[s], int(k))
    return np.clip(out, 0, 255).astype(np.uint8)
