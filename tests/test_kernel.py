"""rso_kernel spike (design 6.6, phase 0): the C++ module builds, imports in a fresh process and
gives the same numbers as the Python Pinocchio / Coal it links."""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

# Needs an MSVC C++ toolset + Windows 10 SDK (VS "Desktop development with C++"); without them the
# extension cannot be built and these tests skip with the reason below (docs/STATUS.md).
pytest.importorskip(
    "rso_kernel", reason="rso_kernel not built: install the VS C++ workload, then pip install -e kernel"
)

ROOT = Path(__file__).resolve().parents[1]
UR20 = ROOT / "assets" / "robots" / "ur20" / "ur20.urdf"


def test_import_fresh_process():
    r = subprocess.run(
        [sys.executable, "-c", "import rso_kernel; print(rso_kernel.version())"],
        capture_output=True,
        text=True,
        cwd=str(ROOT.parent),  # not the repo: the installed package, not a source folder
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "0.1.0"


def test_fk_matches_python():
    import pinocchio as pin
    import rso_kernel

    q = [0.1, -1.2, 1.0, -0.5, 0.3, 0.2]
    model = pin.buildModelFromUrdf(str(UR20))
    data = model.createData()
    pin.framesForwardKinematics(model, data, np.array(q))
    expected = data.oMf[model.getFrameId("tool0")].translation
    got = rso_kernel.frame_position(str(UR20), "tool0", q)
    assert np.allclose(got, expected, atol=1e-9)


def test_box_distance():
    import rso_kernel

    T_a = np.eye(4).ravel().tolist()
    T_b = np.eye(4)
    T_b[0, 3] = 3.0
    assert abs(rso_kernel.box_distance([1, 1, 1], T_a, [1, 1, 1], T_b.ravel().tolist()) - 2.0) < 1e-9
    T_b[0, 3] = 0.5
    assert rso_kernel.box_distance([1, 1, 1], T_a, [1, 1, 1], T_b.ravel().tolist()) <= 0.0
