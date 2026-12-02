"""Run a multi-run study without the GUI (design 7.5) and write its table.

    python scripts/run_study.py OUT_FOLDER --parts a.stl b.step --tools orbital_sander scanner \
        --axes rail gantry [--workers 4] [--preset quick] [--spacing 400] [--csv table.csv]

``--mandrels`` adds the four shipped mandrels (assets/parts/mandrels/*.stl). Running it again on
the same folder resumes: finished runs are kept.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from doc import study as st  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("--parts", nargs="*", default=[])
    ap.add_argument("--mandrels", action="store_true")
    ap.add_argument("--tools", nargs="+", default=["orbital_sander"])
    ap.add_argument("--axes", nargs="+", default=["rail"])
    ap.add_argument("--robot", default="ur20")
    ap.add_argument("--preset", default="quick")
    ap.add_argument("--spacing", type=float, default=400.0)
    ap.add_argument("--max-stations", type=int, default=6)
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--csv", type=Path, default=None)
    a = ap.parse_args(argv)
    parts = [str(Path(p).resolve()) for p in a.parts]
    if a.mandrels:
        parts += [str(p) for p in sorted((ROOT / "assets" / "parts" / "mandrels").glob("*.stl"))]
    spec = st.StudySpec(
        robot=a.robot,
        parts=parts,
        tools=a.tools,
        axes=a.axes,
        preset=a.preset,
        spacing_mm=a.spacing,
        max_stations=a.max_stations,
    )
    problems = spec.check()
    if problems:
        print("; ".join(problems))
        return 2
    t0 = time.perf_counter()

    def progress(done, n, row):
        msg = row["error"] or f"{row['reached']}/{row['total']} reached, {row['stations']} stations"
        print(f"[{done}/{n}] {row['key']}: {msg}", flush=True)

    rows = st.run_study(spec, a.out, a.workers, progress)
    text = st.table_csv(rows)
    (a.csv or a.out / "table.csv").write_text(text, encoding="utf-8")
    print(text)
    print(f"{len(rows)} runs in {time.perf_counter() - t0:.0f} s")
    return 0 if all(not r["error"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
