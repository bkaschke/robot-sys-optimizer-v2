"""doc.commands.SetItem: undo / redo, merging of drags (design 6.2: every edit is a command)."""

from pathlib import Path

import pytest

from core.schema import load_project
from doc.commands import SetItem
from doc.document import Document

EX = Path(__file__).resolve().parents[1] / "examples" / "rail_long_part"


@pytest.fixture
def doc() -> Document:
    return Document(load_project(EX / "project.json"), folder=EX)


def moved(doc, dx):
    part = doc.get("part")
    xyz = list(part.pose.xyz)
    xyz[0] += dx
    return part.model_copy(update={"pose": part.pose.model_copy(update={"xyz": tuple(xyz)})})


def x(doc):
    return doc.get("part").pose.xyz[0]


def test_set_item_undo_redo(doc):
    seen = []
    doc.listeners.append(seen.append)
    x0 = x(doc)
    c = SetItem(doc, "part", moved(doc, 0.1), "Move part")
    c.redo()
    assert x(doc) == pytest.approx(x0 + 0.1)
    c.undo()
    assert x(doc) == pytest.approx(x0)
    c.redo()
    assert x(doc) == pytest.approx(x0 + 0.1)
    assert seen == ["part", "part", "part"]
    assert c.text == "Move part"


def test_merge(doc):
    x0 = x(doc)
    first = SetItem(doc, "part", moved(doc, 0.1), "Move part", merge="drag")
    first.redo()
    for _ in (2, 3):
        nxt = SetItem(doc, "part", moved(doc, 0.1), "Move part", merge="drag")
        nxt.redo()
        assert first.merge(nxt)
    assert x(doc) == pytest.approx(x0 + 0.3)
    first.undo()
    assert x(doc) == pytest.approx(x0)
    first.redo()
    assert x(doc) == pytest.approx(x0 + 0.3)


def test_no_merge_across_items_or_keys(doc):
    a = SetItem(doc, "part", moved(doc, 0.1), "a", merge="drag")
    assert not a.merge(SetItem(doc, "part", moved(doc, 0.2), "b", merge="other"))
    assert not a.merge(SetItem(doc, "robot", doc.get("robot"), "c", merge="drag"))
    n = SetItem(doc, "part", moved(doc, 0.1), "n")
    assert not n.merge(SetItem(doc, "part", moved(doc, 0.2), "m"))
    assert n.merge_key is None
