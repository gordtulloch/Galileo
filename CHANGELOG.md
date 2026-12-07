# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are pre-releases (`0.9.NNalpha`) tagged `v0.9.NNalpha`.

**Each release has its own archive file in [`docs/changelog/`](docs/changelog/)**, named after the version (e.g. [`0.9.03alpha.md`](docs/changelog/0.9.03alpha.md)); the older monthly files (`2026-09.md`, `2026-10.md`) hold entries from before versioned headings began. This file holds only `[Unreleased]` and the index below, so it stays short. Search the archives (`grep -rn <term> docs/changelog/`) rather than reading them end to end.

**At each release:** run `python scripts/archive_changelog.py <version>` (e.g. `0.9.04alpha`). It moves everything under `[Unreleased]` into `docs/changelog/<version>.md`, leaves `[Unreleased]` empty and adds a line to the index. Then bump the version in `galileo/__init__.py` and `pyproject.toml` (the registration ping follows `__version__` automatically), write `docs/release-notes/v<version>.md`, and tag.

## [Unreleased]

### Added

- **A device server only has to be typed once per session (`PROF-140`).** Entering the Driver (INDI or Alpaca), Server and Port on any Equipment page now fills them in on every other Equipment page that has no saved device, including pages already open, so when all your devices are on one server you just press **Scan** on each page. Pages with a saved device keep their own connection, a loopback address is not shared, and nothing is written until you press **Save**; the shared value lasts until Galileo closes.
- Competitive analysis of Astrolarius's planning functions, with 14 screen captures from its demo, at `docs/competitive/Astrolarius.md`. It lists ten gaps in Galileo's Planning module (a night go/no-go verdict, a multi-night outlook, imaging projects with hour goals, derived seeing and rain watch, exposure and filter advisors, smarter multi-rig planning and others), with proposed priorities and sequencing, as input to future core enhancements. Documentation only; no code or requirements changed.
- What's Up Tonight now shows the selected Observatory's modelled Bortle class and estimated zenith SQM (sky brightness) under the day/night band, looked up from the darkskysites.com API (`WUT-130`). Enter a free DarkSkySites API key under Options > Planning; with no key the line is hidden. The lookup is cached for a day per Observatory, the key is stored in the database and sent only as a header, and an explicit "Data: DarkSkySites.com" credit, linked to https://darkskysites.com as the service requires, is shown beside the values. Informational only; ranking is unchanged. Documented in the inline help, the Planning wiki article, SRS/SDD/RTM.

### Changed

- **Equipment > Camera: *Cool on connect* is now a checkbox instead of a toggle button.** It is an on/off setting saved with the camera, and a checkbox shows that more clearly than a highlighted button. It behaves as before: tick it and press **Save**.
- **Installers and upgrade scripts now install Galileo in editable mode from `pyproject.toml`.** Runtime dependencies come from the package metadata instead of a separate list, preventing installer dependency drift; editable mode also keeps the app tied to the source checkout as it updates.
- **The INDI package is now relocatable and installs in `~/.indiserver` without root.** `scripts/build_indi_package.sh` gives every program and library a RUNPATH relative to itself (needs `patchelf`, installed with the build dependencies), checks that nothing still loads the build machine's `/opt/galileo-indi`, smoke-tests the staged copy, and writes two archives: the user's files and the root-only files (USB rules, firmware). `install.sh` installs the first as the user and, with `--system --user NAME`, the second as root; `uninstall.sh` mirrors both. The next package must be built again and published; the earlier one, made for `/opt`, is refused by plugin 0.1.1. Not yet built or run on Linux; data files whose path INDI compiled in may still point at the build prefix.
- **INDI Server plugin 0.1.1 (design documents and wiki): only the Galileo INDI package is used.** The "Server program" and "Location" settings are removed, because someone with their own INDI has no need of the plugin, and the plugin no longer shows where the package is installed. Also fixed in the plugin: choosing Nightly and pressing **Download package** fetched Stable, because the channel only took effect after **Save**.

### Fixed

- **The Sessions tab could stop responding to clicks after you right-clicked a block to edit it (macOS).** On macOS the right-click fired when the button went *down*, so the block's parameter dialog opened while the button was still held. The dialog then received the button release, and the main window never did. After the dialog closed, Qt still thought the right button was pressed and ignored every later click, so the window looked frozen even though it was still running. The dialog now opens only once the right button is released. Block drags now start only with the left button, since a right-button drag could lose its release in the same way. Regression tests in `tests/test_ses.py`. The help text and wiki needed no change: right-click still edits a block.
- **The Star Atlas showed no constellation names (or boundaries) on a new install while VizieR's main server was down.** Both are built from the IAU boundary catalogue, which Galileo downloads from VizieR once and then caches. It only ever asked CDS in Strasbourg, which was answering every query with a "Page unavailable" 404, so nothing was cached and the names were never drawn. The boundaries and the Bright Star Catalogue now fall back to VizieR's Harvard and IUCAA mirrors when CDS fails. Once the catalogue is cached, no network is needed.
- **Galileo could abort ("Fatal Python error: Aborted", a glibc heap-corruption error) a moment after a Library screen finished loading.** The Library ran each catalog query as a Python `QRunnable` holding its own signal object. Qt deleted the finished job on its pool thread while the UI thread was deleting that signal object, so two threads tore down the same PySide wrapper. Seen on Linux with Python 3.14 and PySide6 6.11; it depends on timing, so it is rare. Library queries now run on a plain thread pool that holds no Qt objects and report back through one long-lived object on the UI thread. Each worker also closes its database connection when it finishes, so a query after the Library location changes reads the new catalog.
- **AllSkyCam plugin 1.1.1 (plugin source and its design document): the same crash fix.** Its downloads and connection tests used the same Python `QRunnable` pattern as the Library screens, and now run the same way: a plain thread pool whose jobs hold no Qt object, reporting through one long-lived object on the UI thread.
- **Linux source installs on Python 3.14 (e.g. Ubuntu 26.04) failed with `sep.c: fatal error: Python.h: No such file or directory`.** PyPI has no prebuilt `sep` wheel for 3.14, so pip compiles it, which needs the Python headers and a C compiler that the installer never installed. `install-linux.sh` now installs `build-essential` and `python3.X-dev` for the Python it chose (`base-devel` on Arch); `upgrade-linux.sh` warns before installing, and again if pip fails, giving the command to run. On an existing install, run `sudo apt-get install build-essential python3.14-dev` (use your Python version), then `install/upgrade-linux.sh`.
- **`build_indi_package.sh` stopped at "Preparing the staging tree" with a `sed` error.** The new `@GALILEO_INDI_PREFIX@` placeholder in the USB rules clashed with the `@` that `sed` used as its delimiter. Introduced and fixed within this unreleased work.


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
