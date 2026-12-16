"""Test helper: the Equipment pages auto-save when a field edit finishes."""

from __future__ import annotations

from galileo.ui.app_window._autosave import Autosave


def save_page(widget) -> None:
    """Do what leaving a field does: run the page's auto-save now (there is no focus in a test)."""
    saves = widget.findChildren(Autosave)
    assert saves, "page has no auto-save installed"
    for autosave in saves:
        autosave.save_now()
