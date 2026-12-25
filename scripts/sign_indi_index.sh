#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
#
# Create the INDI package signing key, and add packages to the website index and
# sign it. Run by the owner only, on the machine that holds the private key.
# That key must never be on the web server or in a repository.
#
# Design: docs/plugins/indi_server/SDD.md (requirement ISRV-BLD-100).
#
#     bash scripts/sign_indi_index.sh keygen ~/.ssh/galileo-indi-signing
#     bash scripts/sign_indi_index.sh sign --key ~/.ssh/galileo-indi-signing \
#          --index index.json --add path/to/galileo-indi-....tar.gz
#
# "keygen" writes the public half to indi_package/allowed_signers: commit it, and copy it to the
# plugin's indi_server/allowed_signers (the plugin only trusts keys in its own copy). Several keys may
# be listed; any one of them can sign. "keygen --no-passphrase" makes a key for unattended builds.
# "sign" without --add re-signs the index. Each package is listed under its slot
# (mac-stable, linux_x64-latest, ...): adding one replaces the entry already there.
# Nothing is uploaded (build_indi_package.sh does that).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SIGNERS="$SCRIPT_DIR/indi_package/allowed_signers"
IDENTITY="galileo-indi"
NAMESPACE="galileo-indi-index"

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<EOF
Usage: $0 keygen KEYFILE [--no-passphrase] [--label TEXT] [--signers FILE]
       $0 sign --key KEYFILE --index index.json [--add PACKAGE.tar.gz]... [--signers FILE]
EOF
}

find_python() {
    local p
    for p in python3 python; do
        if "$p" -c "" >/dev/null 2>&1; then PYTHON="$p"; return; fi
    done
    die "Python 3 is required"
}

verify_index() {
    ssh-keygen -Y verify -f "$SIGNERS" -I "$IDENTITY" -n "$NAMESPACE" -s "$1.sig" <"$1" >/dev/null
}

keygen() {
    local key="$1" dir repo
    [ ! -e "$key" ] || die "$key already exists"
    dir="$(cd "$(dirname "$key")" && pwd)" || die "the folder for $key does not exist"
    repo="$(cd "$SCRIPT_DIR/.." && pwd)"
    case "$dir/" in "$repo"/*) die "keep the private key outside the repository" ;; esac
    if [ "$NO_PASSPHRASE" -eq 1 ]; then
        echo "Making a key WITHOUT a passphrase, for unattended (cron) builds on one machine:"
        echo "anyone who can read the key file can sign packages, so keep it mode 600 on that machine only."
        ssh-keygen -q -t ed25519 -N "" -f "$key" -C "$NAMESPACE"
    else
        echo "Choose a passphrase: anyone with the key file and passphrase can sign packages."
        ssh-keygen -q -t ed25519 -f "$key" -C "$NAMESPACE"
    fi
    [ -z "$LABEL" ] || printf '# %s\n' "$LABEL" >>"$SIGNERS"
    printf '%s namespaces="%s" %s\n' "$IDENTITY" "$NAMESPACE" "$(cut -d' ' -f1,2 "$key.pub")" >>"$SIGNERS"
    echo "Private key: $key  (back it up somewhere safe, off the web server)"
    echo "Public key added to $SIGNERS  (commit this file)"
}

sign() {
    local key="$1" index="$2"
    shift 2
    [ -f "$key" ] || die "no key file: $key"
    [ -f "$SIGNERS" ] || die "no $SIGNERS; run keygen first"
    find_python
    # An existing index probably came back from the web server: never re-sign one
    # that is not already validly signed.
    if [ -e "$index" ]; then
        [ -f "$index.sig" ] || die "$index has no signature ($index.sig); move it aside to start a new index"
        verify_index "$index" || die "the signature of $index is not valid: do not publish it, and check the web server"
    fi
    work="$(mktemp -d)"
    trap 'rm -rf "$work"' EXIT
    "$PYTHON" -I - "$index" "$work/index.json" "$@" <<'PY'
import datetime
import hashlib
import json
import pathlib
import sys
import time

old, new, *packages = sys.argv[1:]
index = {"schema": 1, "serial": 0, "bundles": []}
if pathlib.Path(old).exists():
    index = json.loads(pathlib.Path(old).read_bytes())

for name in packages:
    package = pathlib.Path(name)
    if not package.name.endswith(".tar.gz"):
        sys.exit(f"ERROR: not a package: {name}")
    entry_file = package.with_name(package.name[: -len(".tar.gz")] + ".index-entry.json")
    entry = json.loads(entry_file.read_bytes())
    digest = hashlib.sha256()
    with package.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    if (entry["file"], entry["size"], entry["sha256"]) != (package.name, package.stat().st_size, digest.hexdigest()):
        sys.exit(f"ERROR: {package.name} does not match {entry_file.name}; it changed after it was built")
    if not entry.get("slot"):
        sys.exit(f"ERROR: {entry_file.name} names no slot; rebuild the package with the current build script")
    if package.name != f"galileo-indi-{entry['slot']}.tar.gz" or entry["path"] != f"{entry['slot']}/{package.name}":
        sys.exit(f"ERROR: {package.name} is not named for its slot {entry['slot']}")
    # One package per slot: a new build replaces the one there. (Entries from before slots are dropped:
    # the plugin ignores them.)
    replaced = [b for b in index["bundles"] if b.get("slot") == entry["slot"]]
    index["bundles"] = [b for b in index["bundles"] if b.get("slot") and b["slot"] != entry["slot"]] + [entry]
    old_version = f" (replacing {replaced[0]['version']} {replaced[0]['build']})" if replaced else ""
    print(f"{entry['slot']}: {entry['version']} build {entry['build']}{old_version}: {entry['sha256']}")

# Always increases, so an older signed index can be recognised and refused.
index["serial"] = max(int(time.time()), index.get("serial", 0) + 1)
index["signed"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
pathlib.Path(new).write_bytes((json.dumps(index, indent=2) + "\n").encode())
PY
    ssh-keygen -q -Y sign -f "$key" -n "$NAMESPACE" "$work/index.json"
    verify_index "$work/index.json" ||
        die "$key does not match any public key in $SIGNERS; nothing was changed"
    mv "$work/index.json" "$index"
    mv "$work/index.json.sig" "$index.sig"
    echo "Signed $index and $index.sig"
}

main() {
    local command="${1:-}" key="" index="" keyfile="" add=()
    NO_PASSPHRASE=0; LABEL=""
    [ -n "$command" ] || { usage >&2; exit 1; }
    shift
    if [ "$command" = "keygen" ]; then keyfile="${1:-}"; [ $# -eq 0 ] || shift; fi
    while [ $# -gt 0 ]; do
        case "$1" in
            --key) key="${2:-}"; shift 2 ;;
            --index) index="${2:-}"; shift 2 ;;
            --add) add+=("${2:-}"); shift 2 ;;
            --signers) SIGNERS="${2:-}"; shift 2 ;;
            --no-passphrase) NO_PASSPHRASE=1; shift ;;
            --label) LABEL="${2:-}"; shift 2 ;;
            *) usage >&2; die "unknown argument: $1" ;;
        esac
    done
    case "$command" in
        keygen) [ -n "$keyfile" ] || die "keygen needs a file name"; keygen "$keyfile" ;;
        sign)
            [ -n "$key" ] && [ -n "$index" ] || die "sign needs --key and --index"
            sign "$key" "$index" ${add[@]+"${add[@]}"} ;;
        -h|--help) usage ;;
        *) usage >&2; die "unknown command: $command" ;;
    esac
}

main "$@"
