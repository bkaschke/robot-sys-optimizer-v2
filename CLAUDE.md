# robot-sys-optimizer v2 — Claude Code guide

Qt desktop rebuild of the robot cell / end-effector optimizer (v1: `../robot-sys-optimizer`, tag
`v1-final`, Viser browser app). It answers: where should the robot base / external axis stand, how
long must the tool be, which robot fits; every answer proven point by point.

**Design:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` (the authority). **Plans:**
`docs/superpowers/plans/` (one per phase group). **Progress:** `docs/STATUS.md` (update at the end
of every task). v1's `docs/HISTORY.md` explains how each carried-over `core/` / `opt/` module was
built: read the section of the area you change.

## Layers (each imports only the ones below)

| Layer | What | Rule |
|---|---|---|
| `kernel/` | C++ extension `rso_kernel` (nanobind, scikit-build-core, MSVC 2022) | kept only if >= 1.5x faster end to end; Python stays the reference |
| `core/` | math from v1 (schema, robot + IK, tool, carrier, collision, targets, patterns, paths, exports) | never imports Qt / pyvista / vtk / viser / `app` |
| `opt/` | optimizers from v1 | same |
| `doc/` | project document: items, dependency graph, commands (undo), file I/O | same |
| `app/` | Qt GUI (PySide6 + pyvistaqt / VTK) | the only layer with Qt |

`tests/test_layers.py` enforces the import rules.

## Environment

- Windows 10, Git Bash or PowerShell. Miniforge at `C:\Users\Ben\miniforge3` (not on PATH).
- Conda env **`rso2`** (clone of v1 `rso` + PySide6, pyvista, pyvistaqt, nanobind,
  scikit-build-core, cmake, opencv): `PY=/c/Users/Ben/miniforge3/envs/rso2/python.exe`.
- **BLAS must be OpenBLAS** (MKL crashes this PC on any matmul); `tests/test_env.py` checks it.
- Kernel build: `$PY -m pip install --no-build-isolation -e kernel` (MSVC 2022 is installed).

## Conventions (unchanged from v1)

- Internally **metres and radians**; the GUI shows mm and degrees and converts at the boundary.
- `world` z up; `T_a_b` = pose of frame b in frame a; target z = outward normal; a target is reached
  when origins coincide and `tcp.z = -target.z` within the group's tolerances.
- Robot-agnostic: robots from `assets/robots/<name>/`; IK only via `core/ik` (`solve`, `solve_batch`,
  ...); no payload / torque checks.
- Files under ~500 lines is a preference, never a reason to split working code badly.
- Tests never write to the user's workspace (`tests/conftest.py` sets `RSO_WORKSPACE`). Memory is
  tight: run the suite in batches of a few files.
- Heredocs mangle quotes / non-ASCII in Git Bash: write patch scripts to a file and run them with
  `$PY -I script.py`. Never round-trip files through PowerShell Get-Content / Set-Content.
- Commits: local, one per task, **no `Co-Authored-By` trailer**; push / release only when the user
  asks.

## Commands

```
PY=/c/Users/Ben/miniforge3/envs/rso2/python.exe
RUFF=/c/Users/Ben/miniforge3/envs/rso2/Library/bin/ruff.exe
$PY -m pytest tests/test_env.py -q
$PY -m pytest tests -q -m "not slow"        # in batches if memory runs out
$RUFF check . && $RUFF format --check .
$PY scripts/make_mandrels.py                 # regenerate assets/parts/mandrels
```

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. When the answer is under a Markdown heading, `graphify section "<heading>"` prints that section's text, so the .md need not be opened. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- A committed graphify-out/graph.json is rewritten whole on every build, so a large diff to it in a pull request is expected. Do not flag it as churn or suggest skipping the graph rebuild or its hooks.
