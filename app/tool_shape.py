"""Setup ▸ End effector ▸ Connector (phase 14; GitHub #8: shown in every mode): the parametric
connector between the flange and the tool head. Each value's min / max bounds the tool optimizer
(Plan ▸ Tool shape); the nominal is the shape drawn now (drag its end with the handle: select the
tool in the model tree). Each edit is one undo step."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QInputDialog,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.undo import QtCommand
from doc import tool_shape as ts
from doc.commands import SetItem

COLS = ("Value", "Min", "Max", "Now")


class ToolShape(QGroupBox):
    def __init__(self, window):
        super().__init__("Connector (flange to tool head)")
        self.w = window
        self._loading = False
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.kind = QComboBox()
        for k in ts.TYPES:
            self.kind.addItem(ts.TYPE_LABELS[k], k)
        self.kind.activated.connect(lambda _i: self.set_type(self.kind.currentData()))
        f.addRow("Shape", self.kind)
        self.radius = QDoubleSpinBox()
        self.radius.setRange(1, 500)
        self.radius.setSuffix(" mm")
        self.radius.setKeyboardTracking(False)
        self.radius.setToolTip("Radius of the connector tube (collision checks).")
        self.radius.valueChanged.connect(lambda v: None if self._loading else self.set_radius(v))
        f.addRow("Tube radius", self.radius)
        self.collision = QCheckBox("Collision geometry")
        self.collision.setToolTip(
            "Check the connector tube (its radius along the spline) for collisions. Off: only the "
            "tool head counts, the tube is drawn see-through."
        )
        self.collision.toggled.connect(lambda on: None if self._loading else self.set_collision(on))
        f.addRow(self.collision)
        lay.addLayout(f)
        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setToolTip(
            "Min / max: what the tool optimizer may try (equal values fix it). Now: the shape used today."
        )
        self.table.itemChanged.connect(self._edited)
        lay.addWidget(self.table)
        b = QPushButton("Save to tool library...")
        b.setToolTip("Keep this tool (shape and ranges) in the library for other projects.")
        b.clicked.connect(lambda: self.save_to_library())
        lay.addWidget(b)

    @property
    def ee(self):
        return self.w.doc.get("tool") if self.w.doc is not None else None

    def keys(self) -> tuple[str, ...]:
        ee = self.ee
        return ts.keys_for(ee.extension.type) if ee is not None else ()

    def refresh(self) -> None:
        ee = self.ee
        self.setEnabled(ee is not None)
        self._loading = True
        try:
            if ee is None:
                self.table.setRowCount(0)
                return
            x = ee.extension
            self.kind.setCurrentIndex(max(self.kind.findData(x.type), 0))
            self.radius.setValue(x.radius * 1000)
            self.collision.setChecked(x.collision)
            keys = self.keys()
            self.table.setRowCount(len(keys))
            for i, k in enumerate(keys):
                label, f = ts.FIELDS[k]
                it = QTableWidgetItem(f"{label} ({ts.unit(k)})")
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                it.setData(Qt.ItemDataRole.UserRole, k)
                self.table.setItem(i, 0, it)
                lo, hi = getattr(x, k)
                for c, v in ((1, lo), (2, hi), (3, getattr(x.nominal, k))):
                    self.table.setItem(i, c, QTableWidgetItem(f"{v * f:g}"))
            self.table.resizeColumnsToContents()
        finally:
            self._loading = False

    def _push(self, new, text: str) -> bool:
        if new == self.ee:
            return False
        self.w.undo_stack.push(QtCommand(SetItem(self.w.doc, "tool", new, text)))
        return True

    def _try(self, fn, text: str) -> bool:
        if self.ee is None:
            return False
        try:
            new = fn(self.ee)
        except ValueError as e:
            self.w.say(f"Not changed: {e}")
            self.refresh()
            return False
        return self._push(new, text)

    def _edited(self, it: QTableWidgetItem) -> None:
        if self._loading:
            return
        k = self.table.item(it.row(), 0).data(Qt.ItemDataRole.UserRole)
        try:
            v = float(it.text().strip())
        except ValueError:
            self.w.say(f"Not a number: {it.text()!r}")
            self.refresh()
            return
        x = self.ee.extension
        f = ts.FIELDS[k][1]
        lo, hi = (a * f for a in getattr(x, k))
        if it.column() == 1:
            self.set_range(k, v, hi)
        elif it.column() == 2:
            self.set_range(k, lo, v)
        else:
            self.set_nominal(k, v)

    # --- edits (GUI units: mm / deg) --------------------------------------------------------

    def set_type(self, kind: str) -> bool:
        return self._try(lambda ee: ts.set_type(ee, kind), f"Tool shape: {ts.TYPE_LABELS.get(kind, kind)}")

    def set_range(self, key: str, lo: float, hi: float) -> bool:
        f, label = ts.FIELDS[key][1], ts.FIELDS[key][0]
        return self._try(
            lambda ee: ts.set_range(ee, key, lo / f, hi / f), f"{label} range {lo:g} to {hi:g} {ts.unit(key)}"
        )

    def set_nominal(self, key: str, v: float) -> bool:
        f = ts.FIELDS[key][1]
        return self._try(
            lambda ee: ts.set_nominal(ee, key, v / f), f"{ts.FIELDS[key][0]} {v:g} {ts.unit(key)}"
        )

    def set_collision(self, on: bool) -> bool:
        return self._try(
            lambda ee: ts.set_collision(ee, on),
            "Connector " + ("checked" if on else "not checked") + " for collisions",
        )

    def set_radius(self, mm: float) -> bool:
        return self._try(lambda ee: ts.set_radius(ee, mm / 1000), f"Tube radius {mm:g} mm")

    def save_to_library(self, name: str | None = None) -> bool:
        from core.tool import save_tool

        ee = self.ee
        if ee is None:
            return False
        if name is None:
            name, ok = QInputDialog.getText(self, "Save to tool library", "Tool name", text=ee.name)
            if not ok or not name.strip():
                return False
        try:
            save_tool(ee, name.strip())
        except (ValueError, OSError) as e:
            self.w.say(f"Not saved: {e}")
            return False
        self.w.say(f"Tool saved to the library as {name.strip()}.")
        self.w.setup.reload_tools()
        return True
