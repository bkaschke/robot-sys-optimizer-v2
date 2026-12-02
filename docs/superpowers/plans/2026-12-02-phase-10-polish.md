# Phase 10: Polish and Portable Zip Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Graphics settings with individual switches and a frame-rate readout; example projects for the four mandrels; a start page and a "first quote" walkthrough; the user guide inside the app; a portable zip that runs from a folder with no conda.

**Architecture:** `app/graphics.py` gains `transparency` (depth peeling) and a settings dialog (`app/graphics_dialog.py`) with `Viewport.measure_fps()`. `scripts/make_examples.py` makes `examples/mandrel_*` with `doc.study.make_run_doc` from the STEP mandrels (small, B-rep faces). `app/start_page.py` (a dialog listing examples, recent folder, New / Open) and `app/walkthrough.py` (highlights the Quote panel control of `doc.quote.first_missing`). `docs/USER_GUIDE.md` is shown in a Help dock (`QTextBrowser.setMarkdown`). `scripts/make_portable.py` is v1's packer for v2 (`run.bat` uses `env\python.exe` when present).

**Tech Stack:** PySide6, pyvista, conda-pack.

**Spec:** `docs/superpowers/specs/2026-12-01-qt-v2-design.md` (6.4 graphics, 6.8 packaging, 7.2 start page, 7.4 learning aids, 10 phase 10 row, mandrel examples).

## Global Constraints

- Settings are per user (QSettings), not per project. The guide needs no web server.
- The zip holds committed files only (`git archive HEAD`) plus the env; no compiler on the target.
- Commits local, no `Co-Authored-By` trailer.

## Review Focus

1. **Start page with no examples folder** (portable copy moved): the page still offers New / Open.
2. **Walkthrough on a finished quote**: says the quote is complete, highlights nothing.
3. **Graphics dialog Cancel** restores the previous settings.
4. **Example projects open read-only** (Save makes a copy), as the other examples.
5. **Portable start on a folder with spaces in its path.**

---

### Task 1: Graphics settings dialog

**Files:** Modify `app/graphics.py`, `app/viewport.py`, `app/main_window.py`; Create `app/graphics_dialog.py`, `tests/test_graphics_dialog.py`
- Produces: `GraphicsSettings.transparency: bool` (depth peeling); `Viewport.measure_fps(frames=10) -> float`; `GraphicsDialog(window)` with preset combo + switches (anti-aliasing none / FXAA / MSAA, ambient occlusion, shadows, feature edges, transparency quality, simplified display while moving), *Measure frame rate*, OK / Cancel; View ▸ Graphics ▸ *Settings...*. Changing a switch makes the preset "Custom"; OK saves, Cancel restores.
- [ ] Test: set Quality then Cancel → previous settings; switch a box → "Custom" saved and loaded back; `measure_fps() > 0`. Implement; commit `v2 app: graphics settings dialog`.

### Task 2: Mandrel example projects

**Files:** Create `scripts/make_examples.py`, `examples/mandrel_{wing_skin,fuselage_panel,spar,nacelle}/`, `tests/test_examples.py`
- Produces: wing skin on a gantry, fuselage panel on a gantry, spar on a rail, nacelle on a mobile base; sanding targets on upward faces (STEP parts, 400 mm grid), saved with `save_project`.
- [ ] Test: every `examples/mandrel_*` opens, its part is a STEP file inside the project, it has targets and the planned axis type; (slow) the spar example plans with *Quick* and reaches every target. Implement; commit `v2 examples: mandrel projects`.

### Task 3: Start page and first-quote walkthrough

**Files:** Create `app/start_page.py`, `app/walkthrough.py`, `tests/test_start_page.py`; Modify `app/main_window.py`, `app/__main__.py`, `app/quote_panel.py`
- Produces: `StartPage(window)` (QDialog): examples with one-line descriptions (`examples/<name>/README.txt` first line or the folder name), *New project*, *Open project...*, *Show at start* (QSettings `start/show`); shown by `python -m app` without a folder and from Help ▸ *Start page*. `Walkthrough(window)`: Help ▸ *First quote walkthrough* (checkable); on each document change raises the Quote dock and highlights (`setStyleSheet` border) the control of `first_missing` (`QuotePanel.step_widget(name)`), text in the status hint; done → "Quote complete" and no highlight.
- [ ] Test: start page lists examples and opens one; with the examples folder missing only New / Open; walkthrough on an empty project highlights the part button, after loading the rail example highlights Run, after a result highlights the report; turning it off clears the highlight. Implement; commit `v2 app: start page and walkthrough`.

### Task 4: User guide in the app

**Files:** Create `docs/USER_GUIDE.md`, `tests/test_guide.py`; Modify `app/main_window.py`
- Produces: Help ▸ *User guide* (F1) opens a "Guide" dock (`QTextBrowser`, markdown, internal anchors work); guide sections: Start, Quote, Layout, Paths & Programs, Builder, Studies, Real cell, Graphics, Files, Troubleshooting.
- [ ] Test: F1 action shows the dock, its text contains every section title; every workspace name in `WORKSPACES` appears in the guide. Implement; commit `v2 app: user guide`.

### Task 5: Portable zip

**Files:** Create `scripts/make_portable.py`, `tests/test_portable.py`; Modify `run.bat`
- Produces: `make_portable.py [--out dist]`: `git archive HEAD` + conda-pack of rso2 (development files left out, v1's `runtime_only`) + `Start Robot System Optimizer.bat`; `run.bat` uses `env\python.exe` (running `conda-unpack` once) when present.
- [ ] Test: `runtime_only` keeps run-time files and drops headers / pytest / ruff; the start .bat quotes paths. Build the zip, unzip it into a folder with a space in its name, run `env\Scripts\conda-unpack.exe` and `env\python.exe -m app --smoke` (opens each example offscreen, exits 0). Record size and times in `docs/STATUS.md`. Commit `v2: portable zip`.
