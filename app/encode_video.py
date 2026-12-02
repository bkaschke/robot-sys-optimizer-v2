"""Encode a recording's frames into a video (phase 15). Run as its own process
(``python -m app.encode_video FRAMES_DIR OUT [FPS]``): OpenCV and OR-Tools load clashing DLLs in
one process on Windows, so the app never imports cv2 itself.

``FRAMES_DIR/frames.txt`` lists ``<file> <seconds since the start>`` per captured frame. The video
runs at FPS with each frame held until the next one was taken, so it plays at the speed things
happened on screen even when frames were captured late. Frames of another size (the window was
resized) are scaled to the first frame's size; odd sizes are cropped to even (H.264 / MPEG-4 need
even sizes). OUT ending in .gif writes an animated GIF (Pillow) instead of an MP4.
"""

from __future__ import annotations

import sys
from pathlib import Path

MAX_GIF_FPS = 10


def read_list(folder: Path) -> list[tuple[Path, float]]:
    out = []
    for line in (folder / "frames.txt").read_text(encoding="utf-8").splitlines():
        name, _, t = line.rpartition(" ")
        if name:
            out.append((folder / name, float(t)))
    return out


def timeline(times: list[float], fps: float) -> list[int]:
    """Index of the captured frame shown at each output frame (held until the next capture)."""
    if not times:
        return []
    n = max(1, int(round((times[-1] - times[0]) * fps)) + 1)
    out, k = [], 0
    for i in range(n):
        t = times[0] + i / fps
        while k + 1 < len(times) and times[k + 1] <= t + 1e-9:
            k += 1
        out.append(k)
    return out


def encode(folder: Path, out: Path, fps: float = 15.0) -> int:
    """Write ``out``; returns the number of frames written."""
    import cv2

    frames = read_list(folder)
    if not frames:
        raise ValueError("no frames recorded")
    first = cv2.imread(str(frames[0][0]))
    h, w = first.shape[:2]
    w, h = w - w % 2, h - h % 2
    order = timeline([t for _, t in frames], fps if out.suffix.lower() != ".gif" else min(fps, MAX_GIF_FPS))
    cache: dict[int, object] = {}

    def image(k):
        if k not in cache:
            cache.clear()
            img = cv2.imread(str(frames[k][0]))
            if img.shape[0] < h or img.shape[1] < w or img.shape[:2] != first.shape[:2]:
                img = cv2.resize(img, (first.shape[1], first.shape[0]))
            cache[k] = img[:h, :w]
        return cache[k]

    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix.lower() == ".gif":
        from PIL import Image

        pics = [Image.fromarray(cv2.cvtColor(image(k), cv2.COLOR_BGR2RGB)) for k in order]
        step = int(round(1000 / min(fps, MAX_GIF_FPS)))
        pics[0].save(out, save_all=True, append_images=pics[1:], duration=step, loop=0, optimize=True)
        return len(pics)
    vw = cv2.VideoWriter(str(out), cv2.VideoWriter_fourcc(*"mp4v"), float(fps), (w, h))
    if not vw.isOpened():
        raise RuntimeError("the video writer did not open (codec missing?)")
    try:
        for k in order:
            vw.write(image(k))
    finally:
        vw.release()
    return len(order)


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    n = encode(Path(argv[0]), Path(argv[1]), float(argv[2]) if len(argv) > 2 else 15.0)
    print(f"{n} frames")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
