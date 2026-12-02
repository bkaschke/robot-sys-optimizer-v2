"""Marker images in a process of their own (doc.fiducials): OpenCV's DLLs and OR-Tools' clash in
one process on this env (each order fails to load), so this module is the only place cv2 is
imported, and it runs as ``python -I -m doc.marker_render job.json``.

Job: ``{"render": {"kind", "size_mm", "dpi", "pages": [{"id", "station", "pdf", "png"}]}}`` writes
each A4 page (PDF at ``dpi``, 1:1; PNG when given), or ``{"decode": {"kind", "png"}}`` prints
``{"ids": [...], "edges_px": [...]}``.
"""

from __future__ import annotations

import json
import sys

import numpy as np

A4_MM = (210.0, 297.0)
MARGIN_MM = 15.0
CHARUCO = (5, 7)
DICTS = {
    "aruco_4x4_50": "DICT_4X4_50",
    "aruco_5x5_100": "DICT_5X5_100",
    "aruco_6x6_250": "DICT_6X6_250",
    "apriltag_16h5": "DICT_APRILTAG_16h5",
    "apriltag_25h9": "DICT_APRILTAG_25h9",
    "apriltag_36h11": "DICT_APRILTAG_36h11",
    "charuco_5x7": "DICT_5X5_250",
}


def _dict(cv2, kind):
    return cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, DICTS[kind]))


def page(kind: str, size_mm: float, dpi: int, mid: int, station: int, label: str) -> np.ndarray:
    import cv2

    px = lambda mm: int(round(mm / 25.4 * dpi))  # noqa: E731
    W, H = px(A4_MM[0]), px(A4_MM[1])
    img_page = np.full((H, W), 255, np.uint8)
    n = px(size_mm)
    if kind.startswith("charuco"):
        sq = size_mm / CHARUCO[0]
        d = _dict(cv2, kind)
        k = len(cv2.aruco.CharucoBoard(CHARUCO, 1.0, 0.75, d).getIds())
        board = cv2.aruco.CharucoBoard(CHARUCO, sq, 0.75 * sq, d, np.arange(mid, mid + k))
        h = px(size_mm * CHARUCO[1] / CHARUCO[0])
        img = board.generateImage((n, h), marginSize=0)
    else:
        img = cv2.aruco.generateImageMarker(_dict(cv2, kind), mid, n)
        h = n
    x0, y0 = (W - n) // 2, px(MARGIN_MM + 20)
    img_page[y0 : y0 + h, x0 : x0 + n] = img
    lines = [
        f"Station {station + 1}   id {mid}   {label}",
        f"Edge {size_mm:.0f} mm - print at 100 % (no fit to page)",
    ]
    for i, line in enumerate(lines):
        y = y0 + h + px(12 + 8 * i)
        cv2.putText(img_page, line, (x0, y), cv2.FONT_HERSHEY_SIMPLEX, dpi / 300 * 1.2, 0, max(1, dpi // 150))
    return img_page


def render(job: dict) -> None:
    from PIL import Image

    for p in job["pages"]:
        img = Image.fromarray(
            page(job["kind"], job["size_mm"], job["dpi"], p["id"], p["station"], job["label"])
        )
        img.save(p["pdf"], "PDF", resolution=float(job["dpi"]))
        if p.get("png"):
            img.save(p["png"])


def decode(job: dict) -> dict:
    import cv2

    img = cv2.imread(job["png"], cv2.IMREAD_GRAYSCALE)
    corners, ids, _ = cv2.aruco.ArucoDetector(_dict(cv2, job["kind"])).detectMarkers(img)
    if ids is None:
        return {"ids": [], "edges_px": []}
    return {
        "ids": [int(i) for i in ids.ravel()],
        "edges_px": [float(np.linalg.norm(c[0][0] - c[0][1])) for c in corners],
    }


def main() -> None:
    with open(sys.argv[1], encoding="utf-8") as f:
        job = json.load(f)
    if "render" in job:
        render(job["render"])
    if "decode" in job:
        print(json.dumps(decode(job["decode"])))


if __name__ == "__main__":
    main()
