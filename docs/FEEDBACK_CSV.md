# Controller feedback CSV

The result file of a reach test run (design 7.9). *Real cell ▸ Controller feedback ▸ Export reach
test* writes one program per station (`rso_reach_s1.script`, `.ls` or `.mod`) and
`reach_test_template.csv`. Run each program on the controller or the vendor simulator, fill in the
template, then *Import results*.

| Column | Meaning |
|---|---|
| `station` | Station number, from 1, as in the program names |
| `target` | Target point id |
| `reached` | `1` reached, `0` not reached, empty = not tested (the row is ignored) |
| `reason` | Optional: why not (the controller's message, e.g. `joint limit`, `singularity`) |
| `j1`..`j6` | Optional: measured joints in radians |

Example:

```
station,target,reached,reason,j1,j2,j3,j4,j5,j6
1,0,1,,,,,,,
1,1,0,joint limit,,,,,,
2,14,1,,0.12,-1.4,1.9,-2.1,-1.57,0.3
```

On import, rows naming a station or target the plan does not have are listed and left out.
*Re-plan* keeps every station; targets refused at their station are planned again on their own
(new stations are added), and an unreached target the controller did reach joins that station.
