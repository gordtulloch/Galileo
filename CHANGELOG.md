# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are pre-releases (`0.9.NNalpha`) tagged `v0.9.NNalpha`.

**Each release has its own archive file in [`docs/changelog/`](docs/changelog/)**, named after the version (e.g. [`0.9.03alpha.md`](docs/changelog/0.9.03alpha.md)); the older monthly files (`2026-09.md`, `2026-10.md`) hold entries from before versioned headings began. This file holds only `[Unreleased]` and the index below, so it stays short. Search the archives (`grep -rn <term> docs/changelog/`) rather than reading them end to end.

**At each release:** run `python scripts/archive_changelog.py <version>` (e.g. `0.9.04alpha`). It moves everything under `[Unreleased]` into `docs/changelog/<version>.md`, leaves `[Unreleased]` empty and adds a line to the index. Then bump the version in `galileo/__init__.py` and `pyproject.toml` (the registration ping follows `__version__` automatically), write `docs/release-notes/v<version>.md`, and tag.

## [Unreleased]

### Added

- **A script that builds a complete INDI install package (`ISRV-BLD`).** [`scripts/build_indi_package.sh`](scripts/build_indi_package.sh), run by hand on a Debian 12, Debian 13 or Ubuntu 26.04 build machine (x86-64 or ARM64; the package suits only that release), builds the latest stable INDI release (or nightly with `--channel nightly`) with every 3rd-party driver that can be built there, and writes a tarball with an installer and uninstaller, a checksum, a build record and the website index entry. The package installs under `/opt/galileo-indi` with `sudo ./install.sh`, on a telescope node with or without Galileo. It is based on Dušan Poizl's astro-soft-build scripts. Nothing is uploaded. **Not yet run on any of those releases:** version selection, packaging, install, upgrade and uninstall were exercised with a stand-in build; compiling INDI, dependency detection and the smoke test were not.
- **INDI packages can be verified before they are installed (`ISRV-BIN-110`/`120`, `ISRV-BLD-100`/`110`).** [`scripts/sign_indi_index.sh`](scripts/sign_indi_index.sh) creates the owner's signing key and signs the website index holding each package's SHA-256; [`scripts/verify_indi_package.sh`](scripts/verify_indi_package.sh) checks a download on a machine without Galileo. The build now uses only the source commits listed in [`sources.lock`](scripts/indi_package/sources.lock) and stops if one has changed or a new INDI release is not yet listed; Nightly INDI itself cannot be pinned. **Still to do:** the owner has to create the key and review the first listed commits, and the plugin's own check is designed but not written. No wiki or inline-help change.
- **INDI packages: machines without `ssh-keygen` or `sudo` are covered (`ISRV-BIN-130`/`140`).** The design has the plugin say what is missing and how to proceed. The installer and uninstaller now work when run with `su` on Debian, and the verify script reports a missing `ssh-keygen` instead of a bad signature. The plugin side is not written yet. No wiki or inline-help change.
- **Requirements, design and traceability for the INDI Server plugin** ([`docs/plugins/indi_server/`](docs/plugins/indi_server/SRS.md): SRS, SDD, RTM). The plugin itself is not written yet. No wiki or inline-help change: there is nothing in the application to describe so far.
- **The INDI Server scope changed (PSD v1.0):** the user chooses Stable or Nightly; all drivers including 3rd party are included, not a curated set; the package is a tarball installed with `sudo` and downloaded from the website, not wheels installed with the plugin; Debian and Ubuntu come first.

### Changed

- **The Star Atlas now draws deep-sky objects that have no catalogued magnitude (`SKYMAP-010`).** Nebulae and clusters such as NGC 281 were missing when browsing the map. They now appear whenever their catalogue is switched on; the deep-sky magnitude limit does not hide them, so the NGC and IC catalogues look noticeably busier (about 800 and 1,000 more objects across the whole sky).

### Fixed

- **The INDI package build skipped its optional build libraries, so many drivers failed to configure (`ISRV-BLD-010`).** The script's check for whether a package was available wrongly said no, so libraries such as libftdi, Qt, LibRaw and GPhoto were never installed. After updating, delete `~/galileo-indi-build/stable/build` and run the build again. No help or wiki change.
- **Star Atlas Find now finds objects that have no catalogued magnitude (`SKYMAP-120`).** Searching for "NGC 281" (the Pacman Nebula) went to the galaxy NGC 2810 across the sky, because the map dropped objects of unknown magnitude and Find only searched what was left. Find now reaches them, accepts a name with or without spaces, no longer offers NGC 2810 when NGC 281 exists, and shows an unknown magnitude as a dash instead of 99.0. If you saved a target from the wrong result, remove it from Planning > Targets.

### Removed

- **The scripts to build INDI from source on Arch Linux are gone** (`build_indi_stable.sh`, `build_indi_nightly.sh`, `indi_build_common.sh`). They were never part of a release, and Arch Linux / StellarMate OS is no longer a platform we are pursuing for this. The wiki's Installation page no longer mentions them.

### Fixed

- **Set Park Position no longer claims success when the mount refuses (`EQP-MNT-010`).** Over INDI, Galileo sent the command and never read the answer, so a refusal (the ZWO AM5 refuses on old firmware, in alt-az mode, before homing, while moving, or when a park position already exists) looked like success and the next Park went elsewhere. Galileo now waits for the driver's reply and shows its reason in the status bar, with the mount firmware (where the driver reports it) and the INDI driver version. The Mount screen's help lists the AM3/AM5 conditions.

### Added

- **Feasibility study: INDI on Windows in Docker** ([`docs/INDI on Windows.md`](<docs/INDI on Windows.md>)). Evaluates running INDI in a container, with USB devices forwarded by usbipd-win, instead of an Alpaca bridge to ASCOM drivers. Conclusion: feasible but not ready to recommend; nothing was tested with hardware. It includes step-by-step setup instructions, also untested, for running INDI in WSL 2 without Docker. Documentation only, so no help, wiki, requirement or README changes.

- **Article: running INDI on Windows with Docker or WSL 2** (`docs/INDI on Windows - Substack.md`). A reader-friendly summary of the pros and cons from the feasibility study, for posting publicly. Documentation only.

- **Cool on connect (`EQP-CAM-050`).** Each camera on Equipment > Camera has a new **Cool on connect** toggle button (off by default; press Save). When on, the cooler starts as soon as the camera connects, by any route including the headless Master and remote clients, so the camera can cool while you set up, and the Imaging screen's **Cooler on** box is ticked. The Imaging screen's cooling **Target** is now remembered per camera, and is the temperature used. Adds database migration 043.

- **A remote capture now uses the filter it names (`CSURF-120`).** `imaging.capture` accepted a filter but only wrote it into the frame's header; the wheel did not move, so a frame could be labelled with a filter it was not taken through. The Master now moves the wheel first (applying the filter's focus offset), refuses a filter the wheel does not have, and, when none is named, records the filter the wheel is on. Needs the Master restarted; no plugin reinstall.

- **Remote clients can watch an autofocus run.** Each autofocus exposure now becomes the Pier's latest frame for previews (`PREV-070`), so the Focus screen picture in the MobileConnect apps updates point by point. The same frame is what other clients' current-frame views show until the next capture. Needs the Master restarted; no plugin reinstall.

- **Flats runs say what they are doing (`CAL-110`).** The Flats Assistant and session Flat Capture blocks now post notices when starting, preparing the mount or flat panel, changing filter, adjusting exposure or panel brightness, capturing each frame, and finishing, stopping or failing.

### Changed

- **Flats appear on the Imaging screen like other frames.** Each exposure is shown in the preview, and the status line reports how many flats reached the Library. Saved flats now carry the full FITS header (telescope, camera, gain, temperature and so on), so the Library no longer files them with those unknown.

## Releases

| Version | Date | Notes |
|---|---|---|
| 0.9.10alpha | 2026-11-25 | [Changelog](docs/changelog/0.9.10alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.10alpha) |
| 0.9.09alpha | 2026-11-23 | [Changelog](docs/changelog/0.9.09alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.09alpha) |
| 0.9.08alpha | 2026-11-18 | [Changelog](docs/changelog/0.9.08alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.08alpha) |
| 0.9.07alpha | 2026-11-12 | [Changelog](docs/changelog/0.9.07alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.07alpha) |
| 0.9.06alpha | 2026-11-09 | [Changelog](docs/changelog/0.9.06alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.06alpha) |
| 0.9.05alpha | 2026-11-05 | [Changelog](docs/changelog/0.9.05alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.05alpha) |
| 0.9.04alpha | 2026-11-03 | [Changelog](docs/changelog/0.9.04alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.04alpha) |
| 0.9.03alpha | 2026-10-31 | [Changelog](docs/changelog/0.9.03alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.03alpha) |
| 0.9.02alpha and earlier (0.9.0alpha, 0.9.01alpha) | 2026-10-25 and before | [Changelog](docs/changelog/0.9.02alpha-and-earlier.md), [GitHub releases](https://github.com/gordtulloch/Galileo/releases) |
