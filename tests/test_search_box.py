"""The search box's status text: a long error must not widen the screen."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from ui.components.search_box import STATUS_GAP, STATUS_MAX_W, SearchBox


@pytest.fixture(scope="module")
def qt():
    yield QApplication.instance() or QApplication([])


def test_a_long_error_never_widens_the_box(qt):
    box = SearchBox("Search")
    empty = box.minimumSizeHint().width()
    box._input.setText("is:fo")  # half-typed is:foil: its error lists every is: filter
    box._apply()
    box.resize(box.sizeHint())
    box.show()
    qt.processEvents()
    assert box.minimumSizeHint().width() == empty
    assert box._status.width() <= STATUS_MAX_W + STATUS_GAP
    assert "…" in box._status.text() and "is:fo" in box._status.text()
    assert "supported:" in box._status.toolTip() and "…" not in box._status.toolTip()


def test_a_result_count_is_shown_whole(qt):
    box = SearchBox("Search")
    box.set_result_text("3 results")
    box.resize(box.sizeHint())
    box.show()
    qt.processEvents()
    assert box._status.text() == "3 results" and box._status.toolTip() == ""
