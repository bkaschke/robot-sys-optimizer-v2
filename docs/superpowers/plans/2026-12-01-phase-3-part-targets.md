# Phase 3: Part and Targets Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Import a STEP or mesh part, select surfaces (a STEP face by one click; a mesh by brush / fill), make target groups whose generator settings are kept and re-run on change, edit points by hand, and preview each group's path.

**Architecture:** `core/step_faces.py` tessellates STEP B-rep faces with a face id per triangle (OCP via CadQuery). `doc/targets.py` keeps one `GroupFeature` per group (selection + method + settings + hand edits) in the document (`Document` item `"features"`, saved in `rso2.json`) and regenerates the group's points from it. `app/` adds pick tools on the viewport and a Targets panel; every change is one `SetItems` command (targets + features together) on the undo stack.

**Tech Stack:** CadQuery 2.8 / OCP, trimesh, v1 `core.surface_grid`, `core.targets`, `core.target_tools`, `core.patterns`; PySide6 / pyvistaqt.

**Spec:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` (6.2 generators kept, 6.5 STEP B-rep faces, 7.1, phase 3 row of section 10).

## Global Constraints

- Internally metres; STEP files are read in their own units by OpenCascade (mm) and scaled to m.
- `core/`, `doc/` never import Qt / pyvista / vtk.
- Every user edit is undoable (one command per user action; a brush stroke is one step).
- v1 projects: their groups are *frozen* (points kept, no feature); a frozen group can be turned into a feature by selecting surfaces and generating, which replaces its points.
- Commits local, no `Co-Authored-By` trailer.

## Review Focus

1. **STEP face orientation**: triangles of reversed B-rep faces must have outward normals (targets point out of the part); a closed STEP solid's mesh has positive volume.
2. **Regeneration keeps hand edits**: points added by hand survive a spacing change; points deleted by hand stay deleted when the regenerated set has a point within `tol` of the deleted position.
3. **Point ids**: regenerating a group keeps the other groups' point ids unchanged (plans refer to ids).
4. **Undo of generation**: one undo restores both the points and the feature (no feature without its points or the reverse).
5. **Empty selection / spacing larger than the surface**: a clear message, no crash, nothing changed.

---

### Task 1: STEP parts with B-rep faces

**Files:**
- Create: `core/step_faces.py`, `tests/test_step_faces.py`
- Modify: `doc/document.py` (part mesh from STEP; `part_faces()`)

**Interfaces:**
- Produces:
  - `core.step_faces.StepMesh` (dataclass): `mesh: trimesh.Trimesh` (m), `face_of: np.ndarray` (int per triangle: B-rep face index), `n_faces: int`.
  - `core.step_faces.load_step(path: Path, tolerance_mm: float = 0.5, angular: float = 0.2) -> StepMesh`; `STEP_EXTS = (".step", ".stp")`.
  - `Document.part_mesh()` accepts STEP parts (the `units` field is ignored for STEP: OpenCascade gives mm); `Document.part_faces() -> np.ndarray | None` (`face_of` for STEP parts, None for meshes); `doc.document.PART_EXTS = MESH_EXTS + STEP_EXTS`.
- [ ] **Step 1: Write `tests/test_step_faces.py`**: `load_step(assets/parts/mandrels/spar.step)`: `n_faces == len(cq faces)`, `face_of` covers `0..n_faces-1`, mesh extents ≈ (10, 0.4, 0.3) m within 1 cm, `mesh.volume > 0` (outward normals), the triangles of the face with the highest centroid z all have `normal z > 0.9`; `nacelle.step` volume > 0 too; a `Document` whose part mesh is `assets/parts/mandrels/wing_skin.step` gives `part_faces()` of length `len(part_mesh().faces)`.
- [ ] **Step 2: Run** → fail. **Step 3: Implement** (CadQuery `importers.importStep`, per `Face.tessellate`, flip triangles of faces whose OCC orientation is reversed if CadQuery does not already, verify by the volume test). **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 core: STEP parts as B-rep faces`.

### Task 2: Target groups as features

**Files:**
- Create: `doc/targets.py`, `tests/test_doc_targets.py`
- Modify: `doc/document.py` (item `"features"`), `doc/files.py` (save / load features in `rso2.json`), `doc/commands.py` (`SetItems`)

**Interfaces:**
- Consumes: `Document`, `part_mesh`, `part_faces` (Task 1).
- Produces:
  - `doc.targets.METHODS = ("grid", "projected", "poisson", "raster")` with labels `LABELS = {"grid": "Surface grid (rows / columns)", "projected": "Projected grid", "poisson": "Even spacing", "raster": "Raster lines"}`.
  - `GroupFeature(BaseModel)`: `faces: list[int]` (triangle ids of the part mesh), `brep_faces: list[int]` (STEP face ids picked; informational), `method: str = "grid"`, `row_mm: float = 50`, `col_mm: float = 50`, `spacing_mm: float = 50`, `stepover_mm: float = 50`, `inset_mm: float = 0`, `angle_deg: float = 0`, `added: list[tuple[Vec3, Vec3]] = []` (p, n in the part frame), `removed: list[Vec3] = []`, `tol_mm: float = 2.0`.
  - `generate(mesh, feature) -> tuple[np.ndarray, np.ndarray, str]` (P, N, note; `ValueError` with a readable message on empty selection or no points).
  - `rebuild_group(targets: Targets, name: str, P, N) -> Targets` (replaces that group's points; other points keep their ids; new ids from max id + 1).
  - `regenerate(doc, name, feature) -> tuple[Targets, dict[str, GroupFeature]]` (new targets + features with `name` set; applies `removed` (drop generated points within `tol_mm`) and `added`).
  - `Document.get("features") -> dict[str, GroupFeature]`, `Document.set("features", d)` (validated; not a study input).
  - `doc.commands.SetItems(doc, values: dict[str, object], text: str, merge: str | None = None)` (several items in one undo step; same `redo/undo/merge` contract as `SetItem`).
  - `rso2.json` gains `"features": {name: feature dict}`; a v1 project has none.
- [ ] **Step 1: Write `tests/test_doc_targets.py`** on a `Document` of `examples/rail_long_part` with the top faces of the part (`face_normals z > 0.9`) selected:
  - `test_generate_methods`: each method gives > 5 points with normals z > 0.9.
  - `test_regenerate_keeps_other_ids`: add group "g2" via regenerate; group "top" point ids unchanged.
  - `test_spacing_change_regenerates`: halving `row_mm`/`col_mm` gives more points; feature stored.
  - `test_hand_edits_survive`: add a point (`added`) and remove one generated point (`removed`), change spacing slightly → added point present, a point within tol of the removed position absent.
  - `test_empty_selection`: `faces=[]` → `ValueError` "select".
  - `test_set_items_undo`: `SetItems(doc, {"targets": t, "features": f}).redo(); undo()` restores both.
  - `test_features_saved(tmp_path)`: save / reopen keeps features.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 doc: target groups as features (generators kept, hand edits on top)`.

### Task 3: Import part, pick tools

**Files:**
- Create: `app/pick_tools.py`, `tests/test_pick_tools.py`
- Modify: `app/main_window.py` (File ▸ Import part...), `app/viewport.py` (selection highlight, `part_pick(x, y)`), `doc/files.py` (`import_part`)

**Interfaces:**
- Consumes: `Document`, `SetItem`, `Viewport`.
- Produces:
  - `doc.files.import_part(doc, path: Path) -> schema.Part` (STEP: units "mm"; STL/OBJ/PLY: units from `core.mesh_units.guess_units`; pose identity; raises `ProjectError` for unreadable files). Saving bundles a part outside the project folder into `assets/` and stores the relative path.
  - `app.pick_tools.MODES = ("Orbit", "Face", "Brush +", "Brush −", "Fill +", "Fill −", "Add point", "Delete points")`.
  - `PickTools(viewport, on_point, on_delete, say)`: `mode`, `radius_m = 0.05`, `fill_deg = 20.0`, `selected: set[int]` (triangle ids), `selection_changed` callback list; `apply_at(face: int, point_world, normal_world)` (what a click / drag sample does in the current mode; Face mode adds/toggles all triangles of the clicked B-rep face, falling back to Fill on meshes); `clear()`, `select_all()`, `set_selection(faces)`; VTK observers (priority 5) translate mouse events into `apply_at` via a cell picker on the part actor; middle drag orbits while a tool is on; one brush stroke = one `stroke` number.
  - `Viewport.show_selection(faces: np.ndarray)` (yellow highlight via the part's cell scalars).
- [ ] **Step 1: Write `tests/test_pick_tools.py`** (gui): window imports `assets/parts/mandrels/spar.step` into a new document; Face mode `apply_at` on a top triangle selects exactly the triangles of that B-rep face; Brush + on the rail example (mesh) at a top point selects triangles within the radius only; Fill + selects the connected smooth region; Brush − removes; `import_part` of an STL in mm gets units "mm".
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 app: import part (STEP / mesh), pick tools (face, brush, fill, points)`.

### Task 4: Targets panel and path preview

**Files:**
- Create: `app/targets_panel.py`, `app/path_view.py`, `tests/test_targets_panel.py`
- Modify: `app/main_window.py` (Targets dock tabbed with Properties; tool modes on the Quote and Layout toolbars), `app/viewport.py`

**Interfaces:**
- Consumes: `GroupFeature`, `regenerate`, `SetItems`, `PickTools`, `core.patterns.order_points`, `PatternSettings`, `PATTERNS`.
- Produces:
  - `TargetsPanel(window)`: group combo (+ "New group"), method combo (LABELS), the method's fields (mm / deg), *Generate* (selection → feature → `SetItems`), live regenerate when a field of an existing feature group changes (merged into one undo step per field edit), *Delete group*, pattern combo (`PATTERNS`) + angle + corner, *Show path* checkbox, info label (points, path length).
  - `app.path_view.PathView(viewport)`: `show(runs: list[np.ndarray])` (tubes 3 mm off the surface, start/end balls, links between groups), `clear()`.
  - Add point / Delete points modes write `added` / `removed` into the group's feature (frozen groups: points edited directly).
- [ ] **Step 1: Write `tests/test_targets_panel.py`** (gui, the phase 'done when'): (a) STEP: import `wing_skin.step`, Face-click the top face, Generate grid 400 mm → group has > 20 points, normals z > 0.5; Show path → `PathView` has actors and the info label shows a length > 0; one undo removes the points and the feature; (b) mesh: rail example, Brush + stroke of 3 samples on the top, Generate → points inside the brushed area only; changing row to 25 mm regenerates (more points) as one undo step.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass; screenshot of the wing with targets and path for the record.
- [ ] **Step 5: Commit** `v2 app: targets panel, live regenerate, path preview`; update `docs/STATUS.md`.
