"""The start page (design 7.2, 7.4): example projects with a line each on what they show, New and
Open. Shown when the app starts without a project (unless turned off) and from Help > Start page."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from app.graphics import store

KEY = "start/show"


def last_mode() -> str:
    """The layout chosen last time: "quote" or "engineering"."""
    return "quote" if str(store().value("ui/mode", "engineering")) == "quote" else "engineering"


def show_at_start() -> bool:
    return str(store().value(KEY, True)).lower() in ("true", "1")


def _set_show(on: bool) -> None:
    store().setValue(KEY, bool(on))


def describe(folder: Path) -> str:
    """The first line of the example's README.txt, else its folder name in words."""
    f = folder / "README.txt"
    if f.is_file():
        line = f.read_text(encoding="utf-8").strip().splitlines()
        if line:
            return line[0]
    return folder.name.replace("_", " ").capitalize()


class StartPage(QDialog):
    def __init__(self, window, examples_dir: Path | None = None):
        super().__init__(window)
        from app.main_window import EXAMPLES

        self.w = window
        self.setWindowTitle("Start")
        self.resize(560, 420)
        lay = QVBoxLayout(self)
        head = QLabel(
            "<b>Robot System Optimizer</b><br>Where should the robot stand, which axis and tool fit, "
            "and how long does the job take? Open an example to look around, or start a new project "
            "with your part (the Quote steps lead the way)."
        )
        head.setWordWrap(True)
        lay.addWidget(head)
        from PySide6.QtWidgets import QButtonGroup, QRadioButton

        self.quote_btn = QRadioButton("Quick quote: the steps to a quote (part, robot, plan, paths, report)")
        self.eng_btn = QRadioButton("Engineering: every panel and setting")
        grp = QButtonGroup(self)
        for b in (self.quote_btn, self.eng_btn):
            grp.addButton(b)
            lay.addWidget(b)
        (self.quote_btn if last_mode() == "quote" else self.eng_btn).setChecked(True)
        folder = Path(examples_dir) if examples_dir is not None else EXAMPLES
        found = (
            sorted(p for p in folder.iterdir() if (p / "project.json").is_file()) if folder.is_dir() else []
        )
        self.list = QListWidget()
        for p in found:
            it = QListWidgetItem(f"{p.name}: {describe(p)}")
            it.setData(Qt.ItemDataRole.UserRole, p)
            self.list.addItem(it)
        self.list.itemDoubleClicked.connect(lambda _it: self.open_selected())
        self.list.setVisible(bool(found))
        label = QLabel(
            "Examples (double-click to open; Save makes a copy):" if found else "No examples found."
        )
        lay.addWidget(label)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.ex_btn = QPushButton("Open example")
        self.ex_btn.setEnabled(bool(found))
        self.ex_btn.clicked.connect(self.open_selected)
        self.new_btn = QPushButton("New project")
        self.new_btn.clicked.connect(self.new_project)
        self.open_btn = QPushButton("Open project...")
        self.open_btn.clicked.connect(self._open)
        for b in (self.ex_btn, self.new_btn, self.open_btn):
            row.addWidget(b)
        lay.addLayout(row)
        self.show_box = QCheckBox("Show this page at start")
        self.show_box.setChecked(show_at_start())
        self.show_box.toggled.connect(_set_show)
        lay.addWidget(self.show_box)
        if found:
            self.list.setCurrentRow(0)

    def open_selected(self) -> bool:
        it = self.list.currentItem()
        if it is None:
            return False
        ok = self.w.open_folder(it.data(Qt.ItemDataRole.UserRole))
        if ok:
            self._apply_mode()
            self.accept()
        return ok

    def mode(self) -> str:
        return "quote" if self.quote_btn.isChecked() else "engineering"

    def _apply_mode(self) -> None:
        if hasattr(self.w, "set_mode"):
            self.w.set_mode(self.mode())

    def new_project(self) -> bool:
        ok = self.w.new_document()
        if ok:
            self._apply_mode()
            self.accept()
        return ok

    def _open(self) -> None:
        self.w.open_dialog()
        if self.w.doc is not None and self.w.doc.folder is not None:
            self._apply_mode()
            self.accept()
