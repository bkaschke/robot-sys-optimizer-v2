# Phases 17-21: user review round (2026-12-02)

**Source:** the user's notes of 2026-12-02 and the review written back to them (conversation). User
answers: joint configuration preference **per project**; Quote mode is for **sales / application
engineers**; process map = **pass count / dwell only** (no removal rate), with an editable **spray
plume table** (paint) and **scanner field of view**, visual only; the configuration-order report
was the AMR-with-lift example.

**Measured on mobile_lift (before):** Quick plan = 1 stop in 7 arm configurations (6
reconfigurations); Cost based = 1 stop, 2 configurations (`S-E+W+` -> `S+E-W-`, every axis flips);
no stop or configuration block revisited (the order logic is right; the planner has no
configuration preference). Path build 242-248 s for one stop.

Rules: TDD per task, one commit per task, no `Co-Authored-By`, no push / zip until the user asks.

## Phase 17: fixes

1. **Scrollable panels, tabs on top.** Every dock's panel in a QScrollArea; dock tabs North. Test:
   Setup in Advanced mode at a small window height has a scroll bar, every widget reachable.
2. **Playback without stutter.** Carrier bodies drawn once per playback and moved by matrix (as the
   robot links); the collision checker built with the paths (not on the first red sample). Test:
   go_to on mobile_lift does not re-create axis actors (actor identity kept); timing per frame.
3. **Dark mode default**; **unreached colour** (magenta, by reason in Advanced mode);
   **target size** (View ▸ Graphics settings, scale); **Studies: parts only** (no mandrel button).
4. **Jog speed** slider and step mode (+1 deg / +1 mm per click).
5. **Path build time** on mobile_lift profiled; fix the measured hot spot if it is ours.

## Phase 18: results

6. **Plans in the model tree** (Plans node, one child per plan; overlay children with eye toggles:
   coverage, markers, ghosts, envelope, unreached; right-click Show / Use / Build paths / Delete);
   Show-on-part moves out of the Plan panel. Shown only when a plan exists.
7. **Results dock**: summary (stops, reached, cycle split process / transit / reconfigure /
   settle, configuration changes, worst clearance / manipulability), per stop, per point (sortable;
   select = robot at that pose, point highlighted, arrow keys step), joint plots (angle and speed vs
   limits over the cycle) once paths exist, CSV export.
8. **Colour key** in the view corner, following what is shown.
9. **Quote**: metrics after a plan; new step *Paths (default settings)* between Run and Report;
   cycle time marked estimated / simulated in the quote and PDF.
10. **Play bar** always present with a plan: step back / forward, loop, timeline coloured by stop
    with issue and reconfiguration marks.

## Phase 19: direct manipulation

11. **Gizmo** (from the prototype) on the selected part / stay-out / speed zone; one undo step per
    drag; snapping 10 mm / 5 deg; typed values in Properties.
12. **Properties for every tree item**; right-click **Opacity**, **Show coordinate frame**, **Frame
    size** (world, robot base, flange, TCP, part, user frame per stop). Saved per project (view
    state in rso2.json).
13. **View cube drag to orbit** (click still snaps).

## Phase 20: planning and motion

14. **Joint configuration preference** (per project): shoulder / elbow / wrist each Any /
    Preferred (cost) / Required (rule); used by cost-based, quick, rule-based planners and paths.
    Test: mobile_lift with Required gives one configuration per stop.
15. **Blending in exported programs** (UR blend radius, FANUC CNT, ABB zone; none at approach /
    retract; from point spacing).
16. **Constant surface speed** (process moves at the process speed; only transit optimized).
17. **Joint-move shortcutting** (between groups / stops; collision checked).
18. **Smoothness score** in Results (peak joint speed / jerk, reconfigurations, time stopped).

## Phase 21: process map and Quote mode

19. **Pass / dwell map**: the surface painted as the tool passes during playback; at the end a
    heatmap of pass count and dwell time. Tool footprint: sander pad disc, scanner field of view
    (editable width x depth), spray plume table (stand-off -> spray width, editable); plume and FOV
    drawn on the tool. Visual only.
20. **Startup chooser**: Quick quote / Engineering, then open a project or example. Quote mode =
    Quote steps, 3D view, Results summary; *Open in engineering mode* switches layout in place.
