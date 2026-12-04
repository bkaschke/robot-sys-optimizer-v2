"""Units / scale of the part (GitHub #1): asked after File ▸ Import part and from right-click Part ▸
Units / scale.... Each choice shows the size it gives, so a wrong one is obvious."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)

from doc.part_units import is_step, size_text, sizes

NAMES = {"mm": "Millimetres", "m": "Metres", "in": "Inches"}


class UnitsDialog(QDialog):
    def __init__(self, parent, doc):
        super().__init__(parent)
        self.setWindowTitle("Part units and scale")
        part = doc.get("part")
        self.step = is_step(doc)
        self._sizes = sizes(doc)
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.units = QComboBox()
        if self.step:
            self.units.addItem(f"From the STEP file ({size_text(self._sizes['mm'])})", part.units)
            self.units.setEnabled(False)
            self.units.setToolTip("A STEP file says its own units; use the scale to change the size.")
        else:
            for u, ext in self._sizes.items():
                self.units.addItem(f"{NAMES[u]} ({size_text(ext)})", u)
            self.units.setCurrentIndex(max(0, self.units.findData(part.units)))
            self.units.setToolTip("The units the file was drawn in (STL / OBJ / PLY files do not say).")
        f.addRow("File units", self.units)
        self.scale = QDoubleSpinBox()
        self.scale.setRange(0.0001, 10000.0)
        self.scale.setDecimals(4)
        self.scale.setValue(float(part.scale))
        self.scale.setToolTip("A custom scale on top of the units (2 = twice the size).")
        f.addRow("Scale", self.scale)
        self.size = QLabel()
        f.addRow("Part size", self.size)
        lay.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.units.currentIndexChanged.connect(lambda _i: self._update())
        self.scale.valueChanged.connect(lambda _v: self._update())
        self._update()

    def values(self) -> tuple[str, float]:
        return self.units.currentData(), float(self.scale.value())

    def _update(self) -> None:
        u, s = self.values()
        ext = self._sizes["mm" if self.step else u] * s
        self.size.setText(size_text(ext))
