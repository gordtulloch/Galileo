#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Install the Galileo INDI package for macOS unpacked beside this script
# (ISRV-BIN-050/060, ISRV-BLD-120). This is packaged as install.sh.
#
#     ./install.sh            your own copy, in ~/.indiserver (no root)
#
# macOS needs no USB rules, firmware step or system libraries: every library the
# programs need is in the package. For the plugin's sake, "--system" is accepted and
# does nothing.
#
# Options:
#   --dir DIR   install in DIR instead of ~/.indiserver
#   --force     install even if this Mac is older than the one the package was built on,
#               or has another kind of processor
#   --system    accepted, does nothing (there is no system step on macOS)
#   --user [N]  accepted with --system, ignored
#
# Written for the bash 3.2 and BSD tools that macOS ships.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

DIR=""
FORCE=0
SYSTEM=0
while [ $# -gt 0 ]; do
    case "$1" in
        --system) SYSTEM=1; shift ;;
        --user)
            if [ -n "${2:-}" ] && [ "${2#-}" = "$2" ]; then shift 2; else shift; fi ;;
        --dir) DIR="${2:-}"; [ -n "$DIR" ] || die "--dir needs a directory"; shift 2 ;;
        --force) FORCE=1; shift ;;
        *) die "unknown argument: $1" ;;
    esac
done

if [ "$SYSTEM" -eq 1 ]; then
    echo "Nothing to do: Galileo INDI on macOS has no system step."
    exit 0
fi

for needed in payload.tar package.env build-info.json uninstall.sh; do
    [ -f "$HERE/$needed" ] || die "the package is incomplete or of an older kind: $needed is missing"
done
[ "$(uname -s)" = "Darwin" ] || die "this package is for macOS"

env_value() { sed -n "s/^$1=//p" "$HERE/package.env"; }
CHANNEL="$(env_value CHANNEL)"
VERSION="$(env_value VERSION)"
OS_VERSION="$(env_value OS_VERSION)"
ARCH="$(env_value ARCH)"

if [ "$FORCE" -eq 0 ]; then
    this_arch="$(uname -m)"
    [ "$this_arch" != "x86_64" ] || this_arch="amd64"
    [ "$this_arch" = "$ARCH" ] || die "this package is for $ARCH (this Mac is $this_arch); --force overrides"
    this_major="$(sw_vers -productVersion | cut -d. -f1)"
    [ "$this_major" -ge "$OS_VERSION" ] ||
        die "this package was built on macOS $OS_VERSION and needs that or newer (this is macOS $this_major); --force overrides"
fi

# Refuse any archive entry that could land outside the folder it is unpacked into.
check_list() {
    local path
    while IFS= read -r path; do
        case "/$path/" in
            //*|*/../*) die "unsafe path in the package: $path" ;;
        esac
    done <"$1"
}

[ "$(id -u)" -ne 0 ] || [ -n "$DIR" ] || die "run this as your normal user, not root"
dest="${DIR:-${GALILEO_INDI_HOME:-$HOME/.indiserver}}"
[ -n "$dest" ] && [ "$dest" != "/" ] || die "no folder to install in"
state="$dest/.galileo-indi"
list="$(mktemp)"
trap "rm -f '$list'" EXIT
tar -tf "$HERE/payload.tar" >"$list"
check_list "$list"

# Replace a previous installation: remove exactly what it installed.
if [ -f "$state/manifest.txt" ]; then
    echo "==> Removing the installed version first"
    while IFS= read -r path; do
        case "/$path/" in //*|*/../*) continue ;; esac
        rm -f "${dest:?}/$path"
    done <"$state/manifest.txt"
    find "$dest" -mindepth 1 -type d -empty -delete 2>/dev/null || true
fi

echo "==> Installing Galileo INDI $VERSION ($CHANNEL)"
mkdir -p "$state"
# The manifest is written first, so a failed extraction can still be uninstalled.
cp "$list" "$state/manifest.txt"
tar -C "$dest" -xf "$HERE/payload.tar" --no-same-owner --no-same-permissions
# A package that came through a browser carries a quarantine mark that would make
# Gatekeeper refuse each program separately.
xattr -dr com.apple.quarantine "$dest" 2>/dev/null || true
cp "$HERE/build-info.json" "$HERE/package.env" "$HERE/uninstall.sh" "$state/"
chmod +x "$state/uninstall.sh"
cat <<DONE

Galileo INDI $VERSION ($CHANNEL) is installed for $(id -un).
  * To remove it:  $state/uninstall.sh
DONE
