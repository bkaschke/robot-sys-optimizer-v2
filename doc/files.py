"""Project folders (design 6.2): v2 opens v1 projects and saves its own.

A project is a folder: ``project.json`` (inputs, ``core.schema``), ``state.json`` (plans, work
state; v1 v14) and ``assets/`` (meshes copied into the project). v2 adds ``rso2.json``:

    {"format": "rso2", "version": 1, "studies": {plan key: {item: hash}},
     "features": {group: doc.targets.GroupFeature}}

A folder without it is a v1 project: its target groups are *frozen* (no feature: v1 stored no
generator settings to regenerate them from, so the points are kept as they are) and its plans have
no recorded inputs, so they show as "from v1, re-run" (design 11).
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from core import schema
from doc.document import Document
from doc.extras import EXTRAS

SIDECAR = "rso2.json"
FORMAT, VERSION = "rso2", 1


class ProjectError(Exception):
    """A project folder that cannot be opened; the message says which file and why."""


def open_project(folder: Path) -> Document:
    folder = Path(folder)
    path = folder / "project.json"
    if not path.is_file():
        raise ProjectError(f"{folder} is not a project folder (no project.json)")
    try:
        project = schema.load_project(path)
    except Exception as e:  # noqa: BLE001 - JSON or validation: shown to the user as one message
        raise ProjectError(f"{folder.name}/project.json cannot be read: {e}") from e
    side = folder / SIDECAR
    if side.is_file():
        try:
            meta = json.loads(side.read_text(encoding="utf-8"))
        except ValueError as e:
            raise ProjectError(f"{folder.name}/{SIDECAR} cannot be read: {e}") from e
        studies, features = meta.get("studies", {}), meta.get("features", {})
        system = meta.get("system")
        extras = meta.get("extras", {})
    else:  # v1 project
        studies, features, system, extras = {}, {}, None, {}
    try:
        doc = Document(project, folder, studies, features, system, extras)
    except ValueError as e:
        raise ProjectError(f"{folder.name}/{SIDECAR}: bad target group settings: {e}") from e
    if project.part is not None:
        try:
            doc.part_mesh()  # fail now, not on first draw, if the mesh is missing or broken
        except (FileNotFoundError, ValueError) as e:
            raise ProjectError(
                f"{folder.name}: the part mesh {project.part.mesh} cannot be loaded: {e}"
            ) from e
    return doc


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def save_project(doc: Document, folder: Path | None = None) -> Path:
    """Save to ``folder`` (default: the document's). Saving to another folder copies the project's
    ``assets/`` along, so relative mesh paths keep resolving. Returns the project.json path."""
    dest = Path(folder) if folder is not None else doc.folder
    if dest is None:
        raise ValueError("no folder to save to")
    dest.mkdir(parents=True, exist_ok=True)
    if doc.folder is not None:
        old = doc.folder / "assets"
        if old.is_dir() and old.resolve() != (dest / "assets").resolve():
            shutil.copytree(old, dest / "assets", dirs_exist_ok=True)
    doc_folder, doc.folder = doc.folder, dest
    bundle_part(doc, dest)  # an imported part file is copied into the project
    doc.folder = doc_folder
    path = dest / "project.json"
    tmp = path.with_suffix(".json.tmp")  # state.json goes beside it first (core.project_state)
    schema.save_project(doc.project, tmp)
    tmp.replace(path)
    meta = {
        "format": FORMAT,
        "version": VERSION,
        "studies": doc.study_inputs,
        "features": {k: v.model_dump(mode="json") for k, v in doc.get("features").items()},
        "system": doc.get("system").model_dump(mode="json"),
        "extras": {k: doc.get(k).model_dump(mode="json") for k in EXTRAS},
    }
    _write_atomic(dest / SIDECAR, json.dumps(meta, indent=2) + "\n")
    doc.folder = dest
    return path


def import_part(doc: Document, path: Path) -> schema.Part:
    """A ``Part`` for the file at ``path`` (STEP in mm; STL / OBJ / PLY with units guessed from
    their size, ``core.mesh_units``), placed at the world origin. The file is checked by loading
    it; saving the project copies it into the project's ``assets/parts``."""
    from core.mesh_units import guess_units
    from doc.document import MESH_EXTS, PART_EXTS, STEP_EXTS, load_mesh

    path = Path(path)
    ext = path.suffix.lower()
    if ext not in PART_EXTS:
        raise ProjectError(f"{path.name}: use a STEP, STL, OBJ or PLY file")
    try:
        if ext in STEP_EXTS:
            from core.step_faces import load_step

            load_step(path)
            units = "mm"
        else:
            assert ext in MESH_EXTS
            raw = load_mesh(path, "m")
            units = guess_units(float(max(raw.extents)))[0]
    except (ValueError, OSError) as e:
        raise ProjectError(f"{path.name} cannot be loaded: {e}") from e
    return schema.Part(mesh=str(path.resolve()), units=units)


def bundle_part(doc: Document, dest: Path) -> None:
    """Copy a part file that lies outside ``dest`` into ``dest/assets/parts`` and point the part
    at the copy. Studies that were up to date stay up to date (same file, new place)."""
    part = doc.project.part
    if part is None or not Path(part.mesh).is_absolute():
        return
    src = Path(part.mesh)
    if src.is_relative_to(dest.resolve()):
        rel = src.relative_to(dest.resolve()).as_posix()
    else:
        (dest / "assets" / "parts").mkdir(parents=True, exist_ok=True)
        target = dest / "assets" / "parts" / src.name
        if not target.exists() or target.resolve() != src.resolve():
            shutil.copy2(src, target)
        rel = f"assets/parts/{src.name}"
    current = [s for s in doc.studies() if not doc.out_of_date(s.key)]
    doc.project = doc.project.model_copy(update={"part": part.model_copy(update={"mesh": rel})})
    for s in current:
        doc.record_study(s)
