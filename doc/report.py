"""The plan report (design phase 6): v1's HTML report (``core.report``) assembled from a document
and a plan, as v1's ``ui/export_ui.py`` did, and printed to PDF offline with Edge headless.
"""

from __future__ import annotations

import base64
from pathlib import Path

from core import export as ex
from core.report import ReportInput, build_report, html_to_pdf, md_html


def report_input(doc, sol, results: dict | None, images=(), cycle: dict | None = None) -> ReportInput:
    """``cycle``: the cycle time of the built paths (simulated); None: the planner's estimate."""
    from core.robot import Robot

    robot = Robot(doc.robot_model().spec)
    tm = doc.tool_model()
    tool = doc.get("tool")
    base = doc.get("axis")
    rows = ex.tcp_rows(sol, results or {}, doc.get("targets"), robot, tm, base, doc.T_world_base())
    notes = sorted({n for r in (results or {}).values() for n in getattr(r, "notes", [])})
    if not results:
        notes.append(
            "Per-point joint solutions are not stored for this plan (loaded from a project): "
            "re-run the plan for the full point table."
        )
    unreached = len(sol.unreached)
    sections = [
        (
            "Summary",
            md_html(
                f"**{sol.label}**: {len(sol.stations)} station(s), "
                f"{len(sol.assignment)} of {len(doc.get('targets').points)} points reached"
                + (f", {unreached} unreached" if unreached else "")
                + f"; cost {sol.cost:.3f}."
                + _cycle_text(sol, cycle)
            ),
        )
    ]
    part = doc.get("part")
    t = doc.get("targets")
    return ReportInput(
        title=f"Cell plan: {sol.label}",
        robot=robot.spec.name,
        tool=tool.name if tool else "-",
        process=tool.process if tool else "-",
        base_mode=f"{base.mode}" + (f" ({base.carrier})" if base.mode == "movable" else ""),
        solution=sol,
        rows=rows,
        station_poses=[ex.station_pose(base, st, doc.T_world_base()) for st in sol.stations],
        envelope_svg=ex.envelope_svg(tm, sol.tool_values),
        images=list(images),
        notes=notes,
        sections=sections,
        settings={
            "part": Path(part.mesh).name if part else "-",
            "targets": f"{len(t.points)} points in {len(t.groups)} group(s)",
            "system": doc.get("system").kind,
        },
    )


def _cycle_text(sol, cycle: dict | None) -> str:
    if cycle and cycle.get("total"):
        return f" Cycle time {cycle['total'] / 60:.1f} min (simulated from the robot paths)."
    if sol.cycle_s:
        return f" Estimated cycle time {sol.cycle_s / 60:.1f} min (estimate: build the paths to simulate it)."
    return " Cycle time: build the paths to simulate it."


def export_report(
    doc, sol, results: dict | None, out_dir: Path, png: bytes | None = None, pdf: bool = True, cycle=None
):
    """Write ``report.html`` (and ``report.pdf``) to ``out_dir``. Returns (html, pdf or None, message)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    images = []
    if png:
        images.append(
            ("3D view at export time", "data:image/png;base64," + base64.b64encode(png).decode("ascii"))
        )
    html = out_dir / "report.html"
    html.write_text(build_report(report_input(doc, sol, results, images, cycle)), encoding="utf-8")
    if not pdf:
        return html, None, f"Report written: {html}"
    path = out_dir / "report.pdf"
    if html_to_pdf(html, path):
        return html, path, f"PDF written: {path}"
    return html, None, f"No Edge (or Chrome) found to print the PDF; the HTML report is at {html}."
