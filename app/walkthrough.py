"""The "first quote" walkthrough (design 7.4): Help > First quote walkthrough highlights the
control of the next Quote step that is still missing and says in the status bar what it needs;
it follows the document as the user works and says when the quote is complete."""

from __future__ import annotations

from PySide6.QtCore import Qt

from doc.quote import LABELS, first_missing

STYLE = "#walkStep { border: 2px solid #e8a000; border-radius: 4px; background: #fff4d6; }"


class Walkthrough:
    def __init__(self, window):
        self.w = window
        self.on = False
        self.target = None  # the highlighted widget

    def set_on(self, on: bool) -> None:
        self.on = on
        act = getattr(self.w, "walk_action", None)
        if act is not None and act.isChecked() != on:
            act.blockSignals(True)
            act.setChecked(on)
            act.blockSignals(False)
        if on:
            self.w.docks["Quote"].raise_()
            self.w.workspaces.setCurrentIndex(0)
        self.update()

    def _clear(self) -> None:
        if self.target is not None:
            self.target.setStyleSheet("")
            self.target.setObjectName("")
        self.target = None

    def update(self) -> None:
        self._clear()
        if not self.on:
            return
        q = self.w.quote
        doc = self.w.doc
        if doc is None:
            step, missing = "part", "Open a part or an example."
        else:
            st = first_missing(doc, q.reported)
            if st is None:
                self.w.say("Walkthrough: the quote is complete. Turn the walkthrough off in the Help menu.")
                return
            step, missing = st.step, st.missing
        t = q.step_widget(step)
        t.setObjectName("walkStep")
        t.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        t.setStyleSheet(STYLE)
        self.target = t
        self.w.say(f"Walkthrough, next step: {LABELS[step]}. {missing}")
