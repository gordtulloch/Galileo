#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Build a complete INDI install package for MACOS (indiserver, core drivers, every
# 3rd-party driver that can be built for this Mac) as a tarball with an installer, for
# upload to the Galileo website. The macOS counterpart of build_indi_package_linux.sh.
#
# Design: docs/plugins/indi_server/{PSD,SRS,SDD,RTM}.md (requirements ISRV-BLD-*, in
# particular ISRV-BLD-120). Same sources, build order and compiler workarounds as the
# Linux script, which is based on the astro-soft-build scripts by Dusan Poizl
# (https://gitea.nouspiro.space/nou/astro-soft-build.git, permissive licence).
#
# Run on a dedicated Mac with Xcode's command line tools and Homebrew, as a normal user
# (no sudo is used). The package only suits the processor type it was built for (Apple
# silicon "arm64" or Intel "amd64") and macOS of the same or a newer major version.
#
#     bash scripts/build_indi_package_macos.sh                    # latest stable release
#     bash scripts/build_indi_package_macos.sh --channel nightly  # today's master
#     bash scripts/build_indi_package_macos.sh --help
#
# Differences from the Linux build, all because macOS is different:
#   * The build installs into <BUILD_DIR>/<channel>/prefix, not /opt: no root needed.
#   * Build dependencies come from Homebrew. A package cannot ask the user to install
#     Homebrew libraries, so every non-system library the programs load is COPIED into
#     the package (scripts/indi_package/relocate_macos.py), each program is pointed at
#     them with @loader_path, and everything is signed ad hoc. Their licences are
#     collected into the package (they are redistributed, which the Linux package does not).
#   * There are no udev rules, firmware step or fxload on macOS, so the package has no
#     system part: install.sh only installs the user's copy in ~/.indiserver.
#   * Only Linux-only components are skipped up front; others that do not build on macOS
#     fail and are recorded. The first run will probably need --allow-failures.
#
# Only the source commits listed in indi_package/sources.lock are built (nightly INDI
# itself excepted). This script uploads nothing: build_indi_package.sh runs it and then publishes the
# result (upload, signed index) to the website slot named for this machine and channel.
#
# Written for the bash 3.2 and BSD tools (tar, sed, find) that macOS ships.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATE_DIR="$SCRIPT_DIR/indi_package"
# shellcheck source=indi_package/target.sh
. "$TEMPLATE_DIR/target.sh"
# shellcheck source=indi_package/gsc.sh
. "$TEMPLATE_DIR/gsc.sh"

MIN_MACOS=13
# The oldest macOS the package is built to run on. Bundled Homebrew libraries are built for the
# release Homebrew supports, which can be newer; the real minimum is recorded after the build.
DEPLOY_TARGET="${GALILEO_INDI_MACOS_TARGET:-14}"

INDI_REPO="https://github.com/indilib/indi.git"
INDI_3RD_REPO="https://github.com/indilib/indi-3rdparty.git"
LIBXISF_REPO="https://gitea.nouspiro.space/nou/libXISF.git"
AHP_XC_REPO="https://github.com/ahp-electronics/libahp-xc.git"
AHP_GT_REPO="https://github.com/ahp-electronics/libahp-gt.git"
LIBXISF_VERSION="v0.2.13"             # as pinned by nou's build-soft-stable.sh
LOCK_FILE="$TEMPLATE_DIR/sources.lock" # the commits that may be built

CHANNEL="stable"
VERSION_OVERRIDE=""
ALLOW_FAILURES=0
SKIP_DEPS=0

BUILT=()
MAC_3RD_ARGS=()     # extra cmake arguments for the indi-3rdparty components (see write_macos_fix_module)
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
  --skip-deps       do not run brew (build dependencies already installed).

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
release_tags() { grep -E '^v[0-9]+\.[0-9]+\.[0-9]+(\.[0-9]+)?$' | sort -t. -k1.2,1n -k2,2n -k3,3n -k4,4n; }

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

# Set OS_ID, OS_VERSION (the macOS major version) and ARCH (arm64 or amd64, as the plugin
# names them), or stop if the build is not supported on this Mac.
detect_os() {
    [ "$(uname -s)" = "Darwin" ] || die "this script builds for macOS; on Linux use build_indi_package_linux.sh"
    OS_ID="macos"
    OS_VERSION="$(sw_vers -productVersion | cut -d. -f1)"
    [ "$OS_VERSION" -ge "$MIN_MACOS" ] || die "macOS $OS_VERSION is too old to build on; $MIN_MACOS or newer is needed"
    case "$(uname -m)" in
        arm64) ARCH="arm64" ;;
        x86_64) ARCH="amd64" ;;
        *) die "unsupported processor: $(uname -m)" ;;
    esac
}

check_host() {
    [ "$(id -u)" -ne 0 ] || die "run as a normal user; Homebrew refuses to run as root"
    detect_os
    xcode-select -p >/dev/null 2>&1 || die "Xcode's command line tools are missing: run  xcode-select --install"
    command -v brew >/dev/null || die "Homebrew is not installed (https://brew.sh)"
    BREW_PREFIX="$(brew --prefix)"
    local formula
    for formula in indi libindi indi-3rdparty indi-3rdparty-drivers; do
        if brew list --formula "$formula" >/dev/null 2>&1; then
            die "the Homebrew formula '$formula' is installed; it would leak into the build. Run 'brew uninstall $formula' or use a clean Mac"
        fi
    done
    if [ -e "$BREW_PREFIX/include/libindi" ] || ls "$BREW_PREFIX"/lib/libindi* >/dev/null 2>&1; then
        die "INDI files are already in $BREW_PREFIX; they would leak into the build. Remove them or use a clean Mac"
    fi
    if [ -e "$PREFIX" ] && [ ! -e "$PREFIX/.build-tree" ]; then
        die "$PREFIX exists and was not created by this script. Remove it first"
    fi
    [ -f "$TEMPLATE_DIR/install_macos.sh" ] && [ -f "$TEMPLATE_DIR/uninstall_macos.sh" ] &&
        [ -f "$TEMPLATE_DIR/relocate_macos.py" ] && [ -f "$LOCK_FILE" ] ||
        die "installer templates, relocate_macos.py or sources.lock are missing from $TEMPLATE_DIR"
}

# Homebrew formulae. Libraries that need Qt or FFmpeg are left out on purpose: bundling
# them would add hundreds of megabytes and GPL-licensed codecs to the package, and the
# drivers that need them are recorded as failed.
REQUIRED_DEPS=(
    cmake pkgconf git python3
    libnova cfitsio libusb gsl jpeg-turbo libtiff fftw libev
)
OPTIONAL_DEPS=(
    libusb-compat libftdi gpsd libraw libdc1394 libgphoto2 boost librtlsdr limesuite
    zeromq theora libogg erfa lz4 zstd pugixml hidapi nlohmann-json aravis glib
    openssl@3 nut mosquitto libexif libtool gd dbus
)

install_build_deps() {
    [ "$SKIP_DEPS" -eq 0 ] || return 0
    log "Installing build dependencies"
    export HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_ENV_HINTS=1
    brew install "${REQUIRED_DEPS[@]}"
    local pkg
    for pkg in "${OPTIONAL_DEPS[@]}"; do
        if ! brew info --formula "$pkg" >/dev/null 2>&1; then
            warn "build dependency not available in Homebrew: $pkg"
        elif ! brew install "$pkg"; then
            warn "build dependency failed to install: $pkg"
        fi
    done
}

# Start from an empty install prefix, so that an old header or library cannot be
# picked up. It is inside the build folder: nothing outside it is touched.
clean_previous_build_install() {
    [ ! -e "$PREFIX/.build-tree" ] || rm -rf "$PREFIX"
    mkdir -p "$PREFIX/lib"
    touch "$PREFIX/.build-tree"
}

# --- building -----------------------------------------------------------------

setup_build_env() {
    JOBS="${JOBS:-$(sysctl -n hw.ncpu)}"
    if [ -z "${JOBS_FORCED:-}" ] && [ "$(sysctl -n hw.memsize)" -lt 5000000000 ] && [ "$JOBS" -gt 2 ]; then
        warn "low memory: limiting to 2 jobs"
        JOBS=2
    fi
    export MACOSX_DEPLOYMENT_TARGET="$DEPLOY_TARGET.0"
    # nou's flags without -march=native: the package must run on other Macs. The header
    # padding leaves room for install_name_tool to rewrite library names afterwards.
    export CFLAGS="-w -D_FILE_OFFSET_BITS=64 -I$PREFIX/include -I$BREW_PREFIX/include"
    export CXXFLAGS="$CFLAGS"
    export LDFLAGS="-L$PREFIX/lib -L$BREW_PREFIX/lib -Wl,-rpath,$PREFIX/lib -Wl,-headerpad_max_install_names"
    export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig:$PREFIX/share/pkgconfig:$BREW_PREFIX/lib/pkgconfig:$BREW_PREFIX/share/pkgconfig:$BREW_PREFIX/opt/openssl@3/lib/pkgconfig"
    export PATH="$PREFIX/bin:$PATH"
}

# cmake_component <name> <source dir> [cmake args...]
# Configure, compile, install into the staging tree (what gets packaged) and into
# the build prefix (what later components compile against). Returns non-zero on failure.
cmake_component() {
    local name="$1" src="$2" bdir="$BUILD_ROOT/$1" logfile="$LOG_DIR/$1.log"
    shift 2
    log "Building $name"
    : > "$logfile"
    if ! cmake -S "$src" -B "$bdir" \
            -DCMAKE_BUILD_TYPE=Release \
            -DCMAKE_INSTALL_PREFIX="$PREFIX" \
            -DCMAKE_INSTALL_LIBDIR=lib \
            -DCMAKE_PREFIX_PATH="$PREFIX;$BREW_PREFIX;$BREW_PREFIX/opt/openssl@3" \
            -DCMAKE_INSTALL_RPATH="$PREFIX/lib" \
            -DCMAKE_MACOSX_RPATH=ON \
            -DCMAKE_FIND_FRAMEWORK=LAST \
            -DCMAKE_OSX_DEPLOYMENT_TARGET="$DEPLOY_TARGET.0" \
            -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
            ${MAC_3RD_ARGS[@]+"${MAC_3RD_ARGS[@]}"} \
            ${@+"$@"} >>"$logfile" 2>&1; then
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
    if ! cmake --install "$bdir" >>"$logfile" 2>&1 </dev/null; then
        warn "$name: install failed, see $logfile"
        return 1
    fi
    rm -f "$bdir/install_manifest.txt"
}

# A component whose failure is recorded rather than fatal.
optional_component() {
    if cmake_component "$@"; then BUILT+=("$1"); else FAILED+=("$1"); fi
}

# Components that cannot be built for this machine, with the reason that goes in
# the build record. Prints nothing for a component that should be built.
skip_reason() {
    case "$1" in
        indi-asi-power|indi-rpi-gpio|libpigpiod) echo "Raspberry Pi GPIO only" ;;
        indi-libcamera) echo "Raspberry Pi camera stack only" ;;
        indi-bno-imu) echo "needs the BNO08x library, which is not packaged" ;;
        indi-icm-imu) echo "needs the ICM20948 library, which is not packaged" ;;
        indi-astarbox) echo "needs the Linux I2C headers" ;;
        indi-gpio) echo "needs libgpiod, which is Linux only" ;;
        libpktriggercord|indi-pentax) echo "needs the Linux SCSI headers" ;;
        indi-nut) echo "needs libnutclient, which Homebrew does not provide" ;;
        libinovasdk|indi-inovaplx) echo "the vendor ships no macOS library" ;;
        libastroasis|indi-astroasis|libsbig|indi-sbig)
            # Prebuilt vendor libraries that exist for Intel only: an arm64 driver cannot link them.
            if [ "$(uname -m)" = arm64 ]; then echo "the vendor's macOS library is Intel only"; fi ;;
    esac
}

build_core() {
    fetch_source libXISF "$LIBXISF_REPO" "$LIBXISF_COMMIT" "$LIBXISF_COMMIT"
    cmake_component libXISF "$SRC_DIR/libXISF" -DUSE_BUNDLED_ZLIB=OFF || die "libXISF failed"
    BUILT+=(libXISF)

    fetch_source indi "$INDI_REPO" "$INDI_REF" "$INDI_COMMIT"
    cmake_component indi "$SRC_DIR/indi" || die "INDI core failed"
    BUILT+=(indi)
}

# The vendor SDK libraries call FIX_MACOS_LIBRARIES, which indi-3rdparty defines only in its own
# top-level CMakeLists.txt, and we build every component on its own. Take those macros from the
# fetched source (so they follow upstream) into a file that cmake includes at the first project(),
# and let them correct the vendor libraries' install names and links, as upstream's FIX_MACOS_LIBS
# option does (they are re-signed when the package is made relocatable). INDI's own headers need
# C++17 (std::any) and some drivers do not ask for it.
write_macos_fix_module() {
    local src="$SRC_DIR/indi-3rdparty/CMakeLists.txt" out="$BUILD_ROOT/macos-fix-libraries.cmake"
    sed -n '/# FIX_LIBRARY_LINK Macro/,/endmacro(FIX_MACOS_LIBRARIES)/p' "$src" >"$out"
    grep -q 'endmacro(FIX_MACOS_LIBRARIES)' "$out" && grep -q 'FIX_LIBRARY_ID' "$out" ||
        die "the macOS library macros are not where expected in $src; indi-3rdparty has changed, so this script needs updating"
    # The vendor libraries pick their arm64 or x86_64 binary from CMAKE_OSX_ARCHITECTURES, which cmake
    # does not set by itself: without it they take the Intel one and linking an arm64 driver fails.
    # QHY's driver looks for camera firmware in $INDIPREFIX/Contents/Resources/... on macOS (the
    # plugin sets INDIPREFIX), instead of the /usr/local default the library would install into.
    # Apogee, Fishcamp, SBIG and DSI hard-code /usr/local/lib/indi/DriverSupport for their config and
    # firmware, which an unprivileged install cannot write; point them into the prefix as QHY's is.
    grep -rl --include=CMakeLists.txt '/usr/local/lib/indi/DriverSupport' "$SRC_DIR/indi-3rdparty" 2>/dev/null |
        while IFS= read -r f; do
            sed -i '' 's#/usr/local/lib/indi/DriverSupport#${CMAKE_INSTALL_PREFIX}/Contents/Resources/DriverSupport#g' "$f"
        done
    MAC_3RD_ARGS=(-DCMAKE_PROJECT_TOP_LEVEL_INCLUDES="$out" -DFIX_MACOS_LIBS=ON
                  -DCMAKE_CXX_STANDARD=17 -DCMAKE_CXX_STANDARD_REQUIRED=ON
                  -DCMAKE_OSX_ARCHITECTURES="$(uname -m)"
                  -DQHY_FIRMWARE_INSTALL_DIR="$PREFIX/Contents/Resources/DriverSupport/qhy/firmware")
}

build_third_party() {
    fetch_source indi-3rdparty "$INDI_3RD_REPO" "$INDI_3RD_REF" "$INDI_3RD_COMMIT"
    local tp="$SRC_DIR/indi-3rdparty" dir name reason brand toupbase_off=()
    write_macos_fix_module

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
        reason="$(skip_reason "$name")"
        if [ -n "$reason" ]; then SKIPPED+=("$name|$reason"); continue; fi
        optional_component "$name" "$dir"
    done

    # indi-toupbase covers many brands; leave out any whose SDK did not install.
    for name in toupcam altaircam bressercam mallincam meadecam nncam ogmacam omegonprocam starshootg tscam svbonycam; do
        if [ ! -e "$PREFIX/lib/lib$name.dylib" ]; then
            brand="$(printf '%s' "$name" | tr '[:lower:]' '[:upper:]')"
            toupbase_off+=("-DWITH_$brand=OFF")
        fi
    done

    # Every driver directory, each on its own so one failure does not stop the rest.
    for dir in "$tp"/indi-*/; do
        [ -f "$dir/CMakeLists.txt" ] || continue
        name="$(basename "$dir")"
        reason="$(skip_reason "$name")"
        if [ -n "$reason" ]; then SKIPPED+=("$name|$reason"); continue; fi
        if [ "$name" = "indi-toupbase" ]; then
            optional_component "$name" "$dir" ${toupbase_off[@]+"${toupbase_off[@]}"}
        else
            optional_component "$name" "$dir"
        fi
    done
}

# --- staging ------------------------------------------------------------------

# Files and symlinks in a staging tree, relative to its root, sorted.
stage_file_list() { (cd "$1" && find . \( -type f -o -type l \) | sed 's#^\./##' | LC_ALL=C sort); }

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

# The libraries copied in from Homebrew are redistributed, so their licences go along:
# each formula's LICENSE/COPYING/COPYRIGHT files from its Cellar folder.
collect_bundled_licences() {
    python3 -I - "$BASE_DIR/bundled.json" "$STAGE_DIR$PREFIX/share/doc/galileo-indi/licenses" <<'PY'
import json
import pathlib
import shutil
import sys

report, dest = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
seen = set()
for item in json.loads(report.read_text()):
    parts = pathlib.Path(item["source"]).parts
    if "Cellar" not in parts:
        print("WARNING: no licence found for %s (%s is not in a Homebrew Cellar)" % (item["name"], item["source"]),
              file=sys.stderr)
        continue
    i = parts.index("Cellar")
    formula, version = parts[i + 1], parts[i + 2]
    if formula in seen:
        continue
    seen.add(formula)
    folder = pathlib.Path(*parts[:i + 3])
    names = ("LICENSE*", "LICENCE*", "COPYING*", "COPYRIGHT*", "license*", "*License.txt", "*-or-later.txt",
             "*-only.txt", "AUTHORS*")
    found = []
    for where in (folder, folder / "share" / "doc" / formula, folder / "LICENSES", folder / "licenses"):
        found += [f for pattern in names for f in where.glob(pattern) if f.is_file()]
    target = dest / ("%s-%s" % (formula, version))
    # Homebrew's SBOM records the licence the formula declares: always keep it, as the licence of
    # last resort for a library that ships no licence text.
    sbom = folder / "sbom.spdx.json"
    for f in found + ([sbom] if sbom.is_file() else []):
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, target / f.name)
    if not found:
        print("WARNING: Homebrew's %s %s ships no licence text%s" % (
            formula, version, "; its declared licence is in sbom.spdx.json" if sbom.is_file() else "; add one by hand"),
            file=sys.stderr)
PY
}

finish_stage() {
    log "Preparing the staging tree"
    local root="$STAGE_DIR$PREFIX" f
    collect_licences
    find "$root" -name '*.a' -delete
    for f in "$root"/bin/*; do
        if [ -f "$f" ] && [ ! -L "$f" ] && file -b "$f" | grep -q 'Mach-O'; then
            strip -x "$f" 2>/dev/null || true
        fi
    done
    log "Making the package self-contained and relocatable"
    python3 -I "$TEMPLATE_DIR/relocate_macos.py" relocate "$root" --prefix "$PREFIX" --report "$BASE_DIR/bundled.json" ||
        die "making the package relocatable failed"
    collect_bundled_licences
    log "Checking the package finds its own libraries"
    python3 -I "$TEMPLATE_DIR/relocate_macos.py" check "$root" || die "the package is not relocatable (see problems above)"

    # OS_VERSION from here on is the oldest macOS the package runs on: the target we built for, or
    # newer if a bundled library (Homebrew's) was itself built for a newer release.
    local need needed_by
    read -r need needed_by < <(python3 -I "$TEMPLATE_DIR/relocate_macos.py" minos "$root") || need=0
    OS_VERSION="$DEPLOY_TARGET"
    if [ "${need:-0}" -gt "$OS_VERSION" ]; then
        warn "the package needs macOS $need, not the macOS $DEPLOY_TARGET target: ${needed_by:-a bundled library} was built for it"
        OS_VERSION="$need"
    fi
    log "The package runs on macOS $OS_VERSION or newer"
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
    env -u DYLD_LIBRARY_PATH -u DYLD_FALLBACK_LIBRARY_PATH HOME="$tmp" PATH="$server_dir/bin:$PATH" \
        python3 -I - "$server_dir/bin/indiserver" "$tmp/fifo" "$tmp/indi.sock" <<'PY'
import socket
import subprocess
import sys
import time

server_path, fifo, sock = sys.argv[1], sys.argv[2], sys.argv[3]
with socket.socket() as probe:
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
# "-u" (a private local-socket path) exists only in builds with INDI's shared-memory support;
# a server without it prints its usage text and exits, so pass it only if the usage lists it.
usage = subprocess.run([server_path, "-h"], capture_output=True, text=True)
command = [server_path, "-v", "-p", str(port)]
if " -u " in usage.stdout + usage.stderr:
    command += ["-u", sock]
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
                    if ('device="%s"' % device).encode() in seen:
                        return
        except OSError:
            time.sleep(0.5)
    raise SystemExit("smoke test failed: no answer from %s" % device)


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
    python3 -I - "$STAGE_DIR$PREFIX" <<'PY'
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
    local version stamp name pkg_dir
    version="$(package_version)"
    stamp="$(date -u +%Y%m%d%H%M)"
    # The name is the slot: the website keeps one package per slot, and a new build replaces it.
    # The version and build time are in package.env, the build record and the index entry.
    name="galileo-indi-$SLOT"
    pkg_dir="$BASE_DIR/pack/$name"
    rm -rf "$BASE_DIR/pack"
    mkdir -p "$pkg_dir" "$OUTPUT_DIR"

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
    # Everything is the user's copy (relative to its folder); anything installed elsewhere
    # would have nowhere to go, since there is no system part on macOS.
    local prefix_rel="${PREFIX#/}"
    sed -n "s#^$prefix_rel/##p" "$BASE_DIR/files.txt" >"$BASE_DIR/payload-files.txt"
    if grep -v "^$prefix_rel/" "$BASE_DIR/files.txt" >"$BASE_DIR/outside-files.txt"; then
        warn "files installed outside the prefix are not packaged: $(tr '\n' ' ' <"$BASE_DIR/outside-files.txt")"
    fi

    CHANNEL="$CHANNEL" VERSION="$version" BUILD="$stamp" OS_ID="$OS_ID" OS_VERSION="$OS_VERSION" ARCH="$ARCH" \
    COMPILER="$(cc --version | head -n 1)" PREFIX_REL="$prefix_rel" \
    python3 -I - "$BASE_DIR" "$STAGE_DIR" "$pkg_dir" <<'PY'
import hashlib
import json
import os
import pathlib
import sys

base, stage, pkg = (pathlib.Path(p) for p in sys.argv[1:])
lines = lambda name: [x for x in (base / name).read_text().splitlines() if x]
record = {key.lower(): os.environ[key]
          for key in ("CHANNEL", "VERSION", "BUILD", "OS_ID", "OS_VERSION", "ARCH", "COMPILER")}
record["min_macos"] = os.environ["OS_VERSION"]
record["sources"] = [dict(zip(("name", "url", "ref", "commit"), x.split("|"))) for x in lines("sources.txt")]
record["built"] = lines("built.txt")
record["failed"] = lines("failed.txt")
record["skipped"] = [dict(zip(("name", "reason"), x.split("|", 1))) for x in lines("skipped.txt")]
record["drivers_missing"] = lines("missing.txt")
bundled = []
for item in json.loads((base / "bundled.json").read_text()):
    parts = pathlib.Path(item["source"]).parts
    formula = version = ""
    if "Cellar" in parts:
        i = parts.index("Cellar")
        formula, version = parts[i + 1], parts[i + 2]
    bundled.append({"library": item["name"], "formula": formula, "version": version})
record["bundled_libraries"] = bundled
hashes = {}
for rel in lines("payload-files.txt"):
    path = stage / os.environ["PREFIX_REL"] / rel
    if not path.is_symlink():
        hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
record["files"] = hashes
(pkg / "build-info.json").write_text(json.dumps(record, indent=2) + "\n")
PY

    # The templates are written for macOS; the package carries them as install.sh/uninstall.sh.
    tr -d '\r' <"$TEMPLATE_DIR/install_macos.sh" >"$pkg_dir/install.sh"
    tr -d '\r' <"$TEMPLATE_DIR/uninstall_macos.sh" >"$pkg_dir/uninstall.sh"
    chmod +x "$pkg_dir/install.sh" "$pkg_dir/uninstall.sh"

    # Files and links only: extraction must not change the owner or mode of any folder.
    # (bsdtar: no AppleDouble "._" files or extended attributes in the archive.)
    export COPYFILE_DISABLE=1
    tar -C "$STAGE_DIR$PREFIX" --uid 0 --gid 0 --uname root --gname wheel --numeric-owner --no-xattrs \
        --no-recursion -cf "$pkg_dir/payload.tar" -T "$BASE_DIR/payload-files.txt"

    local tarball="$OUTPUT_DIR/$name.tar.gz"
    rm -f "$tarball" "$tarball.sha256" "$OUTPUT_DIR/$name.build-info.json" "$OUTPUT_DIR/$name.index-entry.json"
    tar -C "$BASE_DIR/pack" --uid 0 --gid 0 --uname root --gname wheel --no-xattrs -czf "$tarball" "$name"
    (cd "$OUTPUT_DIR" && shasum -a 256 "$name.tar.gz" >"$name.tar.gz.sha256")
    cp "$pkg_dir/build-info.json" "$OUTPUT_DIR/$name.build-info.json"

    # The entry for this bundle in the website's index.json (SDD 3.2).
    CHANNEL="$CHANNEL" VERSION="$version" BUILD="$stamp" OS_ID="$OS_ID" OS_VERSION="$OS_VERSION" ARCH="$ARCH" SLOT="$SLOT" \
    python3 -I - "$tarball" "$OUTPUT_DIR/$name.index-entry.json" <<'PY'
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
         "platform": "darwin", "slot": os.environ["SLOT"], "os": "%s-%s" % (os.environ["OS_ID"], os.environ["OS_VERSION"]),
         "arch": os.environ["ARCH"], "min_macos": os.environ["OS_VERSION"],
         "file": tarball.name, "size": tarball.stat().st_size,
         "sha256": digest.hexdigest(), "path": "%s/%s" % (os.environ["SLOT"], tarball.name)}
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
    if build_gsc "$LOG_DIR/gsc.log" -mmacosx-version-min="$DEPLOY_TARGET.0"; then
        mkdir -p "$STAGE_DIR$PREFIX/bin" "$licences"
        install -m 755 "$BUILD_ROOT/gsc/gsc" "$STAGE_DIR$PREFIX/bin/gsc"
        install -m 644 "$BUILD_ROOT/gsc/COPYING.GSC" "$licences/COPYING.GSC"
        mkdir -p "$PREFIX/bin"
        install -m 755 "$BUILD_ROOT/gsc/gsc" "$PREFIX/bin/gsc"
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
        mac) ;;
        *) die "this script builds the macOS packages, but this machine is $TARGET: use build_indi_package.sh, which chooses the right script" ;;
    esac
    SLOT="$(indi_slot "$TARGET" "$CHANNEL")" || exit 1
    [ -z "${JOBS:-}" ] || JOBS_FORCED=1
    umask 022

    BASE_DIR="${BUILD_DIR:-$HOME/galileo-indi-build}"
    OUTPUT_DIR="${OUTPUT_DIR:-$BASE_DIR/dist}"
    SRC_DIR="$BASE_DIR/$CHANNEL/src"
    BUILD_ROOT="$BASE_DIR/$CHANNEL/build"
    STAGE_DIR="$BASE_DIR/$CHANNEL/stage"
    LOG_DIR="$BASE_DIR/$CHANNEL/logs"
    PREFIX="$BASE_DIR/$CHANNEL/prefix"
    case "$BASE_DIR" in /*) ;; *) die "BUILD_DIR must be an absolute path" ;; esac
    check_host
    mkdir -p "$SRC_DIR" "$BUILD_ROOT" "$LOG_DIR" "$OUTPUT_DIR"
    rm -rf "$STAGE_DIR"; mkdir -p "$STAGE_DIR"

    install_build_deps
    resolve_refs
    log "Channel $CHANNEL: INDI $INDI_REF, indi-3rdparty $INDI_3RD_REF"
    clean_previous_build_install
    setup_build_env
    build_core
    build_third_party
    install_gsc

    if [ ${#FAILED[@]} -gt 0 ] && [ "$ALLOW_FAILURES" -eq 0 ]; then
        printf '\nFailed components:\n' >&2
        local c
        for c in "${FAILED[@]}"; do printf '  %s (log: %s)\n' "$c" "$LOG_DIR/$c.log" >&2; done
        die "not packaging an incomplete build; fix the above or re-run with --allow-failures"
    fi
    smoke_test
    finish_stage
    smoke_test "$STAGE_DIR$PREFIX"
    make_package
}

# Sourcing the script (for tests) defines the functions without building anything.
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
fi
