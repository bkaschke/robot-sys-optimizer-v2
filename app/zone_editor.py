"""A stay-out / reduced-speed zone's name, shape and sizes (GitHub #16), in Setup and in the zone's
Properties window. Sizes are typed in mm; each field's edit is one undo step (a held spin box merges
into one); ``doc.zones`` does the work."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QFormLayout, QLineEdit, QWidget

from app.undo import QtCommand
from doc import zones as zs
from doc.commands import SetItem


class ZoneEditor(QWidget):
    def __init__(self, doc_fn, undo_stack, say=None, parent=None):
        """``doc_fn()``: the open document; ``say(text)``: a refused edit's reason."""
        super().__init__(parent)
        self.doc_fn, self.undo_stack, self.say = doc_fn, undo_stack, say or (lambda _t: None)
        self.index: int | None = None
        self._loading = False
        self._edit = 0
        f = QFormLayout(self)
        f.setContentsMargins(0, 0, 0, 0)
        self.name = QLineEdit()
        self.name.setMaxLength(64)
        self.name.editingFinished.connect(
            lambda: self._apply(lambda z: zs.set_name(z, self.name.text()), "Rename zone")
        )
        f.addRow("Name", self.name)
        self.shape = QComboBox()
        for s in zs.SHAPES:
            self.shape.addItem(zs.SHAPE_LABELS[s], s)
        self.shape.currentIndexChanged.connect(
            lambda _i: self._apply(lambda z: zs.set_shape(z, self.shape.currentData()), "Zone shape")
        )
        f.addRow("Shape", self.shape)
        self.spins: dict[str, QDoubleSpinBox] = {}
        self.rows = {}
        for key in ("length", "width", "diameter", "height"):
            s = QDoubleSpinBox()
            s.setRange(zs.MIN_M * 1000, 1e5)
            s.setDecimals(0)
            s.setSingleStep(50)
            s.setSuffix(" mm")
            s.setKeyboardTracking(False)
            s.valueChanged.connect(lambda v, k=key: self._size(k, v))
            s.editingFinished.connect(self._finished)
            f.addRow(zs.SIZE_LABELS[key], s)
            self.spins[key] = s
        self.form = f
        self.set_index(None)

    def zone(self):
        doc = self.doc_fn()
        if doc is None or self.index is None:
            return None
        cur = doc.get("stayouts")
        return cur[self.index] if 0 <= self.index < len(cur) else None

    def set_index(self, i: int | None) -> None:
        self.index = i
        self.refresh()

    def refresh(self) -> None:
        z = self.zone()
        self.setEnabled(z is not None and z.shape in zs.SHAPES)
        self._loading = True
        try:
            keys = zs.KEYS.get(z.shape, ()) if z is not None else zs.KEYS["box"]
            for k, s in self.spins.items():
                self.form.setRowVisible(s, k in keys)
            if z is None:
                self.name.setText("")
                return
            self.name.setText(z.name)
            self.shape.setCurrentIndex(max(self.shape.findData(z.shape), 0))
            for k, v in zs.sizes(z).items():
                self.spins[k].setValue(v * 1000)
        finally:
            self._loading = False

    def _finished(self) -> None:
        self._edit += 1

    def _size(self, key: str, mm: float) -> None:
        if self._loading:
            return
        self._apply(
            lambda z: zs.set_size(z, key, mm / 1000),
            f"Zone {zs.SIZE_LABELS[key].lower()} {mm:g} mm",
            merge=f"zone-size-{self.index}-{key}-{self._edit}",
        )

    def _apply(self, fn, text: str, merge: str | None = None) -> bool:
        if self._loading:
            return False
        z, doc = self.zone(), self.doc_fn()
        if z is None:
            return False
        try:
            new = fn(z)
        except ValueError as e:
            self.say(f"Not changed: {e}")
            self.refresh()
            return False
        if new == z:
            return False
        cur = list(doc.get("stayouts"))
        cur[self.index] = new
        self.undo_stack.push(
            QtCommand(SetItem(doc, "stayouts", cur, f"{text} ({new.name or 'zone'})", merge=merge))
        )
        return True
