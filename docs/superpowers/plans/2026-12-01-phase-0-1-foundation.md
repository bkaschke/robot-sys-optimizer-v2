# Phase 0-1: Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new repo `robot-sys-optimizer-v2` with its own conda env, v1's math (`core/`, `opt/`) and its viser-free tests passing, a C++ extension module that links Pinocchio and Coal, v1 speed baselines, and four generated aerospace layup mandrels (STEP + STL).

**Architecture:** Python 3.12 packages at the repo root (`core/`, `opt/`, later `doc/`, `app/`), a separate C++ package `kernel/` (nanobind + scikit-build-core + MSVC) installed editable into the env. `core/` and `opt/` come from v1 at tag `v1-final` unchanged except the dropped features.

**Tech Stack:** conda env `rso2` (clone of v1 `rso` + PySide6, pyvista, pyvistaqt, nanobind, scikit-build-core, cmake, opencv), Pinocchio / Coal / Eigen C++ from conda-forge, CadQuery 2.8 (OCP), pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` (phases 0 and 1, sections 4, 6.1, 6.6, 6.7, 8, 9, 10).

## Global Constraints

- Windows 10; Git Bash or PowerShell; Miniforge at `C:\Users\Ben\miniforge3` (not on PATH).
- Python 3.12; BLAS **must be OpenBLAS** (`libblas=*=*openblas`); MKL crashes this PC on any matmul.
- Internally SI (m, rad); `T_a_b` = pose of b in a; z up.
- `core/`, `opt/`, `doc/` never import Qt (PySide6), pyvista or viser (test enforced).
- Robot-agnostic: no hard-coded robot; IK only through `core/ik` solver interface.
- Commits local, no `Co-Authored-By` trailer, no push.
- Tests never write to a user workspace (`RSO_WORKSPACE` set to a temp dir in `tests/conftest.py`).
- Dropped in phase 1 (spec section 8): `opt/approach_cones.py` (and its uses), the URSim check script, the fence suggestion.
- Memory is tight: run tests in batches of a few files when the suite grows.

## Review Focus

1. **Kernel import in a fresh process**: `import rso_kernel` must work without the conda `Library\bin` on PATH being set by an activated shell (Python 3.8+ ignores PATH for DLLs): add `os.add_dll_directory` in the package `__init__`. Test runs the import in a subprocess of the env's python.
2. **Mandrel units**: STEP files in millimetres (CAD convention), STL files in metres with v1's unit guess (`core.mesh_units`) giving "m" for them; a test loads each STL through `core.mesh_units` and checks the guess.
3. **OpenBLAS kept after adding packages**: `numpy.show_config()` / `threadpoolctl` reports openblas in `rso2`; a matmul runs.
4. **Copied tests that touched v1 `ui/`**: none may import `ui`; `tests/test_layers.py` fails on any `ui` / Qt / viser import in `core`, `opt`.
5. **v1 untouched**: the baseline run uses a temp workspace and v1 at `v1-final`; v1's working tree stays clean apart from `docs/perf_history.csv` rows, which are not committed there.

---

### Task 1: Repo scaffold and environment `rso2`

**Files:**
- Create: `CLAUDE.md`, `README.md`, `.gitignore`, `.gitattributes`, `pyproject.toml`, `environment.yml`, `tests/__init__.py`, `tests/conftest.py`, `tests/test_env.py`, `docs/STATUS.md`

**Interfaces:**
- Produces: env `rso2` at `C:\Users\Ben\miniforge3\envs\rso2` (python `…\envs\rso2\python.exe`); pytest config in `pyproject.toml` (`testpaths = ["tests"]`, marker `slow`); ruff config (line length 110, select E,F,I,UP,B).

- [ ] **Step 1: Create the env** — `conda create -n rso2 --clone rso -y`, then `conda install -n rso2 -c conda-forge pyside6 pyvista pyvistaqt nanobind scikit-build-core cmake opencv "libblas=*=*openblas" -y`. Write `environment.yml` (name rso2: v1's list + these).
- [ ] **Step 2: Write `tests/test_env.py`**

```python
def test_qt_vtk_import():
    import PySide6, pyvista, pyvistaqt, vtk  # noqa
def test_openblas():
    import numpy as np, threadpoolctl
    libs = {i["internal_api"] for i in threadpoolctl.threadpool_info()}
    assert "openblas" in libs and "mkl" not in libs
    a = np.random.rand(200, 200); assert (a @ a).shape == (200, 200)
def test_aruco():
    import cv2
    d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    assert cv2.aruco.generateImageMarker(d, 0, 100).shape == (100, 100)
def test_cadquery():
    import cadquery as cq; assert cq.Workplane().box(1, 1, 1).val().isValid()
```

- [ ] **Step 3: Run** `…\envs\rso2\python.exe -m pytest tests/test_env.py -q` → 4 passed.
- [ ] **Step 4: Commit** scaffold + spec + this plan: `git commit -m "v2: repo scaffold, env rso2"`.

### Task 2: Carry over `core/`, `opt/`, assets and the viser-free tests

**Files:**
- Copy from v1 `v1-final`: `core/` (all), `opt/` (all but `approach_cones.py`), `assets/robots`, `assets/tools`, `assets/parts`, `tools/` (tool library YAML), the 29 viser-free tests (28 `pure` + `test_collision_config.py` minus its `ui.jobs` part), `tests/helpers.py`, `tests/step_fixture.py`, `tests/fillet_part.py` if used.
- Create: `tests/test_layers.py`

**Interfaces:**
- Produces: importable `core.*`, `opt.*` exactly as v1 (names unchanged).

- [ ] **Step 1: Copy** with `git -C ../robot-sys-optimizer archive v1-final core opt assets tools tests | tar -x`, then delete the tests that import `ui`/`viser`, `opt/approach_cones.py`, and the references to it (grep `approach_cones` in `core/`/`opt/`; remove the import + call sites, keeping behaviour otherwise).
- [ ] **Step 2: Write `tests/test_layers.py`**: parse every `core/*.py`, `core/**/*.py`, `opt/*.py` with `ast`; assert no import starts with `ui`, `app`, `PySide6`, `pyvista`, `pyvistaqt`, `viser`, `vtk`.
- [ ] **Step 3: Run** the carried tests in batches of 5 files → all pass (slow-marked included once).
- [ ] **Step 4: Commit** `git commit -m "v2: carry v1 core/opt/assets and viser-free tests (v1-final)"`.

### Task 3: C++ kernel spike `rso_kernel`

**Files:**
- Create: `kernel/pyproject.toml`, `kernel/CMakeLists.txt`, `kernel/src/module.cpp`, `kernel/rso_kernel/__init__.py`, `tests/test_kernel.py`

**Interfaces:**
- Produces (Python): `rso_kernel.version() -> str`; `rso_kernel.frame_position(urdf: str, frame: str, q: list[float]) -> list[float]` (Pinocchio C++ FK, world position of `frame`); `rso_kernel.box_distance(size_a, T_a, size_b, T_b) -> float` (Coal C++, boxes of full sizes `size_*` at 4x4 poses given as 16 floats row-major).

- [ ] **Step 1: Write `tests/test_kernel.py`**
  - `test_import_fresh_process`: `subprocess.run([sys.executable, "-c", "import rso_kernel; print(rso_kernel.version())"])` returns 0.
  - `test_fk_matches_python`: UR20 URDF from `assets/robots/ur20`, `q = [0.1, -1.2, 1.0, -0.5, 0.3, 0.2]`, frame `tool0`: kernel position equals `pinocchio` Python `oMf` translation within 1e-9.
  - `test_box_distance`: unit boxes 3 m apart along x (centres) → 2.0 within 1e-9; overlapping → <= 0.
- [ ] **Step 2: Run** → fails (no module).
- [ ] **Step 3: Implement** nanobind module; CMake finds `pinocchio`, `coal`, `Eigen3` via `CMAKE_PREFIX_PATH=%CONDA_PREFIX%\Library`; build with `pip install --no-build-isolation -v -e kernel` from the rso2 env (MSVC 2022 generator). `__init__.py` calls `os.add_dll_directory(sys.prefix + r"\Library\bin")` before importing the extension.
- [ ] **Step 4: Run** → 3 passed.
- [ ] **Step 5: Commit** `git commit -m "v2: rso_kernel spike (nanobind, Pinocchio + Coal C++)"`.

### Task 4: v1 baselines

**Files:**
- Create: `bench/baseline_v1.csv`, `bench/README.md` (how it was made; one paragraph)

- [ ] **Step 1: Run in v1** at `v1-final`: `…\envs\rso\python.exe scripts/profile_plan.py --record --all` (temp workspace, ~7 min).
- [ ] **Step 2: Copy** the new rows of v1 `docs/perf_history.csv` to `bench/baseline_v1.csv` with header `date,version,example,seconds,results,best_cost`; then `git -C ../robot-sys-optimizer checkout -- docs/perf_history.csv`.
- [ ] **Step 3: Commit** `git commit -m "v2: v1 speed baselines (v1-final)"`.

### Task 5: Aerospace layup mandrels

**Files:**
- Create: `core/mandrels.py`, `scripts/make_mandrels.py`, `assets/parts/mandrels/{wing_skin,fuselage_panel,spar,nacelle}.{step,stl}`, `tests/test_mandrels.py`

**Interfaces:**
- Produces: `core.mandrels.BUILDERS: dict[str, Callable[[], cadquery.Workplane]]` (keys `wing_skin`, `fuselage_panel`, `spar`, `nacelle`; geometry in **mm**, z up, base on z = 0); `core.mandrels.export_all(out_dir: Path) -> list[Path]` (STEP in mm, STL in m, tolerance 1 mm linear / 0.2 rad angular).
- Sizes (spec 10): wing skin ~8000 x 2500 mm cambered / slightly twisted tool surface on a box base with a trim border; fuselage panel R ~2000 mm, ~6000 mm long, ~120 deg arc on a frame; spar tapered C ~10000 mm (web 400 -> 200 mm, flanges ~120 mm); nacelle lofted half shell ~2500 mm diameter, ~3000 mm long.

- [ ] **Step 1: Write `tests/test_mandrels.py`**
  - `test_bounds[name]`: each builder's bounding box (mm) within the ranges: wing x 7500-8500, y 2300-2800; fuselage length 5500-6500; spar length 9500-10500; nacelle length 2700-3300, width 2300-2700; all z-min = 0 within 1 mm.
  - `test_step_has_faces`: exported STEP re-imported with `cadquery.importers.importStep` has >= 6 faces and is valid.
  - `test_stl_units`: STL loaded by trimesh has extents in metres (max extent < 11) and `core.mesh_units` guesses "m".
  - `test_targets_on_top`: `core.surface_grid.surface_grid` on the up-facing faces of the wing STL (normal z > 0.7) with 200 mm spacing gives > 100 points.
- [ ] **Step 2: Run** → fails.
- [ ] **Step 3: Implement** builders with CadQuery (`Workplane.spline` / `loft` / `revolve` / `extrude`), `export_all`; `scripts/make_mandrels.py` calls `export_all(ROOT/"assets/parts/mandrels")`.
- [ ] **Step 4: Run** `scripts/make_mandrels.py`, then the tests → pass.
- [ ] **Step 5: Commit** `git commit -m "v2: aerospace layup mandrels (STEP mm + STL m)"`; update `docs/STATUS.md` (phase 0-1 done, numbers).
