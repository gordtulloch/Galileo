#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Install the Galileo INDI package unpacked beside this script (ISRV-BIN-050/060).
#
#     sudo ./install.sh          (without sudo:  su -c "$PWD/install.sh")
#
# Options:
#   --no-deps   do not run apt-get for the runtime libraries
#   --force     install even if the Linux release or architecture does not match
#   --root DIR  install under DIR instead of / (for testing: no root, no apt, no udev)

set -euo pipefail

# Root reached with plain "su" keeps the user's PATH, without ldconfig and udevadm.
export PATH="$PATH:/usr/local/sbin:/usr/sbin:/sbin"

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX_REL="opt/galileo-indi"

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

ROOT=""
DEPS=1
FORCE=0
while [ $# -gt 0 ]; do
    case "$1" in
        --root) ROOT="${2:-}"; [ -n "$ROOT" ] || die "--root needs a directory"; shift 2 ;;
        --no-deps) DEPS=0; shift ;;
        --force) FORCE=1; shift ;;
        *) die "unknown argument: $1" ;;
    esac
done

for needed in payload.tar package.env build-info.json apt-depends.txt uninstall.sh; do
    [ -f "$HERE/$needed" ] || die "the package is incomplete: $needed is missing"
done

env_value() { sed -n "s/^$1=//p" "$HERE/package.env"; }
CHANNEL="$(env_value CHANNEL)"
VERSION="$(env_value VERSION)"
OS_ID="$(env_value OS_ID)"
OS_VERSION="$(env_value OS_VERSION)"
ARCH="$(env_value ARCH)"

if [ -z "$ROOT" ]; then
    [ "$(id -u)" -eq 0 ] || die "run as root: sudo $0   (without sudo: su -c $0)"
    # shellcheck disable=SC1091
    . /etc/os-release
    if [ "$FORCE" -eq 0 ]; then
        [ "${ID:-}" = "$OS_ID" ] && [ "${VERSION_ID:-}" = "$OS_VERSION" ] ||
            die "this package is for $OS_ID $OS_VERSION (this is ${ID:-?} ${VERSION_ID:-?}); --force overrides"
        [ "$(dpkg --print-architecture)" = "$ARCH" ] || die "this package is for $ARCH; --force overrides"
    fi
    if [ "$DEPS" -eq 1 ]; then
        echo "==> Installing runtime libraries"
        apt-get update
        # shellcheck disable=SC2046
        apt-get install -y --no-install-recommends $(tr '\n' ' ' <"$HERE/apt-depends.txt")
    fi
fi

# Read the payload's file list and refuse anything that could escape the root.
LIST="$(mktemp)"
trap 'rm -f "$LIST"' EXIT
tar -tf "$HERE/payload.tar" >"$LIST"
while IFS= read -r path; do
    case "/$path/" in
        //*|*/../*) die "unsafe path in the package: $path" ;;
    esac
    case "$path" in
        bin/*|sbin/*|lib/*|lib64/*) die "package would write through a /usr symlink: $path" ;;
    esac
done <"$LIST"

STATE="$ROOT/$PREFIX_REL/.galileo-indi"
BACKUP="$ROOT/var/lib/galileo-indi/backup"

# Replace a previous installation: remove exactly what it installed. Its backups of
# files that were there before Galileo stay, for the eventual uninstall.
if [ -f "$STATE/manifest.txt" ]; then
    echo "==> Removing the installed version first"
    while IFS= read -r path; do
        case "/$path/" in //*|*/../*) continue ;; esac
        rm -f "$ROOT/$path"
    done <"$STATE/manifest.txt"
    if [ -d "$ROOT/$PREFIX_REL" ]; then
        find "$ROOT/$PREFIX_REL" -mindepth 1 -type d -empty -delete
    fi
fi

# Keep a copy of any file outside the prefix that is about to be overwritten.
while IFS= read -r path; do
    case "$path" in "$PREFIX_REL"/*) continue ;; esac
    if [ -e "$ROOT/$path" ] || [ -L "$ROOT/$path" ]; then
        if [ ! -e "$BACKUP/$path" ] && [ ! -L "$BACKUP/$path" ]; then
            echo "==> Saving existing /$path (restored on uninstall)"
            mkdir -p "$(dirname "$BACKUP/$path")"
            cp -a "$ROOT/$path" "$BACKUP/$path"
        fi
    fi
done <"$LIST"

echo "==> Installing Galileo INDI $VERSION ($CHANNEL)"
mkdir -p "${ROOT:-/}"
# The manifest is written first, so a failed extraction can still be uninstalled.
mkdir -p "$STATE"
cp "$LIST" "$STATE/manifest.txt"
tar -C "${ROOT:-/}" -xf "$HERE/payload.tar" --no-same-owner
cp "$HERE/build-info.json" "$HERE/package.env" "$HERE/uninstall.sh" "$STATE/"

if [ -z "$ROOT" ]; then
    ldconfig
    if [ -x "/$PREFIX_REL/bin/indi_pentax" ]; then
        setcap cap_sys_rawio+ep "/$PREFIX_REL/bin/indi_pentax" || echo "WARNING: setcap failed for indi_pentax"
    fi
    if command -v udevadm >/dev/null; then
        udevadm control --reload-rules && udevadm trigger || echo "WARNING: could not reload udev rules"
    fi
fi

cat <<EOF

Galileo INDI $VERSION ($CHANNEL) is installed in /$PREFIX_REL.
  * Reconnect USB devices so the new udev rules and firmware apply.
  * Serial devices need your user in the dialout group:
        sudo usermod -aG dialout ${SUDO_USER:-\$USER}      (then log out and in)
  * New login shells have /$PREFIX_REL/bin on PATH.
  * To remove it:  sudo /$PREFIX_REL/.galileo-indi/uninstall.sh
EOF
