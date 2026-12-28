# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are pre-releases (`0.9.NNalpha`) tagged `v0.9.NNalpha`.

**Each release has its own archive file in [`docs/changelog/`](docs/changelog/)**, named after the version (e.g. [`0.9.03alpha.md`](docs/changelog/0.9.03alpha.md)); the older monthly files (`2026-09.md`, `2026-10.md`) hold entries from before versioned headings began. This file holds only `[Unreleased]` and the index below, so it stays short. Search the archives (`grep -rn <term> docs/changelog/`) rather than reading them end to end.

**At each release:** run `python scripts/archive_changelog.py <version>` (e.g. `0.9.04alpha`). It moves everything under `[Unreleased]` into `docs/changelog/<version>.md`, leaves `[Unreleased]` empty and adds a line to the index. Then bump the version in `galileo/__init__.py` and `pyproject.toml` (the registration ping follows `__version__` automatically), write `docs/release-notes/v<version>.md`, and tag.

## [Unreleased]

### Added

- **A code review of 0.9.14alpha**, with the results of the static checks, in [`docs/Code Review 0.9.14alpha.md`](docs/Code%20Review%200.9.14alpha.md).

### Changed

- **The wiki's Getting Started page is brought up to date with 0.9.14alpha**, and screenshots there and in the Equipment, Planning, Imaging, Focus, Guiding and Library articles are replaced with ones from the soak test. It now lists the current menus, leaves out features held back from this release, and describes Save Mode, Mount Control and the current Library actions. Documentation only, so no help or design document change.

### Fixed

- **Opening or closing a roll-off roof froze Galileo until the roof stopped**, for up to three minutes, so **Abort** could not be pressed (`EQP-DOME-010`). The Dome page now sends these commands in the background; Open, Close and Park are greyed out meanwhile. Unpark Mount (Mount page, Mount Control window and Star Atlas menu) no longer freezes the window either. Their tests now wait for the background command instead of expecting it at once.
- **A calibrated frame could be calibrated a second time** if a queued stack and **Calibrate** reached it together, leaving the calibrated file filed as an original (`LIB-350`).
- **A session ending in a Stack block could make duplicate or empty Library sessions** (`LIB-160`): the run's end and the stack job made them at the same time.
- **A second master could overwrite the first** when two sessions differed only in gain or offset (`LIB-040`). The second now gets a numbered name.
- **Update Library and Recover Catalog skipped a processed copy of a hidden frame** as if it were identical (`LIB-360`). A file whose contents differ is now added.
- **Cloud backup could report a calibrated frame as backed up without uploading it**, and then delete the local copy of a hidden one (`LIB-130`). Contents are now compared, and a different file is uploaded beside the existing one. Cloud sync is still switched off in releases.
- **Live stacking could save the stack in place of a sub** (`IMG-160`). If the stack of an earlier frame finished while the camera was still being asked about the next one (this needed a plugin such as live photometry to be running, and a camera that takes time to answer, as an Alpaca camera does), the file saved and added to the Library for that exposure held the stack and the raw frame was not written anywhere. Such subs from 0.9.14alpha cannot be recovered; they show as noticeably smoother than their neighbours.
- **Restoring a hidden frame could swap the raw and calibrated files** (`LIB-350`). If the first file move failed, or Galileo ended just as the restore began, undoing it exchanged the two while the Library still described them the other way round. The journal of moves now records each one as it starts, and only those are undone (database migration 052). If you restored a frame in 0.9.14alpha and saw an error or a crash, check that the two files are what their names say.
- **A restore that failed twice could delete the raw frame** (`LIB-350`): the move failed and so did putting it back, and the temporary folder holding the frame was then removed. The folder is now kept while it has a file in it, and the frame is put back when Galileo next starts.

### Changed (Imaging)

- **The wiki's Getting Started page shows the AutoConfigure dialog** (`assets/screenshots/autoconfigure.png`).
- **Camera cooling is in its own window**, opened by a **Cooling** button beside **Refocus**, which leaves more room in the capture settings. The controls and what they do are unchanged. The wiki's Imaging screenshot still shows the old box.
- **Mount Control moved beside Cooling**, above the image preview (under **Tools** in the portrait layout).

### Fixed (review of the fixes above)

- **Calibrate and Library > Sessions froze while another task held the Library** (`NFR-PERF-020`), with Cancel dead.
  They now stay responsive while waiting, can be cancelled, and get the next turn rather than waiting out a whole
  queued stack.
- **Calibrate without replace could redo a frame** that a queued stack had just calibrated; it is now skipped
  (`LIB-350`).
- **Remaking a numbered master made another file** each time, `(3)`, `(4)` and so on (`LIB-040`). It is written back
  to its own file.
- **Quitting during a roof or unpark command could crash Galileo** (`EQP-DOME-010`). It now waits for the command to
  finish, which for a slow roof can take up to three minutes.
- **Recover Catalog could leave a hidden raw frame without a record** when a processed copy carried its ID
  (`LIB-360`).
- **The command-line cloud sync checked the wrong cloud object** before deleting a local copy (`LIB-130`).

## Releases

| Version | Date | Notes |
|---|---|---|
| 0.9.14alpha | 2026-12-28 | [Changelog](docs/changelog/0.9.14alpha.md), [GitHub release](https://github.com/gordtulloch/Galileo/releases/tag/v0.9.14alpha) |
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
