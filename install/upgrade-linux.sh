#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
# Galileo Upgrade Script for Linux (Debian/Ubuntu)
# Manually pulls the latest code and refreshes Python dependencies.
# The desktop launcher (install/launch_galileo.sh) already does this
# automatically on every launch, so this script is for:
#   - updating without starting the app, or
#   - after local changes blocked the automatic update.
#
# Usage:  bash install/upgrade-linux.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(dirname "$SCRIPT_DIR")"
cd "$REPO_ROOT"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
info()    { echo -e "\033[0;32m$*\033[0m"; }
warn()    { echo -e "\033[0;33m$*\033[0m"; }
error()   { echo -e "\033[0;31m$*\033[0m" >&2; }

info "========================================"
info "Galileo Upgrade (Linux)"
info "========================================"
echo
info "Working directory: $REPO_ROOT"
echo

# ---------------------------------------------------------------------------
# git pull
# ---------------------------------------------------------------------------
if ! command -v git >/dev/null 2>&1; then
    error "git was not found on PATH."
    error "Install it with your package manager, e.g.:  sudo apt-get install git  /  sudo pacman -S git"
    exit 1
fi

info "Running: git pull"
if ! git pull; then
    error "git pull failed."
    error "Resolve any local changes or conflicts and try again."
    exit 1
fi
echo

# ---------------------------------------------------------------------------
# Dependency refresh
# ---------------------------------------------------------------------------
VENV_PYTHON="$REPO_ROOT/.venv/bin/python"
if [[ ! -x "$VENV_PYTHON" ]]; then
    warn "Virtual environment not found at $VENV_PYTHON."
    warn "Run install/install-linux.sh to perform a full installation first."
    exit 1
fi

# Packages with no prebuilt wheel for this Python (e.g. `sep` on 3.14) are
# compiled from source and need the interpreter's headers and a C compiler.
PY_VER="$("$VENV_PYTHON" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')"
BUILD_HINT="sudo apt-get install build-essential python${PY_VER}-dev   (Arch: sudo pacman -S base-devel)"
if ! "$VENV_PYTHON" -c 'import os, sysconfig, sys; sys.exit(0 if os.path.exists(os.path.join(sysconfig.get_paths()["include"], "Python.h")) else 1)' \
    || ! command -v cc >/dev/null 2>&1; then
    warn "The Python $PY_VER headers or a C compiler are missing. Dependencies without a"
    warn "prebuilt wheel for this Python will fail to build. Install them with:"
    warn "  $BUILD_HINT"
    echo
fi

info "Upgrading pip..."
"$VENV_PYTHON" -m pip install --upgrade pip

info "Refreshing Galileo and dependencies from pyproject.toml..."
if ! "$VENV_PYTHON" -m pip install --editable "$REPO_ROOT"; then
    error "Galileo or dependency installation failed. See the output above for details."
    error "If it reports 'Python.h: No such file or directory', run:"
    error "  $BUILD_HINT"
    exit 1
fi

echo
info "========================================"
info "Galileo upgrade complete!"
info "========================================"
echo
echo "Start Galileo with:  $REPO_ROOT/install/launch_galileo.sh"
echo
