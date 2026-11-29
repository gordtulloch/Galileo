# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are pre-releases (`0.9.NNalpha`) tagged `v0.9.NNalpha`.

**Each release has its own archive file in [`docs/changelog/`](docs/changelog/)**, named after the version (e.g. [`0.9.03alpha.md`](docs/changelog/0.9.03alpha.md)); the older monthly files (`2026-09.md`, `2026-10.md`) hold entries from before versioned headings began. This file holds only `[Unreleased]` and the index below, so it stays short. Search the archives (`grep -rn <term> docs/changelog/`) rather than reading them end to end.

**At each release:** run `python scripts/archive_changelog.py <version>` (e.g. `0.9.04alpha`). It moves everything under `[Unreleased]` into `docs/changelog/<version>.md`, leaves `[Unreleased]` empty and adds a line to the index. Then bump the version in `galileo/__init__.py` and `pyproject.toml` (the registration ping follows `__version__` automatically), write `docs/release-notes/v<version>.md`, and tag.

## [Unreleased]

### Added

- **The INDI package signing public key** (`scripts/indi_package/allowed_signers`). The verify script and the plugin accept only packages listed in an index signed by it. No wiki or help change.

- **The INDI Server plugin (`ISRV`), version 0.1.0, is written.** It lives in the Galileo Plugins repository (`indi_server`): on Linux and macOS it downloads the Galileo INDI package, checks its signature and checksum and shows the install command, runs and watches a local `indiserver`, and manages its drivers. It has not yet run on a real server. The design documents are updated to match what was built, and the wiki has a new article.

- **A script that builds a complete INDI install package (`ISRV-BLD`).** [`scripts/build_indi_package.sh`](scripts/build_indi_package.sh), run by hand on a Debian 12, Debian 13 or Ubuntu 26.04 build machine (x86-64 or ARM64; the package suits only that release), builds the latest stable INDI release (or nightly with `--channel nightly`) with every 3rd-party driver that can be built there, and writes a tarball with an installer and uninstaller, a checksum, a build record and the website index entry. The package installs under `/opt/galileo-indi` with `sudo ./install.sh`, on a telescope node with or without Galileo. It is based on Dušan Poizl's astro-soft-build scripts. Nothing is uploaded. **Not yet run on any of those releases:** version selection, packaging, install, upgrade and uninstall were exercised with a stand-in build; compiling INDI, dependency detection and the smoke test were not.

- **INDI packages can be verified before they are installed (`ISRV-BIN-110`/`120`, `ISRV-BLD-100`/`110`).** [`scripts/sign_indi_index.sh`](scripts/sign_indi_index.sh) creates the owner's signing key and signs the website index holding each package's SHA-256; [`scripts/verify_indi_package.sh`](scripts/verify_indi_package.sh) checks a download on a machine without Galileo. The build now uses only the source commits listed in [`sources.lock`](scripts/indi_package/sources.lock) and stops if one has changed or a new INDI release is not yet listed; Nightly INDI itself cannot be pinned. **Still to do:** the owner has to create the key and review the first listed commits, and the plugin's own check is designed but not written. No wiki or inline-help change.

- **INDI packages: machines without `ssh-keygen` or `sudo` are covered (`ISRV-BIN-130`/`140`).** The design has the plugin say what is missing and how to proceed. The installer and uninstaller now work when run with `su` on Debian, and the verify script reports a missing `ssh-keygen` instead of a bad signature. The plugin side is not written yet. No wiki or inline-help change.

- **Requirements, design and traceability for the INDI Server plugin** ([`docs/plugins/indi_server/`](docs/plugins/indi_server/SRS.md): SRS, SDD, RTM). The plugin itself is not written yet. No wiki or inline-help change: there is nothing in the application to describe so far.

- **The INDI Server scope changed (PSD v1.0):** the user chooses Stable or Nightly; all drivers including 3rd party are included, not a curated set; the package is a tarball installed with `sudo` and downloaded from the website, not wheels installed with the plugin; Debian and Ubuntu come first.

- **Feasibility study: INDI on Windows in Docker** ([`docs/INDI on Windows.md`](<docs/INDI on Windows.md>)). Evaluates running INDI in a container, with USB devices forwarded by usbipd-win, instead of an Alpaca bridge to ASCOM drivers. Conclusion: feasible but not ready to recommend; nothing was tested with hardware. It includes step-by-step setup instructions, also untested, for running INDI in WSL 2 without Docker. Documentation only, so no help, wiki, requirement or README changes.

### Fixed

- **A plugin panel for Equipment > Control Panel now appears (`PLUG-070`).** The page ignored plugins that asked to be there. Such panels are now tabs beside **Devices**, which holds the INDI property browser; restart Galileo after installing the plugin.

- **The INDI package build skipped its optional build libraries, so many drivers failed to configure (`ISRV-BLD-010`).** The script's check for whether a package was available wrongly said no, so libraries such as libftdi, Qt, LibRaw and GPhoto were never installed. After updating, delete `~/galileo-indi-build/stable/build` and run the build again. No help or wiki change.

### Removed

- **The scripts to build INDI from source on Arch Linux are gone** (`build_indi_stable.sh`, `build_indi_nightly.sh`, `indi_build_common.sh`). They appeared only in 0.9.11alpha, and Arch Linux / StellarMate OS is no longer a platform we are pursuing for this. The wiki's Installation page no longer mentions them.

## Releases

| Version | Date | Notes |
|---|---|---|
| 0.9.11alpha | 2026-11-29 | [Changelog](docs/changelog/0.9.11alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.11alpha) |
| 0.9.10alpha | 2026-11-25 | [Changelog](docs/changelog/0.9.10alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.10alpha) |
| 0.9.09alpha | 2026-11-23 | [Changelog](docs/changelog/0.9.09alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.09alpha) |
| 0.9.08alpha | 2026-11-18 | [Changelog](docs/changelog/0.9.08alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.08alpha) |
| 0.9.07alpha | 2026-11-12 | [Changelog](docs/changelog/0.9.07alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.07alpha) |
| 0.9.06alpha | 2026-11-09 | [Changelog](docs/changelog/0.9.06alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.06alpha) |
| 0.9.05alpha | 2026-11-05 | [Changelog](docs/changelog/0.9.05alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.05alpha) |
| 0.9.04alpha | 2026-11-03 | [Changelog](docs/changelog/0.9.04alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.04alpha) |
| 0.9.03alpha | 2026-10-31 | [Changelog](docs/changelog/0.9.03alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.03alpha) |
| 0.9.02alpha and earlier (0.9.0alpha, 0.9.01alpha) | 2026-10-25 and before | [Changelog](docs/changelog/0.9.02alpha-and-earlier.md), [GitHub releases](https://github.com/gordtulloch/Galileo/releases) |
