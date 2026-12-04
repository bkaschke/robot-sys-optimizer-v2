# Robot System Optimizer: user guide

The program answers three questions about a robot cell: **where the robot should stand** (and on
which external axis), **which tool fits** and **how long the job takes**. Every answer is checked
point by point: a target counts as reached only when the robot can put the tool on it without
hitting anything.

Press **F1** to open this guide. Help ▸ *Start page* lists the examples; Help ▸ *First quote
walkthrough* highlights the next thing to do.

## Start

- **Quick quote or Engineering**: the start page asks first. *Quick quote* (for sales and
  application engineers) shows only the Quote steps, the 3D view and the Results summary;
  *Engineering* shows every panel. *Open in engineering mode* (top of the Quote panel) or View ▸
  *Quick quote mode* switches in place, with the project as it is. The choice is remembered.
- **Open an example** from the start page (or File ▸ Open example). Examples open read-only:
  *Save* makes a copy in a folder you choose.
- **New project**: File ▸ New project, then follow the Quote steps.
- The window has the **model tree** (left), the **3D view** (centre) and the **panels** (right,
  as tabs: Quote, Plan, Paths, Builder, ...). One toolbar holds the views and the Orbit / Face
  mouse tools.
- **Right-click** an item in the model tree for *Properties...* (its position and a summary, in a
  window that stays open and follows the items you pick) and *Show* / *Hide*; for a drawn item also
  *Opacity...*, and for the part, the robot (base) and the tool (TCP) *Show coordinate frame* and
  *Frame size...* (red x, green y, blue z; the tool's frame follows the robot; the tool row also
  shows the robot's flange frame). The part frame is also every stop's user frame in the
  programs. View ▸ *World coordinate frame* shows the world's. These view settings are saved with the project.
- **Moving things**: select the part or a stay-out / speed zone (under *Stay-out zones*) in the
  model tree and drag the handle in the view: an arrow moves it along that world axis, a ring
  turns it. Moves snap to 10 mm / 5° (View ▸ *Snap moves* switches it); each drag is one undo
  step. Exact values: *Properties...*. The handle goes when nothing is selected, on Esc or when a
  plan runs; right-click the item ▸ *Show move handle* / *Hide move handle*. The handle also moves
  the **robot base** on a fixed mount, the **rail / gantry** (where it is installed), and a
  **mobile base** (that drives it like the Jog pad: not saved, no undo step).
- **Right-click in the view** on a model (part, a target, robot, tool, external axis, a zone, a
  stop marker): *Properties...*, *Show move handle*, *Hide*, *Select in model tree* (a target:
  also *Delete target*); on empty space: *Fit view*, *Show all*. A right-drag still zooms.
- Mouse: left-drag rotates, middle-drag pans, the wheel zooms. View ▸ Fit (F), Iso (0), Top (7),
  Front (1), Right (3).
- **View cube** (top right of the view): click a face (Top, Front, Right, ...), an edge or a corner
  to look from that side; the part under the mouse lights up first. Drag the cube to orbit the
  view. The zoom stays. If the cube draws wrongly on your graphics card, tick *Simple view cube*
  (View ▸ Graphics settings): no highlight under the mouse, clicks and drags still work.
- **Colour key** (View ▸ *Colour key*): click its title to collapse it to one row (*[+]* opens it);
  right-click it to move it to another corner of the view. Both are remembered.
- **Paths** (model tree, once paths are built): untick it, or right-click ▸ *Hide*, to hide the
  path preview; saved with the project.
- **Part units and scale**: after File ▸ *Import part* the window asks the file's units (mm, m or
  in; each shows the part size it gives) and a custom scale. A STEP file brings its own units, so
  only the scale applies. Change them later with right-click *Part* ▸ *Units / scale...*: one undo
  step; the target points stay on the surface and plans are cleared.
- **Targets in the tree**: each target group lists its points (P1, P2, ...; 200 at a time, the
  last row lists more). Click a point: it lights up in the view, and Properties shows its x, y, z
  (mm) and rx, ry, rz (degrees) in the part coordinate system, with its normal (select the text to
  copy it).
- **Select targets** (Targets panel ▸ *Select points* / *Brush points*): picks targets, not the
  surface, and only those facing you. *Select points*: click one (its tree row follows), Ctrl+click
  to add or remove, or drag a loop around several (lasso). *Brush points*: paint over them (Ctrl:
  unselect). **Delete** (key or *Delete selected*) deletes the picked targets in one undo step;
  they stay deleted when the group is made again with other settings. Esc clears the pick.
- **Delete the part**: right-click *Part* ▸ *Delete part...* (or select it and press Delete). Its
  target groups and plans go with it; the robot, tool, system and stay-out zones stay. One undo
  step brings it all back. File ▸ *Import part* loads a new one.
- **Plans are cleared** when the part (or its position), the targets, the robot, the tool or the
  system changes: the status bar says why, and Ctrl+Z brings them back.
- Every change can be undone (Ctrl+Z) and redone (Ctrl+Y).

## Quote

The Quote panel takes a part to a price-ready answer in six steps; each says what it still
needs. Once there is a plan, the panel shows the quote's numbers: stops, points reached, cycle
time (*estimated* by the planner, or *simulated* once the paths are built), arm configuration
changes, robot, tool and how it is carried.

1. **Part**: *Open part...* takes a STEP file (CAD faces kept: one click picks a whole face) or
   an STL / OBJ / PLY mesh (units guessed from its size).
2. **Surfaces**: *Pick faces* and click the faces to work on (Brush and Fill in the Targets panel
   paint areas), choose the process (sanding, scanning or grinding) and *Make targets*. The process sets
   the point spacing and how far the tool may tilt or stand off.
3. **Equipment**: the robot, the tool and how the robot is carried (fixed, pedestal, rail, floor
   X-Y rails, overhead gantry, mobile base, mobile base with lift).
4. **Run**: *Run quick plan* finds the stops of the robot. Stops are coloured in the view; the
   Plan panel lists the plans, best first.
5. **Paths** (optional): *Build paths* builds the robot paths of the best plan with default
   settings, for a simulated cycle time.
6. **Report**: *Export PDF...* writes the report (HTML and PDF) with the view, the stops and the
   cycle time, saying whether it is estimated or simulated.

## Placing and planning

**Screenshots and videos** (View menu): *Screenshot* (F12) saves the 3D view as a PNG and copies it
to the clipboard (paste it straight into an e-mail or a document). *Record video* (Ctrl+F12) starts
recording (a red *REC* timer in the status bar); Ctrl+F12 again stops it and saves an MP4 that plays
at the speed things happened on screen (path playback included). *Capture the whole window* takes
the panels too; *Also save a GIF* writes an animated GIF beside the MP4 (for slides or chat). Files
go to the project's `screenshots` folder (an example or unsaved project asks where).

**Advanced mode** (View ▸ Advanced mode, Ctrl+Shift+A; remembered): shows the expert settings,
marked below with *(advanced)*. With it off the panels show only what most jobs need.

*Group tolerances* (Targets panel, *advanced*): per group, the spin about the tool axis (± degrees,
or free), how far the tool may tilt from the normal, the standoff and the allowed TCPs.
*Refine part mesh* (*advanced*): splits the part's triangles until no edge is longer than *Max edge
length*; the shape stays, picking and brushes work on the finer mesh. Saved as
`assets/parts/<name>_refined_<N>mm.stl`; the selections and points are kept (undo restores the old part).

*Paths ▸ Advanced* (*advanced*): free tool spin, joint-path smoothing, point order (pattern or the
shortest tour), moves between groups (direct or via home), timing (time-optimal or trapezoid), the
joint jump limit, the lift between runs, and *Coordinated motion*: on a rail or gantry the carrier
follows the tool while the arm works (one pass per face) instead of stop-and-go.

*Export user frames...* (Paths panel): userframes.csv, one row per stop of the chosen plan, with the
part frame in the robot base frame in the robot's own format (UR x y z rx ry rz; FANUC X Y Z W P R)
plus the rotation matrix. Teach these as user frames; no built paths needed.

*Collision geometry* (*advanced*; right-click the robot, tool, external axis or part in the model
tree): how that body collides: auto (reduce large meshes), same as visual, reduced triangles, convex
hull or a wrap (offset shell). Saved with the project; plans made before the change show out of date.

*Builder*: *Open package...* loads a saved package folder to change it (contacts, collision settings
and coordinate systems as saved). A STEP mesh part keeps its coordinate systems: *From coordinate
system* ▸ *Add TCP here* puts a TCP exactly on one. *(advanced)* *Contact parts* per TCP (the parts
allowed to touch the work), and *Collision geometry*: the package's mode, *Show collision shapes*
(blue wireframe) and *Check* (names, stages, travel, meshes and their collision copies).

*Max stations* (Plan panel) is saved with the project. **Where the base may go**: a mobile base
is not held to a travel box; the planner looks all around the part (its outline plus the robot's
reach). A rail or gantry keeps its length unless **Adaptive length** (Plan panel, rail / gantry) is on:
then *Run* (and *Find position*) first lengthens the axis so the carriage can stand over every
target (one undo step, the bodies follow). With it off, the plan (and the best position) says how
many points were out of reach because the axis is too short.

*Tool design* (Plan panel ▸ *Optimizer*): two versions. **Tool only (keep the plan's stops)**
changes only the tool, for the stops of the plan chosen in the list (run a station plan first): the
robot, rail and gantry positions stay. **Tool and stops together** plans the stops with each tool
shape, so both change. Each finds the **shortest tool** that reaches the targets, then the best
**bend / offset / roll** (or the free spline's head pose; tool only does not do spline tools),
within the ranges set in Setup ▸ *Connector*: per value a min and max (equal values fix it) and
the value used now. The best designs are listed with points reached, stops and cost, plus how
many points each tried length reaches. Click a design to see its connector drawn see-through
(blue) on the tool; double-click it (or *Use this design*) to give the tool that shape and take
its plan — one undo step.

**Connector** (Setup ▸ End effector): the tube between the flange and the tool head, drawn in the
view (red when it collides). *Shape*: straight, bent, two bends or a **free spline** (the head's
x, y, z and rx, ry, rz relative to the mount; the tube follows a smooth spline to it; the sample
tools use it). *Tube radius*: the collision radius along the connector. *Collision geometry*: off
leaves the tube out of collision checks (drawn see-through). Select the tool in the model tree to
drag the connector's end with the handle: arrows move the head, rings turn it, each inside its
range, one undo step per drag. *(advanced)*: shape search method (CMA-ES,
Bayesian), objective (weighted cost or a Pareto front of trade-offs), whether the stops are
re-planned after each shape step, number of shape evaluations. *Save to tool library...* keeps a
tool (shape and ranges) for other projects.

*Advanced planner settings* *(advanced, Plan panel)*: refinement method (CMA-ES, Bayesian TPE /
Gaussian process, none); objective (weighted cost, a **Pareto front** of trade-off plans over stops,
cycle time and clearance, or **robust**: plans scored by their worst case under part / stop
tolerance); candidate grid spacing; arm-configuration zones; one connected area per stop; *Must
reach every point*; *Must keep one arm configuration per group*; *Include edge points in the
optimization* (plans, checks the points between targets where stops meet, adds the ones not reached
as targets and plans again — the targets and plans change in one undo step). The cycle speeds and
reduced-speed zones of the project are used by every plan.

*Tolerance check of the shown plan* *(advanced, Plan panel)*: moves the part (± mm, ± °) and each
stop (± mm) at random, *Samples* times, and reports how often every planned point is still reached
and the weakest points (with the smallest offset at which each failed).

*Show on the part* *(advanced)*: *Paint the part by* a score of the shown plan's points instead of
the stop colours (clearance, manipulability, joint-limit margin, tolerance reach rate; red = poor,
green = good), and *Base placement map*: the floor coloured by how many targets a robot standing
there could reach (reachability map, no collisions), the best position marked blue.
*Reach envelope at each stop* *(advanced)*: a see-through sphere per stop (robot reach plus the
tool), a layout aid, not a safety assessment.

*Stay-out and reduced-speed zones* (Setup panel): *Add box* / *Add cylinder* make a keep-out zone
(nothing may enter it); *Add speed zone* makes a yellow box where the robot moves at *Speed in the
zone* % (it never blocks anything; a move ending inside takes 100 / speed % as long, and the cycle
time counts it). Under the list, the selected zone's **name**, **shape** (box or cylinder) and
**sizes** in mm (length, width, height; a cylinder's diameter and height), also in the zone's
Properties window. Select a zone in the model tree to get, besides the move handle, a small white
**size handle on each face** (a cylinder: its side and top): drag one to move that face only (the
opposite face stays), snapped to 10 mm like the move handle, never below 10 mm; one undo step per
drag. A zone's height grows from the floor up.

*Find rail / gantry position* (Plan panel; needs a rail or gantry): tries frames around the part
(standoff from the part, along / across it, mount height), scores each like the planner's first
step, plans the best few with the chosen preset and lists them best first. The project changes only
when you double-click a position (or *Use this position*): the axis moves there, the robot rides
along and the position's plans come with it — one undo step.

These panels are for placing and comparing by hand:

- **Setup** panel: robot, mount (floor, wall, ceiling, angled, pedestal), external axis and its
  travel ranges, drive type of a mobile base, the tool, stay-out boxes.
  **Mobile base: side and standoff**: tick the robot side(s) that may face the part, the part
  sides it may work from (none ticked: all) and the standoff range (base outline to part outline,
  top view). The planner then stops the base along the part's edge with that side parallel to it;
  the allowed band is drawn green on the floor. No robot side ticked: the base may stand anywhere.
  *Import URDF...* (beside the robot list): a robot from a URDF folder or .zip with its meshes,
  copied into the project (the flange is the end of the longest chain). It uses a numeric IK:
  display, jogging and the reach check work; planning needs a built-in robot and says so.
  *Robot settings* (click to open): each joint's min / max and home in degrees (double-click a
  value; limits can only narrow the robot's own and must keep the home pose inside; *Robot
  defaults* puts them back) and the speeds the cycle time uses (joint speed / acceleration / jerk,
  process and approach speed, carrier and lift speed, settle time per stop). Saved with the project.
- **Jog** panel: move the joints, the TCP (world, base or tool frame) and the external axes.
  *Mode*: **Continuous** moves while a - / + button is held, at the *Speed* (100 % = 250 mm/s
  along an axis, 45°/s about one or per joint); **Step** moves one increment (mm / °) per click.
  A **mobile base** drives without X / Y limits (type any position in mm). *Drive*: the arrows
  move it one step (10 to 500 mm) or turn it (1 to 15°), held to repeat, in the base's frame
  (forward = its front) or the world's; the **joystick pad** drives while you drag its dot (the
  further from the centre, the faster, up to 0.5 m/s) and the slider under it turns the base.
- **Plan** panel ▸ *Optimizer*: *Quick (cost based, no refinement)*, *Cost based (refined, zoned)*,
  *Rule based*, *Check only* (from where the base is now), and the two *Tool design* versions (see
  above). Only the settings the chosen optimizer uses are shown: the Costs for the cost-based ones
  and tool design; for *Rule based* the **Rules** to meet (every point reached; one arm
  configuration per group; the singularity limit; orientation, joint limits and collision are
  always checked), the goal (fewest stations or fewest groups) and the singularity limit. Also the
  most stops allowed and the edge-point check. A plan made before a change is marked out of date in
  the model tree.
  - **Costs** (click to open): what the planner trades off, e.g. the cost of an extra stop, of
    carrier travel, of an arm configuration change at a stop, of joint motion or cycle time. Hover
    a value for what raising it does; *Reset to defaults* puts them back. Each change is one undo
    step and marks earlier plans out of date: plan again to see its effect.
  - **Arm configuration** (saved with the project, used by every optimizer, the tool design and
    the paths): shoulder, elbow and wrist each *Any*, *Prefer +/−* or *Require +/−*, the signs of
    the robot's configuration label (e.g. S+E−W+; Results ▸ Points shows each point's). *Prefer*
    is a cost: that configuration is used wherever it reaches the point, so fewer configuration
    changes (and fewer pauses) at a stop. *Require* is a rule: another one is never used, and points
    only another one reaches stay unreached ("arm configuration not allowed", yellow by reason).
    On the mobile_lift example, requiring the most used one (S−E+W+) gives one configuration per
    stop and no reconfiguration (cycle 452 s → 411 s); preferring it, 354 s.
- **Model tree ▸ Plans**: the plans, best first (click one to show it); right-click a plan to
  *Build paths* or *Delete plan* (one undo step). Under them, while there is a plan, **Show on the
  part** switches what is drawn for the selected plan (right-click *Coverage* to choose what it is
  coloured by):
    - *Coverage of each stop*: the part painted in each stop's colour. Once the Paths panel has
      built the plan's paths it is the stripe the tool sweeps (the TCP's scan width, else the target
      spacing); before that, the area nearest each stop's targets. Another shade of a stop's colour
      = the same stop reaching that area in another arm configuration (elbow / wrist flip).
      Grey = not covered.
    - *Stop markers*: a numbered disc on the floor at each stop.
    - *Robot ghosts*: a see-through robot, tool and carriage at every stop at once, in the stop's
      colour, posed at the stop's first point (home pose for a plan opened from a file).
- **Targets** panel: target groups, how each was made (grid, projected, even, raster), their
  tolerances and path pattern; hand edits are kept when a group is re-made. **Edit on the part**
  holds the mouse tools: *Brush +/−* paint or erase the selection, *Fill +/−* select or unselect a
  smooth region, *Add point*, *Delete points*. *Orbit* and *Face* stay on the toolbar; picking
  *Orbit* ends an edit tool.

## Paths and programs

- **Build paths** over the selected plan: the order of the points at each stop, the moves between
  them and the drives between stops, checked for collisions.
- **Playback**: a bar under the 3D view whenever there is a plan (*Build paths* on it until the
  paths exist). It plays, pauses and steps one sample back / on (◀ ▶, hold to keep going), loops,
  and plays at 0.5x to 10x of the cycle time. The strip under the slider is the cycle by stop
  (the stops' colours); red ticks are issues, yellow ones planned configuration changes; click it
  to jump there. Robot links, the tool or the carriage turn red at a
  sample that collides, and the bar names what touches what.
- **Process map** (Paths panel): *Paint the part* colours the part as the tool's footprint passes
  while the paths play, by *Passes* (how often each spot is passed over; 4+ in red) or *Dwell
  time*; at the end of the cycle it is the whole heat map, and the colour key says what the colours
  mean. *Footprint on the tool* draws it at the TCP. *Footprint...* sets it: from the tool's
  process (sander / grinder disc, scanner field of view, spray plume) or a chosen shape; the disc's
  diameter, the field of view's width (tool x) × depth (tool y), and for a spray gun the plume
  table (stand-off → spray width, add or remove rows) and the gun's stand-off. Visual only: it
  does not change plans or paths; saved with the project.
- **Motion**: process moves run at a **constant surface speed** (the process speed, ramping up and
  down only at a run's ends, slower only where a joint cannot follow; Robot settings ▸ Speeds ▸
  *Constant surface speed*, off = as fast as the limits allow, slowing at corners). Moves to,
  from and between surface runs stay time-optimal. *Shortcut chained joint moves* (Paths ▸
  advanced, on by default) replaces detours between two surface runs of a stop with straight joint
  moves where they are collision-free; the tool still backs off and approaches along its axis.
- **Results** dock: the selected plan as a reach study. *Summary*: stops, points reached,
  configuration changes, smallest clearance, joint-limit margin and manipulability, the cycle time
  by part once the paths are built. *Stops* and *Points* tables (sortable; select a point to see
  the robot reach it, the arrow keys step through the points). *Joints*: each joint's angle
  (dotted: its limits) and speed over the cycle, once the paths are built. *Export points (CSV)*.
  Once the paths are built the Summary also rates the motion: a **smoothness score** (share of the
  surface moved at the process speed × share of the cycle something moves × 0.9 per arm
  reconfiguration), the surface speed held and its dips, reconfigurations, time stopped, the peak
  joint speed (and its share of that joint's limit) and the joint jerk (99th percentile).
- **Colour key**: the lower left of the view says what the colours shown mean (View ▸ Colour key
  switches it).
- **Programs**: export a robot program (URScript for UR, TP for FANUC, RAPID for ABB) and the cycle
  table (CSV) with the time of each stop. Programs use the project's speeds. Surface moves blend
  into the next one by the **blend radius** (Robot settings ▸ Speeds, default 5 mm; UR `r`, FANUC
  CNT, 5 mm = CNT50, ABB the largest zone within it), at most 0.4 × the spacing to the
  neighbouring points so blends never overlap; approach, lift and retract moves, joint moves and
  the last move before a carrier move or the end stop exactly (FINE / `fine`). 0 = every move
  stops exactly.

## Builder

The Builder panel makes your own equipment from boxes, cylinders and meshes (STL, OBJ, PLY,
STEP): an **end effector** (with its TCPs), a **rail**, a **gantry**, a **mobile robot** (*Add
mobile base*, *Add vertical stage*) or a **part** package. While the Builder is open the 3D view
shows only the package.

- *Save package...* writes a folder with the URDF, `package.yaml` and the meshes (the same format
  as v1's package builder).
- *Use in project* makes it the project's tool or external axis (one undo step); it is saved in
  the project's `assets/packages` folder.

## Studies

*Compare robots on this project* (top of the Studies panel): tick robots, choose a preset and click
*Compare*. Each robot is planned on the open project (same base, tool and targets; its own home and
limits); the table shows stops, points reached and cost, best first. Double-click a robot (or *Use
this robot*) to put it, with its plans, into the project — one undo step.

The **Studies** panel runs one setup over many cases: **parts × end effectors × axis types**.

1. Add parts (*Add parts...*; the shipped examples are in `assets/parts/mandrels`), tick the end effectors
   and axis types. The panel shows how many runs that makes and about how long they take.
2. *Run study...* asks for a folder. Runs go in parallel (*Runs at once*, set from this PC's cores
   and free memory). Cancel stops the runs not yet started.
3. The table sorts by any column; **double-click a run to open it** as the project. *Export CSV...*
   writes the table.

Each run places the part by a fixed rule (beside a rail, under a gantry, inside a mobile base's
floor area) and puts targets on its upward faces. Running a study again in the same folder keeps
the finished runs and does the rest (also after a crash).

## Real cell

- **Tool changer**: list extra tools and which tool may do each target group, the change time and
  where the rack is. *Plan* then plans each tool's groups and adds every change to the cycle.
- **Controller feedback**: export a reach-test program per stop, run it on the real controller,
  fill in the result CSV (`docs/FEEDBACK_CSV.md`), import it and *Re-plan*: the stops are kept and
  the refused points planned again.
- **Station markers**: ArUco, AprilTag or ChArUco markers printed 1:1 on A4, a floor layout and
  the marker poses, for finding the stops of a mobile robot.

## Graphics

**Dark mode** is on by default: View ▸ Dark mode (Ctrl+Shift+D) switches it; it is remembered.

**Target size**: View ▸ Graphics ▸ *Settings...* ▸ *Target size* (100 % follows the part's size).

**Unreached points** of the plan shown are **magenta**. In Advanced mode they are coloured by why
no stop reaches them: magenta out of reach, orange a joint limit, cyan a singularity, red a
collision.

**Panels** scroll when they are taller than the window; their tabs are along the top.

View ▸ Graphics: *Performance*, *Balanced* or *Quality*, or *Settings...* for the switches behind
them (anti-aliasing, ambient occlusion, shadows, feature edges, transparency quality, simplified
display while the view moves). *Measure frame rate* shows how smooth the current scene is; above
about 20 frames per second feels smooth. With shadows on, feature edges are not drawn (the 3D
engine cannot shadow lines). The settings are kept for you, not per project.

## Files

- A project is a **folder**: `project.json` (the cell, targets and results, readable by v1),
  `rso2.json` (v2 settings), `assets/` (the part file and packages).
- v1 project folders open directly.
- A study folder holds `study.json`, `parts/` and one project per run in `runs/`.

## Troubleshooting

- **"Not changed: ..."** in the status bar: the change would make the project invalid; the
  message says why and nothing was changed.
- **A plan reaches few points**: check the tool's tilt and standoff tolerances (Targets panel),
  the axis travel (Setup) and stay-out boxes; *Check only* shows which points fail and why.
- **The view is slow**: choose View ▸ Graphics ▸ *Performance* or turn on *Simplified display while
  moving*.
- **Plans marked out of date**: something they depend on changed; run the planner again.
- **The portable copy does not start**: unzip it into a folder you can write to (not Program
  Files); the first start prepares the bundled Python once and takes about a minute.
- **"Path too long" while unzipping** (error 0x80010135): unzip to a short folder such as `C:
so`
  (Extract All ▸ type `C:
so`), or use 7-Zip. The zip's own paths are short (top folder `rso2`).
