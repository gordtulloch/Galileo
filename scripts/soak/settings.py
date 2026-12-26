# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Where the soak test runs and what it talks to. Every value can be overridden by an environment variable."""
import os
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# The throw-away configuration, logs and work files. Kept outside the repository: it holds a copy of your settings.
WORK = Path(os.environ.get("SOAK_DIR") or Path(tempfile.gettempdir()) / "galileo-soak").resolve()
RUN = WORK / "run"
OUT = RUN / "out"

# The computer running the INDI simulators and PHD2.
HOST = os.environ.get("SOAK_HOST", "localhost")
INDI = (HOST, int(os.environ.get("SOAK_INDI_PORT", "7624")))
PHD2 = (os.environ.get("SOAK_PHD2_HOST", HOST), int(os.environ.get("SOAK_PHD2_PORT", "4400")))

# The Observatory and Pier in your Galileo configuration that point at the simulators.
OBSERVATORY = os.environ.get("SOAK_OBSERVATORY", "INDI Test")
PIER = os.environ.get("SOAK_PIER", "INDI Pier")
