"""python -m app [project folder]: start the v2 desktop app."""

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from app.main_window import MainWindow


def main(argv: list[str]) -> int:
    qapp = QApplication(argv)
    qapp.setApplicationName("Robot System Optimizer")
    w = MainWindow()
    w.show()
    w.raise_()
    w.activateWindow()
    if len(argv) > 1:
        w.open_folder(Path(argv[1]))
    else:
        from app.start_page import show_at_start

        if show_at_start():
            w.start_page()
    return qapp.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
