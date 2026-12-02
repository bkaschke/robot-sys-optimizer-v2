"""Target groups as features (design 6.2): generator settings kept, points regenerated from them,
hand edits kept on top, one undo step for points + feature."""

from pathlib import Path

import numpy as np
import pytest

from doc.commands import SetItems
from doc.files import open_project, save_project
from doc.targets import METHODS, GroupFeature, generate, regenerate

EX = Path(__file__).resolve().parents[1] / "examples" / "rail_long_part"


@pytest.fixture
def doc():
    return open_project(EX)


@pytest.fixture
def top(doc) -> list[int]:
    m = doc.part_mesh()
    return np.flatnonzero(m.face_normals[:, 2] > 0.9).tolist()


def _apply(doc, name, feature):
    targets, features = regenerate(doc, name, feature)
    SetItems(doc, {"targets": targets, "features": features}, "Generate").redo()


def _group(doc, name):
    pts = [p for p in doc.get("targets").points if p.group == name]
    return np.array([p.p for p in pts]), np.array([p.n for p in pts]), [p.id for p in pts]


@pytest.mark.parametrize("method", METHODS)
def test_generate_methods(doc, top, method):
    f = GroupFeature(faces=top, method=method, row_mm=40, col_mm=40, spacing_mm=40, stepover_mm=40)
    P, N, _note = generate(doc.part_mesh(), f)
    assert len(P) > 5
    assert np.all(N[:, 2] > 0.9)


def test_regenerate_keeps_other_ids(doc, top):
    before = _group(doc, "top")[2]
    _apply(doc, "g2", GroupFeature(faces=top, row_mm=50, col_mm=50))
    assert _group(doc, "top")[2] == before
    ids = [p.id for p in doc.get("targets").points]
    assert len(ids) == len(set(ids))
    assert "g2" in doc.get("features") and "g2" not in doc.frozen_groups
    assert "top" in doc.frozen_groups  # v1 group: no feature


def test_spacing_change_regenerates(doc, top):
    _apply(doc, "g", GroupFeature(faces=top, row_mm=60, col_mm=60))
    n1 = len(_group(doc, "g")[0])
    f = doc.get("features")["g"].model_copy(update={"row_mm": 30.0, "col_mm": 30.0})
    _apply(doc, "g", f)
    assert len(_group(doc, "g")[0]) > n1
    assert doc.get("features")["g"].row_mm == 30.0


def test_hand_edits_survive(doc, top):
    _apply(doc, "g", GroupFeature(faces=top, row_mm=50, col_mm=50))
    P, N, _ = _group(doc, "g")
    gone = tuple(P[3])
    extra = (tuple(P[0] + N[0] * 0.0 + np.array([0.011, 0.007, 0.0])), tuple(N[0]))
    f = doc.get("features")["g"].model_copy(update={"removed": [gone], "added": [extra], "inset_mm": 0.5})
    _apply(doc, "g", f)
    P2, _, _ = _group(doc, "g")
    assert np.min(np.linalg.norm(P2 - np.array(gone), axis=1)) > f.tol_mm / 1000
    assert np.min(np.linalg.norm(P2 - np.array(extra[0]), axis=1)) < 1e-9


def test_empty_selection(doc):
    with pytest.raises(ValueError, match="[Ss]elect"):
        generate(doc.part_mesh(), GroupFeature(faces=[]))


def test_set_items_undo(doc, top):
    t0, f0 = doc.get("targets"), doc.get("features")
    targets, features = regenerate(doc, "g", GroupFeature(faces=top))
    c = SetItems(doc, {"targets": targets, "features": features}, "Generate")
    c.redo()
    assert "g" in doc.get("features")
    c.undo()
    assert doc.get("targets") == t0 and doc.get("features") == f0


def test_features_saved(doc, top, tmp_path):
    _apply(doc, "g", GroupFeature(faces=top, method="poisson", spacing_mm=45))
    save_project(doc, tmp_path / "p")
    back = open_project(tmp_path / "p")
    assert back.get("features") == doc.get("features")
    assert back.frozen_groups == ["top"]
