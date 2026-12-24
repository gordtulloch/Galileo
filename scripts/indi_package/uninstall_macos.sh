#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Remove the installed Galileo INDI package on macOS (ISRV-BIN-070, ISRV-BLD-120).
# This is packaged as uninstall.sh.
#
#     ~/.indiserver/.galileo-indi/uninstall.sh
#
# --dir DIR   remove the copy in DIR instead of ~/.indiserver
# --system    accepted, does nothing (there is no system step on macOS)
#
# The whole script is one function so that it is read in full before it deletes itself.

set -euo pipefail

main() {
    local dir="" path
    while [ $# -gt 0 ]; do
        case "$1" in
            --system) echo "Nothing to do: Galileo INDI on macOS has no system step."; return 0 ;;
            --root) shift 2 ;;
            --dir) dir="${2:?--dir needs a directory}"; shift 2 ;;
            *) echo "ERROR: unknown argument: $1" >&2; exit 1 ;;
        esac
    done

    [ "$(id -u)" -ne 0 ] || [ -n "$dir" ] || { echo "ERROR: run as your normal user, not root" >&2; exit 1; }
    local dest="${dir:-${GALILEO_INDI_HOME:-$HOME/.indiserver}}"
    local ustate="$dest/.galileo-indi"
    if [ ! -f "$ustate/manifest.txt" ]; then
        echo "Galileo INDI is not installed."
        return 0
    fi
    while IFS= read -r path; do
        case "/$path/" in //*|*/../*) continue ;; esac
        rm -f "${dest:?}/$path"
    done <"$ustate/manifest.txt"
    rm -rf "$ustate"
    find "$dest" -depth -mindepth 1 -type d -empty -delete 2>/dev/null || true
    rmdir "$dest" 2>/dev/null || true
    echo "Galileo INDI has been removed."
}

main "$@"
