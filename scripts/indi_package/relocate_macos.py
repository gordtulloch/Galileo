# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch
"""Make a staged INDI tree for macOS self-contained and relocatable (ISRV-BLD-120).

Used by ``scripts/build_indi_package_macos.sh``; it needs Apple's command line tools
(``otool``, ``install_name_tool``, ``codesign``) and the Python 3 that ships with them
(3.9), so no newer syntax.

    relocate_macos.py relocate ROOT --prefix BUILD_PREFIX [--report FILE]
    relocate_macos.py check ROOT

``relocate`` finds every Mach-O file under ROOT and makes each find its libraries next
to itself, with no copy of the build machine's Homebrew or install prefix needed:

* a library outside macOS (``/usr/lib``, ``/System``) that a file loads, by absolute path
  or through an ``@rpath`` the file's own search path resolves, is copied into
  ``ROOT/lib`` and given the install name ``@rpath/<name>``, and so on for what it loads;
* a library the build installed under BUILD_PREFIX is the same file under ROOT;
* every file's search path is replaced by one relative to itself (``@loader_path``);
* each file is signed ad hoc again, which Apple silicon requires after any change.

``check`` proves it: nothing may load a library by an absolute path outside macOS, every
``@rpath`` and ``@loader_path`` name must resolve to a file inside ROOT, and every search
path must be relative. ``--report`` writes the bundled libraries as JSON.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys

SYSTEM_PREFIXES = ("/usr/lib/", "/System/")
MACHO_MAGIC = {b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe",
               b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}
DEP_COMMANDS = {"LC_LOAD_DYLIB", "LC_LOAD_WEAK_DYLIB", "LC_REEXPORT_DYLIB", "LC_LAZY_LOAD_DYLIB",
                "LC_LOAD_UPWARD_DYLIB"}


class RelocateError(Exception):
    pass


def run(*argv):
    result = subprocess.run(argv, capture_output=True, text=True)  # noqa: S603 - fixed Apple tools, our own paths
    if result.returncode != 0:
        raise RelocateError(f"{' '.join(argv[:2])} failed: {(result.stderr or result.stdout).strip()}")
    return result.stdout


def is_macho(path):
    if os.path.islink(path) or not os.path.isfile(path):
        return False
    try:
        with open(path, "rb") as handle:
            magic = handle.read(4)
    except OSError:
        return False
    if magic not in MACHO_MAGIC:
        return False
    # 0xcafebabe is also a Java class file: ask otool.
    return magic != b"\xca\xfe\xba\xbe" or subprocess.run(["otool", "-h", path], capture_output=True).returncode == 0  # noqa: S603, S607


def macho_files(root):
    found = []
    for folder, _dirs, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            if is_macho(path):
                found.append(path)
    return sorted(found)


def load_commands(path):
    """(own install name or None, dependencies, rpaths) of the first architecture in *path*."""
    install_id, deps, rpaths = None, [], []
    command = None
    for line in run("otool", "-l", path).splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "cmd":
            command = parts[1]
        elif len(parts) >= 2 and parts[0] in ("name", "path") and command is not None:
            value = line.strip()[len(parts[0]):].strip()
            value = value.rsplit(" (offset", 1)[0]
            if command == "LC_ID_DYLIB" and parts[0] == "name":
                install_id = install_id or value
            elif command in DEP_COMMANDS and parts[0] == "name":
                deps.append(value)
            elif command == "LC_RPATH" and parts[0] == "path":
                rpaths.append(value)
    return install_id, deps, rpaths


def is_system(name):
    return name.startswith(SYSTEM_PREFIXES)


def expand(name, loader_dir, rpaths):
    """The files *name* could be, as loader would look. @executable_path is taken to be the
    loader's own folder: the files this is used on sit in bin/ or lib/ next to each other."""
    if name.startswith("@rpath/"):
        tail = name[len("@rpath/"):]
        return [os.path.normpath(os.path.join(expand_dir(r, loader_dir), tail)) for r in rpaths]
    if name.startswith(("@loader_path/", "@executable_path/")):
        return [os.path.normpath(os.path.join(loader_dir, name.split("/", 1)[1]))]
    return [os.path.normpath(name)] if os.path.isabs(name) else []


def expand_dir(rpath, loader_dir):
    if rpath.startswith(("@loader_path", "@executable_path")):
        tail = rpath.split("/", 1)[1] if "/" in rpath else ""
        return os.path.normpath(os.path.join(loader_dir, tail))
    return rpath


def inside(path, root):
    return os.path.realpath(path).startswith(os.path.realpath(root) + os.sep)


def relative_rpath(file_path, lib_dir):
    rel = os.path.relpath(lib_dir, os.path.dirname(file_path))
    return "@loader_path" if rel == "." else "@loader_path/" + rel


def relocate(root, prefix, report=None):
    root = os.path.abspath(root)
    lib_dir = os.path.join(root, "lib")
    os.makedirs(lib_dir, exist_ok=True)
    prefix = os.path.realpath(prefix)
    bundled = {}                       # destination name -> source path
    origin = {}                        # bundled copy -> the file it was copied from
    queue = macho_files(root)
    done = set()

    def internal_target(name, file_path, rpaths):
        """The file under ROOT that *name* means for *file_path*, or None."""
        loader_dir = os.path.dirname(file_path)
        for candidate in expand(name, loader_dir, rpaths):
            real = os.path.realpath(candidate)
            if inside(real, root) and os.path.exists(real):
                return real
            if real.startswith(prefix + os.sep):
                mapped = os.path.join(root, os.path.relpath(real, prefix))
                if os.path.exists(mapped):
                    return mapped
        if name.startswith("@rpath/") and os.path.exists(os.path.join(lib_dir, name[len("@rpath/"):])):
            return os.path.join(lib_dir, name[len("@rpath/"):])
        return None

    def bundle(name, file_path, rpaths):
        """Copy the external library *name* into ROOT/lib; the file there, or None if not found.
        A bundled copy looks for its own libraries where the original was, not where the copy is."""
        base = os.path.basename(name)
        for candidate in expand(name, os.path.dirname(origin.get(file_path, file_path)), rpaths):
            if os.path.exists(candidate):
                destination = os.path.join(lib_dir, base)
                source = os.path.realpath(candidate)
                if base in bundled and bundled[base] != source:
                    raise RelocateError(f"two different libraries are both called {base}: {bundled[base]} and {source}")
                if base not in bundled:
                    shutil.copy2(source, destination)
                    os.chmod(destination, 0o755)  # noqa: S103 - a program library, as the build made it
                    bundled[base] = source
                    origin[destination] = source
                    queue.append(destination)
                return destination
        return None

    while queue:
        path = queue.pop(0)
        if path in done:
            continue
        done.add(path)
        install_id, deps, rpaths = load_commands(path)
        changes = []
        for dep in deps:
            if is_system(dep) or dep == install_id:
                continue
            target = internal_target(dep, path, rpaths)
            if target is None:
                target = bundle(dep, path, rpaths)
            if target is None:
                raise RelocateError(f"{os.path.relpath(path, root)} needs {dep}, which cannot be found")
            new = ("@rpath/" + os.path.relpath(target, lib_dir)) if inside(target, lib_dir) \
                else "@loader_path/" + os.path.relpath(target, os.path.dirname(path))
            if new != dep:
                changes += ["-change", dep, new]
        arguments = ["install_name_tool"]
        if install_id is not None and os.path.dirname(path) == lib_dir and install_id != "@rpath/" + os.path.basename(path):
            arguments += ["-id", "@rpath/" + os.path.basename(path)]
        arguments += changes
        for rpath in dict.fromkeys(rpaths):   # otool lists every architecture of a universal binary, so an rpath repeats; delete it once
            arguments += ["-delete_rpath", rpath]
        if len(arguments) > 1:
            run(*arguments, path)
        run("install_name_tool", "-add_rpath", relative_rpath(path, lib_dir), path)

    for path in macho_files(root):
        run("codesign", "--force", "--sign", "-", path)
    if report:
        with open(report, "w") as handle:
            json.dump([{"name": name, "source": source} for name, source in sorted(bundled.items())], handle, indent=2)
            handle.write("\n")
    print(f"{len(done)} files made relocatable, {len(bundled)} libraries bundled")


def check(root):
    root = os.path.abspath(root)
    problems = []
    files = macho_files(root)
    for path in files:
        shown = os.path.relpath(path, root)
        install_id, deps, rpaths = load_commands(path)
        for rpath in rpaths:
            if not rpath.startswith("@loader_path"):
                problems.append(f"{shown}: search path {rpath} is not relative to the file")
            elif not os.path.isdir(expand_dir(rpath, os.path.dirname(path))) \
                    or not inside(expand_dir(rpath, os.path.dirname(path)), root):
                problems.append(f"{shown}: search path {rpath} leaves the package")
        for dep in deps:
            if is_system(dep) or dep == install_id:
                continue
            if not dep.startswith(("@rpath/", "@loader_path/")):
                problems.append(f"{shown}: loads {dep} by an absolute path")
                continue
            found = [c for c in expand(dep, os.path.dirname(path), [expand_dir(r, os.path.dirname(path)) for r in rpaths])
                     if os.path.exists(c) and inside(c, root)]
            if not found:
                problems.append(f"{shown}: {dep} does not resolve inside the package")
    for problem in problems:
        print("PROBLEM: " + problem, file=sys.stderr)
    if problems:
        return 1
    print(f"{len(files)} files load only the package's own libraries and macOS")
    return 0


def minimum_macos(root):
    """(highest minimum macOS major version any file in *root* asks for, that file) for this Mac's CPU."""
    root = os.path.abspath(root)
    arch = platform.machine()
    best, best_file = 0, None
    for path in macho_files(root):
        result = subprocess.run(["vtool", "-arch", arch, "-show-build", path],  # noqa: S603,S607 - Apple tool
                                capture_output=True, text=True)
        if result.returncode != 0:
            continue    # no slice for this CPU (a vendor library for another one): it is never loaded
        command = None
        for line in result.stdout.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[0] == "cmd":
                command = parts[1]
            # LC_BUILD_VERSION says "minos"; the older LC_VERSION_MIN_MACOSX says "version" (elsewhere
            # "version" is the linker's own).
            wanted = "minos" if command == "LC_BUILD_VERSION" else "version" if command == "LC_VERSION_MIN_MACOSX" else None
            if len(parts) == 2 and parts[0] == wanted and parts[1][0].isdigit():
                major = int(parts[1].split(".")[0])
                if major > best:
                    best, best_file = major, os.path.relpath(path, root)
    return best, best_file


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="action", required=True)
    one = sub.add_parser("relocate")
    one.add_argument("root")
    one.add_argument("--prefix", required=True, help="where the build installed (absolute install names point there)")
    one.add_argument("--report")
    two = sub.add_parser("check")
    two.add_argument("root")
    three = sub.add_parser("minos", help="print the highest macOS version the files in ROOT need")
    three.add_argument("root")
    args = parser.parse_args(argv)
    try:
        if args.action == "relocate":
            relocate(args.root, args.prefix, args.report)
            return 0
        if args.action == "minos":
            major, source = minimum_macos(args.root)
            print(f"{major} {source or ''}".rstrip())
            return 0
        return check(args.root)
    except RelocateError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
