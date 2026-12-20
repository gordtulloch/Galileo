# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are pre-releases (`0.9.NNalpha`) tagged `v0.9.NNalpha`.

**Each release has its own archive file in [`docs/changelog/`](docs/changelog/)**, named after the version (e.g. [`0.9.03alpha.md`](docs/changelog/0.9.03alpha.md)); the older monthly files (`2026-09.md`, `2026-10.md`) hold entries from before versioned headings began. This file holds only `[Unreleased]` and the index below, so it stays short. Search the archives (`grep -rn <term> docs/changelog/`) rather than reading them end to end.

**At each release:** run `python scripts/archive_changelog.py <version>` (e.g. `0.9.04alpha`). It moves everything under `[Unreleased]` into `docs/changelog/<version>.md`, leaves `[Unreleased]` empty and adds a line to the index. Then bump the version in `galileo/__init__.py` and `pyproject.toml` (the registration ping follows `__version__` automatically), write `docs/release-notes/v<version>.md`, and tag.

## [Unreleased]

### Added

- **Save Mode on the Imaging screen: Save Local, Download or Both**, with a **Local save folder** setting on Options > Imaging (`IMG-250`). Frames used to be sent over the network even when the camera was on the same computer. **Save Local is the new default**: each frame is written to the folder and the Library takes it from there, so with Auto-Save on it no longer passes through the scratch folder. With an INDI server on the same Linux or macOS computer the camera driver writes the file and nothing is transferred (the first exposure is also sent, to check the file is readable). A remote server, any INDI server on Windows (WSL or a container) and Alpaca cameras still download, and Galileo writes the file into the folder. Autofocus, plate solving and the Flats assistant always download.
- **Binning on the Focus screen.** The Camera box (and Options > Focus) has a **Binning** setting (1–4, default 1) for the focus exposures, saved per Pier. Autofocus, Capture, Loop, filter-offset measurement and session-triggered autofocus all use it, and Subtract dark now matches a dark master at the same binning (FOC-070).

- **Cooling temperature beside Cool on connect** (Equipment > Camera). You can set what the camera cools to without going to the Imaging screen; it is the same saved value as that screen's **Target** (`EQP-CAM-050`).
- **Inline help for the Skyshot (blind, local) solver button** on the Solve screen, which appears when the Skyshot plugin is installed and had no help entry.
- **Options > General, with a font size setting.** Users found the text too small and were lowering their screen resolution to compensate. The size (7 to 24 pt) applies at once, a few labels and buttons following after a restart, and **Reset to default** undoes it (`UI-040`).

### Changed

- **Three tests brought up to date with Save Local and the Solve screen's layout button.** They still expected the old scratch-folder default and the removed **View** box. No effect on the application, so no help or wiki change.
- **Equipment Server fields default to `localhost`, and loopback addresses are accepted.** You can now use a server on the same computer without looking up its name. The field shows `localhost` until a saved device, a server entered on another page or your own typing replaces it, including in AutoConfigure. The PHD2 host on the Guiding screen still refuses loopback addresses. If you replicate settings between nodes with NodeConnect, a `localhost` device means a different computer on each node.
- **A Portrait / Landscape button replaces the View layout controls** on the Imaging, Focus and Solve screens. It sits on the row with **Fit** and switches to the other layout. The **Choose layout manually** tick box and **Layout** list are gone (on Focus and Solve, the whole View panel; Imaging keeps Live Stack, Debayer and Subtract dark there). The layout still follows the frame's shape until you press the button, and switching back to that shape resumes following it (`IMG-120`).
- **The Mount Control window stays open when you leave the Imaging screen.** It used to close itself; it now stays up over every screen until you close it, so you can nudge the mount while working elsewhere (IMG-130).
- **The Imaging screen's stretch slider and histogram are now one Histogram window**, opened from a button beside **Crosshair**, which gives the preview the space beneath it. It is modelled on Siril's Histogram Transformation: draggable shadows / midtones / highlights points and number boxes, the transfer curve, input or stretched histogram per R/G/B channel, log scale, grid, zoom and pan, a value readout, clipped percentages, statistics, linked or unlinked autostretch and Linear (`IMG-190`, `IMG-240`).
- **The stretch slider now works over its whole travel.** It sets the sky background's brightness (Siril's autostretch) instead of clipping 0–2.5% from each end, whose upper half did almost nothing. **The preview therefore looks brighter by default than before.** Saved files are unaffected.
- **Equipment screens show the background picture through their panels.** The framed device panels and tables were solid blocks; fields, drop-down lists and buttons stay solid so they remain readable. No help or wiki change: no control differs.
- **Larger default text on macOS.** The default is now 12 pt there, which looks like the 9 pt used on Windows and Linux; macOS had been drawing 9 pt noticeably smaller.

### Removed

- **VSTarget's ACP observing-script requirement (`VST-060`), retired.** Creating a Galileo Session from the plan (`VST-100`) is the plugin's main use case, and its design documents now say so. The unused export code was removed in the Galileo-Plugins repository.
- **iTelescope downloading, entirely**, because iTelescope downloads no longer work by any method. Gone: the Download window entry, the iTelescope username, password and certificate settings under Options > Library, the command-line downloader's `-t iTelescope`, `-u` and `-p`, and the FTPS code. `LIB-100` is retired. Frames already in the Library from iTelescope are still treated as pre-calibrated. A password saved earlier stays in the operating system's keychain (service `galileo-library`, account `itelescope`) until you delete it there.
- **Field derotation, from the Rotator screen.** It is descoped from the initial release. The rate correction, **Start Derotation** and the site, target, FITS sync and rate panel are gone; backlash, position, **Goto**, **Reverse** and **Set Current Position as Zero** are unchanged. The calculations stay in `galileo.derotation` for a later release.

### Fixed

- **"Error calling Python override of QProxyStyle::styleHint()" in the console.** The longer tooltip delay's style could be handed a leftover layout item in place of a widget by the Qt bindings, and failed while passing it on. It now ignores anything that is not a widget. No help or wiki change: nothing on screen differs.
- **Crash after moving the stretch slider.** The preview lagged, the slider stuck and Galileo stopped with an access violation in the Qt bindings. Every pause in a drag started another full-frame render while earlier ones still ran. Only one render now runs at a time and intermediate positions are skipped; debayering is done once per frame, so later moves are much quicker.
- **Subtract dark had no effect on a debayered preview.** The dark was subtracted and then the raw frame was debayered in its place.
- **Possible crash opening Plugins > Marketplace (unconfirmed).** The application stopped with an access violation inside the Qt bindings while building the Marketplace list. It could not be reproduced; as a precaution the Installed tiles are now rebuilt only when an update tag changes, instead of being destroyed and re-created as the list loads. No help or wiki change.
- **Window wider or taller than the screen.** Long observatory, Pier, optics or camera names, and the widest screen's controls, could force the window past the edges of the display, cutting off the right-hand or bottom controls. The top-bar selectors now shrink with the window and cut long names short with "…" (hover, or open the list, for the full name). Only the screen on view sets the space needed; if it is still too big for the display, that page (and, separately, the sidebar) scrolls. Dialogs are also limited to the screen size. No help or wiki change: no control was added or renamed.
- **Fields clipped when the window is narrowed.** Text boxes, number boxes and drop-down lists kept the width their contents asked for, so their right-hand ends were cut off. They now narrow with the window, and long hints and status messages wrap onto more lines. The button rows on Imaging, Schedule, Weather, Connect Link Outreach, the Library's Images page and the zoom buttons over previews now carry on to a second line when there is no room, and the Images page's first buttons are no longer capped at a width that cut off larger text. Screens made of side-by-side columns, such as Solve, can still scroll sideways in a small window. No help or wiki change: no control differs.
- **Imaging screen controls cut off in the installed app.** The settings column was fixed at 300 px, but builds with a newer Qt (6.11) draw number boxes wider, so the preview covered the right-hand edge of the controls, including the Rotator's Set button and the spin arrows. The column now widens to fit its contents. No help or wiki change: nothing about using the screen differs.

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
