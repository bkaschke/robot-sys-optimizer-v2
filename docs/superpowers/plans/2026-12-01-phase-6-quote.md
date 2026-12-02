# Phase 6: Quote Workspace and PDF Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A beginner goes from a STEP (or an example) to a PDF report in five guided steps: Part, Surfaces (with a process preset), Equipment, Run, Report; each step says when it is done and what is missing.

**Architecture:** `doc/report.py` assembles v1's `core.report.ReportInput` from a document and a plan (what v1's `ui/export_ui.py` did) and prints it with v1's `html_to_pdf` (Edge headless, offline). `doc/quote.py` is the step logic (pure). `app/quote_panel.py` is the step panel shown in the Quote workspace, driving the existing panels (pick tools, targets, setup, plan).

**Tech Stack:** v1 `core.report`, `core.export`, `core.process`; PySide6.

**Spec:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` (7.2, phase 6 row of section 10).

## Global Constraints

- `doc/` never imports Qt. The PDF is printed offline (Edge headless); without Edge the HTML report is still written and the user is told.
- Each step's state is a sentence a beginner understands ("Click a face of the part to choose where to work.").
- Commits local, no `Co-Authored-By` trailer.

## Review Focus

1. **Steps out of order**: pressing Run or Report before the earlier steps are done says which step is missing and does nothing else.
2. **Report without point results** (plans loaded from a project): the report is still written, with a note to re-run for the point table.
3. **No Edge**: the HTML report is written and the message says the PDF needs Edge.
4. **Process preset on a frozen (v1) group**: tolerances change, points stay.
5. **Report folder**: written next to the project (`reports/`), or a folder the user picks for an unsaved project; never inside the repo's examples.

---

### Task 1: Report from a document

**Files:** Create `doc/report.py`, `tests/test_report.py`

**Interfaces:**
- Produces: `report_input(doc, sol, results: dict | None, images=()) -> core.report.ReportInput`; `export_report(doc, sol, results, out_dir: Path, png: bytes | None = None) -> tuple[Path, Path | None, str]` (html, pdf or None, message).
- [ ] **Step 1: Write `tests/test_report.py`**: quick plan of `rail_long_part` → `export_report` to tmp: html exists and names the robot (ur20) and the tool, has one table row per target; with `results=None` the html carries the re-run note; pdf exists when Edge is installed (else None and the message names Edge).
- [ ] **Step 2: Run** → fail. **Step 3: Implement** (port of `ui/export_ui.export_report` / `export_pdf`). **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 doc: report from a document (HTML + PDF)`.

### Task 2: Quote steps and process presets

**Files:** Create `doc/quote.py`, `tests/test_quote.py`

**Interfaces:**
- Produces: `STEPS = ("part", "surfaces", "equipment", "run", "report")` with `LABELS`; `StepState(step, done: bool, missing: str)`; `steps(doc, reported: bool = False) -> list[StepState]`; `first_missing(doc) -> StepState | None`; `PROCESSES = ("sanding", "scanning", "grinding")`; `SPACING_MM = {"sanding": 50, "scanning": 100, "grinding": 25}`; `apply_process(targets, group, process) -> Targets` (group tolerances from `core.process.PRESETS`).
- [ ] **Step 1: Write `tests/test_quote.py`**: a new document's first missing step is `part` with a sentence; the rail example has part, surfaces, equipment done and `run` missing until it has results; `apply_process` on the rail example's frozen group sets tilt 10 (sanding) and keeps the points.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass.
- [ ] **Step 5: Commit** `v2 doc: quote steps, process presets`.

### Task 3: Quote panel

**Files:** Create `app/quote_panel.py`, `tests/test_quote_panel.py`; Modify `app/main_window.py` (Quote dock shown with the Quote workspace)

**Interfaces:**
- Produces: `QuotePanel(window)`: one row per step (tick or the missing sentence, and its action: *Open part...*, *Pick faces* (Face mode) + process combo + *Make targets*, robot + system combos, *Run quick plan*, *Export PDF...*); `refresh()`; `make_targets(process) -> bool`; `run() -> bool` (blocking quick plan); `export(out_dir) -> Path | None`.
- [ ] **Step 1: Write `tests/test_quote_panel.py`** (gui, the phase 'done when'): (a) rail example: `run()` then `export(tmp)` writes the report; all five steps done; (b) STEP: new document, import `spar.step`, Face-click the top face, `make_targets("sanding")` → step `surfaces` done with group tolerances tilt 10; `run()` before choosing a robot returns False and the hint names the Equipment step.
- [ ] **Step 2: Run** → fail. **Step 3: Implement.** **Step 4: Run** → pass; screenshot.
- [ ] **Step 5: Commit** `v2 app: quote workspace (guided steps to a PDF)`; update `docs/STATUS.md`.
