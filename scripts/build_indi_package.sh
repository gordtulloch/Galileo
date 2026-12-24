#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Build the Galileo INDI package for THIS machine and publish it to the website
# (ISRV-BLD-130). One command on any build machine:
#
#     bash scripts/build_indi_package.sh --key ~/.ssh/galileo-indi-signing
#     bash scripts/build_indi_package.sh --key KEY --channel latest
#
# It works out what this machine builds, runs the right script, then publishes:
#
#   machine                      build script                 website folder (slot)
#   macOS                        build_indi_package_macos.sh  mac-stable | mac-latest
#   Linux on x86-64              build_indi_package_linux.sh  linux_x64-stable | linux_x64-latest
#   Linux on ARM (Raspberry Pi)  build_indi_package_linux.sh  linux_rpi-stable | linux_rpi-latest
#
# "stable" is the newest INDI release, "latest" is INDI's current master (the nightly
# channel). The website holds ONE package per slot, so a new build REPLACES the one there:
# there are no folders per version or build to choose between. The version and build time
# are in the signed index, which the plugin reads.
#
# Publishing, in this order (nothing is changed on the website until the package is
# uploaded and its SHA-256 checked there):
#   1. Fetch the website's index.json and its signature, and check them.
#   2. Add this package to the index (replacing its slot) and sign it, with your key.
#   3. Upload the package into its slot folder under a temporary name, check its SHA-256
#      on the server, then rename it into place.
#   4. Upload the index and signature, keeping the previous pair as *.prev.
# A client that fetches between 3 and 4 sees a package that does not match its index,
# discards it and tries again later: nothing wrong is ever installed.
#
# The signing key is the owner's private key (see sign_indi_index.sh) and stays on THIS
# machine. Upload uses ssh/scp, so www.galileo-imaging.com (or --host) must accept your
# ssh key; put the user name in ~/.ssh/config or give --host USER@HOST.
#
#   --channel stable|latest   which slot family to build (default: stable); "nightly" = latest
#   --version TAG             stable only: build this INDI release instead of the newest
#   --allow-failures          package even if some drivers fail to build (recorded in the build record)
#   --skip-deps               do not install build dependencies
#   --no-upload               build only, publish nothing
#   --upload-only             publish the package built earlier for this machine and channel
#   --key FILE                the index signing key (or GALILEO_INDI_SIGNING_KEY)
#   --host [USER@]HOST        web server (default www.galileo-imaging.com, or GALILEO_INDI_HOST)
#   --remote-dir DIR          the indi folder on the server (default /var/www/galileo/indi)
#   --yes                     publish without asking first
#   --unattended              for cron: implies --yes, never prompts, fails at once if it would have to
#                             (see "Unattended builds" below)
#
# Unattended builds (cron). --unattended answers yes to everything, gives the job a usable PATH
# (Homebrew's), closes stdin, makes ssh/scp refuse to prompt, and checks BEFORE the long build that
# publishing can work: the signing key exists and has no passphrase, the server answers over ssh
# with a key (no password), and (Linux) sudo needs no password. Only one build runs at a time per
# machine (a second one exits at once). Example, nightly at 02:30 into a log:
#
#   30 2 * * *  /bin/bash $HOME/Galileo/scripts/build_indi_package.sh --unattended --channel latest \
#                 --allow-failures --key $HOME/.ssh/galileo-indi-signing >> $HOME/galileo-indi-build/cron.log 2>&1
#
# The key must be usable without anyone present, so use a key made for this machine (add its public
# half to indi_package/allowed_signers with sign_indi_index.sh keygen) rather than your main one, and
# keep it readable by this user only. Exit status is non-zero on any failure.
#
# Environment: BUILD_DIR, OUTPUT_DIR, JOBS, INDI_TARGET (mac, linux_x64 or linux_rpi: override
# the detection, e.g. for a 64-bit ARM machine that is not a Raspberry Pi).
#
# Written for the bash 3.2 and BSD tools that macOS ships.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=indi_package/target.sh
. "$SCRIPT_DIR/indi_package/target.sh"

DEFAULT_HOST="www.galileo-imaging.com"
DEFAULT_REMOTE_DIR="/var/www/galileo/indi"
SIGNING_SCRIPT="$SCRIPT_DIR/sign_indi_index.sh"
# The programs used to talk to the server; tests substitute their own.
SSH="${GALILEO_INDI_SSH:-ssh}"
SCP="${GALILEO_INDI_SCP:-scp}"

CHANNEL="stable"
BUILD_ARGS=()
UPLOAD=1
BUILD=1
KEY="${GALILEO_INDI_SIGNING_KEY:-}"
HOST="${GALILEO_INDI_HOST:-$DEFAULT_HOST}"
REMOTE_DIR="$DEFAULT_REMOTE_DIR"
ASSUME_YES=0
UNATTENDED=0
CLEANUP=()

log() { printf '\n==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

usage() { sed -n '5,/^# Written for/p' "${BASH_SOURCE[0]}" | sed '$d; s/^# \{0,1\}//'; }

parse_args() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --channel) CHANNEL="${2:-}"; shift 2 ;;
            --version) BUILD_ARGS+=(--version "${2:-}"); shift 2 ;;
            --allow-failures) BUILD_ARGS+=(--allow-failures); shift ;;
            --skip-deps) BUILD_ARGS+=(--skip-deps); shift ;;
            --no-upload) UPLOAD=0; shift ;;
            --upload-only) BUILD=0; shift ;;
            --key) KEY="${2:-}"; shift 2 ;;
            --host) HOST="${2:-}"; shift 2 ;;
            --remote-dir) REMOTE_DIR="${2:-}"; shift 2 ;;
            --yes) ASSUME_YES=1; shift ;;
            --unattended) UNATTENDED=1; ASSUME_YES=1; shift ;;
            -h|--help) usage; exit 0 ;;
            *) usage >&2; die "unknown argument: $1" ;;
        esac
    done
    case "$CHANNEL" in
        stable) ;;
        latest|nightly) CHANNEL="nightly" ;;
        *) die "--channel must be stable or latest" ;;
    esac
    [ "$UPLOAD" -eq 1 ] || [ "$BUILD" -eq 1 ] || die "--no-upload and --upload-only together leave nothing to do"
    [[ "$HOST" =~ ^([A-Za-z0-9._-]+@)?[A-Za-z0-9.-]+$ ]] || die "--host must be HOST or USER@HOST"
    # Used inside commands run on the server, so only plain path characters.
    [[ "$REMOTE_DIR" =~ ^/[A-Za-z0-9._/-]+$ ]] && [[ "$REMOTE_DIR" != *..* ]] || die "--remote-dir must be a plain absolute path"
}

cleanup() {
    local item
    for item in ${CLEANUP[@]+"${CLEANUP[@]}"}; do rm -rf "$item"; done
}

# One build at a time on this machine: they share the build folder and Homebrew/apt.
take_lock() {
    local lock="${BUILD_DIR:-$HOME/galileo-indi-build}/.build-lock" pid
    mkdir -p "$(dirname "$lock")"
    if ! mkdir "$lock" 2>/dev/null; then
        pid="$(cat "$lock/pid" 2>/dev/null || true)"
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            die "another build is running (process $pid); not starting a second one"
        fi
        echo "Removing the lock of a build that is no longer running."
        rm -rf "$lock"
        mkdir "$lock" || die "could not take the build lock $lock"
    fi
    echo "$$" >"$lock/pid"
    CLEANUP+=("$lock")
}

# Settings for a run nobody is watching.
setup_unattended() {
    export PATH="/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/local/sbin:$PATH"
    export NONINTERACTIVE=1 DEBIAN_FRONTEND=noninteractive HOMEBREW_NO_ENV_HINTS=1 GALILEO_UNATTENDED=1
    exec </dev/null
    SSH="$SSH -o BatchMode=yes -o ConnectTimeout=30"
    SCP="$SCP -o BatchMode=yes -o ConnectTimeout=30"
}

# Everything publishing needs, checked before the build so a long build is not wasted.
preflight() {
    [ -n "$KEY" ] || die "publishing needs your index signing key: --key FILE (or GALILEO_INDI_SIGNING_KEY); see sign_indi_index.sh"
    [ -f "$KEY" ] || die "no key file: $KEY"
    command -v ssh-keygen >/dev/null || die "ssh-keygen is needed to sign the index"
    if [ "$UNATTENDED" -eq 1 ]; then
        ssh-keygen -y -P "" -f "$KEY" >/dev/null 2>&1 ||
            die "the signing key $KEY has a passphrase, which an unattended run cannot give. Use a key without one (see the notes on unattended builds)"
    fi
    if ! $SSH "$HOST" true >/dev/null 2>&1; then
        [ "$UNATTENDED" -eq 0 ] || die "cannot log in to $HOST with ssh without a password; fix that first (a key in ~/.ssh, and the host in known_hosts)"
        die "cannot log in to $HOST with ssh"
    fi
}

build_script_for() {
    case "$1" in
        mac) echo "$SCRIPT_DIR/build_indi_package_macos.sh" ;;
        linux_x64|linux_rpi) echo "$SCRIPT_DIR/build_indi_package_linux.sh" ;;
    esac
}

sha256_of() { shasum -a 256 "$1" | cut -d' ' -f1; }

# publish <package.tar.gz>: sign the index with the package in its slot, upload both.
publish() {
    local package="$1" slot="$2"
    local entry="${package%.tar.gz}.index-entry.json" name
    name="$(basename "$package")"
    [ -f "$package" ] && [ -f "$entry" ] ||
        die "no built package for $slot ($package). Build it first (leave out --upload-only)"
    [ "$name" = "galileo-indi-$slot.tar.gz" ] || die "$name is not named for the slot $slot"
    local version size
    version="$(sed -n 's/.*"version": "\([^"]*\)".*/\1/p' "$entry" | head -n 1)"
    size="$(wc -c <"$package" | tr -d ' ')"
    local remote_slot="$REMOTE_DIR/$slot" remote_file="$REMOTE_DIR/$slot/$name"
    cat <<EOF

Ready to publish to the website:
    slot        $slot
    package     $name  (INDI $version, $size bytes)
    server      $HOST
    replaces    $remote_file
    index       $REMOTE_DIR/index.json (re-signed with $KEY)
EOF
    if [ "$ASSUME_YES" -eq 0 ]; then
        local answer
        read -r -p "Replace what is there now? [y/N] " answer </dev/tty || answer=""
        case "$answer" in y|Y|yes|YES) ;; *) die "not published" ;; esac
    fi

    local work
    work="$(mktemp -d)"
    CLEANUP+=("$work")

    log "Fetching the website's index"
    if $SSH "$HOST" "test -f '$REMOTE_DIR/index.json'"; then
        $SCP -q "$HOST:$REMOTE_DIR/index.json" "$work/index.json" ||
            die "could not fetch $REMOTE_DIR/index.json"
        $SCP -q "$HOST:$REMOTE_DIR/index.json.sig" "$work/index.json.sig" ||
            die "the server has an index with no signature; check it before publishing"
    else
        echo "The server has no index yet: starting a new one."
    fi

    log "Adding the package to the index and signing it"
    bash "$SIGNING_SCRIPT" sign --key "$KEY" --index "$work/index.json" --add "$package"

    log "Uploading the package to $slot"
    $SSH "$HOST" "mkdir -p '$remote_slot' && chmod 755 '$remote_slot'"
    $SCP -q "$package" "$HOST:$remote_file.part"
    local remote_hash local_hash
    local_hash="$(sha256_of "$package")"
    remote_hash="$($SSH "$HOST" "sha256sum '$remote_file.part'" | cut -d' ' -f1)"
    if [ "$remote_hash" != "$local_hash" ]; then
        $SSH "$HOST" "rm -f '$remote_file.part'" || true
        die "the uploaded file's SHA-256 on the server ($remote_hash) is not the local one ($local_hash); nothing was changed"
    fi
    $SSH "$HOST" "chmod 644 '$remote_file.part' && mv -f '$remote_file.part' '$remote_file'"

    log "Uploading the signed index"
    $SCP -q "$work/index.json" "$HOST:$REMOTE_DIR/index.json.new"
    $SCP -q "$work/index.json.sig" "$HOST:$REMOTE_DIR/index.json.sig.new"
    $SSH "$HOST" "cd '$REMOTE_DIR' && chmod 644 index.json.new index.json.sig.new &&
        { [ ! -f index.json ] || cp -p index.json index.json.prev; } &&
        { [ ! -f index.json.sig ] || cp -p index.json.sig index.json.sig.prev; } &&
        mv -f index.json.new index.json && mv -f index.json.sig.new index.json.sig"

    log "Published"
    echo "$slot now holds INDI $version: https://$(printf '%s' "$HOST" | sed 's/^.*@//')/indi/$slot/$name"
}

main() {
    parse_args "$@"
    local target slot script out
    trap cleanup EXIT
    [ "$UNATTENDED" -eq 0 ] || setup_unattended
    take_lock
    target="$(indi_target)" || exit 1
    slot="$(indi_slot "$target" "$CHANNEL")" || exit 1
    script="$(build_script_for "$target")"
    out="${OUTPUT_DIR:-${BUILD_DIR:-$HOME/galileo-indi-build}/dist}"
    log "This machine builds $target; channel $CHANNEL goes to the website slot $slot ($(date '+%Y-%m-%d %H:%M'))"
    [ "$UPLOAD" -eq 0 ] || preflight
    if [ "$BUILD" -eq 1 ]; then
        export OUTPUT_DIR="$out"
        INDI_TARGET="$target" bash "$script" --channel "$CHANNEL" ${BUILD_ARGS[@]+"${BUILD_ARGS[@]}"}
    fi
    if [ "$UPLOAD" -eq 1 ]; then
        publish "$out/galileo-indi-$slot.tar.gz" "$slot"
    else
        echo "Built, not published (--no-upload): $out/galileo-indi-$slot.tar.gz"
    fi
}

# Sourcing the script (for tests) defines the functions without building anything.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
fi
