#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Remove the installed Galileo INDI package (ISRV-BIN-070).
#
#     ~/.indiserver/.galileo-indi/uninstall.sh            your copy (no root)
#     sudo /var/lib/galileo-indi/uninstall.sh --system    the USB rules, firmware and saved files
#
# --dir DIR   remove the user copy in DIR instead of ~/.indiserver
# --root DIR  with --system: remove what `install.sh --system --root DIR` installed (testing)
#
# The whole script is one function so that it is read in full before it deletes itself.

set -euo pipefail

# Root reached with plain "su" keeps the user's PATH, without udevadm.
export PATH="$PATH:/usr/local/sbin:/usr/sbin:/sbin"

main() {
    local system=0 root="" dir="" path
    while [ $# -gt 0 ]; do
        case "$1" in
            --system) system=1; shift ;;
            --root) root="${2:?--root needs a directory}"; shift 2 ;;
            --dir) dir="${2:?--dir needs a directory}"; shift 2 ;;
            *) echo "ERROR: unknown argument: $1" >&2; exit 1 ;;
        esac
    done

    if [ "$system" -eq 1 ]; then
        if [ -z "$root" ] && [ "$(id -u)" -ne 0 ]; then
            echo "ERROR: run as root (sudo, or su -c)" >&2
            exit 1
        fi
        local state="$root/var/lib/galileo-indi"
        local backup="$state/backup"
        if [ ! -f "$state/manifest.txt" ]; then
            echo "The system part of Galileo INDI is not installed."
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
        fi
        rm -rf "$state"
        if [ -z "$root" ] && command -v udevadm >/dev/null; then
            udevadm control --reload-rules || true
        fi
        echo "The system part of Galileo INDI has been removed."
        return 0
    fi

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
    if [ -f /var/lib/galileo-indi/system.env ]; then
        echo "Its USB rules and firmware remain: sudo /var/lib/galileo-indi/uninstall.sh --system"
    fi
}

main "$@"
