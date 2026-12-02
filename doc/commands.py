"""Undoable edits of the document (design 6.2). The GUI wraps them in a ``QUndoStack``
(``app.undo``); here they are plain objects so the document and its tests need no Qt.

A drag (a handle, a spin box held down) sends many ``SetItem`` with the same ``merge`` key: they are
merged into the first, so one undo goes back to where the drag started.
"""

from __future__ import annotations

from doc.document import Document


class SetItem:
    def __init__(self, doc: Document, item: str, value, text: str, merge: str | None = None):
        self.doc, self.item, self.text = doc, item, text
        self.old, self.new = doc.get(item), value
        self.merge_key = merge

    def redo(self) -> None:
        self.doc.set(self.item, self.new)

    def undo(self) -> None:
        self.doc.set(self.item, self.old)

    def merge(self, other: SetItem) -> bool:
        """Take ``other``'s new value when both are steps of one drag (same item and merge key)."""
        if self.merge_key is None or other.merge_key != self.merge_key or other.item != self.item:
            return False
        self.new = other.new
        return True
