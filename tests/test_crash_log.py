"""GitHub #9: errors and hard crashes are written to logs/, and a crash is reported at the next start."""

import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_errors_are_logged_and_clean_exit_leaves_nothing(tmp_path):
    from app import crash_log

    seen = []
    path = crash_log.install(tmp_path, on_error=lambda p, t: seen.append(t))
    try:
        crash_log.close()
        assert not path.exists()  # clean, no errors: nothing kept
        path = crash_log.install(tmp_path, on_error=lambda p, t: seen.append(t))

        def boom():
            raise RuntimeError("worker failed")

        th = threading.Thread(target=boom, name="planner")
        th.start()
        th.join()
        assert seen and "worker failed" in seen[-1]
        assert "worker failed" in path.read_text(encoding="utf-8")
    finally:
        crash_log.close()
        import faulthandler

        faulthandler.enable()  # pytest's own fault handler back
        threading.excepthook = threading.__excepthook__
        sys.excepthook = sys.__excepthook__
    assert path.exists()  # kept: it holds an error
    found = crash_log.leftover(tmp_path)
    assert found is not None and found.name.startswith("crash-") and "worker failed" in found.read_text()
    assert crash_log.leftover(tmp_path) is None  # reported once


def test_hard_crash_leaves_a_log(tmp_path):
    """A native crash (the planner thread dying in C code) kills the process with no message; the
    log has the stack, and the next start finds it."""
    code = (
        "import sys, ctypes; sys.path.insert(0, sys.argv[2]); from pathlib import Path\n"
        "from app import crash_log\n"
        "crash_log.install(Path(sys.argv[1]))\n"
        "ctypes.string_at(0)\n"
    )
    r = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path), str(ROOT)], capture_output=True, timeout=120
    )
    assert r.returncode != 0
    from app import crash_log

    found = crash_log.leftover(tmp_path)
    assert found is not None
    text = found.read_text(encoding="utf-8", errors="replace")
    assert "Windows fatal exception" in text or "Fatal Python error" in text
