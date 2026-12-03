"""Arm configuration preference of the project (review round 2026-12-02), in the Plan panel:
shoulder, elbow and wrist each Any / Prefer + / Prefer - / Require + / Require -. Prefer is a cost
(the matching IK branch wins when it is feasible); Require is a rule (other branches are not used,
such points are unreached with the reason "arm configuration not allowed"). One undo step each."""

from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QFormLayout, QGroupBox

from app.undo import QtCommand
from doc.commands import SetItem

CHOICES = (  # (text, sign, mode)
    ("Any", "+", "any"),
    ("Prefer +", "+", "preferred"),
    ("Prefer −", "-", "preferred"),
    ("Require +", "+", "required"),
    ("Require −", "-", "required"),
)
FACTORS = (  # (field, row text, letter in the configuration label)
    ("shoulder", "Shoulder", "S"),
    ("elbow", "Elbow", "E"),
    ("wrist", "Wrist", "W"),
)
TIP = (
    "Which arm configuration the planner and the paths use: the signs of the robot's configuration\n"
    "label (e.g. S+E-W+; Results > Points shows each point's). Prefer: that configuration wins when it\n"
    "reaches the point, fewer configuration changes at a stop. Require: never another one (points it\n"
    "cannot reach stay unreached). Plans made before a change are marked out of date."
)


class JointPrefBox(QGroupBox):
    def __init__(self, window):
        super().__init__("Arm configuration")
        self.w = window
        self.setToolTip(TIP)
        f = QFormLayout(self)
        self.combos: dict[str, QComboBox] = {}
        self._busy = False
        for field, text, letter in FACTORS:
            c = QComboBox()
            c.addItems([t for t, _, _ in CHOICES])
            c.setToolTip(f"{text}: the {letter} sign of the configuration label.\n\n{TIP}")
            c.currentIndexChanged.connect(lambda _i, k=field: self._changed(k))
            f.addRow(text, c)
            self.combos[field] = c
        self.refresh()

    def refresh(self) -> None:
        doc = self.w.doc
        self.setEnabled(doc is not None)
        if doc is None:
            return
        jp = doc.get("joint_pref")
        self._busy = True
        try:
            for field, c in self.combos.items():
                r = getattr(jp, field)
                i = next(
                    (i for i, (_, s, m) in enumerate(CHOICES) if m == r.mode and (m == "any" or s == r.sign)),
                    0,
                )
                c.setCurrentIndex(i)
        finally:
            self._busy = False

    def _changed(self, field: str) -> None:
        doc = self.w.doc
        if self._busy or doc is None:
            return
        _, sign, mode = CHOICES[self.combos[field].currentIndex()]
        jp = doc.get("joint_pref")
        rule = getattr(jp, field).model_copy(update={"sign": sign, "mode": mode})
        new = jp.model_copy(update={field: rule})
        if new != jp:
            text = f"{field.capitalize()} configuration: {self.combos[field].currentText()}"
            self.w.undo_stack.push(QtCommand(SetItem(doc, "joint_pref", new, text)))

    def set_choice(self, field: str, text: str) -> None:
        """Pick ``text`` (one of CHOICES) for ``field`` as the user would (tests, scripts)."""
        self.combos[field].setCurrentIndex([t for t, _, _ in CHOICES].index(text))
