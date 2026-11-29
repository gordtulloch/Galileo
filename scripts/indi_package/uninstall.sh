#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Remove the installed Galileo INDI package (ISRV-BIN-070).
#
#     sudo /opt/galileo-indi/.galileo-indi/uninstall.sh
#
# --root DIR  remove an installation made with `install.sh --root DIR` (testing).
#
# The whole script is one function so that it is read in full before it deletes itself.

set -euo pipefail

# Root reached with plain "su" keeps the user's PATH, without ldconfig and udevadm.
export PATH="$PATH:/usr/local/sbin:/usr/sbin:/sbin"

main() {
    local root="" path
    if [ "${1:-}" = "--root" ]; then
        root="${2:?--root needs a directory}"
    elif [ "$(id -u)" -ne 0 ]; then
        echo "ERROR: run as root (sudo, or su -c)" >&2
        exit 1
    fi

    local prefix="$root/opt/galileo-indi"
    local state="$prefix/.galileo-indi"
    local backup="$root/var/lib/galileo-indi/backup"
    if [ ! -f "$state/manifest.txt" ]; then
        echo "Galileo INDI is not installed."
        return 0
    fi

    while IFS= read -r path; do
        case "/$path/" in //*|*/../*) continue ;; esac
        rm -f "$root/$path"
    done <"$state/manifest.txt"

    if [ -d "$backup" ]; then
        (cd "$backup" && find . \( -type f -o -type l \) -print) | while IFS= read -r path; do
            path="${path#./}"
            mkdir -p "$(dirname "$root/$path")"
            cp -a "$backup/$path" "$root/$path"
            echo "Restored /$path"
        done
        rm -rf "$root/var/lib/galileo-indi"
    fi

    rm -rf "$state"
    if [ -d "$prefix" ]; then
        find "$prefix" -depth -type d -empty -delete
    fi

    if [ -z "$root" ]; then
        ldconfig
        if command -v udevadm >/dev/null; then
            udevadm control --reload-rules || true
        fi
    fi
    echo "Galileo INDI has been removed."
}

main "$@"
