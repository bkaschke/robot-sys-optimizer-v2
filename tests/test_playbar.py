"""Play bar (review round 2026-12-02): under the view whenever there is a plan; step back /
forward, loop; a timeline coloured by stop with issue and configuration-change marks."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.gui
ROOT = Path(__file__).resolve().parents[1]


def test_playbar(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from app.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Discard)
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    try:
        assert w.open_folder(ROOT / "examples" / "rail_long_part")
        w.doc.set("results", [])
        p = w.paths
        assert not p.playbar.isVisible()
        w.plan.preset.setCurrentIndex(w.plan.preset.findData("quick"))
        assert w.plan.run(block=True)
        assert p.playbar.isVisible() and not p.play_btn.isEnabled()
        assert p.bar_build.isVisible()  # no paths yet: build them from the bar
        assert p.bar_build_paths(block=True)
        assert p.play_btn.isEnabled() and not p.bar_build.isVisible()
        n = len(p.out.plan.samples)
        p.go_to(10)
        p.step_by(+1)
        assert p.slider.value() == 11
        p.step_by(-1)
        p.step_by(-1)
        assert p.slider.value() == 9
        tl = p.timeline
        segs = tl.segments
        assert segs and segs[0][0] == pytest.approx(p.out.times[0])
        assert segs[-1][1] == pytest.approx(p.out.times[-1])
        stops = {s for _a, _b, s, _c in segs}
        assert stops == {s.station for s in p.out.plan.samples}
        issues = [i for i, s in enumerate(p.out.plan.samples) if s.issue]
        assert len(tl.marks) == len(issues)
        tl.click_at(0.5)  # half way along the cycle
        t_mid = 0.5 * (p.out.times[0] + p.out.times[-1])
        assert abs(p.out.times[p.slider.value()] - t_mid) <= max(1.0, 0.05 * p.out.times[-1])

        p.loop.setChecked(True)
        p.go_to(n - 2)
        p.toggle()
        qtbot.wait(400)
        assert p._timer.isActive()  # looped instead of stopping at the end
        p.pause()
    finally:
        w.undo_stack.setClean()
        w.close()
