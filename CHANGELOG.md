# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are pre-releases (`0.9.NNalpha`) tagged `v0.9.NNalpha`.

**Each release has its own archive file in [`docs/changelog/`](docs/changelog/)**, named after the version (e.g. [`0.9.03alpha.md`](docs/changelog/0.9.03alpha.md)); the older monthly files (`2026-09.md`, `2026-10.md`) hold entries from before versioned headings began. This file holds only `[Unreleased]` and the index below, so it stays short. Search the archives (`grep -rn <term> docs/changelog/`) rather than reading them end to end.

**At each release:** run `python scripts/archive_changelog.py <version>` (e.g. `0.9.04alpha`). It moves everything under `[Unreleased]` into `docs/changelog/<version>.md`, leaves `[Unreleased]` empty and adds a line to the index. Then bump the version in `galileo/__init__.py` and `pyproject.toml` (the registration ping follows `__version__` automatically), write `docs/release-notes/v<version>.md`, and tag.

## [Unreleased]

### Fixed

- **The macOS Intel installer is back** (`.github/workflows/release.yml`). It was removed in the belief that GitHub had retired the Intel runners; only the older `macos-13` had been, and `macos-15-intel` is available until GitHub retires macOS 15 (Fall 2027). The README, install video script, wiki and the web site's download script list it again, from the next release.
- **Each device connection no longer waits 2 seconds before starting** when the server\'s name (such as `name.local`) lists an IPv6 address that does not answer: the check that the server is reachable now tries IPv4 first. This was most of the time spent starting up or switching Pier.

### Changed

- **The AstroFiler back-propagation log's entries are marked Applied**: AstroFiler's Library was replaced with Galileo's current code (AstroFiler commit `1f2bc0d`), so nothing in the log is waiting to be carried over. Documentation only.
- **The INDI Control Panel builds each tab\'s controls when the tab is first opened** (`EQP-AUX-020`), not all of them when it connects. Building every device\'s controls at once froze start-up for over 2 seconds.
- **Connecting a Pier's devices no longer shows a notice or a progress line for every device** (`NOTE-090`). A single notice names any that did not connect.
- **The start-up splash and the Pier-switch progress panel list only the major steps** (`NOTE-090`), such as "Building user interface" and "Loading Pier …", instead of a line for each screen and setting. The log still records each one.
- **Devices with the same Startup Sequence number now connect at the same time on the desktop** (`EQP-100`), as they already did in the headless engine, so start-up, switching Pier and the top bar\'s Connect take about as long as the slowest device instead of all of them added up. A device serving two roles (a camera with a built-in filter wheel) still connects one role at a time. If two serial devices now fail to connect, give them different numbers.
- **Device status reads and commands that wait for a device no longer freeze the window** (`NFR-PERF-050`). The Mount, Focuser, Filter Wheel, Rotator, Dome, Flat Panel, Switches and INDI panel pages, the Imaging screen's mount, rotator, flat panel and switch controls, the Framing Assistant's rotator move and the time/site/optics push after connecting now run in the background. A second command while one is still running is refused with a message. Scan, Connect and Disconnect are unchanged.
- **Alpaca camera images download in binary** (`EQP-CAM-070`). Galileo now asks for Alpaca's ImageBytes format instead of JSON text, which makes large frames much smaller on the network and far quicker to read on every screen. Servers without ImageBytes still work as before. 16-bit frames now also arrive as 16-bit instead of being widened to 64-bit in memory.
- **Focus and Solve exposures now arrive the same way Imaging captures do** (`IMG-250`). Unless **Save Mode** is Download, an INDI camera whose server runs on this computer (Linux or macOS) writes each autofocus, manual-focus and plate-solve frame to disk instead of sending it over the connection; the file is removed once read. Nothing changes on Windows, with a server on another computer, or with an Alpaca camera, where Imaging downloads too.
- **Light sessions in the Library show their flat-dark instead of the bias** (`LIB-180`): **MasterFlatDark**, or **FlatDark: N** while there is no master yet. Without flat-darks the bias is listed as before, including **Bias: None**. A flat-dark master is now found even when its session is not linked to the flats (an imported master, or dark flats taken after midnight), and Auto-Calibration's Analyze step counts flat-dark sessions.
- **Siril's messages now go to `siril.log`** (`LOG-090`) instead of the main log, which they filled. Galileo's own warnings that a Siril job failed stay in the main log.
- **The AstroFiler back-propagation log now covers the flat-dark change** to light sessions, so it can be carried upstream.
- **The version is now 0.9.15alpha**, the next release, which has not been cut yet. The published pre-release is still 0.9.14alpha.

### Added

- **Interface stalls are recorded in `stalls.log`** (`LOG-100`). Any freeze over 200 ms is logged with how long it lasted, the screen last switched to and what the interface was doing, so slow screens can be diagnosed on the computer where they happen. The file is kept when Galileo restarts.
- **A capture log, `capture.log`, in the logs folder** (`LOG-080`). It records each Capture, Stop and frame with the object, frame number and stack size, when the run really ended, and warns if a run starts while an earlier one is still going. Unlike the main log it is kept when Galileo restarts.
- **A camera can be marked One-shot colour (OSC)** on Equipment > Camera (`EQP-CAM-060`). The Imaging screen's Filter is then fixed at `OSC`, the name its flats are filed under. Adds database migration 054.
- **Library > Images now shows new frames as they are added** (`LIB-390`), from captures, Sessions, downloads or another computer, without leaving the screen. Reloading the list, for this or after any other action, now keeps the open groups, the selection and the scroll position.
- **Add an object by hand on Planning > Search** (`SKY-140`). When a name search finds nothing, **Add Object Manually** asks for the name, RA, Dec, type, magnitude and size, and saves the object so that Search, What's Up Tonight and the Star Atlas all have it. A saved object cannot yet be edited or removed.
- **A Search SIMBAD tick box on Planning > Search** (`SKY-100`). It is on by default, as Search already looked in SIMBAD for names missing from the local database; untick it to search only the local database. The choice is remembered. The screen now says when SIMBAD could not be reached instead of only "No matching objects".
- **The Flats and Darks Assistants can create masters when a run finishes** (`CAL-140`). Tick **Create masters after the run** and Galileo stacks a master from each group of frames that run added to the Library (dark flats included), then moves those frames to the Archive folder. Older frames are left out, and a stopped or failed run makes none.
- **`scripts/Build.PHD2.sh` builds PHD2 from source** on macOS, Linux (Debian, Ubuntu) and Raspberry Pi OS, for those who want a newer PHD2 than their system offers. It installs or builds what PHD2 needs, keeps everything under `~/galileo-phd2-build`, and installs only when given `--install`. A change to developer and user tooling only: Galileo itself is unchanged.
- **AutoConfigure fills in the camera details.** After connecting, it reads each camera's pixel size, sensor size and sensor name and saves them, so **Download Info** no longer has to be pressed by hand (`EQP-080`). Download Info on a connected camera now asks over that connection instead of opening a second one, which on Alpaca disconnected the camera when it was closed.
- **Plugins can process Library thumbnails** (`PLUG-270`), for the new SCUNet Denoise plugin, now in the plugin marketplace with its model published (it needs a Galileo newer than 0.9.14alpha). The plain thumbnail appears as before and is replaced in the background; the status bar shows which picture is being worked on, how far it has got and a **Cancel** button, and the session list redraws each one as it is finished. Without such a plugin nothing changes.
- **Full size JPGs of stacks and color images** (`LIB-380`). A new **Processing** tab under Options > Library has **Create full size Image JPG**, off by default. When ticked, each stack, LRGB or SHO color image and finished image is also saved as a stretched full-resolution JPG beside its FITS file, ready to share. Right-clicking on Library > Sessions then offers **View Full Size**, which opens the JPG in your picture viewer.
- **A Startup Sequence number (1–10) on every equipment record** sets the order devices are connected in, lowest first, so that a power box or USB hub such as a Wanderer Box can be connected before the devices plugged into it. It is on each Equipment screen, defaults to 5, and is honoured at start-up, on a Pier switch, by the top bar's Connect button and by the headless engine. To make that possible, Equipment screens now connect after all of them are built rather than each as it is built. Adds database migration 053 (`EQP-100`). Galileo then waits between one number and the next so that attached devices can come up: **Startup settle delay** in Options > Equipment, 5 seconds by default, 0 for none.

### Fixed

- **Closing or rebuilding a screen no longer leaves delayed actions behind.** Auto-save, camera cooling and a few other timed actions could run after their screen was gone, raising "already deleted" errors; this is the likely cause of the test run that crashed on Linux.
- **A colour camera's flats are now found while imaging.** The Imaging screen looked for a flat with a blank filter, but the flats were filed as `OSC`, so it reported none and Live Stack did not apply them.
- **A Library background query can no longer read a previous database.** A connection left open on a worker thread is now closed before the next query.
- **Sky flats now use their dark flats instead of the bias** (`LIB-050`). A flat-dark had to match the exposure of the first flat in the session, but dark flats are taken at the exposure of the last one, so whenever the twilight sky changed the exposure the bias was subtracted. A flat-dark at any of the flats' exposures now counts, the latest first, both when building the master flat and when linking sessions. Masters already made this way need **Recreate** to pick it up.
- **The Planning > Search progress window has a Cancel button**, so a slow SIMBAD lookup or thumbnail download no longer has to be waited out. The window stays responsive while these run.
- **A name finds its object however it is spaced** (`SKY-010`). Searching "NGC869" now finds NGC 869 at once, as do "M 31" for M31 and "NGC 0869". Before, they missed the local database and went to SIMBAD.
- **SIMBAD lookups work when the main SIMBAD server is down.** Galileo now falls back to SIMBAD's Harvard mirror (through its per-object page, as the mirror's query service is usually too busy), for Search, the Imaging target name and the session target lookup. A common name no longer shows with a leading "NAME" (for example "NAMEHorseheadNebula").
- **The VSTarget plugin's SIMBAD lookup uses the mirror too** (needs the plugin reinstalled from its zip). The plugin's design document says so.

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
