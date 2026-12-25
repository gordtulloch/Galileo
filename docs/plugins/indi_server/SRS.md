# INDI Server Plugin — SRS (Software Requirements Specification)

| | |
|---|---|
| **Document** | SRS, v0.5, draft |
| **Date** | 2026-11-29 |
| **Upstream** | [PSD](PSD.md) v1.2 |
| **Downstream** | [SDD](SDD.md), [RTM](RTM.md) |
| **Parent** | [Galileo Core SRS](../../SRS.md) |

Covers the `ISRV` domains from [PSD Section 7](PSD.md). IDs are `ISRV-<SUB>-<###>` in steps of 10; priorities are core's MVP/P2/P3.

**Operating environment.** The plugin runs on core's platforms and is functional on Linux and macOS; on Windows it declares itself unsupported. The Galileo INDI package is published in six **slots** on the website: `mac`, `linux_x64` and `linux_rpi` (any ARM Linux, for Raspberry Pi OS), each `-stable` or `-latest` (the Nightly channel). A slot holds **one** build, made on one operating system release and processor type: a Linux slot suits that Debian or Ubuntu release; the `mac` slot suits one processor type (Apple silicon or Intel) and macOS of the build's version or newer. The plugin installs the Linux and macOS packages. A computer the slot's package does not fit gets discovery-only mode, with the reason.

**Terms.** *Package*: the Galileo INDI tarball. *Channel*: Stable or Nightly. *Managed server*: one the plugin started. *Adopted server*: one already running when the plugin looked.

## 1. `ISRV-BIN` — Install package

| ID | Requirement | Priority |
|---|---|---|
| ISRV-BIN-010 | The user shall be able to choose the **Stable** or **Nightly** channel of the INDI package. The default is Stable. The choice shall be stored in Galileo's database. | MVP |
| ISRV-BIN-020 | A package shall be a single `.tar.gz` holding an installer, an uninstaller, the files to install, the list of runtime system packages, and a build record. The files shall be in two archives: the INDI files, which work from any folder (each program finds its libraries relative to itself) and install in the user's own `~/.indiserver` with no administrator rights; and the udev rules and device firmware, which need root. No library-path or `PATH` file shall be installed system-wide. A macOS package has only the first archive (`ISRV-BLD-120`). | MVP |
| ISRV-BIN-030 | A package shall contain `indiserver`, the INDI core drivers, and every `indi-3rdparty` driver and vendor library that can be built for its platform, with their udev rules, firmware, driver description XML and licence files, and an `fxload` able to load FX3 devices. | MVP |
| ISRV-BIN-040 | The plugin shall download the website's package index and its signature over HTTPS, offer only the entry in the slot for this computer and the chosen channel (`mac`, `linux_x64` or `linux_rpi`, `-stable` or `-latest`), and download that package over HTTPS. It shall verify the size and SHA-256 against the signed index before using it, discard a file that does not match, refuse archive members that would unpack outside the destination, and not block the UI thread. | MVP |
| ISRV-BIN-050 | The plugin shall install a verified package in `~/.indiserver` itself, by running the package's installer as the user, and shall not show the user where it is installed. It shall then show the exact command for the one step that needs root (`sudo`, or as in `ISRV-BIN-140`), with a copy button, whenever that step has not been run for the installed build. The plugin shall never run a command with elevated privileges, and shall install or show a command only for a package that has passed `ISRV-BIN-110` and `ISRV-BIN-040`, including one downloaded earlier. | MVP |
| ISRV-BIN-060 | The installer shall install the user's copy without root, replacing a previous one. Its root step shall check the operating system release and architecture (overridable), install the runtime system packages, USB rules and firmware, point the rules at the user's copy, save any pre-existing file it overwrites, never write through the `/bin`, `/sbin`, `/lib` or `/lib64` links, and reload the udev rules. It shall work without Galileo, for use on a telescope node. | MVP |
| ISRV-BIN-070 | The uninstaller shall remove exactly the files the installer installed and restore the files it saved. | MVP |
| ISRV-BIN-080 | The plugin shall report the installed package's channel, version and build date, and say when the index holds a newer build of the chosen channel, or when the installed channel differs from the chosen one. It shall not install an update without the user running the command. | MVP |
| ISRV-BIN-090 | On a platform with no package, and where the slot's one published build was made for another Linux release, another processor type or a newer macOS, the plugin shall work in discovery-only mode, say why and what the package was built for, and download nothing. | MVP |
| ISRV-BIN-100 | Before showing an install or uninstall command, the plugin shall tell the user if a managed server is running and offer to stop it. | P2 |
| ISRV-BIN-110 | No package shall be used unless the index listing it carries a valid signature made by a key whose public half ships with the plugin. The signature shall be checked before the index is read. The plugin shall refuse an index older than the newest it has accepted. There shall be no option to skip or override these checks. | MVP |
| ISRV-BIN-120 | A machine without Galileo shall be able to verify a downloaded package, by the same signature and hash, before unpacking it or running its installer, using a script and public key obtained from the Galileo repository. | MVP |
| ISRV-BIN-130 | Where `ssh-keygen`, needed to check signatures, is not available, the plugin shall say so, show the command that installs it, and use no package until it is present. The verification script shall likewise report it as missing, not as a failed signature. | MVP |
| ISRV-BIN-140 | Where `sudo` is not installed, or the user does not appear to be allowed to use it, the plugin shall show how to run the root step of the installer, and of the uninstaller, as root instead. Both scripts shall work when run that way. | MVP |

## 2. `ISRV-BLD` — Build and publication

| ID | Requirement | Priority |
|---|---|---|
| ISRV-BLD-010 | `scripts/build_indi_package_linux.sh` shall build the package on Debian 12, Debian 13 or Ubuntu 26.04, for the release and architecture it runs on, run by hand as a normal user, installing its own build dependencies; it shall refuse another operating system release, running as root, or a machine with the distribution's INDI packages installed. | MVP |
| ISRV-BLD-020 | The script shall build the Stable channel by default, from the latest INDI release tag (or one given) and the matching `indi-3rdparty` tag, and the Nightly channel from both repositories' `master`. A new release is built only once listed as required by `ISRV-BLD-110`. | MVP |
| ISRV-BLD-030 | The script shall build libXISF, INDI core, `fxload`, the vendor libraries and each 3rd-party driver separately, including drivers that upstream leaves off by default. A component not buildable for the architecture shall be skipped with a recorded reason. A failed component shall not stop the others, but shall stop packaging unless the user allowed failures; a failure of libXISF, INDI core or `fxload` shall stop the run. | MVP |
| ISRV-BLD-040 | Binaries shall be built to run on any machine of the target architecture (no build-host CPU tuning). | MVP |
| ISRV-BLD-050 | The package shall be collected from a staged install tree, with files under `/bin`, `/sbin`, `/lib` and `/lib64` moved to their `/usr` equivalents, udev rules pointing at the packaged `fxload`, and every program and library given a RUNPATH relative to itself so the package works from any folder. The script shall fail if any staged program would still load a library from the build machine's install. | MVP |
| ISRV-BLD-060 | The script shall determine the system packages providing every shared library the staged binaries load, and treat an unresolved library as a failure. | MVP |
| ISRV-BLD-070 | Before packaging, the script shall start the built server with the telescope simulator, add the CCD simulator through the FIFO, and require both devices to answer, both for the build machine's install and for the staged, relocatable copy with no library path set. | MVP |
| ISRV-BLD-080 | Each build shall produce a package named for its slot (`galileo-indi-<slot>.tar.gz`; a new build of the slot replaces it), its SHA-256, a build record (channel, version, sources with commits, OS, architecture, glibc, compiler, components built, failed and skipped, drivers listed in XML but absent, runtime packages, file hashes) and the package's index entry. | MVP |
| ISRV-BLD-090 | The build scripts shall upload nothing. Publishing shall be a separate step run by the owner (`ISRV-BLD-130`): upload the package into its slot folder under a temporary name, verify the SHA-256 on the server, rename it over the package in the slot, then replace the index and signature, keeping the previous pair. A package in a slot is replaced by the next build of that slot and by nothing else. | P2 |
| ISRV-BLD-100 | A signing script, run only by the owner, shall create the signing key (passphrase-protected, kept outside the repository and off the web server) and add packages to the index and sign it. It shall refuse a package that no longer matches its index entry and an existing index whose signature is not valid, and shall give each signed index a higher serial number than the last. | MVP |
| ISRV-BLD-120 | `scripts/build_indi_package_macos.sh` shall build the package on macOS 13 or newer with Xcode's command line tools and Homebrew, for the processor type (arm64 or amd64) it runs on, run by hand as a normal user without `sudo`, installing into a folder of its own; it shall refuse another operating system, running as root, or a machine with Homebrew's INDI formulae installed. It shall meet `ISRV-BLD-020`, `-030` (without `fxload`, which macOS has no use for), `-040`, `-070`, `-080` and `-110` as the Linux script does, and: build only commits from the same `sources.lock`; copy every library a program loads that is not part of macOS into the package, with its licence files, and record each in the build record; give every program and library a search path relative to itself (`@loader_path`), sign them ad hoc, and fail if any would still load a library from the build machine; and write an index entry with platform `darwin`, `slot`, `os` `macos-<major version>` and `min_macos`. The macOS package has one archive (`payload.tar`): macOS has no USB rules or firmware step and no system libraries to install, so its installer has no root step (`install.sh --system` does nothing) and refuses an older macOS or another processor type unless forced. | MVP |
| ISRV-BLD-130 | `scripts/build_indi_package.sh` shall be the one command for building and publishing: it shall detect whether the machine is a Mac, Linux on x86-64 or Linux on ARM, run the matching build script for the stable or latest channel, then publish the result to the website slot named for that machine and channel (`mac-stable`, `mac-latest`, `linux_x64-stable`, `linux_x64-latest`, `linux_rpi-stable`, `linux_rpi-latest`) at `www.galileo-imaging.com`. Publishing shall: show the slot, version, server and files to be replaced and ask first (unless told `--yes`); fetch the website's index and refuse one whose signature is not valid; add the package to the index in place of that slot's entry and sign it with the owner's key, which stays on the building machine; upload the package under a temporary name, compare its SHA-256 on the server with the local file and only then rename it into place; replace the index and signature, keeping the previous pair; and change nothing on the server if any check fails. It shall be possible to build without publishing and to publish an earlier build without rebuilding. It shall have an unattended mode, for cron, that answers every question yes, never prompts, runs with a usable `PATH` and no terminal, runs only one build at a time per machine, and checks before building that publishing can succeed (signing key present and without a passphrase, server reachable by ssh key, and on Linux passwordless `sudo`), exiting non-zero on any failure. | MVP |
| ISRV-BLD-110 | The build script shall build only source commits listed in `scripts/indi_package/sources.lock`, with the exception of Nightly INDI and `indi-3rdparty`. A source that is not listed, or does not match its listed commit, shall stop the run, whether or not failures are allowed. | MVP |

## 3. `ISRV-DISC` — Discovery

| ID | Requirement | Priority |
|---|---|---|
| ISRV-DISC-010 | The plugin shall find the installed Galileo INDI package and report its version. It shall use no other `indiserver`, and shall not show the user where the package is installed. | MVP |
| ISRV-DISC-020 | The Galileo package shall be the only source of `indiserver`: the plugin has no setting to choose another program or location. (A user with their own INDI has no need of this plugin.) | MVP |
| ISRV-DISC-030 | When the package is not installed the panel shall say so and offer the package download, where one exists for the platform. | MVP |

## 4. `ISRV-PROC` — Process control

| ID | Requirement | Priority |
|---|---|---|
| ISRV-PROC-010 | When Galileo starts, and on demand, the plugin shall check whether a server answers on the configured port (default 7624); if so it shall adopt it and start no second one. | MVP |
| ISRV-PROC-020 | With auto-start on, or on Start, the plugin shall start `indiserver` with the configured port, a control FIFO, the selected drivers on its `PATH`, and captured output. A port already in use by something that is not an INDI server shall be reported. | MVP |
| ISRV-PROC-030 | Stop shall end a managed server cleanly and escalate only if it does not exit within a bounded time. | MVP |
| ISRV-PROC-040 | The user shall choose whether a managed server stops with Galileo or is left running; a server left running shall be adopted at the next start. | MVP |
| ISRV-PROC-050 | The plugin shall never stop, restart or reconfigure an adopted server, other than adding or removing drivers the user asks for. | MVP |
| ISRV-PROC-060 | A recorded process ID shall be verified against the running process before it is trusted, and the user shall be able to stop a server the plugin started earlier. | P2 |
| ISRV-PROC-070 | Stopping a server or removing a driver while the server reports a connected, busy device shall require confirmation. | MVP |

## 5. `ISRV-DRV` — Drivers

| ID | Requirement | Priority |
|---|---|---|
| ISRV-DRV-010 | The driver list shall be built from the source's driver description XML files, grouped as INDI groups them, with a search filter; a missing or unreadable file shall not prevent typing a driver name. | MVP |
| ISRV-DRV-020 | The user shall be able to add and remove drivers while the server runs, through its FIFO, for a managed server and for an adopted one whose FIFO is found and writable; otherwise the panel shall say why driver management is unavailable. | MVP |
| ISRV-DRV-030 | The selected drivers shall be remembered in Galileo's database and loaded at the next start. A selected driver that is no longer installed shall be reported, not dropped. | MVP |
| ISRV-DRV-040 | The simulator drivers shall be offered for a first-run check without hardware. | MVP |
| ISRV-DRV-050 | Drivers shall be chosen in two columns of equal width, each half the page, like an Ekos profile: on the left the available drivers in a tree by category, on the right the selected drivers, with arrow buttons (and double-click) moving drivers between them. | MVP |

## 5a. `ISRV-PIER` — A server per Pier

| ID | Requirement | Priority |
|---|---|---|
| ISRV-PIER-010 | Each Pier shall have its own server with its own port, selected drivers, state and log; the panel and Options page shall show and act on the Pier selected in the top bar. Several shall be able to run at once, and a deleted Pier's managed server shall be stopped. | MVP |
| ISRV-PIER-020 | The first Pier shall get the configured port (default 7624) and each Pier added after it the next port above the highest in use. The user may change a Pier's port, but not to one another Pier has. | MVP |
| ISRV-PIER-030 | A Pier's port and selected drivers shall be stored in Galileo's database under a key that survives renaming; settings made before servers were per Pier shall pass to the first Pier. | MVP |
| ISRV-PIER-040 | Servers shall not collide: each shall have its own control FIFO and, where the server opens a local socket, its own socket path; drivers of every Pier but the first shall keep their saved settings apart. A driver selected on more than one Pier shall be pointed out. | MVP |
| ISRV-PIER-050 | A Pier's running server shall be offered to core as that Pier's INDI server (`PLUG-250`). | MVP |

## 5b. `ISRV-GSC` — The simulators' star catalog

| ID | Requirement | Priority |
|---|---|---|
| ISRV-GSC-010 | The user shall be able to download the Guide Star Catalog, and remove it, from the plugin's settings page. Nothing shall be downloaded unless asked. | MVP |
| ISRV-GSC-020 | The download shall use HTTPS, be checked against a pinned size and SHA-256 before use, be cancellable, and unpack only the catalog's data files; nothing from the archive shall be run by the plugin. | MVP |
| ISRV-GSC-030 | Servers the plugin starts shall be told where the catalog is (`GSCDAT`), unless the user has set it themselves. | MVP |
| ISRV-GSC-040 | The page shall say whether the catalog is installed, its size, and when the installed package has no `gsc` program to read it. | MVP |
| ISRV-GSC-050 | Each INDI package shall include the `gsc` program, built by the package build from an archive pinned by SHA-256 and checked by a star query, with its notice. The catalog shall not be in the package. | MVP |

## 6. `ISRV-SUP` — Supervision

| ID | Requirement | Priority |
|---|---|---|
| ISRV-SUP-010 | The plugin shall show the server state (stopped, starting, running, adopted, restarting, failed) and its recent log output. | MVP |
| ISRV-SUP-020 | A managed server that exits unexpectedly shall be restarted with increasing delay, at most a bounded number of times in a window; after that the plugin shall stop trying and tell the user. | MVP |
| ISRV-SUP-030 | Server up, down, adopted and failed shall be published on the event bus. | MVP |
| ISRV-SUP-040 | Log capture shall be bounded in size. | MVP |

## 7. `ISRV-UI` — User interface

| ID | Requirement | Priority |
|---|---|---|
| ISRV-UI-010 | A panel on Equipment > Control Panel (`panel_level = "equipment:aux"`) shall show state, source, Start/Stop, the driver list and the log. | MVP |
| ISRV-UI-020 | An Options page shall set the channel, port, auto-start, lifetime and package web address (HTTPS), and offer package download, update check and the install command. It shall say that Nightly INDI sources are not reviewed before they are built. | MVP |
| ISRV-UI-030 | Every control shall have inline help, and the wiki shall describe the feature. | MVP |
| ISRV-UI-040 | The Options page shall also show the selected Pier's server state and start and stop it. | MVP |

## 8. `ISRV-PERM` — Permissions and first run

| ID | Requirement | Priority |
|---|---|---|
| ISRV-PERM-010 | On Linux the plugin shall detect that the user lacks membership of a group needed for serial or USB devices and show the command that adds it. | P2 |

## 9. `ISRV-NFR` — Cross-cutting

| ID | Requirement | Priority |
|---|---|---|
| ISRV-NFR-010 | Disabled, or on Windows, the plugin shall be inert; disabling or removing it shall stop a managed server unless it is set to be left running. | MVP |
| ISRV-NFR-020 | All settings shall be stored in Galileo's database through the plugin settings store; the only files the plugin writes are the FIFO, the log and downloaded packages under Galileo's platform directories. | MVP |
| ISRV-NFR-030 | No process, network or file-hashing work shall block the UI thread. | MVP |
| ISRV-NFR-040 | The plugin shall need no change to core's INDI adapters, and a fault in it shall not stop core. | MVP |

## 10. Counts

| Domain | Requirements | MVP | P2 | P3 |
|---|---|---|---|---|
| ISRV-BIN | 14 | 13 | 1 | 0 |
| ISRV-BLD | 13 | 12 | 1 | 0 |
| ISRV-DISC | 3 | 3 | 0 | 0 |
| ISRV-PROC | 7 | 6 | 1 | 0 |
| ISRV-DRV | 5 | 5 | 0 | 0 |
| ISRV-PIER | 5 | 5 | 0 | 0 |
| ISRV-GSC | 5 | 5 | 0 | 0 |
| ISRV-SUP | 4 | 4 | 0 | 0 |
| ISRV-UI | 4 | 4 | 0 | 0 |
| ISRV-PERM | 1 | 0 | 1 | 0 |
| ISRV-NFR | 4 | 4 | 0 | 0 |
| **Total** | **65** | **61** | **4** | **0** |
