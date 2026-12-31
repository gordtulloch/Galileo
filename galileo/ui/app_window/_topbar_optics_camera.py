# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Top bar Optics/Camera selection: optical tube and imaging-filter combos, and the multi-camera selector shown for Piers with more than one camera."""

from __future__ import annotations

from typing import TYPE_CHECKING

import logging

from ._common import apply_filter_focus_offset, _camera_slot_label, _camera_backend_key_for_slot, _optical_tube_label, _OPTICS_SECTIONS, _CAMERA_SECTIONS
from ._threads import _FilterMoveThread

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    # See _state.py: every method below takes an explicit `self:
    # AppWindowState` type so mypy can resolve calls into every
    # *other* mixin's attributes/methods -- mypy's documented
    # pattern for mixin classes. No runtime effect; this class's
    # actual base stays plain `object`.
    from ._state import AppWindowState


class AppWindowTopbarOpticsCameraMixin:
    def _refresh_optics_combo(self: AppWindowState) -> None:
        """Repopulate the top-bar Optics selector from the current Pier's
        saved optical tubes, and show it only on the screens that work with
        one (``_OPTICS_SECTIONS``). With no tubes defined it stays visible
        but disabled, pointing the user at where to define one."""
        from galileo.observatory import list_optical_tubes

        combo = self._optics_combo
        tubes = []
        if self._current_pier is not None:
            try:
                tubes = list_optical_tubes(self._current_pier)
            except Exception:
                logger.exception("Could not load optical tubes for Pier %r", self._current_pier.name)

        combo.blockSignals(True)
        combo.clear()
        if tubes:
            for i, tube in enumerate(tubes):
                combo.addItem(_optical_tube_label(tube, i), i)
            if not 0 <= self._active_optics_position < len(tubes):
                self._active_optics_position = 0
            combo.setCurrentIndex(self._active_optics_position)
        else:
            combo.addItem("None defined — see Equipment > Optics")
            self._active_optics_position = 0
        combo.setEnabled(bool(tubes))
        combo.blockSignals(False)

        show = self._current_primary_section in _OPTICS_SECTIONS
        combo.setVisible(show)
        self._optics_label.setVisible(show)

    def _on_optics_activated(self: AppWindowState, index: int) -> None:
        position = self._optics_combo.itemData(index)
        if position is not None:
            self._active_optics_position = position
        self._push_context_to_devices()
        self._refresh_imaging_filters()
        self._refresh_focus_context()
        self._refresh_dark_availability()

    def _refresh_dark_availability(self: AppWindowState) -> None:
        """The Pier, optics or camera changed, or the screen did: the dark master shown as available
        on the Imaging and Solve screens may no longer match."""
        for holder in (self.__dict__.get("_imaging_ui"), self._device_pages.get("solve")):
            refresh = (holder or {}).get("refresh_dark_available")
            if refresh is not None:
                refresh()

    def _refresh_focus_context(self: AppWindowState) -> None:
        """Tell the Focus page the Optics selection changed, so it shows that tube's focuser."""
        focus = self._device_pages.get("focus") or {}
        page = focus.get("page")
        if page is not None:
            page.refresh_context()

    def _active_filter_wheel(self: AppWindowState):
        """The connected filter wheel that belongs to the active optical tube, or
        ``None``. A tube with a filter wheel associated on the Optics page owns
        it. If no tube on the Pier has one associated the wheel is unassigned, so
        it is offered to whichever tube is selected; if another tube owns it,
        this one has no wheel."""
        adapter = (self._device_pages.get("filter_wheel") or {}).get("adapter")
        if adapter is None or self._current_pier is None:
            return None
        from galileo.observatory import list_optical_tubes
        try:
            tubes = list_optical_tubes(self._current_pier)
        except Exception:
            logger.exception("Could not load optical tubes for Pier %r", self._current_pier.name)
            return adapter
        def has_wheel(tube) -> bool:
            return any(key.startswith("filter_wheel:") for key in (tube.associated or []))
        tube = self.active_optical_tube()
        if tube is not None and has_wheel(tube):
            return adapter
        return None if any(has_wheel(t) for t in tubes) else adapter

    def _active_camera_is_osc(self: AppWindowState) -> bool:
        """Whether the selected camera is set as one-shot colour on Equipment > Camera."""
        if self._current_pier is None:
            return False
        from galileo.observatory import get_device_config
        try:
            cfg = get_device_config(self._current_pier, "camera", slot=self._active_camera_slot)
        except Exception:
            logger.exception("Could not read whether the camera is one-shot colour")
            return False
        return bool(cfg is not None and cfg.is_osc)

    def _refresh_imaging_filters(self: AppWindowState) -> None:
        """Fill the Imaging page's Filter selector from the filter wheel that
        belongs to the active optical tube (see ``_active_filter_wheel``). The
        list is the wheel's own filter names, led by a blank for "no filter";
        with no wheel it is just the blank, and the box stays editable. Reads
        the names the adapter already holds rather than querying the device."""
        self._refresh_use_filter_offsets()
        combo = getattr(self, "_imaging_filter_combo", None)
        if combo is None:
            return
        wheel = self._active_filter_wheel()
        names = [str(n) for n in (getattr(wheel, "filter_names", None) or [])] if wheel is not None else []
        current = combo.currentText()
        osc = self._active_camera_is_osc()
        combo.blockSignals(True)
        combo.clear()
        combo.setEnabled(not osc)
        if osc:      # EQP-CAM-060: the Library's name for a colour camera's frames, as its flats are filed
            combo.addItem("OSC")
            combo.blockSignals(False)
            return
        combo.addItems(["", *names])
        position = getattr(wheel, "position", None)
        if current in names:
            combo.setCurrentText(current)
        elif isinstance(position, int) and 0 <= position < len(names):
            combo.setCurrentText(names[position])     # start on what the wheel is showing now
        combo.blockSignals(False)

    def _refresh_use_filter_offsets(self: AppWindowState) -> None:
        """Show the Pier's "Use Filter Offsets" choice on the Imaging page (on by default once the
        Filter Offsets assistant has produced offsets). Doesn't save, so the default stays a default."""
        check = getattr(self, "_imaging_use_offsets_check", None)
        if check is None:
            return
        from galileo.observatory import use_filter_offsets
        try:
            wanted = use_filter_offsets(self._current_pier)
        except Exception:
            logger.exception("Could not read the Use Filter Offsets setting")
            return
        check.blockSignals(True)
        check.setChecked(wanted)
        check.blockSignals(False)

    def _on_use_filter_offsets_toggled(self: AppWindowState, checked: bool) -> None:
        from galileo.observatory import set_use_filter_offsets
        set_use_filter_offsets(self._current_pier, checked)

    def _on_imaging_filter_activated(self: AppWindowState, _index: int = -1) -> None:
        """The user picked (or typed and confirmed) a filter on the Imaging page:
        move the active tube's wheel to that slot. Text that isn't one of the
        wheel's filters, or no wheel, leaves the box as a plain frame label. Runs
        the move on a worker thread; ``_refresh_imaging_filters`` doesn't fire
        this, so re-populating the list never moves the wheel."""
        from galileo.current_object import pier_key
        combo = getattr(self, "_imaging_filter_combo", None)
        wheel = self._active_filter_wheel()
        if combo is None or wheel is None:
            return
        names = [str(n) for n in (getattr(wheel, "filter_names", None) or [])]
        name = combo.currentText().strip()
        if name not in names or getattr(wheel, "position", None) == names.index(name):
            return
        key = pier_key(self._current_pier)
        if self._imaging_filter_threads.get(key) is not None:
            self._window.statusBar().showMessage("The filter wheel is still moving.", 4000)
            return
        index = names.index(name)
        position = getattr(wheel, "position", None)
        from_name = names[position] if isinstance(position, int) and 0 <= position < len(names) else None

        def done() -> None:
            self._imaging_filter_threads.pop(key, None)
            logger.info("Filter wheel: moved to %r (#%d)", name, index)
            self._window.statusBar().showMessage(f"Filter wheel at {name}.", 4000)
            apply_filter_focus_offset(self, from_name, name)

        def failed(message: str) -> None:
            self._imaging_filter_threads.pop(key, None)
            logger.error("Filter wheel move to %r (#%d) failed: %s", name, index, message)
            self._window.statusBar().showMessage("Filter change failed — see log.", 6000)

        thread = _FilterMoveThread(wheel, index, self._window)
        from PySide6.QtCore import Qt
        thread.finished_ok.connect(done, Qt.ConnectionType.QueuedConnection)
        thread.failed.connect(failed, Qt.ConnectionType.QueuedConnection)
        self._imaging_filter_threads[key] = thread
        self._window.statusBar().showMessage(f"Moving filter wheel to {name}…")
        thread.start()

    def active_optical_tube(self: AppWindowState, pier=None):
        """The optical tube currently chosen in the top-bar Optics selector,
        or ``None`` if the Pier has none defined. For a *pier* other than the
        selected one the selector says nothing, so its first tube is used."""
        from galileo.current_object import pier_key
        selected = self._current_pier
        pier = selected if pier is None else pier
        if pier is None:
            return None
        from galileo.observatory import list_optical_tubes
        try:
            tubes = list_optical_tubes(pier)
        except Exception:
            logger.exception("Could not load optical tubes for Pier %r", pier.name)
            return None
        position = self._active_optics_position if pier_key(pier) == pier_key(selected) else 0
        return tubes[position] if 0 <= position < len(tubes) else None

    def _refresh_camera_combo(self: AppWindowState) -> None:
        """Fill the top-bar Camera selector and show it on every screen that also chooses the
        optics (``_CAMERA_SECTIONS``). It is shown even when the Pier has only one camera: the
        screens that capture frames can do nothing without it, so which camera they will use — and
        whether it is connected — has to be visible rather than inferred. With none configured it
        stays visible but disabled, pointing at where to configure one."""
        from galileo.observatory import list_device_config_slots, get_device_config

        combo = self._camera_combo
        slots: list[str] = []
        if self._current_pier is not None:
            try:
                slots = list_device_config_slots(self._current_pier, "camera")
            except Exception:
                logger.exception("Could not load camera slots for Pier %r", self._current_pier.name)

        combo.blockSignals(True)
        combo.clear()
        for slot in slots:
            label = _camera_slot_label(slot)
            cfg = None
            if self._current_pier is not None:
                try:
                    cfg = get_device_config(self._current_pier, "camera", slot=slot)
                except Exception:
                    cfg = None
            if cfg is not None and cfg.device_name:
                label = f"{label} — {cfg.device_name}"
            if self._camera_backends.get(_camera_backend_key_for_slot(slot)) is None:
                # Without this the selector looks the same whether or not the camera answered,
                # and a screen refusing to capture looks like it has no reason to.
                label = f"{label} (not connected)"
            combo.addItem(label, slot)
        if not slots:
            combo.addItem("None configured — see Equipment > Camera")

        if self._active_camera_slot not in slots:
            self._active_camera_slot = slots[0] if slots else "primary"
        idx = slots.index(self._active_camera_slot) if self._active_camera_slot in slots else -1
        if idx >= 0:
            combo.setCurrentIndex(idx)
        combo.blockSignals(False)

        combo.setEnabled(bool(slots))
        show = self._current_primary_section in _CAMERA_SECTIONS
        combo.setVisible(show)
        self._camera_label.setVisible(show)

    def _on_camera_activated(self: AppWindowState, index: int) -> None:
        slot = self._camera_combo.itemData(index)
        if slot:
            self._active_camera_slot = slot
            self._apply_camera_imaging_defaults()
            self._refresh_dark_availability()

    def _apply_camera_imaging_defaults(self: AppWindowState) -> None:
        """Set the Imaging page's Gain and Offset from the active camera's saved defaults (Equipment >
        Camera). Called when a camera is chosen, the Pier changes, or the camera config is saved; a
        camera with no default set leaves the Imaging fields as they are."""
        focus_page = (self._device_pages.get("focus") or {}).get("page")
        if focus_page is not None:
            focus_page.apply_camera_defaults()     # the Focus screen's own Gain / Offset
        self._refresh_imaging_filters()            # fixed at OSC for a colour camera
        ui = self.__dict__.get("_imaging_ui")
        if not ui or self._current_pier is None:
            return
        from galileo.observatory import get_device_config
        try:
            cfg = get_device_config(self._current_pier, "camera", slot=self._active_camera_slot)
        except Exception:
            logger.exception("Could not load camera defaults for Pier %r", self._current_pier.name)
            return
        from galileo.camera_cooling import cooling_target
        ui["target_temp"].blockSignals(True)             # showing a saved Target is not setting one
        ui["target_temp"].setValue(cooling_target(cfg))
        ui["target_temp"].blockSignals(False)
        if cfg is None:
            return
        if cfg.default_gain is not None:
            ui["gain"].setValue(cfg.default_gain)
        if cfg.default_offset is not None:
            ui["offset"].setValue(cfg.default_offset)
