#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Install the Galileo INDI package unpacked beside this script (ISRV-BIN-050/060).
#
# The package installs in two steps, so that nothing but the second needs root:
#
#     ./install.sh --user                  your own copy, in ~/.indiserver (no root)
#     sudo ./install.sh --system --user NAME
#                                          runtime libraries, USB rules and firmware, for the
#                                          user NAME (without sudo:  su -c "$PWD/install.sh ...")
#
# With no mode, the first is done. The Galileo plugin does it for you and shows the second.
#
# Options:
#   --user [NAME]  with --system: the user whose copy the USB rules point at
#   --dir DIR      install the user copy in DIR instead of ~/.indiserver
#   --no-deps      with --system: do not run apt-get for the runtime libraries
#   --force        with --system: install even if the Linux release or architecture does not match
#   --root DIR     with --system: work under DIR instead of / (for testing: no root, no apt, no udev)

set -euo pipefail

# Root reached with plain "su" keeps the user's PATH, without ldconfig and udevadm.
export PATH="$PATH:/usr/local/sbin:/usr/sbin:/sbin"

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLACEHOLDER="@GALILEO_INDI_PREFIX@"

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

MODE="user"
NAME=""
DIR=""
ROOT=""
DEPS=1
FORCE=0
while [ $# -gt 0 ]; do
    case "$1" in
        --system) MODE="system"; shift ;;
        --user)
            if [ -n "${2:-}" ] && [ "${2#-}" = "$2" ]; then NAME="$2"; shift 2; else shift; fi ;;
        --dir) DIR="${2:-}"; [ -n "$DIR" ] || die "--dir needs a directory"; shift 2 ;;
        --root) ROOT="${2:-}"; [ -n "$ROOT" ] || die "--root needs a directory"; shift 2 ;;
        --no-deps) DEPS=0; shift ;;
        --force) FORCE=1; shift ;;
        *) die "unknown argument: $1" ;;
    esac
done

for needed in payload.tar system.tar package.env build-info.json apt-depends.txt uninstall.sh; do
    [ -f "$HERE/$needed" ] || die "the package is incomplete or of an older kind: $needed is missing"
done

env_value() { sed -n "s/^$1=//p" "$HERE/package.env"; }
CHANNEL="$(env_value CHANNEL)"
VERSION="$(env_value VERSION)"
OS_ID="$(env_value OS_ID)"
OS_VERSION="$(env_value OS_VERSION)"
ARCH="$(env_value ARCH)"

# Refuse any archive entry that could land outside the folder it is unpacked into.
check_list() {
    local list="$1" path
    while IFS= read -r path; do
        case "/$path/" in
            //*|*/../*) die "unsafe path in the package: $path" ;;
        esac
    done <"$list"
}

# --- the user's copy ----------------------------------------------------------

user_install() {
    [ "$(id -u)" -ne 0 ] || [ -n "$DIR" ] ||
        die "run this as your normal user, not root. (The root step is: sudo $0 --system --user NAME)"
    local dest="${DIR:-${GALILEO_INDI_HOME:-$HOME/.indiserver}}"
    [ -n "$dest" ] && [ "$dest" != "/" ] || die "no folder to install in"
    local state="$dest/.galileo-indi" list
    list="$(mktemp)"
    trap "rm -f '$list'" EXIT
    tar -tf "$HERE/payload.tar" >"$list"
    check_list "$list"

    # Replace a previous installation: remove exactly what it installed.
    if [ -f "$state/manifest.txt" ]; then
        echo "==> Removing the installed version first"
        local path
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
    cp "$HERE/build-info.json" "$HERE/package.env" "$HERE/uninstall.sh" "$state/"
    chmod +x "$state/uninstall.sh"
    cat <<EOF

Galileo INDI $VERSION ($CHANNEL) is installed for $(id -un).
  * Cameras and other USB devices need the system step once:
        sudo $HERE/install.sh --system --user $(id -un)
  * To remove it:  $state/uninstall.sh
EOF
}

# --- the system part (root) ---------------------------------------------------

system_install() {
    [ -n "$NAME" ] || die "say whose copy this is: --system --user NAME"
    local home
    if [ -n "$ROOT" ]; then
        home="${DIR:-/home/$NAME}/.indiserver"
    else
        [ "$(id -u)" -eq 0 ] || die "run as root: sudo $0 --system --user $NAME   (without sudo: su -c \"$0 --system --user $NAME\")"
        home="$(getent passwd "$NAME" | cut -d: -f6)"
        [ -n "$home" ] || die "there is no user named $NAME"
        home="${DIR:-$home/.indiserver}"
        if [ "$FORCE" -eq 0 ]; then
            # Read in a subshell: os-release sets NAME and VERSION, which are ours.
            local this_os
            # shellcheck disable=SC1091
            this_os="$(. /etc/os-release && printf '%s %s' "${ID:-?}" "${VERSION_ID:-?}")"
            [ "$this_os" = "$OS_ID $OS_VERSION" ] ||
                die "this package is for $OS_ID $OS_VERSION (this is $this_os); --force overrides"
            [ "$(dpkg --print-architecture)" = "$ARCH" ] || die "this package is for $ARCH; --force overrides"
        fi
        if [ "$DEPS" -eq 1 ]; then
            echo "==> Installing runtime libraries"
            apt-get update
            # shellcheck disable=SC2046
            apt-get install -y --no-install-recommends $(tr '\n' ' ' <"$HERE/apt-depends.txt")
        fi
    fi

    local list state backup path
    list="$(mktemp)"
    trap "rm -f '$list'" EXIT
    tar -tf "$HERE/system.tar" >"$list"
    check_list "$list"
    while IFS= read -r path; do
        case "$path" in
            bin/*|sbin/*|lib/*|lib64/*) die "package would write through a /usr symlink: $path" ;;
        esac
    done <"$list"

    state="$ROOT/var/lib/galileo-indi"
    backup="$state/backup"
    if [ -f "$state/manifest.txt" ]; then
        echo "==> Removing the earlier system files first"
        while IFS= read -r path; do
            case "/$path/" in //*|*/../*) continue ;; esac
            rm -f "$ROOT/$path"
        done <"$state/manifest.txt"
    fi
    # Keep a copy of any file outside the user's folder that is about to be overwritten.
    while IFS= read -r path; do
        if [ -e "$ROOT/$path" ] || [ -L "$ROOT/$path" ]; then
            if [ ! -e "$backup/$path" ] && [ ! -L "$backup/$path" ]; then
                echo "==> Saving existing /$path (restored on uninstall)"
                mkdir -p "$(dirname "$backup/$path")"
                cp -a "$ROOT/$path" "$backup/$path"
            fi
        fi
    done <"$list"

    echo "==> Installing the USB rules and firmware"
    mkdir -p "${ROOT:-/}" "$state"
    cp "$list" "$state/manifest.txt"
    tar -C "${ROOT:-/}" -xf "$HERE/system.tar" --no-same-owner
    # The rules load firmware with the package's own fxload, which is in the user's copy.
    while IFS= read -r path; do
        case "$path" in *.rules) sed -i "s|$PLACEHOLDER|$home|g" "$ROOT/$path" ;; esac
    done <"$list"
    cp "$HERE/uninstall.sh" "$state/uninstall.sh"
    chmod +x "$state/uninstall.sh"
    printf 'BUILD=%s\nVERSION=%s\nCHANNEL=%s\nOWNER=%s\n' "$(env_value BUILD)" "$VERSION" "$CHANNEL" "$NAME" \
        >"$state/system.env"

    if [ -z "$ROOT" ]; then
        if [ -x "$home/bin/indi_pentax" ]; then
            setcap cap_sys_rawio+ep "$home/bin/indi_pentax" || echo "WARNING: setcap failed for indi_pentax"
        fi
        if command -v udevadm >/dev/null; then
            udevadm control --reload-rules && udevadm trigger || echo "WARNING: could not reload udev rules"
        fi
    fi

    cat <<EOF

The system part of Galileo INDI $VERSION is installed.
  * Reconnect USB devices so the new udev rules and firmware apply.
  * Serial devices need $NAME in the dialout group:
        sudo usermod -aG dialout $NAME      (then log out and in)
  * To remove it:  sudo $state/uninstall.sh --system
EOF
}

if [ "$MODE" = "system" ]; then system_install; else user_install; fi
