# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""The "Dark available" label beside "Calibrate" (Imaging) and "Subtract dark" (Solve)."""

from __future__ import annotations

import logging
import os

from PySide6.QtWidgets import QLabel

from galileo import dark_master

logger = logging.getLogger(__name__)


def show_dark_availability(label: QLabel, telescope, instrument, exposure_s: float, binning_x=1, binning_y=1) -> bool:
    """Say on *label* whether the Library holds a dark master for this rig, exposure and binning, with
    the master (or what was looked for) as its tooltip. Returns whether there is one."""
    path = None
    try:
        if telescope and instrument:
            path = dark_master.find_dark_master_path(telescope, instrument, exposure_s, binning_x, binning_y)
    except Exception:
        logger.exception("Could not look for a dark master")
    label.setText("Dark available" if path else "No dark available")
    label.setStyleSheet("color: #31c24a;" if path else "")
    if path:
        tip = f"Dark master: {os.path.basename(path)}"
    elif telescope and instrument:
        tip = (f"No dark master found for {instrument} on {telescope} at {exposure_s:g} s, "
               f"bin {binning_x}x{binning_y}.")
    else:
        tip = "Set up the optical tube and camera (Equipment) so a dark master can be matched."
    label.setToolTip(tip)
    return path is not None


def show_calibration_availability(label: QLabel, telescope, instrument, exposure_s: float, filter_name: str,
                                  binning_x=1, binning_y=1) -> bool:
    """:func:`show_dark_availability`, saying as well whether there is a flat master for the filter. Returns
    whether there is a **dark**: a flat is only applied along with one."""
    dark = show_dark_availability(label, telescope, instrument, exposure_s, binning_x, binning_y)
    flat = None
    try:
        if telescope and instrument:
            flat = dark_master.find_flat_master_path(telescope, instrument, filter_name, binning_x, binning_y)
    except Exception:
        logger.exception("Could not look for a flat master")
    if dark:
        label.setText("Dark and flat available" if flat else "Dark available, no flat")
    else:
        label.setText("Flat available, no dark" if flat else "No dark or flat available")
    tip = label.toolTip()
    if telescope and instrument:
        through = f"filter {filter_name}" if filter_name else "no filter"
        tip += (f"\nFlat master: {os.path.basename(flat)}" if flat
                else f"\nNo flat master found for {through}, bin {binning_x}x{binning_y}.")
    if flat:
        tip += "\nThe flat is applied to Live Stack and mosaic stacks" + ("." if dark else ", only along with a dark.")
    label.setToolTip(tip)
    return dark
