"""Multi-run studies (design 7.5): one cell set up once, run over a matrix of parts x end
effectors x axis types, each run planned in its own worker process and saved as a project folder.

A study folder holds ``study.json`` (the spec), ``parts/`` (one copy of each part file) and
``runs/<key>/`` (a project with its results and ``run.json``, the table row). A run with a
``run.json`` is finished and kept: running the study again only does the rest (resume after a
crash or a cancel). v1's *Compare setups* and *Batch runs* are both this.
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import sys
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

STUDY_FILE = "study.json"
RUN_FILE = "run.json"
AXES = ("rail", "gantry", "floor_xy", "mobile", "static")
AXIS_LABELS = {
    "rail": "Rail",
    "gantry": "Overhead gantry",
    "floor_xy": "Floor XY rails",
    "mobile": "Mobile base",
    "static": "Fixed base",
}
COLUMNS = (
    "run",
    "part",
    "tool",
    "axis",
    "stations",
    "reached",
    "total",
    "cycle_s",
    "cost",
    "seconds",
    "warnings",
    "error",
)
PER_RUN_S = 90.0  # one quick run incl. its process start (spar, 2 workers: 4 runs in 174 s)
MEM_PER_RUN = 1.5 * 2**30  # bytes a run's process needs at most (v1 batch runs, measured)
CLEAR_M = 0.55  # part edge to the rail / floor rails (m)
ABOVE_M = 1.0  # gantry: the robot base this far above the part's top (m)


@dataclass
class StudySpec:
    robot: str = "ur20"
    parts: list[str] = field(default_factory=list)  # part files (STEP / STL / OBJ / PLY)
    tools: list[str] = field(default_factory=list)  # tool library names
    axes: list[str] = field(default_factory=list)  # AXES
    preset: str = "quick"
    spacing_mm: float = 400.0  # target grid on the part's upward faces
    max_stations: int = 6

    def check(self) -> list[str]:
        out = []
        if not self.parts:
            out.append("pick at least one part")
        if not self.tools:
            out.append("pick at least one tool")
        if not self.axes:
            out.append("pick at least one axis type")
        out += [f"unknown axis type {a!r}" for a in self.axes if a not in AXES]
        if self.spacing_mm <= 0:
            out.append("the target spacing must be above 0")
        return out


@dataclass
class Run:
    index: int
    part: str
    tool: str
    axis: str
    key: str


def _stem(path: str) -> str:
    import re

    return re.sub(r"[^A-Za-z0-9_-]+", "_", Path(path).stem) or "part"


def runs(spec: StudySpec) -> list[Run]:
    """Every part x tool x axis type, parts outermost."""
    out = []
    for part in spec.parts:
        for tool in spec.tools:
            for axis in spec.axes:
                k = len(out)
                out.append(Run(k, part, tool, axis, f"{k:03d}_{_stem(part)}_{tool}_{axis}"))
    return out


def free_memory() -> int | None:
    """Bytes of physical memory free now (None when unknown)."""
    if sys.platform == "win32":

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        st = MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return int(st.ullAvailPhys)
        return None
    try:
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (ValueError, OSError, AttributeError):
        return None


def default_workers(n_runs: int) -> int:
    """v1 batch runs: half the logical cores and 80 % of the free memory, at most one per run."""
    cores = os.cpu_count() or 1
    free = free_memory()
    by_mem = int(0.8 * free // MEM_PER_RUN) if free else 1
    return max(1, min(n_runs, max(1, cores // 2), by_mem))


def estimate_s(spec: StudySpec, workers: int = 1) -> float:
    n = len(runs(spec))
    return PER_RUN_S * -(-n // max(1, workers))


# --- one run ----------------------------------------------------------------------------------


def _place(kind: str, lo: np.ndarray, hi: np.ndarray):
    """(carrier Base, part offset) for a part with world bounds lo..hi at the origin."""
    from doc.system import make_base

    size = hi - lo
    half_x = max(0.5, float(size[0]) / 2)
    shift = np.array([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])  # centred, on the floor
    if kind == "rail":
        base = make_base("rail", travel_x=(-half_x, half_x))
        shift[1] = base.pose.xyz[1] + CLEAR_M + 0.15 - lo[1]
    elif kind == "floor_xy":
        base = make_base("floor_xy", travel_x=(-half_x, half_x))
        shift[1] = base.pose.xyz[1] + base.joints.y[1] + CLEAR_M + 0.1 - lo[1]
    elif kind == "gantry":
        half_y = max(0.5, float(size[1]) / 2 + 0.2)
        drop = max(0.3, 4.4 - (float(size[2]) + ABOVE_M))
        base = make_base("gantry", travel_x=(-half_x, half_x), travel_y=(-half_y, half_y), height=-drop)
    elif kind == "mobile":
        rx, ry = half_x + 2.0, max(0.5, float(size[1]) / 2) + 2.0
        base = make_base("mobile", travel_x=(-rx, rx), travel_y=(-ry, ry))
    elif kind == "static":
        base = make_base("static")
        shift[1] = CLEAR_M - lo[1]
    else:
        raise ValueError(f"unknown axis type {kind!r}; one of {', '.join(AXES)}")
    return base, shift


def make_run_doc(spec: StudySpec, run: Run, part_path: str | None = None):
    """The project of one run: robot, tool, the part placed for the axis type (beside a rail,
    under a gantry, inside a mobile base's floor area), the axis travel sized to the part and
    targets on the part's upward faces with the tool's process tolerances."""
    from core import schema
    from core.process import PRESETS
    from core.robot import load_spec
    from core.schema import Robot, TargetGroup
    from core.targets import append_points, projected_grid, select_by_normal
    from core.tool import load_tool
    from core.transforms import matrix_to_pose
    from doc.document import Document
    from doc.files import import_part
    from doc.quote import apply_process
    from doc.system import SystemSettings, base_pose_on

    doc = Document(schema.Project())
    part = import_part(doc, Path(run.part))
    doc.set("part", part)
    m = doc.part_mesh()
    base, shift = _place(run.axis, m.vertices.min(axis=0), m.vertices.max(axis=0))
    part = part.model_copy(update={"pose": schema.Pose(xyz=tuple(float(v) for v in shift))})
    if part_path is not None:
        part = part.model_copy(update={"mesh": part_path})
    doc.set("part", part)
    doc.set("axis", base)
    doc.set("system", SystemSettings(kind=run.axis if run.axis != "static" else "static"))
    rs = load_spec(spec.robot)
    T = base_pose_on(base) if base.mode == "movable" else np.eye(4)
    doc.set(
        "robot", Robot(name=spec.robot, flange_link=rs.flange_link, ik=rs.ik, base_pose=matrix_to_pose(T))
    )
    ee = load_tool(run.tool)
    doc.set("tool", ee)
    faces = select_by_normal(m, (0, 0, 1), 45.0)
    if not len(faces):
        raise ValueError(f"{Path(run.part).name} has no upward faces to work on")
    P, N = projected_grid(m, faces, spec.spacing_mm / 1000)
    if not len(P):
        raise ValueError(f"no targets at {spec.spacing_mm:.0f} mm on {Path(run.part).name}")
    targets = append_points(schema.Targets(groups=[TargetGroup(name="top")]), P, N, "top")
    if ee.process in PRESETS:
        targets = apply_process(targets, "top", ee.process)
    doc.set("targets", targets)
    return doc


def _part_copy(folder: Path, part: str) -> Path:
    """The study's copy of ``part`` (made once, atomically: workers may race)."""
    src = Path(part)
    dest = folder / "parts" / f"{_stem(part)}{src.suffix.lower()}"
    if not dest.exists():
        if not src.is_file():
            raise FileNotFoundError(f"{src.name} not found")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f"{dest.name}.{os.getpid()}.tmp")
        shutil.copy2(src, tmp)
        try:
            os.replace(tmp, dest)
        except PermissionError:  # Windows: another process made it and has it open
            tmp.unlink(missing_ok=True)
            if not dest.exists():
                raise
    return dest


def _run_job(spec_d: dict, run_d: dict, folder: str) -> dict:
    """Plan one run (in a worker process) and save it; returns its table row."""
    from doc.files import save_project
    from doc.plan import PlanRequest, plan

    t0 = time.perf_counter()
    spec, run, folder = StudySpec(**spec_d), Run(**run_d), Path(folder)
    study = folder.parent.parent
    copy = _part_copy(study, run.part)
    folder.mkdir(parents=True, exist_ok=True)
    doc = make_run_doc(spec, run, os.path.relpath(copy, folder).replace(os.sep, "/"))
    doc.folder = folder
    out = plan(doc, PlanRequest(preset=spec.preset, max_stations=spec.max_stations))
    if not out.plans:
        raise RuntimeError(out.status or "no plan")
    sols = [s for s, _r in out.plans]
    doc.set("results", sols)
    for s in sols:
        doc.record_study(s)
    save_project(doc, folder)
    sol = sols[0]
    total = len(doc.get("targets").points)
    row = {
        **asdict(run),
        "stations": len(sol.stations),
        "reached": len(sol.assignment),
        "total": total,
        "cycle_s": round(sol.cycle_s, 1) if sol.cycle_s else None,
        "cost": round(float(sol.cost), 3),
        "seconds": round(time.perf_counter() - t0, 1),
        "warnings": "; ".join(sol.violations),
        "error": "",
    }
    tmp = folder / f"{RUN_FILE}.tmp"
    tmp.write_text(json.dumps(row, indent=2), encoding="utf-8")
    os.replace(tmp, folder / RUN_FILE)  # written last: a run without it is redone
    return row


def _failed(run: Run, e: BaseException) -> dict:
    row = {**asdict(run), **dict.fromkeys(("stations", "reached", "total", "cycle_s", "cost", "seconds"))}
    return {**row, "warnings": "", "error": f"{type(e).__name__}: {e}" if not str(e) else str(e)}


def load_rows(folder: Path) -> tuple[StudySpec | None, list[dict]]:
    """A study folder's spec and its finished runs' rows (unfinished runs: no row)."""
    folder = Path(folder)
    f = folder / STUDY_FILE
    if not f.is_file():
        return None, []
    spec = StudySpec(**json.loads(f.read_text(encoding="utf-8")))
    rows = []
    for r in runs(spec):
        p = folder / "runs" / r.key / RUN_FILE
        if p.is_file():
            rows.append(json.loads(p.read_text(encoding="utf-8")))
    return spec, rows


def run_study(
    spec: StudySpec,
    folder: Path,
    workers: int | None = None,
    progress: Callable[[int, int, dict], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> list[dict]:
    """Run every unfinished run of ``spec`` into ``folder``; returns the rows in run order (a
    failed run: its ``error``; a cancelled one: no row). Runs already finished are kept."""
    problems = spec.check()
    if problems:
        raise ValueError("; ".join(problems))
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / STUDY_FILE).write_text(json.dumps(asdict(spec), indent=2), encoding="utf-8")
    all_runs = runs(spec)
    rows: dict[int, dict] = {}
    todo = []
    for r in all_runs:
        p = folder / "runs" / r.key / RUN_FILE
        if p.is_file():
            rows[r.index] = json.loads(p.read_text(encoding="utf-8"))
        else:
            todo.append(r)
    n, done = len(all_runs), len(rows)
    for part in dict.fromkeys(r.part for r in todo):  # copied once here, before the workers start
        try:
            _part_copy(folder, part)
        except OSError:
            pass  # the run says why
    workers = workers or default_workers(len(todo))
    spec_d = asdict(spec)

    def finish(r: Run, row: dict) -> None:
        nonlocal done
        rows[r.index] = row
        done += 1
        if progress:
            progress(done, n, row)

    if workers <= 1 or len(todo) <= 1:
        for r in todo:
            if cancelled and cancelled():
                break
            try:
                row = _run_job(spec_d, asdict(r), str(folder / "runs" / r.key))
            except Exception as e:  # noqa: BLE001 - a failed run is a row with its reason
                row = _failed(r, e)
            finish(r, row)
    else:
        import multiprocessing as mp

        pool = ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"))
        try:
            futs = {pool.submit(_run_job, spec_d, asdict(r), str(folder / "runs" / r.key)): r for r in todo}
            pending = set(futs)
            while pending:
                ready, pending = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
                for f in ready:
                    r = futs[f]
                    try:
                        row = f.result()
                    except Exception as e:  # noqa: BLE001 - a failed (or crashed) run is a row
                        row = _failed(r, e)
                    finish(r, row)
                if cancelled and cancelled():
                    for f in pending:
                        f.cancel()
                    break
        finally:
            pool.shutdown(wait=not (cancelled and cancelled()), cancel_futures=True)
    return [rows[i] for i in sorted(rows)]


def table_csv(rows: list[dict]) -> str:
    import csv
    import io

    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNS)
    for r in rows:
        w.writerow(
            [r["index"] + 1, Path(r["part"]).name, r["tool"], r["axis"]]
            + ["" if r.get(c) is None else r.get(c) for c in COLUMNS[4:]]
        )
    return buf.getvalue()
