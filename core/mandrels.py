"""Aerospace-sized layup mandrels as test and example parts (v2 design, section 10).

Four generic tools, the size of real aerospace layup mandrels, built with CadQuery (OpenCascade) so
they exist as true CAD (STEP, B-rep faces) and as meshes (STL): the user had no parts to share and
asked for aerospace layup mandrels. Nothing here copies a real program's geometry.

- ``wing_skin``: a cambered, slightly twisted tool surface, ~8 m span x 2.5 m chord, on a plinth.
- ``fuselage_panel``: a 120 deg cylindrical skin (R 2 m) 6 m long, on a base frame.
- ``spar``: a tapered spar block 10 m long (400 -> 200 mm wide) with rounded top edges.
- ``nacelle``: a doubly curved half shell, 2.5 m diameter narrowing to 1.9 m over 3 m.

Geometry in millimetres (CAD convention), z up, the base on z = 0, x along the part's length.
``export_all`` writes STEP in mm and STL in metres (v2's internal unit).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

import cadquery as cq
import numpy as np


def _profile(wp: cq.Workplane, ys: np.ndarray, zs: np.ndarray) -> cq.Workplane:
    """Closed section on a YZ workplane: up the left side, the top curve, down, along the base."""
    pts = [(float(y), float(z)) for y, z in zip(ys, zs, strict=True)]
    return (
        wp.moveTo(pts[0][0], 0)
        .lineTo(*pts[0])
        .spline(pts[1:], includeCurrent=True)
        .lineTo(pts[-1][0], 0)
        .close()
    )


def wing_skin() -> cq.Workplane:
    span, chord, plinth = 8000.0, 2500.0, 300.0
    ys = np.linspace(-chord / 2, chord / 2, 9)
    wp = cq.Workplane("YZ")
    n = 5
    for k in range(n):
        x = k / (n - 1)
        camber = 250.0 - 100.0 * x  # less camber toward the tip
        twist = math.radians(3.0) * x  # the top surface tilts across the chord along the span
        zs = plinth + 300.0 + camber * (1 - (2 * ys / chord) ** 2) + np.tan(twist) * ys
        if k:
            wp = wp.workplane(offset=span / (n - 1))
        wp = _profile(wp, ys, zs)
    body = wp.loft(ruled=False)
    base = (
        cq.Workplane("XY")
        .box(span + 200, chord + 200, plinth, centered=(False, True, False))
        .translate((-100, 0, 0))
    )
    return base.union(body)


def fuselage_panel() -> cq.Workplane:
    length, r_out, skin, base_h = 6000.0, 2000.0, 100.0, 500.0
    a0, a1 = math.radians(30), math.radians(150)
    zc = base_h - r_out * math.sin(a0)  # the arc ends sit on the base
    r_in = r_out - skin

    def pt(r, a):
        return (r * math.cos(a), zc + r * math.sin(a))

    sector = (
        cq.Workplane("YZ")
        .moveTo(*pt(r_out, a0))
        .threePointArc(pt(r_out, math.pi / 2), pt(r_out, a1))
        .lineTo(*pt(r_in, a1))
        .threePointArc(pt(r_in, math.pi / 2), pt(r_in, a0))
        .close()
        .extrude(length)
    )
    width = 2 * r_out * math.cos(a0) + 200
    base = cq.Workplane("XY").box(length, width, base_h, centered=(False, True, False))
    ribs = [
        cq.Workplane("XY")
        .box(80, width - 200, base_h + 700, centered=(True, True, False))
        .translate((x, 0, 0))
        for x in (300.0, length / 2, length - 300.0)
    ]
    out = base.union(sector)
    inside = cq.Workplane("YZ").center(0, zc).circle(r_in + 1.0).extrude(length)
    for r in ribs:  # support ribs under the skin, trimmed to its inside
        out = out.union(r.intersect(inside))
    return out


def spar() -> cq.Workplane:
    length, h = 10000.0, 300.0
    root = cq.Workplane("YZ").center(0, h / 2).rect(400, h)
    tip = root.workplane(offset=length).center(0, 0).rect(200, h)
    body = tip.loft(ruled=True)
    return body.faces(">Z").edges("not |Y").fillet(20.0)  # the two long, tapered top edges


def nacelle() -> cq.Workplane:
    length = 3000.0
    radii = (1250.0, 1210.0, 1120.0, 950.0)
    wp = cq.Workplane("YZ")
    for k, r in enumerate(radii):
        if k:
            wp = wp.workplane(offset=length / (len(radii) - 1))
        wp = wp.moveTo(-r, 200).threePointArc((0, 200 + r), (r, 200)).close()
    shell = wp.loft(ruled=False).faces("<Z").shell(-100.0)  # 100 mm wall, open underneath
    base = cq.Workplane("XY").box(length, 2 * radii[0], 200, centered=(False, True, False))
    return base.union(shell)


BUILDERS: dict[str, Callable[[], cq.Workplane]] = {
    "wing_skin": wing_skin,
    "fuselage_panel": fuselage_panel,
    "spar": spar,
    "nacelle": nacelle,
}


def export_all(
    out_dir: Path, tolerance_mm: float = 1.0, angular: float = 0.2, max_edge_m: float = 0.1
) -> list[Path]:
    """STEP (mm) and STL (m, edges <= ``max_edge_m``) of every mandrel into ``out_dir``."""
    import trimesh

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for name, build in BUILDERS.items():
        wp = build()
        step = out_dir / f"{name}.step"
        cq.exporters.export(wp, str(step))
        verts, tris = wp.val().tessellate(tolerance_mm, angular)
        v = np.array([(p.x, p.y, p.z) for p in verts], float) * 1e-3
        mesh = trimesh.Trimesh(v, np.asarray(tris, int), process=True)
        # CAD tessellation makes long thin triangles; real part STLs are dense: split to <= 100 mm
        vs, fs = trimesh.remesh.subdivide_to_size(mesh.vertices, mesh.faces, max_edge=max_edge_m)
        mesh = trimesh.Trimesh(vs, fs, process=True)
        stl = out_dir / f"{name}.stl"
        mesh.export(stl)
        written += [step, stl]
    return written
