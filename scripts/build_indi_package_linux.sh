#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Build a complete INDI install package for LINUX (indiserver, core drivers, every 3rd-party
# driver that can be built for this machine) as a tarball with an installer, for
# upload to the Galileo website.
#
# Design: docs/plugins/indi_server/{PSD,SRS,SDD,RTM}.md (requirements ISRV-BLD-*).
# Based on the astro-soft-build scripts by Dusan Poizl
# (https://gitea.nouspiro.space/nou/astro-soft-build.git, permissive licence):
# the same sources, build order, compiler workarounds and bundled FX3 fxload.
#
# Run on a dedicated Debian 12 or 13, or Ubuntu 26.04, build machine or VM, as a
# normal user with sudo. The package only suits the release it was built on.
# For a Mac, use build_indi_package_macos.sh instead (this script needs apt, udev, ELF).
#
#     bash scripts/build_indi_package_linux.sh                    # latest stable release
#     bash scripts/build_indi_package_linux.sh --channel nightly  # today's master
#     bash scripts/build_indi_package_linux.sh --help
#
# The build installs into /opt/galileo-indi (and udev rules / firmware into the
# system) on the build machine, so do not use a machine whose INDI you care about.
# The package itself does not need /opt: its programs find their libraries relative to
# themselves, and the plugin installs it in the user's ~/.indiserver without root.
# Only the source commits listed in indi_package/sources.lock are built (nightly
# INDI itself excepted). This script uploads nothing: build_indi_package.sh runs it and then publishes the
# result (upload, signed index) to the website slot named for this machine and channel.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE_DIR="$SCRIPT_DIR/indi_package"
# shellcheck source=indi_package/target.sh
. "$TEMPLATE_DIR/target.sh"
# shellcheck source=indi_package/gsc.sh
. "$TEMPLATE_DIR/gsc.sh"

PREFIX="/opt/galileo-indi"
SUPPORTED_RELEASES="debian-12 debian-13 ubuntu-26.04"
OS_RELEASE_FILE="/etc/os-release"
UDEV_DIR="/usr/lib/udev/rules.d"

INDI_REPO="https://github.com/indilib/indi.git"
INDI_3RD_REPO="https://github.com/indilib/indi-3rdparty.git"
LIBXISF_REPO="https://gitea.nouspiro.space/nou/libXISF.git"
ASTRO_SOFT_REPO="https://gitea.nouspiro.space/nou/astro-soft-build.git"
AHP_XC_REPO="https://github.com/ahp-electronics/libahp-xc.git"
AHP_GT_REPO="https://github.com/ahp-electronics/libahp-gt.git"
LIBXISF_VERSION="v0.2.13"             # as pinned by nou's build-soft-stable.sh
LOCK_FILE="$TEMPLATE_DIR/sources.lock" # the commits that may be built

CHANNEL="stable"
VERSION_OVERRIDE=""
ALLOW_FAILURES=0
SKIP_DEPS=0

BUILT=()
FAILED=()
SKIPPED=()
SOURCES=()

log()  { printf '\n==> %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<EOF
Usage: $0 [--channel stable|latest] [--version TAG] [--allow-failures] [--skip-deps]

  --channel         stable (default): the latest INDI release tag.
                    latest (or nightly): the current master branch of INDI and indi-3rdparty.
  --version TAG     stable only: build this release tag (e.g. v2.2.5).
  --allow-failures  package even if some 3rd-party components fail to build
                    (they are listed in the build record). Without it, a failure
                    stops the run before packaging.
  --skip-deps       do not run apt-get (build dependencies already installed).

Environment:
  BUILD_DIR   where sources and builds are kept (default: \$HOME/galileo-indi-build)
  OUTPUT_DIR  where the package is written      (default: \$BUILD_DIR/dist)
  JOBS        parallel compile jobs             (default: CPUs, 2 if low on memory)
EOF
}

parse_args() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --channel) CHANNEL="${2:-}"; shift 2 ;;
            --version) VERSION_OVERRIDE="${2:-}"; shift 2 ;;
            --allow-failures) ALLOW_FAILURES=1; shift ;;
            --skip-deps) SKIP_DEPS=1; shift ;;
            -h|--help) usage; exit 0 ;;
            *) usage >&2; die "unknown argument: $1" ;;
        esac
    done
    case "$CHANNEL" in
        stable|nightly) ;;
        latest) CHANNEL="nightly" ;;
        *) die "--channel must be stable or latest (nightly)" ;;
    esac
    if [ -n "$VERSION_OVERRIDE" ] && [ "$CHANNEL" != "stable" ]; then
        die "--version only applies to the stable channel"
    fi
}

# --- versions -----------------------------------------------------------------

# Release tags (vX.Y.Z or vX.Y.Z.W) from a list of tag names on stdin, oldest first.
release_tags() { grep -E '^v[0-9]+\.[0-9]+\.[0-9]+(\.[0-9]+)?$' | sort -V; }

# The indi-3rdparty tag that goes with an INDI tag: the newest one sharing
# major.minor.patch (the two repositories do not always cut the same point releases).
# $1 = INDI tag; release tags of indi-3rdparty on stdin. Empty if none matches.
matching_3rd_tag() {
    local base
    base="$(printf '%s' "$1" | cut -d. -f1-3)"
    release_tags | awk -v b="$base" '$0 == b || index($0, b ".") == 1' | tail -n 1
}

remote_tags() { git ls-remote --tags --refs "$1" | awk -F/ '{print $NF}'; }

# The commit listed for <name> <version> in sources.lock; empty if there is none.
pinned_commit() {
    awk -v n="$1" -v v="$2" '{ sub(/\r$/, "") } $1 == n && $2 == v { print $3 }' "$LOCK_FILE"
}

# The commit a remote tag points to (the peeled one for an annotated tag).
tag_commit() {
    git ls-remote "$1" "refs/tags/$2" "refs/tags/$2^{}" |
        awk '/\^\{\}$/ { peeled = $1; next } { plain = $1 } END { print peeled ? peeled : plain }'
}

# require_pin <variable> <name> <version> <url>: set <variable> to the listed
# commit, or stop and say what to review and add.
require_pin() {
    local commit
    commit="$(pinned_commit "$2" "$3")"
    if [[ ! "$commit" =~ ^[0-9a-f]{40}$ ]]; then
        printf 'To build it, review the source, then add this line to %s:\n' "$LOCK_FILE" >&2
        if [ "$3" = "-" ]; then
            printf '  %s  -  <commit>   (from %s)\n' "$2" "$4" >&2
        else
            printf '  %s  %s  %s   (from %s)\n' "$2" "$3" "$(tag_commit "$4" "$3")" "$4" >&2
        fi
        die "$2 $3 has no single full commit in sources.lock"
    fi
    printf -v "$1" '%s' "$commit"
}

resolve_refs() {
    require_pin LIBXISF_COMMIT libXISF "$LIBXISF_VERSION" "$LIBXISF_REPO"
    require_pin FXLOAD_COMMIT astro-soft-build - "$ASTRO_SOFT_REPO"
    require_pin AHP_XC_COMMIT libahp-xc - "$AHP_XC_REPO"
    require_pin AHP_GT_COMMIT libahp-gt - "$AHP_GT_REPO"
    if [ "$CHANNEL" = "nightly" ]; then
        # Nightly INDI is whatever master holds: it cannot be reviewed in advance.
        INDI_REF="master"; INDI_3RD_REF="master"
        INDI_COMMIT=""; INDI_3RD_COMMIT=""
        return
    fi
    INDI_REF="${VERSION_OVERRIDE:-$(remote_tags "$INDI_REPO" | release_tags | tail -n 1)}"
    [ -n "$INDI_REF" ] || die "could not find an INDI release tag"
    INDI_3RD_REF="$(remote_tags "$INDI_3RD_REPO" | matching_3rd_tag "$INDI_REF")"
    [ -n "$INDI_3RD_REF" ] || die "no indi-3rdparty release matches INDI $INDI_REF"
    require_pin INDI_COMMIT indi "$INDI_REF" "$INDI_REPO"
    require_pin INDI_3RD_COMMIT indi-3rdparty "$INDI_3RD_REF" "$INDI_3RD_REPO"
}

# fetch_source <dir> <url> <ref> [commit]: shallow checkout of exactly <ref>.
# With <commit>, stop the whole run if anything else arrives.
fetch_source() {
    local dir="$SRC_DIR/$1" url="$2" ref="$3" expected="${4:-}" head
    log "Fetching $1 ($ref)"
    if [ ! -d "$dir/.git" ]; then
        git init -q "$dir" || return 1
        git -C "$dir" remote add origin "$url" || return 1
    fi
    if [[ "$ref" =~ ^[0-9a-f]{40}$ ]]; then
        # Not every server hands out a bare commit: fall back to the whole history.
        git -C "$dir" fetch -q --depth 1 origin "$ref" 2>/dev/null ||
            git -C "$dir" fetch -q --tags origin || return 1
        git -C "$dir" checkout -q -f --detach "$ref" || return 1
    else
        git -C "$dir" fetch -q --depth 1 origin "$ref" || return 1
        git -C "$dir" checkout -q -f --detach FETCH_HEAD || return 1
    fi
    # Nothing left over from an earlier run may end up in the build.
    git -C "$dir" clean -q -f -d -x || return 1
    head="$(git -C "$dir" rev-parse HEAD)" || return 1
    if [ -n "$expected" ] && [ "$head" != "$expected" ]; then
        die "$1 ($ref) is commit $head but sources.lock says $expected. The source has changed: do not build it until you know why"
    fi
    SOURCES+=("$1|$url|$ref|$head")
}

# --- build machine ------------------------------------------------------------

# Set OS_ID and OS_VERSION, or stop if the build is not supported on this release.
detect_os() {
    [ -r "$OS_RELEASE_FILE" ] || die "cannot tell which Linux this is ($OS_RELEASE_FILE)"
    # shellcheck disable=SC1090
    . "$OS_RELEASE_FILE"
    OS_ID="${ID:-unknown}"
    OS_VERSION="${VERSION_ID:-unknown}"
    case " $SUPPORTED_RELEASES " in
        *" $OS_ID-$OS_VERSION "*) ;;
        *) die "cannot build on $OS_ID $OS_VERSION. Supported: $SUPPORTED_RELEASES" ;;
    esac
}

check_host() {
    [ "$(id -u)" -ne 0 ] || die "run as a normal user; the script calls sudo itself"
    detect_os
    command -v sudo >/dev/null ||
        die "sudo is not installed. As root: apt-get install sudo && usermod -aG sudo <your user>, then log in again"
    ARCH="$(dpkg --print-architecture)"
    local pkg
    for pkg in indi-bin libindi-dev libindi1 libindidriver2; do
        if dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null | grep -q 'install ok installed'; then
            die "the distribution package '$pkg' is installed; it would leak into the build. Remove it or use a clean machine"
        fi
    done
    if [ -e "$PREFIX" ] && [ ! -e "$PREFIX/.build-tree" ]; then
        die "$PREFIX exists and was not created by this script (an installed package?). Uninstall it first"
    fi
    [ -f "$TEMPLATE_DIR/install.sh" ] && [ -f "$TEMPLATE_DIR/uninstall.sh" ] && [ -f "$LOCK_FILE" ] ||
        die "installer templates or sources.lock are missing from $TEMPLATE_DIR"
}

start_sudo_keepalive() {
    if [ -n "${GALILEO_UNATTENDED:-}" ]; then
        sudo -n true 2>/dev/null || die "an unattended build needs sudo without a password for this user (sudoers NOPASSWD)"
    fi
    sudo -v || die "sudo is required"
    ( while kill -0 "$$" 2>/dev/null; do sudo -n true 2>/dev/null || true; sleep 50; done ) &
    SUDO_KEEPALIVE_PID=$!
    trap 'kill "$SUDO_KEEPALIVE_PID" 2>/dev/null || true' EXIT
}

# Build dependencies: nou's install-dependencies.sh minus KStars/PHD2, plus what
# the drivers that nou leaves off need (aravis, Qt, NUT, MQTT, gpiod, ...).
REQUIRED_DEPS=(
    build-essential cmake git pkg-config python3 file libcap2-bin patchelf
    libnova-dev libcfitsio-dev libusb-1.0-0-dev zlib1g-dev libgsl-dev libjpeg-dev
    libcurl4-gnutls-dev libtiff-dev libfftw3-dev libev-dev libudev-dev
)
OPTIONAL_DEPS=(
    libusb-dev libftdi-dev libftdi1-dev libgps-dev libraw-dev libdc1394-dev libgphoto2-dev
    libboost-dev libboost-regex-dev libboost-program-options-dev librtlsdr-dev liblimesuite-dev
    libavcodec-dev libavdevice-dev libavformat-dev libavutil-dev libswscale-dev libzmq3-dev
    libtheora-dev libogg-dev liberfa-dev liblz4-dev libzstd-dev libpugixml-dev libhidapi-dev
    nlohmann-json3-dev libaravis-dev libglib2.0-dev qt6-base-dev libssl-dev libnutclient-dev
    libmosquitto-dev libgpiod-dev libexif-dev libltdl-dev libgd-dev libxml2-dev
    libbluetooth-dev libdbus-1-dev libgpmg1-dev libcamera-dev
    libpigpiod-if-dev  # indi-rpi-gpio and indi-asi-power (Raspberry Pi GPIO)
)

install_build_deps() {
    [ "$SKIP_DEPS" -eq 0 ] || return 0
    log "Installing build dependencies"
    sudo apt-get update
    sudo apt-get install -y "${REQUIRED_DEPS[@]}"
    local pkg policy available=()
    for pkg in "${OPTIONAL_DEPS[@]}"; do
        # Not a pipe into grep -q: it exits at the match, apt-cache is then killed
        # while still writing, and pipefail reports the package as missing.
        policy="$(LC_ALL=C apt-cache policy "$pkg" 2>/dev/null || true)"
        if grep -q 'Candidate: [^(]' <<<"$policy"; then
            available+=("$pkg")
        else
            warn "build dependency not available on this release: $pkg"
        fi
    done
    sudo apt-get install -y "${available[@]}"
}

# Remove what a previous run of this script put on the build machine, so that an
# old header or library cannot be picked up (nou deletes via install manifests).
clean_previous_build_install() {
    local list="$BASE_DIR/installed-files.txt" path
    if [ -f "$list" ]; then
        log "Removing files installed by the previous build"
        while IFS= read -r path; do
            case "$path" in ""|*..*) continue ;; esac
            if ! dpkg -S "/$path" >/dev/null 2>&1; then sudo rm -f "/$path"; fi
        done < "$list"
    fi
    [ ! -e "$PREFIX/.build-tree" ] || sudo rm -rf "$PREFIX"
    sudo mkdir -p "$PREFIX/lib"
    sudo touch "$PREFIX/.build-tree"
    printf '%s\n' "$PREFIX/lib" | sudo tee /etc/ld.so.conf.d/galileo-indi.conf >/dev/null
}

# --- building -----------------------------------------------------------------

setup_build_env() {
    JOBS="${JOBS:-$(nproc)}"
    if [ -z "${JOBS_FORCED:-}" ] && [ "$(awk '/MemTotal/ {print $2}' /proc/meminfo)" -lt 5000000 ] && [ "$JOBS" -gt 2 ]; then
        warn "low memory: limiting to 2 jobs"
        JOBS=2
    fi
    # nou's flags without -march=native: the package must run on other machines.
    export CFLAGS="-w -Wno-psabi -D_FILE_OFFSET_BITS=64 -I$PREFIX/include"
    export CXXFLAGS="$CFLAGS"
    export LDFLAGS="-L$PREFIX/lib -Wl,-rpath,$PREFIX/lib"
    export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig:$PREFIX/share/pkgconfig"
    export PATH="$PREFIX/bin:$PATH"
}

# cmake_component <name> <source dir> [cmake args...]
# Configure, compile, install into the staging tree (what gets packaged) and into
# the build machine (what later components compile against). Returns non-zero on failure.
cmake_component() {
    local name="$1" src="$2" bdir="$BUILD_ROOT/$1" logfile="$LOG_DIR/$1.log"
    shift 2
    log "Building $name"
    : > "$logfile"
    if ! cmake -S "$src" -B "$bdir" \
            -DCMAKE_BUILD_TYPE=Release \
            -DCMAKE_INSTALL_PREFIX="$PREFIX" \
            -DCMAKE_INSTALL_LIBDIR=lib \
            -DCMAKE_PREFIX_PATH="$PREFIX" \
            -DCMAKE_INSTALL_RPATH="$PREFIX/lib" \
            -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
            -DUDEVRULES_INSTALL_DIR="$UDEV_DIR" \
            -DRULES_INSTALL_DIR="$UDEV_DIR" \
            "$@" >>"$logfile" 2>&1; then
        rm -f "$bdir/CMakeCache.txt"
        warn "$name: configure failed, see $logfile"
        return 1
    fi
    if ! cmake --build "$bdir" --parallel "$JOBS" >>"$logfile" 2>&1; then
        warn "$name: compile failed, see $logfile"
        return 1
    fi
    rm -f "$bdir/install_manifest.txt"
    if ! DESTDIR="$STAGE_DIR" cmake --install "$bdir" >>"$logfile" 2>&1 </dev/null; then
        warn "$name: staged install failed, see $logfile"
        return 1
    fi
    rm -f "$bdir/install_manifest.txt"
    if ! sudo cmake --install "$bdir" >>"$logfile" 2>&1 </dev/null; then
        warn "$name: install failed, see $logfile"
        return 1
    fi
    sudo rm -f "$bdir/install_manifest.txt"
    sudo chown -R "$(id -u):$(id -g)" "$bdir"
    sudo ldconfig
}

# A component whose failure is recorded rather than fatal.
optional_component() {
    if cmake_component "$@"; then BUILT+=("$1"); else FAILED+=("$1"); fi
}

# Components that cannot be built for this machine, with the reason that goes in
# the build record. Prints nothing for a component that should be built.
skip_reason() {
    local name="$1" arch="$2"
    case "$name" in
        indi-asi-power|indi-rpi-gpio|libpigpiod)
            case "$arch" in arm64|armhf) ;; *) echo "Raspberry Pi GPIO only" ;; esac ;;
        indi-libcamera)
            case "$arch" in arm64|armhf) ;; *) echo "Raspberry Pi camera stack only" ;; esac ;;
        indi-bno-imu) echo "needs the BNO08x library, which is not packaged" ;;
        indi-icm-imu) echo "needs the ICM20948 library, which is not packaged" ;;
    esac
}

build_core() {
    fetch_source libXISF "$LIBXISF_REPO" "$LIBXISF_COMMIT" "$LIBXISF_COMMIT"
    cmake_component libXISF "$SRC_DIR/libXISF" -DUSE_BUNDLED_ZLIB=OFF || die "libXISF failed"
    BUILT+=(libXISF)

    fetch_source indi "$INDI_REPO" "$INDI_REF" "$INDI_COMMIT"
    cmake_component indi "$SRC_DIR/indi" || die "INDI core failed"
    BUILT+=(indi)

    # nou's fxload understands the FX3 devices the camera udev rules load firmware into.
    fetch_source astro-soft-build "$ASTRO_SOFT_REPO" "$FXLOAD_COMMIT" "$FXLOAD_COMMIT"
    cmake_component fxload "$SRC_DIR/astro-soft-build/fxload" || die "fxload failed"
    BUILT+=(fxload)
}

build_third_party() {
    fetch_source indi-3rdparty "$INDI_3RD_REPO" "$INDI_3RD_REF" "$INDI_3RD_COMMIT"
    local tp="$SRC_DIR/indi-3rdparty" dir name reason brand toupbase_off=()

    # AHP's libraries live in their own repositories (indi-3rdparty clones them the same way).
    local ahp url commit
    for ahp in "libahp-xc|$AHP_XC_REPO|$AHP_XC_COMMIT" "libahp-gt|$AHP_GT_REPO|$AHP_GT_COMMIT"; do
        IFS='|' read -r name url commit <<<"$ahp"
        if fetch_source "$name" "$url" "$commit" "$commit"; then
            optional_component "$name" "$SRC_DIR/$name"
        else
            FAILED+=("$name")
        fi
    done

    # Vendor SDK libraries first: the drivers look for them.
    for dir in "$tp"/lib*/; do
        [ -f "$dir/CMakeLists.txt" ] || continue
        name="$(basename "$dir")"
        reason="$(skip_reason "$name" "$ARCH")"
        if [ -n "$reason" ]; then SKIPPED+=("$name|$reason"); continue; fi
        optional_component "$name" "$dir"
    done

    # indi-toupbase covers many brands; leave out any whose SDK did not install.
    for name in toupcam altaircam bressercam mallincam meadecam nncam ogmacam omegonprocam starshootg tscam svbonycam; do
        if [ ! -e "$PREFIX/lib/lib$name.so" ]; then
            brand="$(printf '%s' "$name" | tr '[:lower:]' '[:upper:]')"
            toupbase_off+=("-DWITH_$brand=OFF")
        fi
    done

    # Every driver directory, each on its own so one failure does not stop the rest.
    for dir in "$tp"/indi-*/; do
        [ -f "$dir/CMakeLists.txt" ] || continue
        name="$(basename "$dir")"
        reason="$(skip_reason "$name" "$ARCH")"
        if [ -n "$reason" ]; then SKIPPED+=("$name|$reason"); continue; fi
        if [ "$name" = "indi-toupbase" ]; then
            optional_component "$name" "$dir" ${toupbase_off[@]+"${toupbase_off[@]}"}
        else
            optional_component "$name" "$dir"
        fi
    done
}

# --- staging ------------------------------------------------------------------

# Debian's and Ubuntu's /bin, /sbin, /lib and /lib64 are symlinks into /usr. A package that
# carried them as directories could replace the links, so move their contents.
usr_merge_stage() {
    local stage="$1" d
    for d in bin sbin lib lib64; do
        if [ -d "$stage/$d" ] && [ ! -L "$stage/$d" ]; then
            mkdir -p "$stage/usr/$d"
            cp -a "$stage/$d/." "$stage/usr/$d/"
            rm -rf "${stage:?}/$d"
        fi
    done
}

# Point the udev rules at the packaged fxload instead of /sbin/fxload. The package is installed
# in the user's own folder, so the installer fills in the real place (placeholder below).
rewrite_fxload_rules() {
    local stage="$1" rules
    for rules in "$stage"/usr/lib/udev/rules.d/*.rules; do
        [ -f "$rules" ] || continue
        sed -i -E "s#(\"| )(/usr)?/sbin/fxload#\1@GALILEO_INDI_PREFIX@/sbin/fxload#g" "$rules"
    done
}

collect_licences() {
    local dest="$STAGE_DIR$PREFIX/share/doc/galileo-indi/licenses" dir f name
    for dir in "$SRC_DIR"/*/ "$SRC_DIR"/indi-3rdparty/*/; do
        [ -d "$dir" ] || continue
        name="$(basename "$dir")"
        for f in "$dir"LICENSE* "$dir"COPYING* "$dir"COPYRIGHT* "$dir"license* "$dir"*[Ll]icense.txt; do
            [ -f "$f" ] || continue
            mkdir -p "$dest/$name"
            cp "$f" "$dest/$name/"
        done
    done
}

finish_stage() {
    log "Preparing the staging tree"
    usr_merge_stage "$STAGE_DIR"
    rewrite_fxload_rules "$STAGE_DIR"
    collect_licences
    find "$STAGE_DIR$PREFIX" -name '*.a' -delete
    local f
    for f in "$STAGE_DIR$PREFIX"/bin/*; do
        if [ -f "$f" ] && [ ! -L "$f" ] && file -b "$f" | grep -q '^ELF'; then
            strip --strip-unneeded "$f" 2>/dev/null || true
        fi
    done
    relocate_rpaths
    check_relocatable
}

# Every program and library finds its libraries next to itself, so the package works from any
# folder (the build machine's copy in /opt/galileo-indi is only for compiling against).
relocate_rpaths() {
    local root="$STAGE_DIR$PREFIX" f dir rel origin count=0
    log "Making the package relocatable"
    while IFS= read -r -d '' f; do
        file -b "$f" | grep -q '^ELF' || continue
        file -b "$f" | grep -q 'dynamically linked\|shared object' || continue
        dir="$(dirname "$f")"
        rel="$(realpath --relative-to="$dir" "$root/lib")"
        if [ "$rel" = "." ]; then origin='$ORIGIN'; else origin="\$ORIGIN/$rel"; fi
        chmod u+w "$f"
        patchelf --set-rpath "$origin" "$f" || die "patchelf failed on ${f#"$STAGE_DIR"}"
        count=$((count + 1))
    done < <(find "$root" -type f -print0)
    echo "$count files"
}

# Prove it: with no library path set, nothing may resolve to the build machine's /opt copy,
# which would hide a missing library until the package ran somewhere else.
check_relocatable() {
    local root="$STAGE_DIR$PREFIX" f out bad=0
    log "Checking the package finds its own libraries"
    while IFS= read -r -d '' f; do
        file -b "$f" | grep -q '^ELF .*dynamically linked' || continue
        out="$(env -u LD_LIBRARY_PATH ldd "$f" 2>/dev/null || true)"
        if grep -q "=> $PREFIX/" <<<"$out"; then
            warn "${f#"$STAGE_DIR"} would load a library from $PREFIX: $(grep "=> $PREFIX/" <<<"$out" | tr -d '\t' | head -n 2 | tr '\n' ' ')"
            bad=1
        fi
    done < <(find "$root" -type f -print0)
    [ "$bad" -eq 0 ] || die "the package is not relocatable (see warnings above)"
}

# Files and symlinks in a staging tree, relative to its root, sorted.
stage_file_list() { (cd "$1" && find . \( -type f -o -type l \) -printf '%P\n' | LC_ALL=C sort); }

# The system packages providing the shared libraries the staged binaries load.
write_runtime_depends() {
    local out="$1" f path real pkg missing=0 libs
    log "Working out runtime dependencies"
    libs="$(mktemp)"
    while IFS= read -r f; do
        f="$STAGE_DIR/$f"
        [ -f "$f" ] && [ ! -L "$f" ] || continue
        file -b "$f" | grep -qE '^ELF .*(executable|shared object).*dynamically linked' || continue
        local ldd_out
        ldd_out="$(env -u LD_LIBRARY_PATH ldd "$f" 2>/dev/null || true)"
        if grep -q 'not found' <<<"$ldd_out"; then
            warn "unresolved library in ${f#"$STAGE_DIR"}: $(grep 'not found' <<<"$ldd_out" | tr -d '\t' | tr '\n' ' ')"
            missing=1
        fi
        awk '$2 == "=>" && $3 ~ /^\// {print $3}' <<<"$ldd_out" >>"$libs"
    done < <(stage_file_list "$STAGE_DIR")

    local pkgs
    pkgs="$(mktemp)"
    # udev loads firmware, libcap2-bin gives the system step its setcap.
    printf '%s\n' udev libcap2-bin >"$pkgs"
    while IFS= read -r path; do
        case "$path" in "$STAGE_DIR"/*|"$PREFIX"/*) continue ;; esac
        real="$(readlink -f "$path")"
        pkg="$( { dpkg -S "$path" || dpkg -S "$real" || dpkg -S "${real#/usr}"; } 2>/dev/null | head -n 1 | cut -d: -f1 || true )"
        if [ -z "$pkg" ]; then
            warn "no system package provides $path"
            missing=1
        else
            printf '%s\n' "$pkg" >>"$pkgs"
        fi
    done < <(LC_ALL=C sort -u "$libs")
    LC_ALL=C sort -u "$pkgs" >"$out"
    rm -f "$libs" "$pkgs"
    if [ "$missing" -ne 0 ] && [ "$ALLOW_FAILURES" -eq 0 ]; then
        die "unresolved shared libraries (see warnings above)"
    fi
}

# --- verification -------------------------------------------------------------

# Start the built indiserver with the telescope simulator, add the CCD simulator
# through the FIFO and check that both devices answer.
smoke_test() {
    local server_dir="${1:-$PREFIX}"
    log "Smoke test: indiserver with simulators ($server_dir)"
    local tmp
    tmp="$(mktemp -d)"
    mkfifo "$tmp/fifo"
    env -u LD_LIBRARY_PATH HOME="$tmp" PATH="$server_dir/bin:$PATH" python3 - "$server_dir/bin/indiserver" "$tmp/fifo" <<'PY'
import socket
import subprocess
import sys
import time

server_path, fifo = sys.argv[1], sys.argv[2]
with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
# "-u" (a private local-socket path) exists only in builds with INDI's shared-memory support;
# a server without it prints its usage text and exits, so pass it only if the usage lists it.
usage = subprocess.run([server_path, "-h"], capture_output=True, text=True)
command = [server_path, "-v", "-p", str(port)]
if " -u " in usage.stdout + usage.stderr:
    command += ["-u", f"galileo-indi-smoke-{port}"]
server = subprocess.Popen(command + ["-f", fifo, "indi_simulator_telescope"])


def wait_for(device):
    deadline = time.time() + 30
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2) as conn:
                conn.sendall(b'<getProperties version="1.7"/>\n')
                seen = b""
                while time.time() < deadline:
                    seen += conn.recv(65536)
                    if f'device="{device}"'.encode() in seen:
                        return
        except OSError:
            time.sleep(0.5)
    raise SystemExit(f"smoke test failed: no answer from {device}")


try:
    wait_for("Telescope Simulator")
    with open(fifo, "w") as control:
        control.write("start indi_simulator_ccd\n")
    wait_for("CCD Simulator")
finally:
    server.terminate()
    server.wait(timeout=10)
print("smoke test passed")
PY
    rm -rf "$tmp"
}

# Executables named in the driver description XML that the package does not hold.
missing_drivers() {
    python3 - "$STAGE_DIR$PREFIX" <<'PY'
import pathlib
import sys
import xml.etree.ElementTree as ET

prefix = pathlib.Path(sys.argv[1])
missing = set()
for xml in (prefix / "share/indi").glob("*.xml"):
    try:
        root = ET.parse(xml).getroot()
    except ET.ParseError:
        continue
    for driver in root.iter("driver"):
        name = (driver.text or "").strip()
        if name and "@" not in name and not (prefix / "bin" / name).exists():
            missing.add(name)
print("\n".join(sorted(missing)))
PY
}

# --- packaging ----------------------------------------------------------------

package_version() {
    if [ "$CHANNEL" = "stable" ]; then
        printf '%s' "${INDI_REF#v}"
        return
    fi
    local cm="$SRC_DIR/indi/CMakeLists.txt" part version=""
    for part in MAJOR MINOR RELEASE; do
        version="$version.$(sed -n "s/^set(CMAKE_INDI_VERSION_$part \([0-9]*\)).*/\1/p" "$cm")"
    done
    printf '%s-nightly.g%s' "${version#.}" "$(git -C "$SRC_DIR/indi" rev-parse --short=8 HEAD)"
}

make_package() {
    local version stamp name pkg_dir glibc
    version="$(package_version)"
    stamp="$(date -u +%Y%m%d%H%M)"
    # The name is the slot: the website keeps one package per slot, and a new build replaces it.
    # The version and build time are in package.env, the build record and the index entry.
    name="galileo-indi-$SLOT"
    pkg_dir="$BASE_DIR/pack/$name"
    rm -rf "$BASE_DIR/pack"
    mkdir -p "$pkg_dir" "$OUTPUT_DIR"
    glibc="$(getconf GNU_LIBC_VERSION | awk '{print $2}')"

    write_runtime_depends "$pkg_dir/apt-depends.txt"

    {
        printf 'CHANNEL=%s\n' "$CHANNEL"
        printf 'VERSION=%s\n' "$version"
        printf 'BUILD=%s\n' "$stamp"
        printf 'OS_ID=%s\n' "$OS_ID"
        printf 'OS_VERSION=%s\n' "$OS_VERSION"
        printf 'ARCH=%s\n' "$ARCH"
    } >"$pkg_dir/package.env"

    printf '%s\n' "${BUILT[@]}" >"$BASE_DIR/built.txt"
    printf '%s\n' ${FAILED[@]+"${FAILED[@]}"} >"$BASE_DIR/failed.txt"
    printf '%s\n' ${SKIPPED[@]+"${SKIPPED[@]}"} >"$BASE_DIR/skipped.txt"
    printf '%s\n' "${SOURCES[@]}" >"$BASE_DIR/sources.txt"
    missing_drivers >"$BASE_DIR/missing.txt"
    stage_file_list "$STAGE_DIR" >"$BASE_DIR/files.txt"
    # The user's copy (relative to its folder) and the files that need root, each its own archive.
    local prefix_rel="${PREFIX#/}"
    sed -n "s#^$prefix_rel/##p" "$BASE_DIR/files.txt" >"$BASE_DIR/payload-files.txt"
    grep -v "^$prefix_rel/" "$BASE_DIR/files.txt" >"$BASE_DIR/system-files.txt" || true

    CHANNEL="$CHANNEL" VERSION="$version" BUILD="$stamp" OS_ID="$OS_ID" OS_VERSION="$OS_VERSION" ARCH="$ARCH" \
    GLIBC="$glibc" COMPILER="$(gcc -dumpfullversion)" \
    python3 - "$BASE_DIR" "$STAGE_DIR" "$pkg_dir" <<'PY'
import hashlib
import json
import os
import pathlib
import sys

base, stage, pkg = (pathlib.Path(p) for p in sys.argv[1:])
lines = lambda name: [x for x in (base / name).read_text().splitlines() if x]
record = {key.lower(): os.environ[key]
          for key in ("CHANNEL", "VERSION", "BUILD", "OS_ID", "OS_VERSION", "ARCH", "GLIBC", "COMPILER")}
record["sources"] = [dict(zip(("name", "url", "ref", "commit"), x.split("|"))) for x in lines("sources.txt")]
record["built"] = lines("built.txt")
record["failed"] = lines("failed.txt")
record["skipped"] = [dict(zip(("name", "reason"), x.split("|", 1))) for x in lines("skipped.txt")]
record["drivers_missing"] = lines("missing.txt")
record["runtime_depends"] = (pkg / "apt-depends.txt").read_text().split()
hashes = {}
for rel in lines("files.txt"):
    path = stage / rel
    if not path.is_symlink():
        hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
record["files"] = hashes
(pkg / "build-info.json").write_text(json.dumps(record, indent=2) + "\n")
PY

    cp "$TEMPLATE_DIR/install.sh" "$TEMPLATE_DIR/uninstall.sh" "$pkg_dir/"
    sed -i 's/\r$//' "$pkg_dir/install.sh" "$pkg_dir/uninstall.sh"
    chmod +x "$pkg_dir/install.sh" "$pkg_dir/uninstall.sh"

    # Files and links only: extraction must not change the owner or mode of any folder.
    tar -C "$STAGE_DIR$PREFIX" --owner=0 --group=0 --numeric-owner --no-recursion \
        -cf "$pkg_dir/payload.tar" -T "$BASE_DIR/payload-files.txt"
    tar -C "$STAGE_DIR" --owner=0 --group=0 --numeric-owner --no-recursion \
        -cf "$pkg_dir/system.tar" -T "$BASE_DIR/system-files.txt"

    local tarball="$OUTPUT_DIR/$name.tar.gz"
    rm -f "$tarball" "$tarball.sha256" "$OUTPUT_DIR/$name.build-info.json" "$OUTPUT_DIR/$name.index-entry.json"
    tar -C "$BASE_DIR/pack" --owner=0 --group=0 -czf "$tarball" "$name"
    (cd "$OUTPUT_DIR" && sha256sum "$name.tar.gz" >"$name.tar.gz.sha256")
    cp "$pkg_dir/build-info.json" "$OUTPUT_DIR/$name.build-info.json"

    # The entry for this bundle in the website's index.json (SDD 3.2).
    CHANNEL="$CHANNEL" VERSION="$version" BUILD="$stamp" OS_ID="$OS_ID" OS_VERSION="$OS_VERSION" ARCH="$ARCH" GLIBC="$glibc" SLOT="$SLOT" \
    python3 - "$tarball" "$OUTPUT_DIR/$name.index-entry.json" <<'PY'
import hashlib
import json
import os
import pathlib
import sys

tarball, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
digest = hashlib.sha256()
with tarball.open("rb") as handle:
    for block in iter(lambda: handle.read(1 << 20), b""):
        digest.update(block)
entry = {"channel": os.environ["CHANNEL"], "version": os.environ["VERSION"], "build": os.environ["BUILD"],
         "platform": "linux", "slot": os.environ["SLOT"],
         "os": f"{os.environ['OS_ID']}-{os.environ['OS_VERSION']}", "arch": os.environ["ARCH"],
         "glibc": os.environ["GLIBC"], "file": tarball.name, "size": tarball.stat().st_size,
         "sha256": digest.hexdigest(), "path": f"{os.environ['SLOT']}/{tarball.name}"}
out.write_text(json.dumps(entry, indent=2) + "\n")
PY

    log "Package written"
    ls -lh "$tarball"
    echo "Built: ${#BUILT[@]}   Failed: ${#FAILED[@]}   Skipped: ${#SKIPPED[@]}"
    [ ${#FAILED[@]} -eq 0 ] || echo "Failed components: ${FAILED[*]}"
    local s
    for s in ${SKIPPED[@]+"${SKIPPED[@]}"}; do echo "Skipped ${s%%|*}: ${s#*|}"; done
    echo "This package replaces whatever is in the website slot $SLOT. To publish it (upload, index, signature):"
    echo "  bash scripts/build_indi_package.sh --upload-only --channel $CHANNEL --key KEY"
}

# The simulators' star program: built like any other component, staged and installed by hand.
install_gsc() {
    local licences="$STAGE_DIR$PREFIX/share/doc/galileo-indi/licenses/gsc"
    log "Building gsc"
    if build_gsc "$LOG_DIR/gsc.log"; then
        mkdir -p "$STAGE_DIR$PREFIX/bin" "$licences"
        install -m 755 "$BUILD_ROOT/gsc/gsc" "$STAGE_DIR$PREFIX/bin/gsc"
        install -m 644 "$BUILD_ROOT/gsc/COPYING.GSC" "$licences/COPYING.GSC"
        sudo mkdir -p "$PREFIX/bin"
        sudo install -m 755 "$BUILD_ROOT/gsc/gsc" "$PREFIX/bin/gsc"
        BUILT+=("gsc")
    else
        warn "gsc: build failed, see $LOG_DIR/gsc.log"
        FAILED+=("gsc")
    fi
}

main() {
    parse_args "$@"
    TARGET="$(indi_target)" || exit 1
    case "$TARGET" in
        linux_*) ;;
        *) die "this script builds the Linux packages, but this machine is $TARGET: use build_indi_package.sh, which chooses the right script" ;;
    esac
    SLOT="$(indi_slot "$TARGET" "$CHANNEL")" || exit 1
    [ -z "${JOBS:-}" ] || JOBS_FORCED=1
    check_host
    umask 022

    BASE_DIR="${BUILD_DIR:-$HOME/galileo-indi-build}"
    OUTPUT_DIR="${OUTPUT_DIR:-$BASE_DIR/dist}"
    SRC_DIR="$BASE_DIR/$CHANNEL/src"
    BUILD_ROOT="$BASE_DIR/$CHANNEL/build"
    STAGE_DIR="$BASE_DIR/$CHANNEL/stage"
    LOG_DIR="$BASE_DIR/$CHANNEL/logs"
    mkdir -p "$SRC_DIR" "$BUILD_ROOT" "$LOG_DIR" "$OUTPUT_DIR"
    rm -rf "$STAGE_DIR"; mkdir -p "$STAGE_DIR"

    start_sudo_keepalive
    install_build_deps
    resolve_refs
    log "Channel $CHANNEL: INDI $INDI_REF, indi-3rdparty $INDI_3RD_REF"
    clean_previous_build_install
    setup_build_env
    build_core
    build_third_party
    install_gsc
    finish_stage
    # Remember what is now on this machine, for the next run's clean-up.
    stage_file_list "$STAGE_DIR" >"$BASE_DIR/installed-files.txt"

    if [ ${#FAILED[@]} -gt 0 ] && [ "$ALLOW_FAILURES" -eq 0 ]; then
        printf '\nFailed components:\n' >&2
        printf '  %s (log: %s)\n' $(for c in "${FAILED[@]}"; do echo "$c $LOG_DIR/$c.log"; done) >&2
        die "not packaging an incomplete build; fix the above or re-run with --allow-failures"
    fi
    smoke_test
    smoke_test "$STAGE_DIR$PREFIX"
    make_package
}

# Sourcing the script (for tests) defines the functions without building anything.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
fi
