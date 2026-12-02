"""Portable zip (design 6.8): which env files go in, the start script."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("mp", ROOT / "scripts" / "make_portable.py")
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)


def test_runtime_only():
    keep = (
        "python.exe",
        "Lib/site-packages/PySide6/QtCore.pyd",
        "Lib/site-packages/vtkmodules/vtkCommonCore.pyd",
        "Library/bin/TKernel.dll",
        "Lib/site-packages/numpy/testing/__init__.py",
    )
    drop = (
        "Library/include/vtk/vtkObject.h",
        "Lib/site-packages/pytest/__init__.py",
        "Lib/site-packages/ruff/__init__.py",
        "Library/bin/ruff.exe",
        "Library/lib/TKernel.lib",
        "Lib/site-packages/scipy/linalg/tests/test_basic.py",
    )
    assert all(mp.runtime_only(n) for n in keep)
    assert not any(mp.runtime_only(n) for n in drop)


def test_start_scripts_quote_paths():
    run = (ROOT / "run.bat").read_text(encoding="utf-8")
    assert '"%~dp0env\\python.exe"' in run or '"%ENV%\\python.exe"' in run
    assert "conda-unpack" in run
    assert '"%~dp0run.bat"' in mp.START


def test_smoke_flag_exists():
    src = (ROOT / "app" / "__main__.py").read_text(encoding="utf-8")
    assert "--smoke" in src


def test_short_paths():
    """User, 2026-12-02: unzipping hit Windows' 260-character path limit on .pyc files."""
    assert len(mp.TOP) <= 6
    drop = (
        "Lib/site-packages/numpy/__pycache__/version.cpython-312.pyc",
        "etc/conda/test-files/scikit-build-core/1/tests/packages/x/__init__.py",
        "Library/lib/qt6/qml/Qt/test/controls/objects-Release/x.cpp.obj",
        "share/ri/4.0.0/system/Gem/GemcutterUtilities/WebauthnListener/x.ri",
        "Lib/ruby/gems/4.0.0/gems/x/lib/x.rb",
        "Lib/site-packages/trame_vuetify/module/x.js",
        "Lib/site-packages/trame/__init__.py",
        "Library/lib/objects-Release/QmlTypeRegistrarPrivate_resources_1/x.obj",
    )
    assert mp.runtime_only("Lib/site-packages/pyvista/__init__.py")  # only the trame* packages go
    assert not any(mp.runtime_only(n) for n in drop)
