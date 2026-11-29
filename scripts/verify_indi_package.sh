#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Check a downloaded Galileo INDI package BEFORE unpacking it or running its
# installer: the website index must be signed by the Galileo signing key, and
# the package must be the one the index lists. For machines without Galileo.
#
# Design: docs/plugins/indi_server/SDD.md (requirement ISRV-BIN-120).
#
#     bash verify_indi_package.sh galileo-indi-....tar.gz
#
# Needs index.json and index.json.sig (by default beside the package) and the
# public key file allowed_signers. Get this script and allowed_signers from the
# Galileo repository, not from the place you got the package.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IDENTITY="galileo-indi"
NAMESPACE="galileo-indi-index"

die() { printf 'NOT VERIFIED: %s\n' "$*" >&2; exit 1; }

usage() { echo "Usage: $0 PACKAGE.tar.gz [--index FILE] [--signature FILE] [--signers FILE]"; }

main() {
    local package="" index="" signature="" signers="" python=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --index) index="${2:-}"; shift 2 ;;
            --signature) signature="${2:-}"; shift 2 ;;
            --signers) signers="${2:-}"; shift 2 ;;
            -h|--help) usage; exit 0 ;;
            -*) usage >&2; die "unknown argument: $1" ;;
            *) package="$1"; shift ;;
        esac
    done
    [ -n "$package" ] || { usage >&2; die "no package named"; }
    [ -f "$package" ] || die "no such file: $package"
    index="${index:-$(dirname "$package")/index.json}"
    signature="${signature:-$index.sig}"
    if [ -z "$signers" ]; then
        signers="$SCRIPT_DIR/indi_package/allowed_signers"
        [ -f "$signers" ] || signers="$SCRIPT_DIR/allowed_signers"
    fi
    [ -f "$index" ] || die "no index: $index"
    [ -f "$signature" ] || die "no signature: $signature"
    [ -f "$signers" ] || die "no public key file: $signers"
    command -v ssh-keygen >/dev/null ||
        die "ssh-keygen is not installed, so the signature cannot be checked: install openssh-client"

    ssh-keygen -Y verify -f "$signers" -I "$IDENTITY" -n "$NAMESPACE" -s "$signature" <"$index" >/dev/null 2>&1 ||
        die "the index is not signed by the Galileo key"

    local p
    for p in python3 python; do
        if "$p" -c "" >/dev/null 2>&1; then python="$p"; break; fi
    done
    [ -n "$python" ] || die "Python 3 is required"
    "$python" -I - "$index" "$package" <<'PY'
import hashlib
import json
import pathlib
import sys

index = json.loads(pathlib.Path(sys.argv[1]).read_bytes())
package = pathlib.Path(sys.argv[2])
entries = [b for b in index["bundles"] if b["file"] == package.name]
if len(entries) != 1:
    sys.exit(f"NOT VERIFIED: the signed index does not list {package.name}")
digest = hashlib.sha256()
with package.open("rb") as handle:
    for block in iter(lambda: handle.read(1 << 20), b""):
        digest.update(block)
if package.stat().st_size != entries[0]["size"] or digest.hexdigest() != entries[0]["sha256"]:
    sys.exit(f"NOT VERIFIED: {package.name} is not the file the index lists. Do not install it.")
print(f"VERIFIED: {package.name} (index signed {index.get('signed', 'at an unknown time')})")
PY
}

main "$@"
