# GitHub issues #1–#14 — plan (for review before any code)

Branch `issues-round-1` (from main 2e4cc65). One local commit per task, no Co-Authored-By trailer,
no push or release until asked. Each task: a failing test first, then the fix, then the per-file suite.
Phases end with the full suite and a merge into main once you approve.

What I found in the code is under each issue. **Q** marks a question for you; the plan assumes the
answer in *italics* until you say otherwise.

---

## Phase A — bugs (planner, settings, crash)

### A1. #12 Max stations resets to 4
Found: the Plan panel's *Max stations* box is never saved to the project. Every refresh (changing
costs, switching tabs, undo) reloads it from the project's stored value (4).
Fix: an edit saves it (one undo step), so it stays. Test: set 14, change a cost, refresh → still 14.

### A2. #14 Targets out of reach at one end of the wing skin (mobile and gantry)
Found: the mobile base has a hidden travel box of ±4 m. The planner's search space is that box, so
stops are refused beyond it. The wing skin is longer than that. The gantry planner is likewise held
to its X/Y travel.
Fix (mobile): the planner's area follows the part: part outline + robot reach + the largest
standoff, on every side, recomputed when the part, robot or tool changes. The ±4 m box only limits
jogging (and that goes away too, see #4).
Fix (gantry): **Q1** below.
Test: mobile_lift on the wing skin mandrel, targets at both ends → every target reached (headless).

### A3. #9 Crash in the station planner (wing skin, mobile lift, sander, 100 mm grid, 14 stations)
Found: the app keeps no crash log, so a crash on the offline PC leaves nothing to read.
1. Add a crash log: Python errors and hard crashes (faulthandler) are written to
   `logs/crash-<date>.txt` next to the project files. The window shows "the app hit an error; the
   log is at ..." when it can carry on.
2. Reproduce your exact setup here headless and in the GUI. Fix the cause and add a test with that
   setup (marked slow).
**Q2** below asks which optimizer was selected.

### A4. #6 Moving the part / new targets should clear plans
Found: plans are marked *out of date* (greyed) but kept.
Fix: when the part pose, the part itself, the targets, the robot, the tool or the system changes,
plans and built paths are cleared. This is part of the same undo step, so Ctrl+Z brings them
back. The status bar says "Plans cleared: the part moved". Study results are not touched.

### A5. #2 View cube distorts the screen on hover (offline PC only)
Found: the cube is drawn on a second render layer that is re-rendered on every mouse move. I can't
reproduce it here (different GPU: RX 480 on the offline PC).
Fix: draw the cube in its own small viewport without the layered render, and re-render only when
the hover region changes. Add a Graphics setting *Simple view cube* (no hover light-up) as a
fallback. **Q3** below.

---

## Phase B — model tree and view

### B1. #7 Hide paths from the model tree
A *Paths* row with a tick box (and Show/Hide in its right-click menu) once paths are built. The
choice is saved with the view settings.

### B2. #10 Delete the part
Right-click *Part* ▸ **Delete part...** (confirmation; one undo step). It removes the part and
everything that depends on it: target groups, plans, paths, coverage and the process map. The
robot, tool, system and stay-outs stay. File ▸ *Import part* can then load a new one. The Delete
key does the same when the part row is selected.

### B3. #11 Part gizmo stays visible
Right-click on the part / a stay-out zone ▸ **Show move handle / Hide move handle**. The handle
is also hidden when the selection moves to another row, a plan runs, or Esc is pressed.

### B4. #13 Colour key too large
Compact key: smaller text, swatches in one or two columns. A **–** button collapses it to a
one-line title and **+** opens it. It can sit at any view corner (right-click on the key ▸
*Move to corner*). Its size and state are saved per user.

---

## Phase C — parts and targets

### C1. #1 Part units / scale
Found: the project already stores the part's units (m, mm, in) but the window never asks; STEP is
always read as mm.
- Import part asks *Units: mm / m / in / custom scale*, with the part's size shown in each, so a
  wrong choice is obvious ("2.4 m × 0.9 m").
- Right-click *Part* ▸ **Units / scale...** and Properties ▸ Part have the same choice. Changing
  it is one undo step and clears plans (A4).

### C2. #3 Targets: list, select, view and delete
- **Model tree**: each target group expands into its points ("P12"), only once targets exist.
  Large groups load in pages of 200 so the tree stays fast.
- **Click a point** in the tree → that target lights up in the view (and the view can centre on
  it). Click a target in the view → its row is selected.
- **Properties** of a point: x, y, z (mm) and rx, ry, rz (deg) in the *part* coordinate system,
  plus its normal and group. Values can be copied.
- **Select to delete**, with the Targets panel *Select* tool:
  - click a point;
  - Ctrl+click to add/remove;
  - **lasso**: drag a loop on the screen;
  - **brush**: paint over points.
- **Delete** (key or button) removes the selected points, one undo step. A deleted point stays
  deleted when the group is regenerated, like today's *Delete points* tool.
- **Q4** below asks about the lasso.

---

## Phase D — mobile robot

### D1. #4 Unlimited jogging, arrows and joystick
- The X/Y jog limits go away for mobile bases.
- Arrow buttons (↑ ↓ ← → and turn ⟲ ⟳) move the base by a step you set (10/50/100/500 mm,
  1/5/15°). Holding a button repeats. Moves are in the base's own frame (forward = the base's
  front) or the world frame (switch).
- A **joystick pad**: drag the dot away from the centre to drive (speed grows with distance);
  release to stop. A second small slider turns the base.
- The X/Y sliders become number fields with no limits.

### D2. #5 Mobile operation side and standoff range
Found: the planner already supports this (the robot side facing the part, the part sides it may
work from, a standoff range measured base outline → part outline; stops follow the part's edge,
parallel to it). The v2 window never offers it.
Setup ▸ System (mobile) gets:
- **Robot side facing the part**: front / back / left / right (one or several).
- **Part sides to work from**: +x / −x / +y / −y of the part (all by default).
- **Standoff range**: min … max mm (base outline to part outline).
- The allowed band is drawn on the floor around the part.
The planner keeps the chosen side parallel to the part edge at each stop.

---

## Phase E — tool connector (collision geometry)

### E1. #8 Connector between flange and tool head
Found: the sample tools already have a connector (sander: bent tube, 0.05–0.6 m long, bend up to
45°). Collision checks and the tool optimizer use it. But the v2 window never **draws** it, and
it is only editable in Advanced mode. So it looks missing.
1. Draw the connector (tube at its radius) in the view, red in a collision like the rest.
2. Setup ▸ End effector ▸ **Connector**, always visible:
   - shape: straight / bent / two bends / free spline;
   - nominal values with min/max ranges for length, bend, twist (roll) and offset;
   - tube radius;
   - a *Collision geometry* tick.
3. 3D handles on the connector end (drag to extend, bend or twist). Each drag is one undo step and
   stays inside the ranges.
4. The generative tool optimizer already varies these values. The view shows the optimized shape
   and *Use this shape* keeps it.
5. Both sample tools (sander and scanner) get a connector with sensible ranges.
**Q5** below.

---

## Order and checkpoints
A (bugs) → B (tree/view) → C (parts/targets) → D (mobile) → E (connector).
Full suite after each phase. I stop for you only if a fix would change something you decided
before. You review this plan first.

## Questions (assumed answer in *italics*)
- **Q1 (#14 gantry)**: when the gantry placement optimizer can't cover the part, should it
  *lengthen the gantry's X/Y axes to fit the part* (and report the length needed), or keep your
  axis lengths and only move where the gantry stands?
  Answer: there should be an option to lengthen the gantry or rail. It should be a check box for adaptive length. If turned off it should find the rail/gantry position that reaches the most points to meet the planner requirements. If points are unreachable due to the length of the gantry/rail add feedback to notify the user that they were unreachable due to the length and to try adaptive length.
- **Q2 (#9)**: which optimizer was selected (*Thorough/cost-based*?), and did the window close
  with no message?
  Answer: I believe cost based. No message. 
- **Q3 (#2)**: which graphics preset was the offline PC on? A phone photo of the distortion would
  help. *Assume default preset.*
  Answer: It was just on the standard graphics. I can't provide a phot right now. But it made a bunch of triangular shaped displays coming out from the cube also kind of looked like wedges. 
- **Q4 (#3)**: should lasso/brush select only points facing you (*yes*: not the points on the back
  of the part), or everything inside the loop?
  Answer: yes and it should select the targets and not the surface the targets are on. 
- **Q5 (#8)**: in the Viser version, was the connector a free spline (extend + bend + twist) and
  dragged with handles in 3D? *Assume yes; the sample tools default to the spline shape.*
Answer: Yes, when performing the adaptive tool generator it would automatically adjust the shape of the adaptive spline. A radius was then configurable to set a collision radius that followed the spline. 