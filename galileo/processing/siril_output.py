# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Gord Tulloch

"""Puts what Siril prints into Galileo's log, one ``SIRIL:`` line at a time."""

from __future__ import annotations

import logging
import subprocess
import threading
from typing import Any

logger = logging.getLogger(__name__)

# For a Popen whose output is to be logged; read as text, so that "\r" progress updates also end a line.
PIPED: dict[str, Any] = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "encoding": "utf-8",
                         "errors": "replace"}


def log_output(process: subprocess.Popen) -> None:
    """Log *process*'s output until it ends. The pipe must be drained, or Siril stops when it fills."""
    stream = getattr(process, "stdout", None)
    if stream is None:
        return

    def drain() -> None:
        try:
            with stream:
                for line in stream:
                    if line.strip():
                        logger.info("SIRIL: %s", line.rstrip())
        except (OSError, ValueError):
            logger.debug("Siril's output pipe closed", exc_info=True)

    threading.Thread(target=drain, daemon=True, name="siril-output").start()
