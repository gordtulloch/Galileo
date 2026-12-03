# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are pre-releases (`0.9.NNalpha`) tagged `v0.9.NNalpha`.

**Each release has its own archive file in [`docs/changelog/`](docs/changelog/)**, named after the version (e.g. [`0.9.03alpha.md`](docs/changelog/0.9.03alpha.md)); the older monthly files (`2026-09.md`, `2026-10.md`) hold entries from before versioned headings began. This file holds only `[Unreleased]` and the index below, so it stays short. Search the archives (`grep -rn <term> docs/changelog/`) rather than reading them end to end.

**At each release:** run `python scripts/archive_changelog.py <version>` (e.g. `0.9.04alpha`). It moves everything under `[Unreleased]` into `docs/changelog/<version>.md`, leaves `[Unreleased]` empty and adds a line to the index. Then bump the version in `galileo/__init__.py` and `pyproject.toml` (the registration ping follows `__version__` automatically), write `docs/release-notes/v<version>.md`, and tag.

## [Unreleased]

### Added

- Competitive analysis of Astrolarius's planning functions, with 14 screen captures from its demo, at `docs/competitive/Astrolarius.md`. It lists ten gaps in Galileo's Planning module (a night go/no-go verdict, a multi-night outlook, imaging projects with hour goals, derived seeing and rain watch, exposure and filter advisors, smarter multi-rig planning and others), with proposed priorities and sequencing, as input to future core enhancements. Documentation only; no code or requirements changed.
- What's Up Tonight now shows the selected Observatory's modelled Bortle class and estimated zenith SQM (sky brightness) under the day/night band, looked up from the darkskysites.com API (`WUT-130`). Enter a free DarkSkySites API key under Options > Planning; with no key the line is hidden. The lookup is cached for a day per Observatory, the key is stored in the database and sent only as a header, and an explicit "Data: DarkSkySites.com" credit, linked to https://darkskysites.com as the service requires, is shown beside the values. Informational only; ranking is unchanged. Documented in the inline help, the Planning wiki article, SRS/SDD/RTM.

### Changed

- **The INDI package is now relocatable and installs in `~/.indiserver` without root.** `scripts/build_indi_package.sh` gives every program and library a RUNPATH relative to itself (needs `patchelf`, installed with the build dependencies), checks that nothing still loads the build machine's `/opt/galileo-indi`, smoke-tests the staged copy, and writes two archives: the user's files and the root-only files (USB rules, firmware). `install.sh` installs the first as the user and, with `--system --user NAME`, the second as root; `uninstall.sh` mirrors both. The next package must be built again and published; the earlier one, made for `/opt`, is refused by plugin 0.1.1. Not yet built or run on Linux; data files whose path INDI compiled in may still point at the build prefix.
- **INDI Server plugin 0.1.1 (design documents and wiki): only the Galileo INDI package is used.** The "Server program" and "Location" settings are removed, because someone with their own INDI has no need of the plugin, and the plugin no longer shows where the package is installed. Also fixed in the plugin: choosing Nightly and pressing **Download package** fetched Stable, because the channel only took effect after **Save**.

### Fixed

- **`build_indi_package.sh` stopped at "Preparing the staging tree" with a `sed` error.** The new `@GALILEO_INDI_PREFIX@` placeholder in the USB rules clashed with the `@` that `sed` used as its delimiter. Introduced and fixed within this unreleased work.
- **Source installs on Linux, macOS and Windows no longer crash at start-up with `No module named 'aiohttp'`.** `requirements.txt`, which every installer and upgrade script installs from, had drifted from `pyproject.toml` and lacked `aiohttp`, `cryptography`, `segno`, `psutil`, `keyring` and `tzdata`, and the `PySide6<6.12` cap. Re-run `install/upgrade.sh` (or the installer) to pick them up. A new test fails if the two lists diverge again.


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
