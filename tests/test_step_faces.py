"""STEP parts as B-rep faces (design 6.5): one click selects a whole CAD face."""

from pathlib import Path

import numpy as np

from core.schema import Part, Project
from core.step_faces import load_step
from doc.document import Document

MANDRELS = Path(__file__).resolve().parents[1] / "assets" / "parts" / "mandrels"


def test_spar_faces():
    import cadquery as cq

    sm = load_step(MANDRELS / "spar.step")
    n_cq = len(cq.importers.importStep(str(MANDRELS / "spar.step")).val().Faces())
    assert sm.n_faces == n_cq
    assert set(np.unique(sm.face_of)) == set(range(sm.n_faces))
    assert len(sm.face_of) == len(sm.mesh.faces)
    assert np.allclose(sm.mesh.extents, (10.0, 0.4, 0.3), atol=0.01)
    assert sm.mesh.volume > 0  # outward normals
    top = max(range(sm.n_faces), key=lambda f: sm.mesh.triangles_center[sm.face_of == f, 2].mean())
    assert np.all(sm.mesh.face_normals[sm.face_of == top, 2] > 0.9)


def test_curved_shell_is_outward():
    sm = load_step(MANDRELS / "nacelle.step")
    assert sm.mesh.volume > 0


def test_document_step_part():
    project = Project(part=Part(mesh=str(MANDRELS / "wing_skin.step")))
    doc = Document(project)
    faces = doc.part_faces()
    assert faces is not None and len(faces) == len(doc.part_mesh().faces)
    assert doc.part_mesh().extents.max() < 11  # metres


def test_mesh_part_has_no_faces():
    ex = Path(__file__).resolve().parents[1] / "examples" / "rail_long_part"
    from core.schema import load_project

    doc = Document(load_project(ex / "project.json"), folder=ex)
    assert doc.part_faces() is None
