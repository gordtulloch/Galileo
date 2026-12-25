# INDI Server Plugin — SDD (Software Design Description)

| | |
|---|---|
| **Document** | SDD, v0.5, draft |
| **Date** | 2026-11-29 |
| **Upstream** | [PSD](PSD.md), [SRS](SRS.md) |
| **Downstream** | [RTM](RTM.md) |
| **Parent** | [Galileo Core SDD](../../SDD.md) |

**Implementation status:** Section 4 (build, signing and verification scripts, installer) is implemented in the Galileo repository and produced a Nightly package for Ubuntu 26.04 in the earlier, `/opt` layout, which was installed on a Linux server; the relocatable layout described here (user install in `~/.indiserver`) is written and its installer tested with a stand-in package, but no package has been built in it yet. Section 2 (the plugin, 0.1.1) is implemented in the Galileo Plugins repository; it has not yet run on a real Linux server or on macOS. The public signing key is in both repositories and verifies the published index.

## 1. Design decisions

### 1.1 A tarball with an installer, not wheels or a `.deb` (ADR-ISRV-001)

**Decision:** the package is a `.tar.gz` holding two archives and `install.sh`. The programs and libraries are relocatable and the plugin installs them in the user's `~/.indiserver` as that user; only the udev rules, firmware and runtime libraries need `sudo`, in one separate step.

**Rationale:** all 3rd-party drivers need udev rules and firmware, which need root, and their size and the Nightly channel rule out delivery through `PLUG-200`. A `.deb` was the alternative; the owner chose a tarball with an installer, which carries over to other distributions later.

**Consequences:** the installer does what a package manager would: it records its files, replaces a previous install, saves files it overwrites, and ships an uninstaller. Runtime libraries are still installed with `apt-get`, from a list computed at build time.

### 1.2 One installed channel at a time

Stable and Nightly share `~/.indiserver`, because udev rules and firmware are system-wide and two copies would collide. Changing channel means installing the other package, which replaces the first. The build record says which is installed.

### 1.3 A private prefix

`~/.indiserver` keeps INDI apart from a distribution INDI in `/usr`, and needs no root. The build compiles against `/opt/galileo-indi` on the build machine, then gives every staged program and library an `$ORIGIN`-relative RUNPATH (`patchelf`) and proves that nothing still resolves to the build machine's copy, so the package works from any folder. `indiserver` starts drivers with `execlp`, so its `PATH` must include the package's `bin`: the plugin sets it for the process it starts. **Not proven:** data files whose location INDI compiled in (for example skeleton XML) are looked up under the build prefix; a driver that needs one will show it in the server log.

### 1.4 Build on the astro-soft-build recipe (ADR-ISRV-002)

[astro-soft-build](https://gitea.nouspiro.space/nou/astro-soft-build.git) (Dušan Poizl, permissive licence) supplies the sources, build order (libXISF → INDI → 3rd-party libraries → 3rd-party drivers), compiler flags and FX3 `fxload`. Differences:

| astro-soft-build | Here | Why |
|---|---|---|
| `-march=native` | removed | The package runs on other machines (`ISRV-BLD-040`) |
| Prefix `/usr` | Build prefix `/opt/galileo-indi`, installed relocated in `~/.indiserver` | Coexists with a distribution INDI; no root for the programs |
| One combined 3rd-party build | each library and driver separately | One failure is isolated and recorded; off-by-default drivers are built |
| Pinned versions edited by hand | release tags resolved at run time | Stable tracks the latest release |
| KStars, StellarSolver, PHD2 | not built | Not INDI |
| `sudo make install` only | staged `DESTDIR` install, then the real one | The stage is the package; CMake's manifests miss some symlinks |
| `fxload` into `/usr` | into the prefix, udev rules rewritten | Does not overwrite the distribution's `fxload` |

### 1.5 A signed index (ADR-ISRV-003)

**Decision:** the website index, which holds every package's SHA-256, is signed with an Ed25519 key (`ssh-keygen -Y sign`, namespace `galileo-indi-index`, identity `galileo-indi`). The public key ships with the plugin and is in the repository as `scripts/indi_package/allowed_signers`.

**Rationale:** a hash served beside the file does not protect against a compromised web server. Hashes built into the plugin would, but would need a plugin release and reinstall for every package, which Nightly rules out. `ssh-keygen` is present on Ubuntu and macOS, so there is no new Python dependency.

**Consequences:**
- The private key has a passphrase, is kept by the owner outside the repository and off the web server, and is not the server login key.
- Each signed index has a rising `serial`; the plugin stores the highest accepted and refuses a lower one. A first-time user has nothing to compare with, so could still be served an old, validly signed index.
- Replacing a lost or exposed key needs a new plugin release. `allowed_signers` may list several keys, so a spare can be shipped in advance.
- A signature shows that a package is the one the owner signed. It says nothing about the build machine or the sources (1.6).

### 1.6 Pinned sources

`scripts/indi_package/sources.lock` lists the commit of each release the build may use: libXISF, astro-soft-build, both AHP libraries, INDI and `indi-3rdparty`. Adding a line is the owner's record of having reviewed it; the build script prints the line for an unlisted release. Nightly builds INDI and `indi-3rdparty` from `master` without review, and pins the rest. Ubuntu packages are verified by `apt`.

### 1.7 What the user's machine must already have

Two things are needed before the installer can bring in anything else, so neither can come from the package:

- **`ssh-keygen`** (Debian and Ubuntu package `openssh-client`), to check the index signature. If `shutil.which("ssh-keygen")` finds nothing, the plugin shows `sudo apt install openssh-client` (in the `su` form below where there is no `sudo`) and does not download or unpack. There is no fallback to an unsigned check (1.5).
- **A way to become root, for the system step only.** The command shown is `sudo <dir>/install.sh --system --user NAME`. Where there is no `sudo`, or the user is not in the `sudo` group, the panel also shows `su -c '<dir>/install.sh'`, which asks for the root password; the path is quoted with `shlex`. Group membership is only a hint, since `sudoers` can grant access otherwise, so the `sudo` command stays shown whenever `sudo` exists. The same applies to the system uninstall command.

Plain `su` keeps the user's `PATH`, which on Debian lacks the `sbin` directories, so `install.sh` and `uninstall.sh` add them.

## 2. Plugin module design (`indi_server`, Galileo Plugins repository)

The plugin attaches to core only through `galileo.plugins` (`PluginBase`, `PluginContext`, `PluginSettings`) and the event bus. All logic modules are Qt-free and testable on any OS with fakes. The one core change it needs: the Control Panel page shows `equipment:aux` plugin panels, as tabs (core SDD, `PLUG-070`).

| Module | Responsibility | Satisfies |
|---|---|---|
| `plugin` (`__init__`) | `PluginBase`: `panel_level = "equipment:aux"`, `options_label`; starts the service; stops it on disable, removal and Galileo exit (`atexit`); inert on Windows | ISRV-NFR-010, ISRV-NFR-040, ISRV-PROC-010 |
| `settings` | Typed, checked view of `PluginSettings`: channel, port, auto-start, lifetime, drivers, package web address, highest index serial, last PID | ISRV-BIN-010, ISRV-NFR-020, ISRV-DRV-030 |
| `packages` | Fetch the index and signature, verify the signature with `ssh-keygen -Y verify` and the shipped `allowed_signers`, reject a lower serial, then parse; select the entry for channel/OS/arch, download to the cache directory with size and SHA-256 checks, re-check before showing the command, check for `ssh-keygen` and `sudo` (1.7), safe extraction (`tarfile` `data` filter), installed-version detection from `/opt/galileo-indi/.galileo-indi/build-info.json`, install command string | ISRV-BIN-040, -050, -080, -090, -100, -110, -130, -140 |
| `discovery` | The Galileo package's `indiserver` (and nothing else), its version from the program's usage text; the install path is never shown | ISRV-DISC-010 … -030 |
| `catalogue` | Parse `share/indi/*.xml` (`devGroup`/`device`/`driver`), tolerate bad files | ISRV-DRV-010, -040 |
| `server` | Everything that touches the operating system: port probe (`getProperties`; a server with no drivers answers nothing, so a silent port counts only with a matching `indiserver` process), `/proc` or `ps` process listing, `mkfifo` and FIFO writes, spawn in a new session writing to a log file, stop with SIGTERM then SIGKILL and then the server's process group (its drivers), busy-device query | ISRV-PROC-010 … -070, ISRV-DRV-020 |
| `supervisor` | State machine (below), restart back-off 1, 2, 5, 15, 30 s, at most 5 restarts in 5 minutes, bounded ring-buffer log, bus events | ISRV-SUP-010 … -040 |
| `permissions` | Group membership (`dialout`, `plugdev`) and the advised command | ISRV-PERM-010 |
| `service` | One thread owns the supervisor; UI actions are queued to it and return futures; it publishes plain snapshots. Package work runs on a separate daemon thread, so a download never delays Galileo closing | ISRV-NFR-030 |
| `ui` | Control Panel panel and Options page; work on a background thread, results by Qt signals; busy-device confirmation | ISRV-UI-010, -020, ISRV-PROC-070, ISRV-NFR-030 |
| `help/` | `plugin.IndiServerPlugin.md` | ISRV-UI-030 |

### 2.1 A server per Pier (`ISRV-PIER`)

**Feasibility.** Several `indiserver` processes run side by side given separate ports and FIFOs (checked with INDI 2.2.6 on macOS with two servers and the simulators). What they would share, and what is done about it:

| Shared | Effect | Handling |
|---|---|---|
| Local socket `/tmp/indiserver` (builds with shared memory, so Linux; not macOS) | The second server fails to bind and exits | `-u /tmp/indiserver-<port>` for every port but 7624, only when the usage text lists `-u`. From the INDI source; not yet run on Linux |
| `~/.indi/<device>_config.xml` and the rest of `~/.indi` | Two Piers with the same mount driver overwrite each other's serial port and site | Every Pier but the first runs with `HOME` set to `<data dir>/indi_server/pier-<key>` |
| USB devices | A vendor camera driver (for example `indi_asi_ccd`) creates a device for every attached camera, on every server running it | Not preventable here: the panel says so, and the user connects only the Pier's own. Not yet tried with two real cameras |

`settings` keeps one entry per Pier key (`port`, `drivers`, `last_pid`, `own_home`) and hands each `Supervisor` a `PierSettings` view, so the supervisor itself is unchanged in what it does. `service` keeps a supervisor per key, on its one thread; the UI tells it which Piers exist and which is selected (`PluginContext.piers()`, `current_pier()`). Ports are assigned in Pier creation order, when the service first sees the Pier (at start-up, or when a panel is next shown). The first Pier keeps the earlier FIFO and log names, so a server left running by an earlier version is still recognised.

### 2.2 The simulators' star catalog (`ISRV-GSC`)

The CCD and guide simulators run `gsc -c <ra> <dec> -r <radius> -m 0 <mag>` from the server's `PATH`. The program is small and goes in the package (`scripts/indi_package/gsc.sh`, sourced by both build scripts, which fetch the pinned archive, compile `gsc`, require a test query to find stars, and stage it with its notice). The data (about 300 MB) is optional: `starcatalogue` downloads the same pinned archive, unpacks only the region files and the two index tables into `<data dir>/indi_server/gsc`, and the supervisor sets `GSCDAT` to that folder. CDS no longer serves the original archive, so a GitHub mirror (`ValNyz/gsc`, release v1.2) is used; the hash fixes its contents. AURA's copyright notice grants no explicit licence.

**Supervisor states**

```
stopped ──Start──▶ starting ──port answers──▶ running ──Stop──▶ stopped
   │                   │                        │
   │                   └─exit/timeout─▶ restarting ◀─unexpected exit
   │                                        │ limit reached ─▶ failed
   └──port already answers──▶ adopted ──port gone──▶ stopped
```

**Events:** `IndiServerUp`, `IndiServerDown`, `IndiServerAdopted`, `IndiServerFailed` on `galileo.bus` (`source="indi_server"`), each with `port` and `version`; `failed` adds `reason`.

**Busy devices** (`ISRV-PROC-070`) are read from the server itself (connected devices with any property `Busy`), which needs nothing from core's INDI adapters and also covers other clients' activity.

## 3. Data design

### 3.1 Settings

Namespace `plugin.IndiServerPlugin` in Galileo's database (`PluginContext.settings()`). `piers` maps a Pier key to its `port`, `drivers`, `last_pid` and `own_home`; `port` is the first Pier's starting port. Defaults: `channel="stable"`, `port=7624`, `auto_start=false`, `lifetime="with_galileo"`, `drivers=[]`, `index_url="https://www.galileo-imaging.com/indi/index.json"`, `last_index_serial=0`, `last_pid=0`. The FIFO and downloaded packages are under Galileo's cache directory, the server log under its log directory (`galileo.platform`); the log is truncated above 2 MB.

### 3.2 Package index (`/var/www/galileo/indi/index.json`)

```json
{
  "schema": 1,
  "serial": 1795824000,
  "signed": "2026-11-28T00:00:00Z",
  "bundles": [
    {"channel": "stable", "version": "2.2.5", "build": "202611281807", "platform": "linux",
     "slot": "linux_x64-stable", "os": "debian-13", "arch": "amd64", "glibc": "2.41",
     "file": "galileo-indi-linux_x64-stable.tar.gz",
     "size": 0, "sha256": "…", "path": "linux_x64-stable/galileo-indi-linux_x64-stable.tar.gz"}
  ]
}
```

A macOS bundle has `"platform": "darwin"`, `"os": "macos-<major version>"` (for example `macos-15`), `"arch"` `arm64` or `amd64`, and `"min_macos"` in place of `glibc`. `path` is relative to the index. There is **one entry per slot**: `mac-stable`, `mac-latest`, `linux_x64-stable`, `linux_x64-latest`, `linux_rpi-stable`, `linux_rpi-latest` (the `latest` slot holds the `nightly` channel). The plugin looks up the slot for its computer and channel, then compares the entry's `os` and `arch` (and `min_macos`) with the computer's, and says why if they differ (`ISRV-BIN-090`); the signing script drops entries that have no slot, which an earlier plugin wrote. The build script writes each entry (`*.index-entry.json`); the signing script adds it to the index and writes `index.json.sig` beside it. The signature covers the exact bytes of the file.

### 3.3 Package layout

```
galileo-indi-<slot>/
├── install.sh, uninstall.sh   (user copy by default; `--system --user NAME` is the root step)
├── package.env          CHANNEL, VERSION, BUILD, OS_ID, OS_VERSION, ARCH
├── apt-depends.txt      runtime system packages
├── build-info.json      build record (ISRV-BLD-080)
├── payload.tar          the user's copy: files and symlinks only, relative to the install folder
└── system.tar           udev rules and firmware, relative to /; rules carry `@GALILEO_INDI_PREFIX@`, filled in by the root step
```

**macOS** (`ISRV-BLD-120`) differs in what it leaves out and what it adds: `payload.tar` is the only archive (no `system.tar`, no `apt-depends.txt`, so no root step), `package.env` has `OS_ID=macos` and `OS_VERSION=<major>`, and `lib/` holds copies of every Homebrew library the programs need, with their licences under `share/doc/galileo-indi/licenses/<formula>-<version>/`.

The archives have no directory entries, so unpacking cannot change the ownership or mode of existing directories. The package file is `galileo-indi-<slot>.tar.gz` and the folder inside has the same name; the version and build time are in `package.env`, the build record and the index entry, not the name. Version strings: `2.2.5` (Stable), `2.2.6-nightly.g1a2b3c4d` (Nightly).

The user copy's state is in `~/.indiserver/.galileo-indi/` (manifest, build record, uninstaller). The root step's is in `/var/lib/galileo-indi/` (manifest, `system.env` naming the build and user, uninstaller, `backup/` of saved originals); the plugin compares `system.env` with the installed build to know whether to show the command.

## 4. Build script and installer

**`scripts/build_indi_package_linux.sh`**, in order:

1. Parse options; check the release is Debian 12 or 13 or Ubuntu 26.04, non-root, `sudo` present, no distribution INDI, that `sources.lock` is present, and that `/opt/galileo-indi` is absent or a previous build tree (`ISRV-BLD-010`).
2. Install build dependencies (required ones fatal, unavailable optional ones warned).
3. Resolve refs: latest `vX.Y.Z[.W]` tag of INDI and the newest `indi-3rdparty` tag with the same `X.Y.Z`; or `master` (`ISRV-BLD-020`). Look up each pinned commit and stop if one is missing; after each fetch, stop if the commit differs (`ISRV-BLD-110`).
4. Remove what the previous run installed on the build machine.
5. Build with `-D_FILE_OFFSET_BITS=64 -w`, no `-march`, `CMAKE_POLICY_VERSION_MINIMUM=3.5` (`ISRV-BLD-040`). Each component: configure, compile, staged install, real install (`ISRV-BLD-030`). Libraries (including AHP's from their own repositories) before drivers; `indi-toupbase` omits brands whose SDK failed. Logs in `<build>/<channel>/logs/`.
6. Finish the stage: `/usr` merge, `fxload` rules rewrite, licences, strip INDI binaries, drop static libraries, make every program and library relocatable (`patchelf`, `$ORIGIN` RUNPATH) and check it (`ISRV-BLD-050`).
7. Stop if anything failed (unless `--allow-failures`); smoke test the build machine's copy, then the staged copy with no library path set (`ISRV-BLD-070`).
8. `ldd` every staged ELF file and map libraries to packages with `dpkg -S` (`ISRV-BLD-060`).
9. Write build record, tarball, checksum and index entry (`ISRV-BLD-080`). Nothing is uploaded (`ISRV-BLD-090`).

**Releases:** the same script serves Debian 12, Debian 13 and Ubuntu 26.04; the release it runs on is recorded in `package.env`, the build record and the index entry (not the file name), and the installer accepts only that release. Because a slot holds one build, the owner chooses which release builds `linux_x64-*` and `linux_rpi-*`: users of the others are told the package was built for another release and use none. Raspberry Pi OS (64-bit) identifies itself as Debian.

**Skipped on x86-64:** `indi-asi-power`, `indi-rpi-gpio`, `libpigpiod` (Raspberry Pi GPIO), `indi-libcamera` (Raspberry Pi cameras), `indi-bno-imu`, `indi-icm-imu` (libraries not packaged).

**`scripts/build_indi_package_macos.sh`** (`ISRV-BLD-120`) follows the same plan with these differences:

1. Checks: Darwin, macOS 13 or newer, arm64 or x86-64 (recorded as `arm64`/`amd64`), non-root, Xcode command line tools, Homebrew, no Homebrew INDI formula or INDI files in Homebrew's prefix, templates and `sources.lock` present.
2. Dependencies come from `brew install` (required ones fatal, unavailable optional ones warned). Qt and FFmpeg are not installed: bundling them would add hundreds of megabytes and GPL codecs, so drivers that need them are recorded as failed.
3. Everything installs into `<build folder>/<channel>/prefix`, so no `sudo`, `/opt` or `ldconfig`. Compiler flags add `-headerpad_max_install_names` so library names can be rewritten later, and `MACOSX_DEPLOYMENT_TARGET` is the build Mac's major version (Homebrew's libraries need it).
4. There is no `fxload`, udev rules or firmware step. Skipped: the same Raspberry Pi and unpackaged-library components as Linux. Also skipped, as Linux-only: `indi-astarbox`, `indi-gpio`, `libpktriggercord`, `indi-pentax`, `indi-nut`. 3rd-party components are built with the library macros taken from the fetched `indi-3rdparty/CMakeLists.txt` (`FIX_MACOS_LIBRARIES`, which the vendor libraries call), `CMAKE_OSX_ARCHITECTURES` set to this Mac's, C++17, and the QHY firmware installed under `Contents/Resources/DriverSupport/qhy/firmware` in the package (the plugin sets `INDIPREFIX` for the server so the QHY driver finds it). Apogee, Fishcamp, SBIG and DSI hard-code `/usr/local/lib/indi/DriverSupport` for config and firmware, so that path is rewritten in the fetched CMake files to `$PREFIX/Contents/Resources/DriverSupport`. Also skipped: `libinovasdk`/`indi-inovaplx` (the vendor ships no macOS library), and on Apple silicon `libastroasis`/`indi-astroasis` and `libsbig`/`indi-sbig` (the vendor's prebuilt macOS libraries are Intel only, so an arm64 driver cannot link them). A driver that still does not build on macOS fails and is recorded, so a first run may need `--allow-failures`. indi-3rdparty v2.2.5 cannot build `indi-asi` for Apple silicon (its `FindASI.cmake` requires a library ZWO does not ship for it); v2.2.6.1 can.
5. `scripts/indi_package/relocate_macos.py relocate` copies every library that is not part of macOS (found by `otool -l`, following `@rpath` through each file's own search paths) into `lib/`, renames it `@rpath/<name>`, rewrites every reference, replaces every search path with one relative to the file (`@loader_path`) and signs each file ad hoc (Apple silicon refuses an unsigned or modified one). `relocate_macos.py check` fails if any file still loads a library by an absolute path outside macOS, or by a name that does not resolve inside the package, or has an absolute search path (`ISRV-BLD-050`'s test, for Mach-O). The bundled libraries' licences are collected from Homebrew's Cellar.
6. Smoke tests run on the build prefix and, after relocation, on the staged copy.
7. The package is built for a fixed deployment target (macOS 14, or `GALILEO_INDI_MACOS_TARGET`; 13.3 is the lowest the sources compile for, since libXISF uses floating-point `std::to_chars`, and `min_macos` is a major version), not the build Mac's own version. Homebrew's bundled libraries can be built for a newer release, so after relocation `relocate_macos.py minos` reads the highest `minos` of every Mach-O file for this CPU and `min_macos` (and the installer's version check) is the larger of that and the target; the script warns when a bundled library raises it. The build record lists `min_macos` and `bundled_libraries` (library, Homebrew formula, version) in place of the glibc version and runtime packages. The archive is made with bsdtar; the installer and uninstaller are `install_macos.sh`/`uninstall_macos.sh`, packaged as `install.sh`/`uninstall.sh`. The installer installs the user's copy only, clears the download quarantine mark, and refuses an older macOS or another processor type unless `--force` is given. It accepts `--system` and does nothing, so a caller written for the Linux package still works.

Both scripts read the same `sources.lock`, and both take their slot from `scripts/indi_package/target.sh` (`mac`, `linux_x64`, or `linux_rpi` for any ARM Linux; `INDI_TARGET` overrides the detection). The plugin installs the macOS package like the Linux one, minus the root step: it sees `OS_ID=macos` in the package and shows no command.

**`scripts/indi_package/install.sh` / `uninstall.sh`** (the Linux ones; macOS has its own, above) implement `ISRV-BIN-060`/`-070`, and add the `sbin` directories to `PATH` for the root step (`ISRV-BIN-140`). `--dir DIR` and `--root DIR` install the user copy and the root step into sandbox directories without root, `apt-get` or udev, for testing.

**`scripts/sign_indi_index.sh`** (`ISRV-BLD-100`): `keygen` makes the key and appends its public half to `allowed_signers`; `sign` verifies the existing index, adds entries whose packages still match them (replacing the entry of the same slot, and refusing a package not named for its slot), raises the serial, signs a temporary copy, checks it against `allowed_signers` and only then replaces the files.

**`scripts/verify_indi_package.sh`** (`ISRV-BIN-120`): checks the index signature, then the package's size and SHA-256 against its entry. A node needs it, `allowed_signers`, the package, `index.json` and `index.json.sig`.

**`scripts/build_indi_package.sh`** (`ISRV-BLD-130`) is the one command. It decides the target (`indi_target`), runs `build_indi_package_macos.sh` or `build_indi_package_linux.sh` with the channel, then publishes (`--no-upload` builds only; `--upload-only` publishes the earlier build). Publishing (`ISRV-BLD-090`), in order, stopping on the first failure:

1. Show the slot, version, server and the file about to be replaced, and ask (`--yes` skips).
2. Fetch `index.json` and `index.json.sig` from the server (none yet: start a new index).
3. `sign_indi_index.sh sign --add`: refuses an index whose signature is not valid, replaces the slot's entry, signs with the owner's key.
4. `mkdir -p <slot>`; upload the package as `<name>.part`; compare `sha256sum` on the server with the local file; `mv -f` it into place. A mismatch deletes the `.part` and stops, with nothing else changed.
5. Upload `index.json.new` and `index.json.sig.new`; keep the current pair as `*.prev`; rename the new pair into place.

`--unattended` (for cron) implies `--yes`, adds Homebrew's folders to `PATH`, closes stdin, sets `NONINTERACTIVE`/`DEBIAN_FRONTEND`, makes `ssh`/`scp` use `BatchMode`, and runs a preflight **before the build**: the signing key exists and opens with an empty passphrase, the server accepts an ssh login without a password, and (Linux build script) `sudo -n` works. A lock folder under the build folder stops a second build starting while one runs; a lock whose process has gone is cleared. The signing key an unattended run uses has no passphrase, so it is a key made for that machine (`sign_indi_index.sh keygen KEY --no-passphrase --label TEXT`), listed in `allowed_signers` alongside the owner's (`ISRV-BLD-100` asks for a passphrase on the owner's own key). The plugin ships its own copy of `allowed_signers` and accepts a signature from any key in it, so adding a key means copying the file into the plugin and releasing a new plugin version.

Uploads use `ssh` and `scp` to `--host` (default `www.galileo-imaging.com`; the user name comes from `~/.ssh/config` or `USER@HOST`) under `--remote-dir` (default `/var/www/galileo/indi`). The package and index cannot be replaced in one step: a client that fetches between 4 and 5 gets a package that does not match its index, discards it, and a client that finds a bad signature fetches both once more before reporting it. Nothing wrong is installed in either case.

## 5. Security

- The plugin runs the installer as the user, and the root step is run by the user, so nothing reaches either without a valid signature on the index and a matching size and hash (1.5). A compromised web server can withhold packages or serve an old signed index, but cannot substitute its own. The user still runs the command.
- The installer rejects archive paths that are absolute or contain `..`, and system paths that would go through a `/usr` link.
- `indiserver` listens on all interfaces; the panel states this. Core's `NFR-SEC-020` advice about trusted networks applies.

## 6. Interfaces and testing

- **Plugin boundary:** `galileo.plugins`, `galileo.bus`, `galileo.platform`. The public key is shipped as `indi_server/allowed_signers`, which `build_plugins.py` includes in the zip and warns about when missing.
- **Package address:** HTTPS only, plain HTTP accepted from this computer for testing; the signature is checked whatever the address.
- **External:** the website index, signature and packages (HTTPS); `ssh-keygen`; `indiserver` (process, TCP port, FIFO).
- **Testing:** plugin logic against a fake `indiserver` and a local HTTP server, in the plugin's own `tests/`. The build script needs a supported release; its helper functions can be exercised by sourcing it, and the installer with `--root`.
