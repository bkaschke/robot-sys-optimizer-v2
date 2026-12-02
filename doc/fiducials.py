"""Fiducial markers at planned stations (design 7.8): one marker on the floor at each stop (offset in
the stop's base frame), printable 1:1 on A4 (PDF at a stated dpi: the printed edge is the marker
size), a floor layout drawing (SVG, mm) and the marker poses in the part frame (CSV) for the
robot's localisation. Images come from OpenCV's aruco module, run in its own process
(``doc.marker_render``: cv2 and OR-Tools cannot share a process in this env)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from doc.marker_render import A4_MM, MARGIN_MM

KINDS = {  # kind -> ids in its dictionary
    "aruco_4x4_50": 50,
    "aruco_5x5_100": 100,
    "aruco_6x6_250": 250,
    "apriltag_16h5": 30,
    "apriltag_25h9": 35,
    "apriltag_36h11": 587,
    "charuco_5x7": 250,  # a 5 x 7 ChArUco board per station (17 ArUco 5x5 markers each)
}
LABELS = {
    "aruco_4x4_50": "ArUco 4x4 (50)",
    "aruco_5x5_100": "ArUco 5x5 (100)",
    "aruco_6x6_250": "ArUco 6x6 (250)",
    "apriltag_16h5": "AprilTag 16h5",
    "apriltag_25h9": "AprilTag 25h9",
    "apriltag_36h11": "AprilTag 36h11",
    "charuco_5x7": "ChArUco board 5x7",
}
CHARUCO_IDS = 17


@dataclass
class Marker:
    id: int  # marker id (a ChArUco board: its first marker id)
    station: int  # 0-based
    T_world_marker: np.ndarray


def _check(s) -> None:
    if s.kind not in KINDS:
        raise ValueError(f"unknown marker type {s.kind!r}; one of {', '.join(KINDS)}")
    most = A4_MM[0] - 2 * MARGIN_MM
    if s.size_mm > most:
        raise ValueError(f"a {s.size_mm:.0f} mm marker does not fit an A4 page (at most {most:.0f} mm)")


def markers(doc, sol, s) -> list[Marker]:
    """One marker per station: on the floor (z = 0), ``s.offset_xy_mm`` from the stop in its base
    frame, turned with the stop. ValueError when the dictionary has too few ids."""
    from core.export import station_pose

    _check(s)
    per = CHARUCO_IDS if s.kind.startswith("charuco") else 1
    need = s.first_id + per * len(sol.stations)
    if need > KINDS[s.kind]:
        raise ValueError(
            f"{s.kind} has {KINDS[s.kind]} ids; {len(sol.stations)} stations from id {s.first_id} need {need}"
        )
    out = []
    dx, dy = (v / 1000 for v in s.offset_xy_mm)
    for k, st in enumerate(sol.stations):
        T_b = station_pose(doc.get("axis"), st, doc.T_world_base())
        p = T_b @ np.array([dx, dy, 0.0, 1.0])
        yaw = float(np.arctan2(T_b[1, 0], T_b[0, 0]))
        T = np.eye(4)
        T[:2, :2] = [[np.cos(yaw), -np.sin(yaw)], [np.sin(yaw), np.cos(yaw)]]
        T[:3, 3] = (p[0], p[1], 0.0)
        out.append(Marker(s.first_id + per * k, k, T))
    return out


def _run(job: dict) -> str:
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "job.json"
        f.write_text(json.dumps(job), encoding="utf-8")
        r = subprocess.run(  # by path: -I (no user site, no cwd on sys.path) and no doc import
            [sys.executable, "-I", str(Path(__file__).with_name("marker_render.py")), str(f)],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    if r.returncode != 0:
        raise RuntimeError(f"marker rendering failed: {r.stderr.strip().splitlines()[-1:]}")
    return r.stdout


def render_pages(
    s, ms: list[Marker], pdfs: list[Path], pngs: list[Path] | None = None, dpi: int = 300
) -> None:
    """Write each marker's A4 page as a 1:1 PDF at ``dpi`` (and a PNG when given)."""
    _check(s)
    pages = [
        {"id": m.id, "station": m.station, "pdf": str(p), "png": str(pngs[i]) if pngs else ""}
        for i, (m, p) in enumerate(zip(ms, pdfs, strict=True))
    ]
    job = {"kind": s.kind, "size_mm": s.size_mm, "dpi": dpi, "label": LABELS[s.kind], "pages": pages}
    _run({"render": job})


def decode(kind: str, png: Path) -> dict:
    """Ids and edge lengths (px) of the markers found in an image (checks of printed pages)."""
    return json.loads(_run({"decode": {"kind": kind, "png": str(png)}}))


def poses_csv(doc, ms: list[Marker]) -> str:
    """Marker poses in the part frame (mm, yaw in degrees about z)."""
    T_pw = np.linalg.inv(doc.T_world_part())
    buf = io.StringIO()
    buf.write("id,station,x_mm,y_mm,z_mm,yaw_deg\n")
    for m in ms:
        T = T_pw @ m.T_world_marker
        yaw = np.degrees(np.arctan2(T[1, 0], T[0, 0]))
        x, y, z = T[:3, 3] * 1000
        buf.write(f"{m.id},{m.station + 1},{x:.1f},{y:.1f},{z:.1f},{yaw:.2f}\n")
    return buf.getvalue()


def layout_svg(doc, sol, ms: list[Marker]) -> str:
    """Top view in mm (world x right, y up, scale 1:10): the part's footprint, stops and markers."""
    from doc.plan import part_footprint

    lo, hi = part_footprint(doc) * 1000
    pts = [np.array(st.xyz[:2]) * 1000 for st in sol.stations] + [m.T_world_marker[:2, 3] * 1000 for m in ms]
    allp = np.vstack([lo, hi, *pts])
    x0, y0 = allp.min(axis=0) - 500
    x1, y1 = allp.max(axis=0) + 500
    w, h = x1 - x0, y1 - y0

    def f(p):
        return (p[0] - x0, y1 - p[1])

    out = [
        f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {w:.0f} {h:.0f}' "
        f"width='{w / 10:.0f}mm' height='{h / 10:.0f}mm' font-family='sans-serif'>",
        "<style>.g{stroke:#ddd;stroke-width:8}.s{fill:none;stroke:#e5484d;stroke-width:20}</style>",
        "<title>Floor layout: stations and markers (mm, scale 1:10, grid 1 m)</title>",
    ]
    for gx in np.arange(np.ceil(x0 / 1000) * 1000, x1, 1000):
        out.append(f"<line x1='{gx - x0:.0f}' y1='0' x2='{gx - x0:.0f}' y2='{h:.0f}' class='g'/>")
    for gy in np.arange(np.ceil(y0 / 1000) * 1000, y1, 1000):
        out.append(f"<line x1='0' y1='{y1 - gy:.0f}' x2='{w:.0f}' y2='{y1 - gy:.0f}' class='g'/>")
    a, b = f(lo), f(hi)
    out.append(
        f"<rect x='{a[0]:.0f}' y='{b[1]:.0f}' width='{hi[0] - lo[0]:.0f}' height='{hi[1] - lo[1]:.0f}' "
        "fill='#c9d6e8' stroke='#3e5f8a' stroke-width='15'/>"
    )
    for k, st in enumerate(sol.stations):
        c = f(np.array(st.xyz[:2]) * 1000)
        out.append(f"<circle cx='{c[0]:.0f}' cy='{c[1]:.0f}' r='120' class='s'/>")
        out.append(f"<text x='{c[0] + 150:.0f}' y='{c[1] - 150:.0f}' font-size='200'>S{k + 1}</text>")
    for m in ms:
        c = f(m.T_world_marker[:2, 3] * 1000)
        out.append(f"<rect x='{c[0] - 75:.0f}' y='{c[1] - 75:.0f}' width='150' height='150' fill='#111'/>")
        out.append(f"<text x='{c[0] + 100:.0f}' y='{c[1] + 200:.0f}' font-size='150'>id {m.id}</text>")
    out.append("</svg>")
    return "\n".join(out)


def export_markers(doc, sol, s, folder: Path, dpi: int = 300) -> list[Path]:
    """``marker_s<k>_id<id>.pdf`` per station, ``marker_layout.svg`` and ``marker_poses.csv``."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    ms = markers(doc, sol, s)
    pdfs = [folder / f"marker_s{m.station + 1}_id{m.id}.pdf" for m in ms]
    render_pages(s, ms, pdfs, dpi=dpi)
    (folder / "marker_layout.svg").write_text(layout_svg(doc, sol, ms), encoding="utf-8")
    (folder / "marker_poses.csv").write_text(poses_csv(doc, ms), encoding="utf-8")
    return [*pdfs, folder / "marker_layout.svg", folder / "marker_poses.csv"]
