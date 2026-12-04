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


ROOT = Path(__file__).resolve().parents[1]


def _crash_log(w: MainWindow) -> None:
    """GitHub #9: errors and hard crashes go to logs/; a crash last time is reported now."""
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtWidgets import QMessageBox

    from app import crash_log

    class _Relay(QObject):
        error = Signal(str, str)

    relay = _Relay(w)
    w._crash_relay = relay

    def shown(path: str, text: str) -> None:
        last = text.strip().splitlines()[-1] if text.strip() else "error"
        w.say(f"The app hit an error ({last}); details are in {path}")

    relay.error.connect(shown, Qt.ConnectionType.QueuedConnection)
    old = crash_log.leftover(ROOT)
    try:
        crash_log.install(ROOT, on_error=lambda p, t: relay.error.emit(str(p), t))
    except OSError as e:  # a read-only folder: run without the log
        w.say(f"No crash log ({e}).")
        return
    if old is not None:
        QMessageBox.information(
            w,
            "Crash log",
            "The app closed unexpectedly last time (or hit an error).\n\n"
            f"What happened is saved in:\n{old}\n\nPlease attach this file when you report it.",
        )


def main(argv: list[str]) -> int:
    qapp = QApplication(argv)
    qapp.setApplicationName("Robot System Optimizer")
    w = MainWindow()
    w.show()
    w.raise_()
    w.activateWindow()
    _crash_log(w)
    from app import crash_log

    qapp.aboutToQuit.connect(crash_log.close)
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
