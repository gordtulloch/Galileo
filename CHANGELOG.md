# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are pre-releases (`0.9.NNalpha`) tagged `v0.9.NNalpha`.

**Each release has its own archive file in [`docs/changelog/`](docs/changelog/)**, named after the version (e.g. [`0.9.03alpha.md`](docs/changelog/0.9.03alpha.md)); the older monthly files (`2026-09.md`, `2026-10.md`) hold entries from before versioned headings began. This file holds only `[Unreleased]` and the index below, so it stays short. Search the archives (`grep -rn <term> docs/changelog/`) rather than reading them end to end.

**At each release:** run `python scripts/archive_changelog.py <version>` (e.g. `0.9.04alpha`). It moves everything under `[Unreleased]` into `docs/changelog/<version>.md`, leaves `[Unreleased]` empty and adds a line to the index. Then bump the version in `galileo/__init__.py` and `pyproject.toml` (the registration ping follows `__version__` automatically), write `docs/release-notes/v<version>.md`, and tag.

## [Unreleased]

### Changed

- **VS Analysis marks analyzed sessions and can hide them** (`VST-AN-110`; code in Galileo-Plugins); the Gain column is dropped. Requirements and design updated in `docs/plugins/vstarget/`.
- **VSTarget plate-solves and measures one image per session** (`VST-AN-020`; code in Galileo-Plugins): the stack, or the only frame. Requirements and design updated in `docs/plugins/vstarget/`.
- **VSTarget can plate-solve with a solver plugin** (`VST-AN-120`; code in Galileo-Plugins). Requirements, design and traceability are in `docs/plugins/vstarget/`; `AST-010`, `SKY-020` and `T3S-010` now require the image's orientation (CD matrix) in a solution.
- **Plugin zips are now rebuilt whenever plugin code changes, without asking first** (a working rule in `CLAUDE.md`). Installing the zip remains a manual step.
- **Library › Images › Load New no longer lists filenames while it looks for masters.** The progress dialog now reads "Scanning for Masters..." for that step, then shows file progress while loading as before.
- **Plugins can now read the selected Pier** (`PluginContext.current_pier()`, `PLUG-230`): its name, Observatory and optical tubes. VSTarget uses it in place of its own telescope settings. Needs Galileo restarted.
- **VSTarget plugin documents now describe a session-based VS Analysis screen** (`docs/plugins/vstarget/`: PSD goal G5, new requirement `VST-AN-110` with SDD and RTM entries). The screen itself is in the Galileo-Plugins repository; reinstall the plugin from its zip to get it.

### Added
- **Sessions have a type: Normal, or VariableStar (`SES-370`).** Saving a VariableStar session, as the VSTarget plugin's Create Session does, adds its targets to the variable-star targets, so their captured images are listed for analysis. Adds database migration 044; existing sessions are Normal.

### Added
- **Planning > History: Requeue Session** makes a new session under Sessions identical to the one in History (`HIST-070`), and an on-screen panel confirms it. History entries now keep the session's blocks, camera and type, so this works for runs from now on; older entries cannot be requeued. Inline help, wiki and design documents updated.

### Changed
- **VS Targets (plugin): Dither is no longer a per-target option;** `VST-100` and its design note say so. Details are in the plugin's changelog.

### Fixed
- **Frames taken by a session run now appear as imaging sessions in the Library** (`LIB-160`), so variable stars show up under VS Analysis. They were catalogued but never grouped. When a run ends, however it ends, sessions are made for every frame that has none yet, as Library > Sessions does; frames from earlier runs are picked up by the next one.
- **Running the test suite no longer writes into your History.** Tests isolated the settings folder but not the data folder, so test sessions ("Could not start: No camera connected") appeared under Planning > History. Entries already there can be removed with Delete Session.
- **Control Panel: filter names show their current value after Set.** The text beside each name box was the driver's fixed label (the CCD Simulator keeps "Red" after the slot is renamed), so it looked as if Set had done nothing. It is now the slot number and the name the driver holds (`EQP-AUX-020`). Inline help updated.
- **Control Panel: values you are entering are no longer put back.** The two-second refresh only spared the field with the cursor in it, so moving on to another filter's name or colour, or pressing **Set**, could restore the old value. Refreshing now pauses from your first change until you press **Set** (`EQP-AUX-020`). Inline help updated.
- **A session that fails now says so.** A block that failed (such as a filter that is not on the wheel) was only logged: the run ended "completed", a Run session was deleted, no notification went out and History showed nothing. The run now ends in error (`SES-380`) and the session is kept. A failed slew or other essential step no longer ends the run on the spot: imaging is skipped, but park, dome close, stop guiding, warm camera and notification blocks still run; each error appears as an on-screen panel (`NOTE-070`); the configured notification channels are told; and History lists the run in red with its error and log, even with no frames (`HIST-060`). Sessions that cannot start are reported the same way.
- **The main window fits a 1080p screen again.** The Star Atlas criteria panel and the Solve screen's left column now scroll; their full height had set the window's minimum above what the screen holds, which printed a `QWindowsWindow::setGeometry: Unable to set geometry` warning and pushed the bottom of the window off screen.
- **VS Targets (plugin): Create Session works again;** it failed with an error and left an unsaved session behind.

### Changed
- **Options > Planning: the Astrospheric and DarkSkySites API keys save automatically** when you press Enter or leave the field; their two Save buttons are gone. Inline help updated.
- **VS Targets (plugin): the Download button is now "Submit Query", on the row of filter checkboxes under the Sections panel.**
- **VS Targets (plugin): Plate solve, Autofocus, Dither and Guiding are chosen per target,** as tick-box columns in the plan; `VST-100` and its design note say so. Details are in the plugin's changelog.
- **A plugin package's menu items now appear in the order the plugin declares them,** not alphabetically by internal class name. With VSTarget installed, the Science menu lists planning (renamed "VS Targets" in the updated plugin) above VS Analysis.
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
