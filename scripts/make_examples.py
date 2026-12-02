"""Make the mandrel example projects (design section 10, mandrels): each STEP mandrel in a cell
with sanding targets on its upward faces, placed as a multi-run study would place it
(``doc.study.make_run_doc``). Run again after changing the mandrels or the placement rules:

    python scripts/make_examples.py
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from doc import study as st  # noqa: E402
from doc.files import save_project  # noqa: E402

MANDRELS = ROOT / "assets" / "parts" / "mandrels"
EXAMPLES = {  # name: (part, axis type, one-line description for the start page)
    "mandrel_wing_skin": (
        "wing_skin",
        "gantry",
        "Wing skin mandrel (8 m) under an overhead gantry, sanding.",
    ),
    "mandrel_fuselage_panel": ("fuselage_panel", "gantry", "Fuselage panel mandrel (6 m) under a gantry."),
    "mandrel_spar": ("spar", "rail", "Spar mandrel (10 m) beside a floor rail, sanding the outside."),
    "mandrel_nacelle": ("nacelle", "mobile", "Nacelle mandrel (3 m, doubly curved) with a mobile robot."),
}


def make(name: str, dest_root: Path = ROOT / "examples") -> Path:
    part, axis, text = EXAMPLES[name]
    spec = st.StudySpec(parts=[str(MANDRELS / f"{part}.step")], tools=["orbital_sander"], axes=[axis])
    doc = st.make_run_doc(spec, st.runs(spec)[0])
    dest = dest_root / name
    if dest.exists():
        shutil.rmtree(dest)
    save_project(doc, dest)  # copies the STEP file into the project's assets/parts
    (dest / "README.txt").write_text(text + "\n", encoding="utf-8")
    return dest


def main() -> None:
    for name in EXAMPLES:
        d = make(name)
        print(name, "->", d)


if __name__ == "__main__":
    main()
