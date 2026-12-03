"""python -m app [project folder]: start the v2 desktop app.

``python -m app --smoke`` opens the window and every example project, then exits (0 when all
opened): the check that a portable copy runs on a new PC."""

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.main_window import MainWindow


def smoke(w: MainWindow, qapp: QApplication) -> int:
    from app.main_window import examples

    bad = []
    for ex in examples():
        ok = w.open_folder(ex)
        for _ in range(5):
            qapp.processEvents()
        print(f"{'ok  ' if ok else 'FAIL'} {ex.name}", flush=True)
        if not ok:
            bad.append(ex.name)
    print(f"fps {w.view.measure_fps():.0f}", flush=True)
    w.undo_stack.setClean()
    w.close()
    print("smoke test passed" if not bad else f"smoke test FAILED: {', '.join(bad)}", flush=True)
    return 1 if bad or not examples() else 0


def main(argv: list[str]) -> int:
    qapp = QApplication(argv)
    qapp.setApplicationName("Robot System Optimizer")
    w = MainWindow()
    w.show()
    w.raise_()
    w.activateWindow()
    if "--smoke" in argv[1:]:
        return smoke(w, qapp)
    if len(argv) > 1:
        w.open_folder(Path(argv[1]))
    else:
        from app.start_page import last_mode, show_at_start

        if show_at_start():
            w.start_page()  # it asks Quick quote or Engineering
        else:
            w.set_mode(last_mode(), save=False)
    return qapp.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
