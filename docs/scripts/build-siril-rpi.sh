#!/usr/bin/env bash
# Build and install Siril 1.4.6 on Raspberry Pi OS / Debian Trixie (arm64)
set -euo pipefail

SIRIL_VERSION=1.4.6
SRC="$HOME/siril"
JOBS=2   # raise to 4 on an 8 or 16 GB Pi

sudo apt update
sudo apt install -y \
  git g++ cmake ninja-build meson pkg-config gnuplot \
  libgtk-3-dev libgtksourceview-4-dev libcairo2-dev libconfig-dev \
  libcfitsio-dev libfftw3-dev libgsl-dev liblcms2-dev wcslib-dev libopencv-dev \
  libexiv2-dev libraw-dev libtiff-dev libjpeg-dev libjxl-dev libpng-dev \
  libheif-dev libxisf-dev libgit2-dev libcurl4-gnutls-dev libffms2-dev \
  libavformat-dev libavutil-dev libavcodec-dev libswscale-dev libswresample-dev

# Keep any earlier source folder, then take a clean copy of the release
if [ -e "$SRC" ]; then
  mv "$SRC" "$SRC.old.$(date +%Y%m%d-%H%M%S)"
fi
git clone --branch "$SIRIL_VERSION" --recurse-submodules \
  https://gitlab.com/free-astro/siril.git "$SRC"
cd "$SRC"

if [ ! -f build/meson.build ]; then
  echo "build/meson.build is missing from the clone" >&2
  exit 1
fi

meson setup _build --buildtype release
ninja -C _build -j"$JOBS"
sudo ninja -C _build install
sudo ldconfig

siril-cli --version