"""The env rso2 has what v2 needs: Qt + VTK, OpenBLAS (never MKL), OpenCV aruco, CadQuery."""


def test_qt_vtk_import():
    import PySide6  # noqa: F401
    import pyvista  # noqa: F401
    import pyvistaqt  # noqa: F401
    import vtk  # noqa: F401


def test_openblas():
    import numpy as np
    import threadpoolctl

    libs = {i["internal_api"] for i in threadpoolctl.threadpool_info()}
    assert "openblas" in libs and "mkl" not in libs
    a = np.random.rand(200, 200)
    assert (a @ a).shape == (200, 200)


def test_aruco():
    import cv2

    d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
    assert cv2.aruco.generateImageMarker(d, 0, 100).shape == (100, 100)


def test_cadquery():
    import cadquery as cq

    assert cq.Workplane().box(1, 1, 1).val().isValid()
