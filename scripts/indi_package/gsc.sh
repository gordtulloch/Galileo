# shellcheck shell=bash
# The gsc program, for the INDI CCD and guide simulators (ISRV-BLD-140). Sourced by both build scripts.
#
# The simulators draw stars by running "gsc", which reads the Hubble Guide Star Catalog. The
# package holds only the program; the catalog (about 300 MB unpacked) is downloaded by the INDI
# Server plugin if the user asks. CDS no longer serves the original archive, so it is taken from
# the mirror below and pinned by hash (the plugin pins the same one).

GSC_URL="https://github.com/ValNyz/gsc/releases/download/v1.2/gsc-1.2.tar.gz"
GSC_SHA256="080b8309581a64c12a62bab50255e826019084dab4e169b883650aaa738ab080"

gsc_hash_ok() {
    [ -f "$1" ] || return 1
    local got
    if command -v sha256sum >/dev/null; then got="$(sha256sum "$1")"; else got="$(shasum -a 256 "$1")"; fi
    [ "${got%% *}" = "$GSC_SHA256" ]
}

# build_gsc <logfile> [compiler flags...]: compile gsc, check that it finds stars, and leave it in
# $BUILD_ROOT/gsc/gsc with its notice in $BUILD_ROOT/gsc/COPYING.GSC. The caller installs both.
build_gsc() {
    local logfile="$1" archive="$SRC_DIR/gsc-1.2.tar.gz" tree="$BUILD_ROOT/gsc/tree" out="$BUILD_ROOT/gsc/gsc" found
    shift
    : >"$logfile"
    mkdir -p "$BUILD_ROOT/gsc"
    if ! gsc_hash_ok "$archive"; then
        curl -fsSL --proto '=https' --retry 3 -o "$archive.part" "$GSC_URL" >>"$logfile" 2>&1 || return 1
        gsc_hash_ok "$archive.part" || { echo "gsc archive does not match its pinned SHA-256" >>"$logfile"; return 1; }
        mv -f "$archive.part" "$archive"
    fi
    rm -rf "$tree"; mkdir -p "$tree"
    tar -xzf "$archive" -C "$tree" >>"$logfile" 2>&1 || return 1
    # 1990s C: the headers are forced in, or functions returning pointers are taken to return int.
    (cd "$tree/src" && ${CC:-cc} -std=gnu89 -O2 -w \
        -Wno-implicit-function-declaration -Wno-implicit-int -Wno-int-conversion \
        -include stdio.h -include stdlib.h -include string.h -include ctype.h \
        -include unistd.h -include fcntl.h -include math.h \
        "$@" -I. gsc.c prtgsc.c dispos.c decode_c.c get_head.c find_reg.c to_d.c dtos.c -o "$out" -lm) \
        >>"$logfile" 2>&1 || return 1
    # A field that certainly has stars (near M51), asked for the way the simulators ask.
    found="$(GSCDAT="$tree" "$out" -c 202.469600 +47.195200 -r 30.0 -m 0 14.00 -n 100 2>>"$logfile" | grep -c '^ *[0-9]')"
    echo "gsc test query found $found stars" >>"$logfile"
    [ "${found:-0}" -gt 0 ] || return 1
    rm -rf "$tree"
    cat >"$BUILD_ROOT/gsc/COPYING.GSC" <<'NOTICE'
The Guide Star Catalog, Version 1.2 (GSC 1.2): the gsc query program.

Copyright 1992, Association of Universities for Research in Astronomy, Inc. (AURA),
under contract with the National Aeronautics and Space Administration.
No explicit licence is granted by AURA. The catalog and its programs have been freely
distributed by CDS (Strasbourg) as VizieR catalog I/254.
NOTICE
}
