"""Builder model (design phase 9): the same packages as v1's builder (bench/v1_builder)."""

import importlib.util
from pathlib import Path

import pytest

from core.urdf_package import Part
from doc.builder import Builder
from doc.files import open_project

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("v1b", ROOT / "scripts" / "v1_builder_baseline.py")
v1b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v1b)


def _replay(key) -> Builder:
    kind, name, parts, tcps, travel, presets = v1b.STEPS[key]
    b = Builder()
    b.set_kind(kind)
    b.rename(name)
    for p in parts:
        b.add(p)
    if tcps:
        b.set_tcps(tcps)
    if travel:
        b.set_travel(**travel)
    for _p, mast, stroke in presets:
        b.add_vertical_stage(mast, stroke)
    return b


@pytest.mark.parametrize("key", sorted(v1b.STEPS))
def test_same_outputs_as_v1(key, tmp_path):
    b = _replay(key)
    urdf = b.write(tmp_path / key)
    ref = ROOT / "bench" / "v1_builder" / key
    assert urdf.read_text(encoding="utf-8") == (ref / urdf.name).read_text(encoding="utf-8")
    yaml_v2 = (tmp_path / key / "package.yaml").read_text(encoding="utf-8")
    assert yaml_v2 == (ref / "package.yaml").read_text(encoding="utf-8")


def test_names_and_kind_change():
    b = Builder()
    b.set_kind("rail")
    b.add(Part(name="box", stage="fixed", shape="box", size=(1, 1, 1)))
    b.add(Part(name="box", stage="carriage", shape="box", size=(1, 1, 1)))
    b.add(Part(name="box", stage="carriage", shape="box", size=(1, 1, 1)))
    assert [p.name for p in b.pkg.parts] == ["box", "box_2", "box_3"]
    b.set_kind("gantry")
    assert {p.stage for p in b.pkg.parts} <= {"fixed", "bridge", "carriage", "lift"}
    assert b.pkg.y is not None
    b.set_kind("mobile")
    assert b.pkg.parts[0].stage == "chassis"


def test_use_rail_and_tool(tmp_path):
    doc = open_project(ROOT / "examples" / "rail_long_part")
    b = _replay("rail")
    values = b.use(doc, tmp_path / "pkg")
    assert values["axis"].mode == "movable" and values["axis"].carrier == "rail"
    assert values["system"].kind == "rail"
    doc.validate(values)
    t = _replay("tool").use(doc, tmp_path / "tool")
    assert t["tool"].tcps[0].name == "tcp"
    bad = Builder()
    bad.set_kind("rail")  # no parts: refused with the reason
    with pytest.raises(ValueError, match="at least one part"):
        bad.use(doc, tmp_path / "bad")
