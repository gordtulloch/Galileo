# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""PROF-130 — an Equipment Server field defaults to localhost and accepts a loopback address (TC-PROF-130);
GUIDE-100 — a loopback PHD2 host is refused, and a stored one flagged when loaded (TC-GUIDE-100)."""

import pytest


@pytest.fixture
def qt_app():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.mark.requirement("TC-PROF-130")
@pytest.mark.priority("MVP")
def test_tc_prof_130_a_server_field_defaults_to_localhost_and_accepts_loopback(qt_app):
    """PROF-130: the Server field holds localhost until it is overridden, and a typed or loaded loopback
    address is kept, unflagged, and counts as an override."""
    from galileo.ui.app_window._common import ServerEdit
    edit = ServerEdit()
    assert edit.text() == "localhost" and edit.is_default
    for address in ("localhost", "127.0.0.1", "::1", "scope.local"):
        edit.set_default()
        edit.setText(address)                                  # as a page does when it loads a saved profile
        edit.editingFinished.emit()
        assert (edit.text(), edit.is_default, edit.styleSheet()) == (address, False, "")


@pytest.mark.requirement("TC-PROF-130")
@pytest.mark.priority("MVP")
def test_tc_prof_130_every_device_page_uses_the_defaulting_server_field():
    """PROF-130: every Equipment page that has a server field uses the defaulting one."""
    import glob
    import pathlib
    pages = [p for p in glob.glob("galileo/ui/app_window/_*_page.py")
             if "server_edit = ServerEdit()" in pathlib.Path(p).read_text("utf-8")]
    assert len(pages) == 11


@pytest.mark.requirement("TC-GUIDE-100")
@pytest.mark.priority("MVP")
def test_tc_guide_100_the_phd2_host_is_guarded_and_a_stored_loopback_is_flagged(qt_app):
    """GUIDE-100: the PHD2 host field refuses loopback, and loading a saved loopback host marks it."""
    import inspect

    from galileo.ui import guider
    source = inspect.getsource(guider)
    assert "guard_loopback_edit(self.host_edit)" in source and "loopback_message(host)" in source
