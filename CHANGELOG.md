# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are pre-releases (`0.9.NNalpha`) tagged `v0.9.NNalpha`.

**Each release has its own archive file in [`docs/changelog/`](docs/changelog/)**, named after the version (e.g. [`0.9.03alpha.md`](docs/changelog/0.9.03alpha.md)); the older monthly files (`2026-09.md`, `2026-10.md`) hold entries from before versioned headings began. This file holds only `[Unreleased]` and the index below, so it stays short. Search the archives (`grep -rn <term> docs/changelog/`) rather than reading them end to end.

**At each release:** run `python scripts/archive_changelog.py <version>` (e.g. `0.9.04alpha`). It moves everything under `[Unreleased]` into `docs/changelog/<version>.md`, leaves `[Unreleased]` empty and adds a line to the index. Then bump the version in `galileo/__init__.py` and `pyproject.toml` (the registration ping follows `__version__` automatically), write `docs/release-notes/v<version>.md`, and tag.

## [Unreleased]

### Added

- **Imaging: "Use Filter Offsets" option at the bottom of Capture Settings.** When ticked, every filter change — the Imaging Filter box, the Filter Wheel page, Sessions and the remote-control surface — shifts the focuser by the difference between the two filters' offsets from the Focus screen's Filter Offsets assistant, so no refocus is needed. Previously offsets were always applied whenever any existed, with no way to turn them off. The choice is saved per Pier in the settings store (`imaging.use_filter_offsets`); until chosen it defaults to on once the assistant has produced offsets for that Pier, and the box updates when the assistant's dialog closes. New `observatory.use_filter_offsets` / `set_use_filter_offsets`. Inline help (`imaging`) and the wiki Imaging article updated; no new requirement (extends FOC-060).

### Changed

- **Library screens: the alternating-row stripes in Sessions, Masters and Dedup lists are now a faint translucent white instead of the default grey,** so the content-area background picture shows through them like the rest of the Library. Visual only; no controls changed, so inline help and the wiki need no change.

## Releases

| Version | Date | Notes |
|---|---|---|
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
