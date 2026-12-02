"""The user guide inside the app (design 7.4: Qt help viewer, no web server)."""

import pytest

pytestmark = pytest.mark.gui
SECTIONS = (
    "Start",
    "Quote",
    "Placing and planning",
    "Paths and programs",
    "Builder",
    "Studies",
    "Real cell",
    "Graphics",
    "Files",
    "Troubleshooting",
)


@pytest.fixture
def win(qtbot):
    from app.main_window import MainWindow

    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    yield w
    w.close()


def test_guide_dock(win):
    assert win.guide_action.shortcut().toString() == "F1"
    win.guide_action.trigger()
    dock = win.docks["Guide"]
    assert dock.isVisible()
    text = win.guide.toPlainText()
    for s in SECTIONS:
        assert s in text, s
    for panel in ("Quote", "Plan", "Paths", "Builder", "Targets"):
        assert panel in text, panel
