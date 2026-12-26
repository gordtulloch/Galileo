# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Saying what is being stopped while Galileo closes (UI-050)."""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from galileo.plugins import PluginBase, PluginManager
from galileo.ui import shutdown, startup_progress


@pytest.mark.requirement("TC-UI-050")
@pytest.mark.priority("P2")
def test_tc_ui_050_closing_names_each_thing_stopped(monkeypatch):
    """UI-050: each thing being stopped is named before it is stopped, and a failure does not stop the rest."""
    events: list[str] = []

    class Server(PluginBase):
        name = "Server"
        options_label = "INDI Server"

        def activate(self, ctx) -> None:
            pass

        def deactivate(self) -> None:
            events.append("deactivated")

    class Broken(PluginBase):
        name = "Broken"

        def activate(self, ctx) -> None:
            pass

        def deactivate(self) -> None:
            raise RuntimeError("no")

    manager = PluginManager()
    manager.load(Broken)
    manager.load(Server)
    monkeypatch.setattr(startup_progress, "transient_progress", lambda total: nullcontext(True))
    monkeypatch.setattr(startup_progress, "report", events.append)
    monkeypatch.setattr(shutdown, "_stop_workers", lambda: events.append("workers stopped"))
    engine = SimpleNamespace(close=lambda confirmed: events.append("engine closed"))

    shutdown.shut_down(SimpleNamespace(_plugin_manager=manager), engine)

    assert events.index("Stopping the device engine") < events.index("engine closed")
    assert events.index("engine closed") < events.index("Stopping INDI Server") < events.index("deactivated")
    assert events[-1] == "workers stopped"
    assert manager.loaded_names() == []
