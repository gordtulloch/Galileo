# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are pre-releases (`0.9.NNalpha`) tagged `v0.9.NNalpha`.

**Each release has its own archive file in [`docs/changelog/`](docs/changelog/)**, named after the version (e.g. [`0.9.03alpha.md`](docs/changelog/0.9.03alpha.md)); the older monthly files (`2026-09.md`, `2026-10.md`) hold entries from before versioned headings began. This file holds only `[Unreleased]` and the index below, so it stays short. Search the archives (`grep -rn <term> docs/changelog/`) rather than reading them end to end.

**At each release:** run `python scripts/archive_changelog.py <version>` (e.g. `0.9.04alpha`). It moves everything under `[Unreleased]` into `docs/changelog/<version>.md`, leaves `[Unreleased]` empty and adds a line to the index. Then bump the version in `galileo/__init__.py` and `pyproject.toml` (the registration ping follows `__version__` automatically), write `docs/release-notes/v<version>.md`, and tag.

## [Unreleased]

### Added
- **Draft scope document for an Internal Guider plugin** ([docs/plugins/internal_guider/PSD.md](docs/plugins/internal_guider/PSD.md)): autoguiding inside Galileo, without PHD2, using mount pulse guiding, with a PHD2-level feature set including a Guiding Assistant and a Calibration Assistant. It is for review only; there is no code yet. It records that core needs changes first (mount pulse guiding, a guider interface plugins can register, camera subframes, access to Library master darks, so the plugin keeps no dark library of its own) and that it reverses the core PSD's "no bundled guiding engine" non-goal for users who install the plugin.

### Changed
- **Equipment pages save automatically; the Save button is gone.** Camera, Mount, Filter Wheel, Focuser, Rotator, Dome, Flat Panel, Switches, Weather/Safety, Optics and the other device pages now store their settings under the selected Pier as soon as you finish editing a field (leave it, press Enter, pick a combo entry or tick a box), and when you remove a camera, focuser or tube panel. It is one small database write per finished edit, not per keystroke, so half-typed host names are never stored. Choosing a scanned device saves it too. With no Pier selected the status bar says so instead of a dialog interrupting each edit. Shared logic is in `galileo/ui/app_window/_autosave.py`. Options/Settings pages keep their Save buttons. Inline help, the wiki and the equipment tests (which now call `tests/autosave_util.save_page`) were updated.

## Releases

| Version | Date | Notes |
|---|---|---|
| 0.9.13alpha | 2026-12-15 | [Changelog](docs/changelog/0.9.13alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.13alpha) |
| 0.9.12alpha | 2026-12-12 | [Changelog](docs/changelog/0.9.12alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.12alpha) |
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
