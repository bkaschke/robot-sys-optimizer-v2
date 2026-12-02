# Phase 4: Robot, Tool and External Axis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Set up a cell in v2 without v1: choose a robot, how it is mounted and what carries it (static, pedestal, rail, floor X-Y, overhead gantry, mobile base omni / differential, with an integrated or a separate lift), each carrier shown as a list of DOFs with ranges and *when it may change*; choose or import a tool and snap it to the flange by a STEP datum; jog the arm and the axis; add stay-out boxes.

**Architecture:** `doc/system.py` turns a system choice into v1's `Base` (bodies from v1's example builders) and keeps what v1's `Base` has no field for (drive type, when each DOF may change, Z ranges) in a `SystemSettings` document item saved in `rso2.json`. `core/snap.py` is the pure "make frame A land on frame B" math with STEP datums and B-rep face frames as sources. `app/setup_panel.py` edits robot / mount / system / tool / stay-outs as undoable commands; `app/jog_panel.py` ports the prototype jog (view state, *Set as home* is undoable).

**Tech Stack:** v1 `core.carrier`, `core.jog`, `core.step_datums`, `core.tool_import`, `core.robot`; PySide6 / pyvistaqt.

**Spec:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` (6.8a, 7.6, phase 4 row of section 10).

## Global Constraints

- `core/`, `doc/` never import Qt / pyvista / vtk; metres and radians inside, mm and degrees shown.
- Mobile bases move only in x, y and heading (z, roll, pitch fixed to the floor; a lift raises the arm, never the base).
- Integrated lift: DOF `lift` may change *during motion*; non-integrated lift: *per station*. Rail / gantry / mobile x, y, yaw: *per station*. Pedestal / riser height, gantry Z: *fixed for the job*, each with a user range.
- Every user edit is one undo step; jogging is view state (not saved) except *Set as home* (`robot.home_deg`).
- v1 projects keep working: a project without `system` in `rso2.json` gets settings inferred from its `Base`.
- Commits local, no `Co-Authored-By` trailer.

## Review Focus

1. **v1 example equivalence**: the rail / gantry / floor X-Y / mobile / mobile-lift presets give the same carrier kind, travel ranges and mount as the v1 examples (the planner of phase 5 is v1's).
2. **Range edits**: lo > hi, or a range that does not contain the current value, gives a readable error and changes nothing.
3. **Snap orientation**: snapping a datum whose z points into the robot needs the flip; a snap with flip must give a proper rotation (det = +1).
4. **Robot change keeps the rest**: changing the robot keeps tool, part, targets, system; the jog joints reset to the new robot's home.
5. **Jog limits**: a TCP jog step that leaves reach or needs a configuration flip is refused with a message, joints unchanged.

---

### Task 1: Robot systems as DOF lists

**Files:**
- Create: `doc/system.py`, `tests/test_system.py`
- Modify: `doc/document.py` (item `"system"`, a study input), `doc/files.py` (save / load `system` in `rso2.json`)

**Interfaces:**
- Produces:
  - `doc.system.SYSTEMS = ("static", "pedestal", "rail", "floor_xy", "gantry", "mobile", "mobile_lift")` with `LABELS` (e.g. `"floor_xy": "Floor X-Y axis (2-axis rail)"`, `"mobile_lift": "Mobile base with lift"`).
  - `WHEN = ("fixed", "station", "motion")` with labels "Fixed for the job", "Per station", "During motion".
  - `Dof` (frozen pydantic): `name: str` (`x`, `y`, `yaw`, `lift`, `z`), `label: str`, `kind: Literal["linear","rotary"]`, `lo: float`, `hi: float` (m or deg), `when: str`, `editable_when: bool`.
  - `SystemSettings` (pydantic): `kind: str = "static"`, `drive: Literal["omni","diff"] = "omni"`, `lift: Literal["integrated","separate"] = "separate"`, `z_range: tuple[float,float] | None = None` (pedestal / gantry / rail height range, m; None = the current height only), `when: dict[str, str] = {}` (overrides of the default per DOF).
  - `make_base(kind: str, travel_x=(lo,hi), travel_y=(lo,hi), height: float | None = None, lift=(0, 1.0)) -> Base` (v1 `scripts/make_examples.py` shapes; `static` → `Base()`; `pedestal` → static base with one riser cylinder body of `height`).
  - `infer_settings(base: Base) -> SystemSettings`.
  - `dof_list(base: Base, s: SystemSettings) -> list[Dof]` (mobile: x, y, yaw (+ lift); rail: x; floor_xy / gantry: x, y; pedestal: z (fixed, range `z_range`); every system with a riser height may add z).
  - `set_range(base: Base, s: SystemSettings, name: str, lo: float, hi: float) -> tuple[Base, SystemSettings]` (`ValueError` for lo > hi or NaN; `z` writes `z_range`, `yaw` in deg, others into `base.joints`).
  - `set_when(s, name, when) -> SystemSettings` (`ValueError` if that DOF's when is not editable: mobile x/y/yaw are always per station).
  - `Document.get("system")` (stored, else `infer_settings(project.base)`); `Document.set("system", s)`; saved in `rso2.json` as `"system"`.
- [ ] **Step 1: Write `tests/test_system.py`**: for rail / floor_xy / gantry / mobile / mobile_lift, `make_base` with the example's travel ranges equals the example's `carrier`, `joints`, `T_mount` (rail_long_part, floor_xy_rails, gantry_overhead, mobile_amr (y range differs: pass it), mobile_lift); `dof_list` names per system; mobile DOFs never include z; `mobile_lift` with `lift="integrated"` → lift when "motion", `"separate"` → "station"; pedestal z DOF is "fixed" with `z_range`; `set_range` lo > hi raises and returns nothing changed; `infer_settings` of every example gives its kind; save / reopen keeps `system`.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 doc: robot systems as DOF lists`.

### Task 2: Mounting and snapping

**Files:**
- Create: `core/snap.py`, `doc/mounting.py`, `tests/test_snap.py`, `tests/step_fixture.py` (from v1)

**Interfaces:**
- Produces:
  - `core.snap.snap(T_world_item, T_world_src, T_world_dst, flip: bool = False) -> np.ndarray` (new `T_world_item` so the frame `src`, rigidly attached to the item, lands on `dst`; `flip` turns src 180 deg about its x first, a CAD mate face-to-face).
  - `core.snap.face_frames(mesh, face_of) -> list[tuple[str, np.ndarray]]` (one frame per B-rep face: area-weighted centre, mean normal as z; name `"face <k>"`).
  - `doc.mounting.MOUNTS = ("floor", "wall", "ceiling", "angled", "pedestal", "axis")` + `LABELS`; `robot_pose(mount, xyz, yaw_deg=0, angle_deg=0, height=0.7) -> Pose` (floor: z up; wall: base z along +x of the wall plane rotated by yaw; ceiling: rpy (pi, 0, yaw); angled: tilted by angle about the base y; pedestal: floor pose raised by height).
  - `doc.mounting.tool_on_datum(ee: EndEffector, datum_T_head: np.ndarray, flip: bool) -> EndEffector` (`T_flange_mount` so the datum lands on the flange: `inv(T_head_datum)` with the optional flip, as v1 `ui/tool_mesh_ui.apply_mount`).
- [ ] **Step 1: Write `tests/test_snap.py`**: `snap` moves a box so a corner frame lands on a target; flip gives `det = +1` and opposite z; `face_frames` of `spar.step` gives one frame per face with the top face's z ≈ +z; `robot_pose("ceiling", ...)` has z axis −z; `tool_on_datum` on the v1 probe STEP (`tests/step_fixture.probe_step`, datum `CSYS_FLANGE`, flip) puts the plate bottom on the flange: `T_flange_mount` origin (0, 0, 0.01), z +z (v1 `test_gui_mesh_tool_with_datums` values).
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 core: snap to datum, mounting poses`.

### Task 3: Setup panel

**Files:**
- Create: `app/setup_panel.py`, `tests/test_setup_panel.py`
- Modify: `app/main_window.py` (Setup dock, tabbed with Properties / Targets; Layout toolbar), `app/viewport.py` (draw stay-outs as boxes; `set_joints(q)`, `set_axis(values)` view state)

**Interfaces:**
- Consumes: Tasks 1-2, `core.robot.list_robots`, `core.tool.list_tools`, `load_tool`, `core.tool_import.import_mesh_tool`, `load_datums`, `mesh_tool_ee`.
- Produces: `SetupPanel(window)` with `robot` combo (registry), `mount` combo + height / angle, `system` combo, DOF table (`dof_table`: rows of name, min, max, when), `drive` and `lift` combos, `tool` combo (library) + *Import tool (STEP / STL)...* + *Snap to flange by datum* (datum combo, flip), stay-outs list with *Add box* / *Delete*. Methods used by tests: `set_robot(name)`, `set_mount(kind)`, `set_system(kind)`, `set_dof_range(name, lo, hi) -> bool`, `set_tool(name)`, `import_tool(path) -> bool`, `snap_tool(datum, flip) -> bool`, `add_stayout() -> int`. Every call is one undo step; errors go to `window.say` and change nothing.
- [ ] **Step 1: Write `tests/test_setup_panel.py`** (gui, the phase 'done when'): new document → `set_robot("ur20")`, `set_system("rail")`, `set_dof_range("x", -2, 2)`, `set_tool("orbital_sander")` → project validates, the viewport has robot, tool and axis actors, the base is a movable rail with x (-2, 2); one undo per step back to empty; `set_system("gantry")` and `("mobile")` give the example kinds; `set_dof_range("x", 3, 1)` returns False and nothing changes; `import_tool(probe.step)` + `snap_tool("CSYS_FLANGE", True)` → `T_flange_mount` origin (0, 0, 0.01); `add_stayout()` adds a box drawn in the viewport.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 app: setup panel (robot, mount, system DOFs, tool, snap, stay-outs)`.

### Task 4: Jog

**Files:**
- Create: `app/jog_panel.py`, `tests/test_jog_panel.py`
- Modify: `app/main_window.py` (Jog dock), `app/viewport.py`

**Interfaces:**
- Consumes: `core.jog.jog_pose`, `nearest_ik`, `Carrier.T_world_base(values)`, `Viewport.set_joints`, `set_axis`.
- Produces: `JogPanel(window)`: frame combo (`Joint`, `World`, `Robot base`, `Tool`), a row per joint / axis with − / + buttons and steps (mm / deg), carrier sliders per DOF; `jog(k: int, sign: int) -> bool`; `set_axis_value(name, v)`; `q` (rad), `axis` (dict); `set_home()` (one undo step writing `robot.home_deg`); *Home* resets to the saved home. A refused step says why.
- [ ] **Step 1: Write `tests/test_jog_panel.py`** (gui): rail example: Joint frame `jog(0, +1)` with step 10 deg changes q[0] by 10 deg; World frame `jog(2, +1)` (z) moves the TCP up by the step (FK check, 1e-6) with joints from IK; `set_axis_value("s", 1.0)` moves the drawn base to x = 1 along the rail; `set_home()` writes `home_deg` and undo restores; a 5 m World x step is refused and q unchanged.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass; screenshot of the gantry example with the jog panel.
- [ ] **Step 5: Commit** `v2 app: jog panel (joints, TCP, external axis, set home)`; update `docs/STATUS.md`.
