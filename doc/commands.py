"""Undoable edits of the document (design 6.2). The GUI wraps them in a ``QUndoStack``
(``app.undo``); here they are plain objects so the document and its tests need no Qt.

A drag (a handle, a spin box held down) sends many ``SetItem`` with the same ``merge`` key: they are
merged into the first, so one undo goes back to where the drag started.
"""

from __future__ import annotations

from doc.document import Document

# GitHub #6: plans made for other inputs are cleared (same undo step), not kept greyed out
CLEARS_PLANS = {
    "part": "the part changed",
    "targets": "the targets changed",
    "robot": "the robot changed",
    "tool": "the tool changed",
    "axis": "the system changed",
    "system": "the system changed",
}


def home_only(old, new) -> bool:
    """True when two robot items differ only in the home position."""
    return new.model_copy(update={"home_deg": old.home_deg}) == old


def _clear_note(doc: Document, values: dict) -> str:
    """Why the plans go when ``values`` (item -> new value) is set; "" when they stay."""
    if "results" in values or not doc.get("results"):
        return ""
    for item, new in values.items():
        if item not in CLEARS_PLANS:
            continue
        old = doc.get(item)
        if new == old:
            continue
        if item == "robot" and old is not None and new is not None and home_only(old, new):
            continue  # GitHub #15: the station planner never uses the home; the paths do
        if item == "part" and old is not None and new is not None and new.pose != old.pose:
            if new.model_copy(update={"pose": old.pose}) == old:
                return "Plans cleared: the part moved."
        return f"Plans cleared: {CLEARS_PLANS[item]}."
    return ""


class SetItem:
    def __init__(self, doc: Document, item: str, value, text: str, merge: str | None = None):
        self.doc, self.item, self.text = doc, item, text
        self.old, self.new = doc.get(item), value
        self.merge_key = merge
        self.note = _clear_note(doc, {item: value})
        self.old_results = doc.get("results") if self.note else None

    def redo(self) -> None:
        self.doc.set(self.item, self.new)
        if self.note:
            self.doc.note = self.note
            self.doc.set("results", [])

    def undo(self) -> None:
        if self.note:
            self.doc.set("results", self.old_results)
        self.doc.set(self.item, self.old)

    def merge(self, other: SetItem) -> bool:
        """Take ``other``'s new value when both are steps of one drag (same item and merge key)."""
        if self.merge_key is None or other.merge_key != self.merge_key or other.item != self.item:
            return False
        self.new = other.new
        return True


class SetItems:
    """Several items changed as one undo step (e.g. a target group's points and its feature)."""

    def __init__(self, doc: Document, values: dict, text: str, merge: str | None = None):
        self.doc, self.text, self.merge_key = doc, text, merge
        self.note = _clear_note(doc, values)
        if self.note:
            values = {**values, "results": []}
        self.items = tuple(values)
        self.old = {k: doc.get(k) for k in self.items}
        self.new = dict(values)

    def redo(self) -> None:
        if self.note:
            self.doc.note = self.note
        for k in self.items:
            self.doc.set(k, self.new[k])

    def undo(self) -> None:
        for k in reversed(self.items):
            self.doc.set(k, self.old[k])

    def merge(self, other) -> bool:
        if (
            self.merge_key is None
            or getattr(other, "merge_key", None) != self.merge_key
            or getattr(other, "items", None) != self.items
        ):
            return False
        self.new = dict(other.new)
        return True
