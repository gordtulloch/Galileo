#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Build PHD2 from source on Linux (Debian, Ubuntu, Raspberry Pi OS) or macOS.
#
#     bash Build.PHD2.sh                 # build
#     bash Build.PHD2.sh --install       # build, then install
#     bash Build.PHD2.sh --help
#
# Run as a normal user. Everything is downloaded and built under one folder
# (default ~/galileo-phd2-build), so a second run only rebuilds what changed.
# PHD2 is a separate project (https://openphdguiding.org, BSD licence); Galileo
# talks to it over its event server.
#
# Linux uses the distribution's libraries (installed with apt). PHD2's own build
# downloads and compiles the INDI client, because Debian 12 and Raspberry Pi OS
# Bookworm ship an INDI older than PHD2 needs.
# macOS builds static copies of the libraries first, so the app does not depend on
# Homebrew at run time. It is built for x86_64, like the official PHD2 release,
# and so runs under Rosetta on Apple Silicon.
#
# Kept compatible with bash 3.2 (the macOS system bash).

set -euo pipefail

PHD2_REPO="https://github.com/OpenPHDGuiding/phd2.git"
PHD2_REF="9174a180"          # a commit of the 2.6.14 development line known to build

# macOS dependency sources
CFITSIO_VER="4.6.3"
WX_VER="3.2.12"
EIGEN_VER="3.4.0"
OPENCV_VER="4.12.0"
LIBNOVA_REPO="https://git.code.sf.net/p/libnova/libnova"
LIBNOVA_REF="655bcd1aec9da10bdb56e6499e2639fa3a953695"
MAC_MIN="14.0"

WORK="${BUILD_DIR:-$HOME/galileo-phd2-build}"
JOBS="${JOBS:-}"
PREFIX="/usr/local"          # Linux install location
OPENSOURCE_ONLY=0
INSTALL=0
SKIP_DEPS=0
CONFIGURE_ONLY=0

log()  { printf '\n==> %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<EOF
Usage: $0 [options]

  --install           install after building. Linux: under --prefix (uses sudo if
                      needed). macOS: PHD2.app into /Applications; an existing
                      copy is renamed, not deleted.
  --ref REF           PHD2 tag, branch or commit to build (default: $PHD2_REF).
  --dir DIR           work folder (default: ~/galileo-phd2-build; no spaces).
  --prefix DIR        Linux install location (default: /usr/local).
  --open-source-only  Linux: leave out the camera makers' closed-source libraries
                      (ZWO, QHY, ToupTek and others). Cameras then work through INDI.
  --jobs N            parallel compile jobs (default: by CPUs and memory).
  --skip-deps         do not install packages with apt-get or Homebrew.
  --configure-only    stop after CMake, without compiling PHD2.
  -h, --help          show this help.
EOF
}

need_arg() { [ $# -ge 2 ] && [ -n "$2" ] || die "$1 needs a value"; }

parse_args() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --install)          INSTALL=1; shift ;;
            --ref)              need_arg "$@"; PHD2_REF="$2"; shift 2 ;;
            --dir)              need_arg "$@"; WORK="$2"; shift 2 ;;
            --prefix)           need_arg "$@"; PREFIX="$2"; shift 2 ;;
            --open-source-only) OPENSOURCE_ONLY=1; shift ;;
            --jobs)             need_arg "$@"; JOBS="$2"; shift 2 ;;
            --skip-deps)        SKIP_DEPS=1; shift ;;
            --configure-only)   CONFIGURE_ONLY=1; shift ;;
            -h|--help)          usage; exit 0 ;;
            *)                  usage >&2; die "unknown option: $1" ;;
        esac
    done
}

# Compile jobs: one per CPU, but no more than one per GB of memory (small Raspberry Pis).
default_jobs() {
    local cpus mem_gb
    if [ "$OS" = Darwin ]; then
        cpus=$(sysctl -n hw.logicalcpu)
        mem_gb=$(( $(sysctl -n hw.memsize) / 1073741824 ))
    else
        cpus=$(nproc)
        mem_gb=$(awk '/^MemTotal:/ {printf "%d", ($2 + 524288) / 1048576}' /proc/meminfo)
    fi
    [ "$mem_gb" -ge 1 ] || mem_gb=1
    if [ "$cpus" -gt "$mem_gb" ]; then echo "$mem_gb"; else echo "$cpus"; fi
}

fetch_phd2() {
    log "Fetching PHD2 ($PHD2_REF)"
    [ -d "$SRC/.git" ] || git clone "$PHD2_REPO" "$SRC"
    git -C "$SRC" fetch --tags origin
    local target="$PHD2_REF"
    # A branch name means the branch as it is on GitHub now.
    if git -C "$SRC" rev-parse -q --verify "origin/$PHD2_REF^{commit}" >/dev/null; then
        target="origin/$PHD2_REF"
    fi
    git -C "$SRC" checkout --detach "$target" \
        || die "cannot check out $PHD2_REF (local changes in $SRC?)"
}

# ---------------------------------------------------------------------------
# Linux
# ---------------------------------------------------------------------------
apt_install_deps() {
    if ! command -v apt-get >/dev/null 2>&1; then
        die "no apt-get here. Install the equivalents of the packages listed in
apt_install_deps() in this script, then run it again with --skip-deps."
    fi
    local sudo_cmd=""
    [ "$(id -u)" -eq 0 ] || sudo_cmd="sudo"

    log "Installing build packages (apt)"
    $sudo_cmd apt-get update
    local wx="libwxgtk3.2-dev"
    apt-cache show "$wx" >/dev/null 2>&1 || wx="libwxgtk3.0-gtk3-dev"
    local pkgs="build-essential git cmake pkg-config gettext zip $wx libx11-dev
        libcfitsio-dev libopencv-dev libusb-1.0-0-dev libudev-dev libv4l-dev
        libnova-dev libeigen3-dev libgtest-dev zlib1g-dev libgsl-dev libjpeg-dev
        libfftw3-dev libev-dev"
    # The GnuTLS and OpenSSL flavours of the curl headers replace each other;
    # keep whichever is already installed.
    command -v curl-config >/dev/null 2>&1 || pkgs="$pkgs libcurl4-gnutls-dev"
    # shellcheck disable=SC2086
    $sudo_cmd apt-get install -y $pkgs
}

build_linux() {
    [ "$SKIP_DEPS" -eq 1 ] || apt_install_deps
    local cmake_ver
    cmake_ver=$(cmake --version | awk 'NR==1 {print $3}')
    [ "$(printf '3.16\n%s\n' "$cmake_ver" | sort -V | head -n1)" = 3.16 ] \
        || die "CMake 3.16 or newer is needed (found $cmake_ver)"
    fetch_phd2

    log "Configuring"
    export CMAKE_POLICY_VERSION_MINIMUM=3.5
    cmake -S "$SRC" -B "$BUILD" -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$PREFIX" -DUSE_SYSTEM_GTEST=1 -DUSE_SYSTEM_LIBUSB=1 \
        -DOPENSOURCE_ONLY="$OPENSOURCE_ONLY"
    [ "$CONFIGURE_ONLY" -eq 0 ] || return 0
    compile_phd2

    if [ "$INSTALL" -eq 1 ]; then
        log "Installing to $PREFIX"
        local parent="$PREFIX"
        while [ ! -e "$parent" ]; do parent=$(dirname "$parent"); done
        if [ -w "$parent" ] && { [ ! -e "$PREFIX/bin" ] || [ -w "$PREFIX/bin" ]; }; then
            cmake --install "$BUILD"
        else
            sudo cmake --install "$BUILD"
        fi
        log "Installed. Start PHD2 with: $PREFIX/bin/phd2"
    else
        log "Built in $BUILD. Run again with --install to install it."
    fi
}

# ---------------------------------------------------------------------------
# macOS
# ---------------------------------------------------------------------------
mac_tools() {
    xcode-select -p >/dev/null 2>&1 \
        || die "Apple's command line tools are missing: run  xcode-select --install"
    local major
    major=$(sw_vers -productVersion | cut -d. -f1)
    [ "$major" -ge "${MAC_MIN%.*}" ] || die "macOS $MAC_MIN or newer is needed"
    if [ "$(uname -m)" = arm64 ] && ! arch -x86_64 /usr/bin/true 2>/dev/null; then
        die "Rosetta is missing: run  softwareupdate --install-rosetta"
    fi
    if [ "$SKIP_DEPS" -eq 0 ]; then
        local missing=""
        command -v cmake >/dev/null 2>&1 || missing="cmake"
        command -v msgfmt >/dev/null 2>&1 || missing="$missing gettext"
        if [ -n "$missing" ]; then
            command -v brew >/dev/null 2>&1 \
                || die "install$missing first (Homebrew: https://brew.sh)"
            # shellcheck disable=SC2086
            brew install $missing
        fi
    fi
    CMAKE_BIN=$(command -v cmake) || die "cmake not found"
    # Without gettext PHD2 builds in English only.
    MSGFMT_BIN=$(command -v msgfmt || true)
    GETTEXT_DIR=""
    [ -z "$MSGFMT_BIN" ] || GETTEXT_DIR=$(dirname "$MSGFMT_BIN")
}

# download URL DIRECTORY: unpack a source archive into DIRECTORY, once.
download() {
    local url="$1" dest="$2" archive
    [ ! -d "$dest" ] || return 0
    log "Downloading $url"
    archive="$WORK/downloads/$(basename "$dest").archive"
    mkdir -p "$WORK/downloads"
    curl -fL --retry 3 -o "$archive" "$url"
    rm -rf "$dest.part" && mkdir -p "$dest.part"
    tar -xf "$archive" -C "$dest.part" --strip-components 1
    mv "$dest.part" "$dest"
}

# cmk SOURCE [cmake options]: build a static library and install it into the prefix.
cmk() {
    local src="$1"; shift
    "$CMAKE_BIN" -S "$src" -B "$src/build-x86" -DCMAKE_OSX_ARCHITECTURES=x86_64 \
        -DCMAKE_OSX_DEPLOYMENT_TARGET="$MAC_MIN" -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$DEPS" -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
        -DCMAKE_IGNORE_PREFIX_PATH="/opt/homebrew;/opt/local;/usr/local" \
        -DBUILD_SHARED_LIBS=OFF "$@"
    "$CMAKE_BIN" --build "$src/build-x86" -j"$JOBS"
    "$CMAKE_BIN" --install "$src/build-x86"
}

# Each library leaves a stamp named after its version, so a finished one is skipped.
done_dep() { [ -f "$DEPS/.built-$1" ]; }
mark_dep() { touch "$DEPS/.built-$1"; }

mac_deps() {
    local dl="$WORK/deps-src"
    mkdir -p "$dl" "$DEPS/lib" "$DEPS/include"

    if ! done_dep "cfitsio-$CFITSIO_VER"; then
        download "https://heasarc.gsfc.nasa.gov/FTP/software/fitsio/c/cfitsio-$CFITSIO_VER.tar.gz" \
            "$dl/cfitsio-$CFITSIO_VER"
        cmk "$dl/cfitsio-$CFITSIO_VER" -DUSE_CURL=OFF -DTESTS=OFF -DUTILS=OFF
        mark_dep "cfitsio-$CFITSIO_VER"
    fi

    if ! done_dep "libnova-$LIBNOVA_REF"; then
        local nova="$dl/libnova"
        [ -d "$nova/.git" ] || git clone "$LIBNOVA_REPO" "$nova"
        git -C "$nova" checkout -f --detach "$LIBNOVA_REF"
        # Its CMake build never generates config.h, and parallax.c misses an include.
        printf '#define HAVE_ROUND 1\n#define HAVE_GETTIMEOFDAY 1\n#define HAVE_SYS_TIME_H 1\n' \
            > "$nova/src/config.h"
        sed -i '' 's|#include <libnova/parallax.h>|&\'$'\n''#include <libnova/earth.h>|' \
            "$nova/src/parallax.c"
        # Library target only: its examples and tests fail to link.
        "$CMAKE_BIN" -S "$nova" -B "$nova/build-x86" -DCMAKE_OSX_ARCHITECTURES=x86_64 \
            -DCMAKE_OSX_DEPLOYMENT_TARGET="$MAC_MIN" -DCMAKE_BUILD_TYPE=Release \
            -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DBUILD_SHARED_LIBRARY=OFF
        "$CMAKE_BIN" --build "$nova/build-x86" --target libnova -j"$JOBS"
        mkdir -p "$DEPS/include/libnova"
        cp "$nova/build-x86/lib/liblibnova.a" "$DEPS/lib/libnova.a"
        cp "$nova"/src/libnova/*.h "$DEPS/include/libnova/"
        find "$nova/build-x86" -name ln_types.h -exec cp {} "$DEPS/include/libnova/" \;
        mark_dep "libnova-$LIBNOVA_REF"
    fi

    if ! done_dep "wx-$WX_VER"; then
        download "https://github.com/wxWidgets/wxWidgets/releases/download/v$WX_VER/wxWidgets-$WX_VER.tar.bz2" \
            "$dl/wx-$WX_VER"
        mkdir -p "$dl/wx-$WX_VER/build-x86"
        (
            cd "$dl/wx-$WX_VER/build-x86"
            ../configure --prefix="$DEPS" --disable-shared --enable-macosx_arch=x86_64 \
                --with-macosx-version-min="$MAC_MIN" --with-libjpeg=builtin --with-libpng=builtin \
                --with-libtiff=builtin --with-regex=builtin --with-expat=builtin \
                --with-zlib=sys --without-liblzma --disable-sys-libs
            make -j"$JOBS"
            make install
        )
        mark_dep "wx-$WX_VER"
    fi

    if ! done_dep "eigen-$EIGEN_VER"; then   # headers only
        download "https://gitlab.com/libeigen/eigen/-/archive/$EIGEN_VER/eigen-$EIGEN_VER.tar.gz" \
            "$dl/eigen-$EIGEN_VER"
        "$CMAKE_BIN" -S "$dl/eigen-$EIGEN_VER" -B "$dl/eigen-$EIGEN_VER/build-x86" \
            -DCMAKE_INSTALL_PREFIX="$DEPS" -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DBUILD_TESTING=OFF
        "$CMAKE_BIN" --install "$dl/eigen-$EIGEN_VER/build-x86"
        mark_dep "eigen-$EIGEN_VER"
    fi

    if ! done_dep "opencv-$OPENCV_VER"; then  # only what PHD2's gear simulator needs
        download "https://github.com/opencv/opencv/archive/refs/tags/$OPENCV_VER.tar.gz" \
            "$dl/opencv-$OPENCV_VER"
        cmk "$dl/opencv-$OPENCV_VER" -DBUILD_LIST=core,imgproc,imgcodecs -DBUILD_TESTS=OFF \
            -DBUILD_PERF_TESTS=OFF -DBUILD_EXAMPLES=OFF -DBUILD_opencv_apps=OFF -DBUILD_ZLIB=OFF \
            -DBUILD_PNG=ON -DBUILD_JPEG=ON -DBUILD_TIFF=ON -DWITH_WEBP=OFF -DWITH_OPENJPEG=OFF \
            -DWITH_JASPER=OFF -DWITH_OPENEXR=OFF -DWITH_OPENCL=OFF -DWITH_IPP=OFF -DWITH_ITT=OFF \
            -DWITH_LAPACK=OFF -DWITH_EIGEN=OFF -DWITH_PROTOBUF=OFF -DWITH_AVIF=OFF -DWITH_KLEIDICV=OFF
        mark_dep "opencv-$OPENCV_VER"
    fi
}

build_mac() {
    [ "$OPENSOURCE_ONLY" -eq 0 ] || die "--open-source-only is for Linux"
    mac_tools
    DEPS="$WORK/deps"
    # Keep Homebrew and MacPorts libraries out of the build.
    export PATH="$DEPS/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    export PKG_CONFIG=/usr/bin/false
    unset CPATH LIBRARY_PATH CFLAGS CXXFLAGS LDFLAGS WXWIN
    mac_deps
    fetch_phd2

    log "Configuring"
    export CMAKE_PREFIX_PATH="$DEPS" CMAKE_POLICY_VERSION_MINIMUM=3.5
    export CPATH="$DEPS/include:$DEPS/include/opencv4"
    # PHD2's macOS rules do not link OpenCV, which its gear simulator needs.
    local l="$DEPS/lib" t="$DEPS/lib/opencv4/3rdparty"
    local opencv="$l/libopencv_imgcodecs.a $l/libopencv_imgproc.a $l/libopencv_core.a"
    opencv="$opencv $t/liblibjpeg-turbo.a $t/liblibpng.a $t/liblibtiff.a -lz"
    local gettext=""
    if [ -n "$GETTEXT_DIR" ]; then
        gettext="-DXGETTEXT=$GETTEXT_DIR/xgettext -DMSGFMT=$GETTEXT_DIR/msgfmt -DMSGMERGE=$GETTEXT_DIR/msgmerge"
    fi
    # shellcheck disable=SC2086
    "$CMAKE_BIN" -S "$SRC" -B "$BUILD" -G "Unix Makefiles" -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_OSX_ARCHITECTURES=x86_64 -DCMAKE_OSX_DEPLOYMENT_TARGET="$MAC_MIN" \
        -DCMAKE_EXE_LINKER_FLAGS="$opencv" \
        -DCMAKE_IGNORE_PREFIX_PATH="/opt/homebrew;/opt/local;/usr/local" \
        -DOPENSOURCE_ONLY=0 $gettext
    [ "$CONFIGURE_ONLY" -eq 0 ] || return 0
    compile_phd2

    local app="$BUILD/PHD2.app"
    [ -d "$app" ] || die "the build finished but $app is missing"
    if [ "$INSTALL" -eq 1 ]; then
        local dest="/Applications/PHD2.app"
        if [ -e "$dest" ]; then
            local old="/Applications/PHD2-previous-$(date +%Y%m%d-%H%M%S).app"
            mv "$dest" "$old" || die "cannot rename the existing $dest"
            log "Existing PHD2 kept as $old"
        fi
        ditto "$app" "$dest"
        log "Installed $dest"
    else
        log "Built $app. Run again with --install to copy it to /Applications."
    fi
}

# ---------------------------------------------------------------------------
# Both
# ---------------------------------------------------------------------------
compile_phd2() {
    # PHD2 builds its INDI client as a separate target that must come first.
    log "Building the INDI client"
    "$CMAKE_BIN" --build "$BUILD" --target indi -j"$JOBS"
    local po lang
    for po in "$SRC"/locale/*/messages.po; do
        lang=$(basename "$(dirname "$po")")
        "$CMAKE_BIN" --build "$BUILD" --target "${lang}_translation" >/dev/null 2>&1 \
            || warn "no $lang translation built"
    done
    log "Building PHD2 ($JOBS jobs)"
    "$CMAKE_BIN" --build "$BUILD" -j"$JOBS"
}

main() {
    parse_args "$@"
    OS=$(uname -s)
    case "$OS" in
        Linux|Darwin) ;;
        *) die "this script builds on Linux and macOS only (Windows: see the PHD2 wiki)" ;;
    esac
    case "$WORK" in *[[:space:]]*) die "the work folder must not contain spaces: $WORK" ;; esac
    mkdir -p "$WORK"
    WORK=$(cd "$WORK" && pwd)
    SRC="$WORK/phd2"
    BUILD="$WORK/build"
    [ -n "$JOBS" ] || JOBS=$(default_jobs)
    CMAKE_BIN="cmake"
    if [ "$OS" = Darwin ]; then build_mac; else build_linux; fi
}

main "$@"
