"""Record v1's package builder outputs (URDF + package.yaml) as the parity baseline of v2's
Builder (phase 9). The same steps are replayed in ``tests/test_builder.py`` with ``doc.builder``.

Run with the rso2 python from the v1 repo (viser runs headless):

    cd ../robot-sys-optimizer && PYTHONPATH=. $PY ../robot-sys-optimizer-v2/scripts/v1_builder_baseline.py \
        ../robot-sys-optimizer-v2/bench/v1_builder
"""

from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from core.schema import Pose
from core.urdf_package import Frame, Part

# the steps: (kind, name, [parts], [tcps], travel {x, y, lift}, presets)
STEPS = {
    "tool": (
        "tool",
        "probe_tool",
        [
            Part(name="body", stage="tool", shape="cylinder", radius=0.04, height=0.2),
            Part(name="head", stage="tool", shape="box", size=(0.1, 0.06, 0.05), pose=Pose(xyz=(0, 0, 0.2))),
        ],
        [Frame(name="tcp", pose=Pose(xyz=(0, 0, 0.25)))],
        {},
        [],
    ),
    "rail": (
        "rail",
        "probe_rail",
        [
            Part(name="rail", stage="fixed", shape="box", size=(6.0, 0.4, 0.2), stretch="x"),
            Part(
                name="carriage",
                stage="carriage",
                shape="box",
                size=(0.6, 0.6, 0.1),
                pose=Pose(xyz=(0, 0, 0.2)),
            ),
        ],
        [],
        {"x": (-2.5, 2.5)},
        [],
    ),
    "gantry": (
        "gantry",
        "probe_gantry",
        [
            Part(name="beam", stage="bridge", shape="box", size=(0.3, 5.0, 0.3), pose=Pose(xyz=(0, 0, 3.0))),
            Part(
                name="carriage",
                stage="carriage",
                shape="box",
                size=(0.5, 0.5, 0.2),
                pose=Pose(xyz=(0, 0, 2.8)),
            ),
        ],
        [],
        {"x": (-3.0, 3.0), "y": (-2.0, 2.0)},
        [],
    ),
    "mobile": ("mobile", "probe_mobile", [], [], {}, [("stage", 1.2, 0.8)]),
}


def run_v1(dest: Path) -> None:
    import viser
    from tests.helpers import free_port
    from ui.package_builder import PackageBuilder
    from ui.package_presets import add_vertical_stage

    for key, (kind, name, parts, tcps, travel, presets) in STEPS.items():
        with tempfile.TemporaryDirectory() as tmp:

            class S:
                project_dir = Path(tmp)
                robot_name = "ur20"

            server = viser.ViserServer(host="127.0.0.1", port=free_port(), verbose=False)
            try:
                b = PackageBuilder(server, S())
                b._set_kind(kind)
                b._update(name=name)
                for p in parts:
                    b._add(p)
                if tcps:
                    b._update(tcps=tcps)
                if travel:
                    b._update(**travel)
                for _p, mast, stroke in presets:
                    add_vertical_stage(b, mast, stroke)
                out = Path(tmp) / "pkg"
                urdf = b._write(out)
                d = dest / key
                if d.exists():
                    shutil.rmtree(d)
                d.mkdir(parents=True)
                shutil.copy(urdf, d / urdf.name)
                shutil.copy(out / "package.yaml", d / "package.yaml")
            finally:
                server.stop()
        print(key, "->", dest / key)


if __name__ == "__main__":
    run_v1(Path(sys.argv[1]))
