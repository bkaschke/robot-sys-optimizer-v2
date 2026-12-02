"""``doc.commands`` on Qt's undo stack (design 6.2: every edit is a command on a QUndoStack)."""

from __future__ import annotations

import zlib

from PySide6.QtGui import QUndoCommand

from doc.commands import SetItem


class QtCommand(QUndoCommand):
    def __init__(self, cmd: SetItem):
        super().__init__(cmd.text)
        self.cmd = cmd

    def redo(self) -> None:
        self.cmd.redo()

    def undo(self) -> None:
        self.cmd.undo()

    def id(self) -> int:  # equal ids may merge (QUndoStack asks mergeWith)
        k = self.cmd.merge_key
        return -1 if k is None else zlib.crc32(k.encode("utf-8")) & 0x7FFFFFFF

    def mergeWith(self, other: QUndoCommand) -> bool:
        return isinstance(other, QtCommand) and self.cmd.merge(other.cmd)
