# Phase 2: Document Model and App Shell Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Qt desktop window that opens a v1 or v2 project, shows it in a model tree and a 3D view, edits item settings through undoable commands, marks studies out of date when their inputs change, and saves a v2 project.

**Architecture:** A pure-Python `doc/` package (no Qt) holds the project (`core.schema.Project`), the item hashes and study inputs (the dependency graph) and undoable `SetItem` commands. `app/` wraps those commands in a `QUndoStack` and draws the document: main window with workspaces, model tree, properties panel and a pyvistaqt viewport (code adapted from v1 `proto/qt_viewer/scene.py`).

**Tech Stack:** PySide6 6.11, pyvista 0.49 / pyvistaqt 0.14, VTK 9, pydantic 2 (core.schema), pytest-qt.

**Spec:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` (sections 6.2, 6.3, 6.4, 7.1; phase 2 row of section 10).

## Global Constraints

- `doc/` never imports PySide6 / pyvista / vtk (tests/test_layers.py covers `doc`).
- Internally m / rad; the properties panel shows mm / deg with suffixes and converts at the boundary.
- `T_a_b` = pose of b in a; poses in the schema are `Pose` (xyz m + rpy rad, `core.transforms.pose_to_matrix`).
- A v1 project folder = `project.json` (+ `state.json`, `assets/`), read by `core.schema.load_project`; v2 writes the same files plus `rso2.json` (study inputs, frozen groups). v1 never needs `rso2.json`.
- Project files are written via temp file + rename (a crash never leaves half a file).
- Tests never touch the user's workspace; GUI tests are marked `gui` and use `qtbot`.
- Commits local, no `Co-Authored-By` trailer.

## Review Focus

1. **Undo of a merged drag**: several `SetItem` commands on one item with the same merge id collapse into one undo step that restores the value from before the first one.
2. **Study out-of-date after undo**: editing the part pose marks studies out of date; undoing the edit makes them current again (hash returns to the recorded one).
3. **v1 project with missing mesh**: `open_project` raises a clear `ProjectError` naming the missing file; the window shows it in a message box and keeps the previous document.
4. **Save-as to another folder** copies `assets/` so relative mesh paths still resolve; reopening gives an equal project.
5. **Unsaved changes on close / open**: the window asks (Save / Discard / Cancel) when the undo stack is not clean.

---

### Task 1: `doc.Document`, items and the dependency graph

**Files:**
- Create: `doc/__init__.py`, `doc/document.py`, `tests/test_document.py`

**Interfaces:**
- Produces:
  - `doc.document.ITEMS: tuple[str, ...] = ("part", "targets", "robot", "tool", "axis", "stayouts", "optimizer")`; item -> `Project` field: part->`part`, targets->`targets`, robot->`robot`, tool->`end_effector`, axis->`base`, stayouts->`stayouts`, optimizer->`optimizer`.
  - `STUDY_INPUTS = ITEMS` (a study depends on every item; finer deps later).
  - `class Document`: `__init__(project: Project, folder: Path | None = None, study_inputs: dict[str, dict[str, str]] | None = None, frozen_groups: list[str] | None = None)`; attributes `project`, `folder`, `study_inputs`, `frozen_groups`, `revision: int`.
  - `get(item) -> object`; `set(item, value) -> None` (validates the whole project with the new value, raises `ValueError` and keeps the old one if invalid; bumps `revision`; calls every listener `fn(item)`).
  - `listeners: list[Callable[[str], None]]`.
  - `item_hash(item) -> str` (sha1 of the item's `model_dump(mode="json")`, keys sorted).
  - `studies() -> list[Solution]` (= `project.results`), `study_key(sol) -> str` (= `sol.key`).
  - `record_study(sol) -> None` (stores the current hashes of `STUDY_INPUTS` for `sol.key`).
  - `out_of_date(key) -> list[str]` (items whose hash differs; `["v1"]` when the study has no recorded inputs, i.e. imported from v1).
  - `resolve(rel: str) -> Path` (absolute; else project folder, then repo root; `FileNotFoundError` naming the file).
  - `T_world_part() -> np.ndarray`, `T_world_base() -> np.ndarray`, `robot_model() -> core.robot.Robot | None` (registry name or URDF, joint limits applied, cached per robot item hash), `home_q() -> np.ndarray | None`, `part_mesh() -> trimesh.Trimesh` (part frame, metres, cached per part hash), `tool_model() -> ToolModel | None`, `carrier() -> core.carrier.Carrier`.

- [ ] **Step 1: Write `tests/test_document.py`** — fixture `doc` = `Document(load_project(examples/rail_long_part/project.json), folder=examples/rail_long_part)`:
  - `test_items_and_hashes`: every item in ITEMS has a 40-char hash; changing the part pose changes only `item_hash("part")`.
  - `test_set_rejects_invalid`: `doc.set("targets", Targets(groups=[], points=[TargetPoint(id=0, p=(0,0,0), n=(0,0,1), group="nope")]))` raises `ValueError`; `doc.get("targets")` unchanged; revision unchanged.
  - `test_listeners_called`: a listener receives `"part"` after `set("part", ...)`.
  - `test_out_of_date`: `doc.record_study(sol)` for each result → `out_of_date(key) == []`; move the part → `["part"]`; set the old part back → `[]`.
  - `test_v1_results_flagged`: a fresh document of the example (no recorded inputs) gives `out_of_date(key) == ["v1"]` for each result.
  - `test_models`: `robot_model().nq == 6`; `part_mesh()` has faces; `T_world_base()` equals `pose_to_matrix(project.robot.base_pose)`; `resolve("missing.stl")` raises `FileNotFoundError` with "missing.stl" in the message.
- [ ] **Step 2: Run** `$PY -m pytest tests/test_document.py -q` → fails (no module `doc`).
- [ ] **Step 3: Implement** `doc/document.py` (adapt v1 `ui/session.py` `resolve`, `load_robot_from_registry` / `_urdf`, `home_q`, `carrier`, `set_tool`; caches keyed by item hash).
- [ ] **Step 4: Run** → all pass; `tests/test_layers.py` passes.
- [ ] **Step 5: Commit** `v2 doc: Document, item hashes, study inputs`.

### Task 2: Commands and project files

**Files:**
- Create: `doc/commands.py`, `doc/files.py`, `tests/test_doc_commands.py`, `tests/test_doc_files.py`

**Interfaces:**
- Consumes: `Document.get/set/item_hash/record_study/study_inputs/frozen_groups` (Task 1).
- Produces:
  - `doc.commands.SetItem(doc, item: str, value, text: str, merge: str | None = None)`: `redo()`, `undo()`, `text`, `merge_key -> str | None`, `merge(other: SetItem) -> bool` (same item and same non-None merge key: take `other`'s new value, keep own old value; returns True).
  - `doc.files.ProjectError(Exception)`.
  - `doc.files.open_project(folder: Path) -> Document` (reads `project.json` via `core.schema.load_project`; reads `rso2.json` if present (`{"format": "rso2", "version": 1, "studies": {key: {item: hash}}, "frozen_groups": [...]}`); without it — a v1 project — every target group is frozen and studies have no inputs; checks the part mesh resolves; any error → `ProjectError(str)` naming the folder and cause).
  - `doc.files.save_project(doc: Document, folder: Path | None = None) -> Path` (save-as copies `<old>/assets` to `<new>/assets`; writes project.json with `core.schema.save_project` to a temp name then renames; writes `rso2.json` the same way; sets `doc.folder`).
- [ ] **Step 1: Write the tests**
  - `test_set_item_undo_redo`: set part pose x+0.1 → redo/undo/redo values right; listeners called each time.
  - `test_merge`: three `SetItem(..., merge="drag")` merged into the first → one `undo()` restores the original pose.
  - `test_no_merge_across_items_or_keys`: different item or merge None → `merge` returns False.
  - `test_open_v1_example`: `open_project(examples/gantry_overhead)` → frozen_groups == all group names; studies flagged `["v1"]`.
  - `test_round_trip(tmp_path)`: open rail_long_part, `record_study` each, save to `tmp_path/p`, reopen → `project.model_dump() ==` original's; `out_of_date` == [] for each; `rso2.json` exists.
  - `test_save_as_copies_assets(tmp_path)`: a project folder with `assets/part.stl` referenced as `assets/part.stl` (copy an example + its mesh into tmp), save-as to another tmp folder → reopen works, the mesh resolves inside the new folder.
  - `test_missing_mesh(tmp_path)`: project.json whose part mesh does not exist → `ProjectError` whose message contains the mesh name.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 doc: undoable SetItem, open v1/v2 projects, save`.

### Task 3: Viewport

**Files:**
- Create: `app/__init__.py`, `app/meshes.py`, `app/viewport.py`, `app/graphics.py`, `tests/test_viewport.py`

**Interfaces:**
- Consumes: `Document` (Task 1).
- Produces:
  - `app.meshes.to_pv(trimesh) -> pv.PolyData`, colours `ROBOT_COLOR, TOOL_COLOR, PART_COLOR, CARRIER_COLOR, TARGET_COLOR` (from the prototype).
  - `app.graphics.PRESETS: dict[str, GraphicsSettings]` for "Performance", "Balanced", "Quality"; `GraphicsSettings` dataclass (`aa: str` in {"none","fxaa","msaa"}, `ssao: bool`, `shadows: bool`, `edges: bool`, `lod_while_moving: bool`); `load_settings() -> GraphicsSettings` / `save_settings(s)` via `QSettings("rso", "rso2")`.
  - `app.viewport.Viewport(QWidget)`: `__init__(parent=None)`; `plotter` (pyvistaqt `QtInteractor`); `set_document(doc)` (draws all); `refresh(item: str)` (redraws that item; robot/tool/axis share one redraw); `apply_graphics(s: GraphicsSettings)`; `view(name)` with names `"iso","top","front","right","fit"`; `actors: dict[str, list]` keyed by item ("part","robot","tool","axis","targets","stayouts").
  - Draws: part mesh at `T_world_part`; robot visual meshes by Pinocchio FK at `home_q`; tool head links; carrier bodies (`Carrier.moving_bodies(values_for_base(T_world_base)) + static_bodies()`); targets as cones along normals (`TARGET_COLOR`), stay-out zones translucent; floor grid; view cube (`add_camera_orientation_widget`); gradient background.
- [ ] **Step 1: Write `tests/test_viewport.py`** (`pytestmark = pytest.mark.gui`; qtbot): rail_long_part document → `actors["part"]`, `["robot"]`, `["axis"]`, `["targets"]` non-empty; after `doc.set("part", moved)` + `refresh("part")` the part actor's `user_matrix` equals the new `T_world_part`; `apply_graphics(PRESETS["Performance"])` and `["Quality"]` both run; `view("top")` makes the camera direction (0,0,-1) within 1e-6.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 app: viewport (part, robot, tool, axis, targets), graphics presets, view cube`.

### Task 4: Main window, model tree, properties, undo

**Files:**
- Create: `app/main_window.py`, `app/model_tree.py`, `app/properties.py`, `app/undo.py`, `app/__main__.py`, `run.bat`, `tests/test_app_shell.py`

**Interfaces:**
- Consumes: `Document`, `SetItem`, `open_project`, `save_project`, `Viewport`, `PRESETS`.
- Produces:
  - `app.undo.QtCommand(QUndoCommand)` wrapping a `SetItem` (`id()` = stable int of the merge key, or -1; `mergeWith` -> `SetItem.merge`).
  - `app.model_tree.ModelTree(QTreeWidget)`: `set_document(doc)`, `rebuild()`; top items "Part", "Targets" (children: group name + point count, frozen groups marked "(frozen)"), "Robot", "Tool", "External axis" (carrier kind or "none"), "Stay-out zones (n)", "Studies" (children: label; out-of-date ones show a warning icon and the tooltip "Out of date: <items> changed — re-run" or "From v1 — re-run to check"); signal `item_selected(str)` emitting the item id ("part", "targets", "targets/<group>", "robot", "tool", "axis", "stayouts", "study/<key>").
  - `app.properties.PropertiesPanel(QWidget)`: `show_item(item_id)`; for "part" and "robot": pose fields X, Y, Z (mm), Rz (deg) as `QDoubleSpinBox` with suffixes; editing pushes `QtCommand(SetItem(doc, item, new, "Move part", merge="part-pose"))` on the window's `QUndoStack`; other items: a read-only summary (`QLabel`), *Advanced* group folded.
  - `app.main_window.MainWindow(QMainWindow)`: menus File (New, Open project..., Open example ▸ (each folder in `examples/` with a project.json), Save, Save as..., Quit), Edit (Undo, Redo), View (Fit, Iso, Top, Front, Right, Graphics ▸ presets); workspace bar `QTabBar` with tabs "Quote", "Layout", "Paths & Programs", "Builder", each switching a toolbar (phase-2 toolbars hold the view actions only); status bar hint; `open_folder(path) -> bool` (on `ProjectError`: `QMessageBox.warning`, keep the old document, return False); `maybe_save() -> bool` (Save / Discard / Cancel when `undo_stack.isClean()` is False); window title "<folder name>[*] — Robot System Optimizer"; `closeEvent` calls `maybe_save`.
  - `python -m app [project folder]`; `run.bat` starts it with the rso2 python.
- [ ] **Step 1: Write `tests/test_app_shell.py`** (gui): window opens `examples/rail_long_part` → tree top-level texts include "Part", "Targets", "Robot", "Studies"; every study child has the out-of-date icon (v1); select "part", set X spin +100 mm → `doc.get("part").pose.xyz[0]` +0.1; `undo_stack.undo()` restores it; `open_folder(tmp missing-mesh project)` returns False and the document is unchanged (message box patched with monkeypatch); after `record_study` on all + edit part → the study tooltip contains "part"; `undo` → tooltip without "Out of date".
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass; also start `python -m app examples/rail_long_part` for 10 s with a screenshot (`plotter.screenshot`) saved to the workspace to check the look.
- [ ] **Step 5: Commit** `v2 app: main window, workspaces, model tree, properties, undo, run.bat`; update `docs/STATUS.md` (phase 2 done).
