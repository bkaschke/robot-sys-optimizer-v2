"""Time one *Thorough* plan of a shipped example (the v2 counterpart of v1
``scripts/profile_plan.py --record``; baseline: ``bench/baseline_v1.csv``).

    python scripts/bench_plan.py rail_long_part            # print the time
    python scripts/bench_plan.py rail_long_part --record   # append a row to bench/v2.csv
    python scripts/bench_plan.py --all --record            # every example, each in a fresh process
"""

from __future__ import annotations

import csv
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("RSO_WORKSPACE", tempfile.mkdtemp())
EXAMPLES = ("floor_xy_rails", "gantry_overhead", "mobile_amr", "mobile_lift", "rail_long_part")


def run(name: str, record: bool) -> None:
    from core.provenance import git_version
    from doc.files import open_project
    from doc.plan import PlanRequest, plan

    doc = open_project(ROOT / "examples" / name)
    t0 = time.time()
    out = plan(doc, PlanRequest(preset="thorough"))
    dt = time.time() - t0
    best = f"{out.plans[0][0].cost:.3f}" if out.plans else ""
    print(f"{name}: {dt:.1f} s, {len(out.plans)} plans, best {best}", flush=True)
    if record:
        path = ROOT / "bench" / "v2.csv"
        new = not path.exists()
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["date", "version", "example", "seconds", "results", "best_cost"])
            w.writerow(
                [
                    datetime.now().isoformat(timespec="seconds"),
                    git_version(),
                    name,
                    f"{dt:.1f}",
                    len(out.plans),
                    best,
                ]
            )


def main() -> int:
    record = "--record" in sys.argv
    if "--all" in sys.argv:
        bad = 0
        for name in EXAMPLES:
            r = subprocess.run([sys.executable, __file__, name, *(["--record"] if record else [])], cwd=ROOT)
            bad += r.returncode != 0
        return bad
    names = [a for a in sys.argv[1:] if not a.startswith("--")]
    run(names[0] if names else "rail_long_part", record)
    return 0


if __name__ == "__main__":
    sys.exit(main())
