# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""PROF-140 — the Driver, Server and Port entered on one Equipment page become the default on every other
Equipment page with nothing saved, for the rest of the session (TC-PROF-140)."""

import pytest


@pytest.fixture
def window(tmp_path):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from galileo.library.database import db, init_db
    init_db(tmp_path / "session.db")
    from galileo.observatory import create_observatory, create_pier
    from galileo.ui.app_window import AppWindow

    win = AppWindow()
    win.app = app
    win._current_pier = create_pier(create_observatory("Session Obs"), "Pier A")
    yield win
    _PAGES.clear()
    win._window.close()
    db.close()


_PAGES: list = []   # the built pages have no parent; keep them alive for the test


def _fields(page):
    """The page's (Driver, Server, Port) widgets; Driver is None on the INDI-only Aux page."""
    _PAGES.append(page)
    from PySide6.QtWidgets import QComboBox, QLineEdit, QSpinBox, QTableWidget
    server = next(e for e in page.findChildren(QLineEdit) if e.placeholderText().startswith("FQDN or IP"))
    tables = [t for t in page.findChildren(QTableWidget) if t.cellWidget(0, 1) is server]
    if tables:
        return tables[0].cellWidget(0, 0), server, tables[0].cellWidget(0, 2)
    spin = next(s for s in page.findChildren(QSpinBox) if s.maximum() == 65535)
    assert not [c for c in page.findChildren(QComboBox) if c.findText("Alpaca") >= 0 and c.findText("INDI") >= 0]
    return None, server, spin


@pytest.mark.requirement("TC-PROF-140")
@pytest.mark.priority("P2")
def test_tc_prof_140_a_server_entered_once_defaults_every_unsaved_equipment_page(window, monkeypatch):
    """PROF-140: entering a Driver and Server on one Equipment page fills the pages already open and those
    opened later, including the Driver and its Port, but never a page with a saved device or a loopback host."""
    from PySide6.QtWidgets import QMessageBox

    from galileo.observatory import save_device_config
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: None)    # PROF-130's refusal message
    save_device_config(window._current_pier, "dome", driver="Alpaca", server="dome.local", port=11111)

    mount = _fields(window._build_mount_page())                 # open before anything is entered
    assert mount[1].text() == "" and mount[0].currentText() == "Alpaca"

    driver, server, port = _fields(window._build_camera_page())
    driver.setCurrentText("INDI")
    server.setText("localhost")
    server.editingFinished.emit()                               # refused by PROF-130, so not shared
    assert mount[1].text() == ""

    server.setText("spao-master.local")
    server.editingFinished.emit()
    assert (mount[0].currentText(), mount[1].text(), mount[2].value()) == ("INDI", "spao-master.local", 7624)

    rotator = _fields(window._build_rotator_page())             # opened afterwards
    assert (rotator[0].currentText(), rotator[1].text(), rotator[2].value()) == ("INDI", "spao-master.local", 7624)
    aux = _fields(window._build_aux_page())
    assert aux[0] is None and (aux[1].text(), aux[2].value()) == ("spao-master.local", 7624)

    dome = _fields(window._build_dome_page())                   # a saved device keeps its own connection
    assert (dome[0].currentText(), dome[1].text(), dome[2].value()) == ("Alpaca", "dome.local", 11111)

    port.setValue(7625)                                         # a later change is shared again...
    assert rotator[2].value() == 7624                           # ...but a filled page is not overwritten
    assert _fields(window._build_focuser_page())[2].value() == 7625
