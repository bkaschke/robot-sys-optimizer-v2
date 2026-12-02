"""Record v1's path build on examples as the parity baseline of v2's (phase 7).

Run with the rso2 python from the v1 repo (it imports v1's ``app``; viser runs headless, no browser):

    cd ../robot-sys-optimizer && $PY ../robot-sys-optimizer-v2/scripts/v1_paths_baseline.py \
        ../robot-sys-optimizer-v2/bench/v1_paths.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

EXAMPLES = ("rail_long_part", "mobile_amr")


def record(name: str) -> dict:
    import viser
    from tests.helpers import confirm_all, free_port

    from app import build_app
    from core.robot_program import program

    server = viser.ViserServer(host="127.0.0.1", port=free_port(), verbose=False)
    try:
        app = build_app(server)
        s, sim = app["session"], app["sim"]
        assert app["project"].load_example(name)
        confirm_all(s)
        app["workflow"].refresh(force=True)
        app["stations"].start(block=True, quick=True)
        app["results"].refresh()
        sim.build(block=True)
        plan = sim.plan
        sol = app["results"].selected()
        T_ft = s.tool_model.T_flange_tcp(plan.samples[0].tcp)
        ur = program("urscript", plan, T_ft, s.part.T_world_part, s.carrier(), s.cycle)
        return {
            "plan": sol.label,
            "stations": len(sol.stations),
            "samples": len(plan.samples),
            "counts": {k: v for k, v in plan.counts().items() if v},
            "cycle": {k: round(float(v), 3) for k, v in sim.cycle.items()},
            "spin_used": sim.spin_used,
            "movel": ur.count("movel("),
        }
    finally:
        server.stop()


def main() -> None:
    out = Path(sys.argv[1])
    data = {name: record(name) for name in EXAMPLES}
    out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
