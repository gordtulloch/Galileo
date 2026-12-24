# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Which package this machine builds, and the website folder ("slot") it goes in
# (ISRV-BLD-130). Sourced by build_indi_package*.sh; works in the bash 3.2 of macOS.
#
#   target: mac | linux_x64 | linux_rpi      (INDI_TARGET overrides the detection)
#   slot:   <target>-stable | <target>-latest ("latest" is the nightly channel)
#
# The website holds exactly one package per slot, and a new build replaces it.

INDI_TARGETS="mac linux_x64 linux_rpi"

# The target for this machine, or non-zero with a message on stderr.
indi_target() {
    local t="${INDI_TARGET:-}"
    if [ -z "$t" ]; then
        case "$(uname -s)" in
            Darwin) t="mac" ;;
            Linux)
                # Any ARM Linux is "linux_rpi": Raspberry Pi OS is what that package is for.
                case "$(uname -m)" in
                    x86_64|amd64) t="linux_x64" ;;
                    aarch64|arm64|armv7l|armv6l|armhf) t="linux_rpi" ;;
                    *) echo "ERROR: no INDI package is built for $(uname -m) processors" >&2; return 1 ;;
                esac ;;
            *) echo "ERROR: no INDI package is built for $(uname -s)" >&2; return 1 ;;
        esac
    fi
    case " $INDI_TARGETS " in
        *" $t "*) printf '%s\n' "$t" ;;
        *) echo "ERROR: unknown target '$t' (one of: $INDI_TARGETS)" >&2; return 1 ;;
    esac
}

# indi_slot <target> <channel: stable|nightly|latest>
indi_slot() {
    case "$2" in
        stable) printf '%s-stable\n' "$1" ;;
        nightly|latest) printf '%s-latest\n' "$1" ;;
        *) echo "ERROR: channel must be stable or latest (nightly)" >&2; return 1 ;;
    esac
}
