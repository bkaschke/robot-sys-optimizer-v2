"""Robot programs and the cycle-time table (design 7.3, phase 7): v1's program export
(``core.robot_program``, URScript / FANUC TP / ABB RAPID) from built paths, and the cycle time
of each stop (``core.cycle_time.path_time`` per stop)."""

from __future__ import annotations

import csv
import io
from pathlib import Path

from core.robot_program import FORMATS, default_format, program

FORMAT_LABELS = {"urscript": "URScript (UR)", "fanuc": "TP (FANUC)", "rapid": "RAPID (ABB)"}
KINDS = ("process", "approach", "joint", "carrier", "settle", "reduced")


def program_format(doc) -> str | None:
    """The robot's own language, or None when it is not known (the user chooses; v1 v12 #3)."""
    r = doc.get("robot")
    if r is None:
        return None
    return default_format(r.name or "", doc.robot_model().spec.frame_convention)


def export_program(doc, out, fmt: str, folder: Path, name: str = "rso_path") -> Path:
    """Write the program of built paths ``out`` (doc.paths.PathOutcome); ValueError with the
    reason when it cannot (several TCPs, unknown format)."""
    if fmt not in FORMATS:
        raise ValueError(f"unknown program format {fmt!r}; one of {', '.join(FORMATS)}")
    tm = doc.tool_model()
    known = {t.name for t in doc.get("tool").tcps}
    tcp = next((p.tcp for p in out.plan.samples if p.tcp in known), doc.get("tool").tcps[0].name)
    carrier = doc.carrier() if doc.get("axis").mode == "movable" else None
    from doc.cycle import cycle_settings

    cs = cycle_settings(doc)  # the project's speeds and blend radius
    text = program(fmt, out.plan, tm.T_flange_tcp(tcp), doc.T_world_part(), carrier, cs=cs, name=name)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}{FORMATS[fmt]}"
    path.write_text(text, encoding="utf-8")
    return path


def cycle_table(doc, out) -> list[dict]:
    """One row per stop (seconds per kind of motion and its total), then the plan's total row.

    Split from the timed samples (``out.times``, path_time's own clock): a move belongs to the stop
    it arrives at (the drive to a stop is that stop's carrier time), each stop's settle is its own.
    Time stretched by reduced-speed zones stays with its kind of motion (the total row has it apart).
    """
    from core.cycle_time import _kind
    from doc.cycle import cycle_settings

    settle = cycle_settings(doc).settle_s
    samples, times = out.plan.samples, out.times
    stops = [dict.fromkeys((*KINDS, "total"), 0.0) for _ in out.plan.stations]
    index = {st.station: k for k, st in enumerate(out.plan.stations)}
    first = set()
    k = 0
    for st in out.plan.stations:
        if st.samples:
            first.add(k)
        k += len(st.samples)
    if samples and 0 in first:
        stops[index[samples[0].station]]["settle"] += settle
    for i in range(1, len(samples)):
        row = stops[index[samples[i].station]]
        dt = float(times[i] - times[i - 1])
        if i in first:
            row["settle"] += settle
            dt -= settle
        row[_kind(samples[i - 1], samples[i])] += dt
    rows = []
    for k, row in enumerate(stops):
        row["total"] = sum(row[kk] for kk in KINDS)
        rows.append({"stop": str(k + 1), **{kk: round(v, 2) for kk, v in row.items()}})
    rows.append(
        {"stop": "total", **{kk: round(float(out.cycle.get(kk, 0.0)), 2) for kk in (*KINDS, "total")}}
    )
    return rows


def cycle_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["stop", *KINDS, "total"], lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()
