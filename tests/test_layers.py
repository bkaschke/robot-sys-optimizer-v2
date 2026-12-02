"""Layer rules (design 6.1): the math (core, opt) and the document (doc) never import the GUI."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = ("ui", "app", "PySide6", "pyvista", "pyvistaqt", "viser", "vtk", "vtkmodules")


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            out.add(n.module)
    return out


def test_math_and_document_never_import_the_gui():
    bad = []
    for layer in ("core", "opt", "doc"):
        for f in (ROOT / layer).rglob("*.py"):
            for mod in _imports(f):
                if mod.split(".")[0] in FORBIDDEN:
                    bad.append(f"{f.relative_to(ROOT)}: {mod}")
    assert not bad, bad
