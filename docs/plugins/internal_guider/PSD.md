# Internal Guider Plugin — PSD (Project Scope Document)

| | |
|---|---|
| **Project** | Galileo — Internal Guider Plugin (autoguiding inside Galileo) |
| **Document** | PSD (Project Scope Document), v0.1, draft |
| **Status** | Draft — for review. No code yet |
| **Date** | 2026-12-16 |
| **Parent project** | [Galileo Core PSD](../../PSD.md) |
| **Downstream documents** | SRS, SDD, RTM (to be written once this scope is agreed) |

---

## 1. Purpose of This Document

This document defines the scope of the **Internal Guider plugin**, a first-party plugin that autoguides a mount from inside Galileo, with no external guiding application. It follows the PSD→SRS→SDD→RTM structure of [the core chain](../../PSD.md). It stays above implementation detail; class and protocol design belong in the SDD.

## 2. Background and Motivation

Galileo guides today only by driving a separate PHD2 process (`GUIDE` domain): PHD2 owns the guide camera and the mount link, and Galileo shows its data and sends it commands. That means a second application to install, configure and keep running, a second copy of the equipment setup, and a guide frame Galileo cannot read when PHD2 is on another computer (`GUIDE-110`).

The core PSD (Section 5) lists a bundled guiding engine as a non-goal, "at least initially". This plugin reverses that for users who install it. Delivering it as a plugin keeps core's position unchanged for everyone else: core ships no guiding algorithm.

## 3. Vision Statement

> The Internal Guider plugin lets a Galileo user guide with the guide camera and mount already configured in their Pier — select a star, calibrate, guide and dither from the Guider screen or a session — with results comparable to PHD2 and nothing else to install.

## 4. Goals and Objectives

| # | Goal |
|---|---|
| G1 | Deliver autoguiding as an installable first-party plugin (ZIP, `PLUG-090`/`PLUG-110`), not bundled in the installer |
| G2 | Use the Pier's own guide camera and mount over INDI or Alpaca, through core device ports only |
| G3 | Offer the same Guider screen, session blocks (start, stop, dither), meridian-flip handling, history and remote control as PHD2 guiding does, with PHD2 still selectable per Pier |
| G4 | Reach the feature set of a normal PHD2 setup (Section 6) |
| G5 | Run on a Raspberry Pi 5 alongside an imaging session without stalling the UI |

## 5. Non-Goals

- **No ST4 guiding.** Corrections go only through the mount driver's pulse-guide function.
- **No dark library of its own.** The plugin does not capture, stack or store darks; the Galileo Library does.
- **No adaptive optics** units.
- **No polar or drift alignment tools.**
- **No planetary, solar, lunar or comet-feature tracking.** Stars only (guiding at a comet's rate is also out of the first release).
- **No direct camera or mount drivers.** A device that has no INDI or Alpaca driver is not supported.
- **No guiding service for other software.** The plugin does not imitate PHD2's network server.
- **No replacement of the PHD2 client.** `GUIDE` in core stays as it is for PHD2 users.

## 6. Functional Scope

Requirement prefix: `NGDR`. All areas below are in the first release, and nothing is released until every build stage (Section 11) is done.

| Area | Scope |
|---|---|
| Guide frames | Continuous exposures from the guide camera; exposure, gain and binning settings; subframe around the guide stars where the camera supports it; saturation and lost-star detection |
| Star selection | Automatic selection and tap-to-select; multi-star guiding with weighting and rejection of poor stars |
| Calibration | RA and Dec calibration, orthogonality and rate sanity checks, stored per Pier and reused; adjustment for declination and pier side |
| Calibration Assistant | Chooses a good place to calibrate (near the celestial equator and the meridian, above the horizon limits), shows it, slews there on the user's confirmation through the core slew guard, warns where conditions would spoil a calibration, then calibrates and reports the result |
| Guiding algorithms | Selectable per axis: hysteresis, resist-switch, low-pass, and predictive periodic-error correction for RA; aggressiveness, minimum move, maximum pulse; Dec mode (off/auto/north/south) |
| Backlash | Dec backlash measurement and compensation |
| Dark subtraction | Master darks come from the Galileo Library, matched to the guide camera, binning and exposure and cropped to the subframe. A bad-pixel map is derived from the master. With no matching master, guiding runs without one and says so |
| Dither | Random and spiral patterns, RA-only option, settle criteria |
| Guiding Assistant | A measured unguided run that reports seeing, drift and backlash and proposes settings |
| Monitoring | The existing graphs, star image, target plot, statistics and log; a guide log file for later analysis |
| Safety | Stop pulses on star loss, device fault, slew, park or safety stop; never leave a session silently waiting (`NFR-REL-020`) |

## 7. Dependencies on Galileo Core

Unlike earlier plugins, this one **needs core changes**. Core has no way to pulse-guide a mount and no way for a plugin to supply a guider.

| # | Core change needed | Why |
|---|---|---|
| C1 | Pulse guiding on the mount port, implemented for INDI and Alpaca | Nothing in core can send a guide correction today |
| C2 | A guider interface that both the PHD2 client and a plugin implement, plus `PluginContext.register_guider_backend` | The Guider screen, session executor and engine are written around PHD2's own commands |
| C3 | Guider screen and saved guider setting can select the engine per Pier | So PHD2 and the Internal Guider coexist |
| C4 | Subframe (region of interest) exposures on the camera port | Fast guide cycles, especially on a Pi |
| C5 | A way for a plugin to use the Pier's guide camera and mount (`PLUG-080`) | The plugin must not import the INDI or Alpaca adapters |
| C6 | Amend core PSD Section 5 and SRS wording on "no bundled guiding algorithm" | Keep the documents true |
| C7 | A way for a plugin to get the Library's master dark for the guide camera, and Library dark capture that can be run on that camera | Darks are the Library's job. Guide frames are matched the same way previews are today (`galileo.dark_master`): telescope, camera, binning and exposure within 1%; gain, offset and temperature are not matched |

C1–C5 and C7 are useful without the plugin installed or cost nothing when it is absent. Their requirements go in the core SRS; the plugin's own requirements stay in this folder.

## 8. Users

| Persona | Primary Interests |
|---|---|
| Astrophotographer on a small computer at the mount | One application to set up; guiding that works with defaults |
| Remote observatory operator | Guiding that recovers or reports by itself; visible from the phone and browser clients |
| Experienced PHD2 user | Familiar terms and settings; comparable RMS; guide logs to analyse |

## 9. Assumptions and Constraints

- **PC1** — The guide camera and mount are separate devices reachable over INDI or Alpaca, and the mount driver supports pulse guiding.
- **PC2** — Algorithms may be adapted from PHD2 (BSD-3-Clause, compatible with GPL-3.0) with its copyright notices kept. Each adapted source file's licence is checked first.
- **PC3** — Dependencies are limited to what Galileo already ships (numpy, SEP, astropy) unless the SDD justifies another.
- **PC4** — Guide-frame processing runs off the UI thread (SDD §2.3 concurrency rules).
- **PC5** — One guider per Pier, as `GUIDE-060`.

## 10. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| The scope is large; guiding quality takes much real-sky tuning | High | Build in the stages of Section 11, each usable and testable on its own |
| No automated test can show real guiding performance | High | A synthetic sky-and-mount model for tests, the INDI simulators for integration, and trials on real hardware before release |
| Network and driver delay over INDI/Alpaca slows the guide cycle or distorts pulse timing | Medium | Measure early (stage 1); use subframes |
| A wrong calibration or sign drives the mount away from target | Medium | Sanity checks, maximum-pulse limits and a runaway cut-out |
| Predictive error correction is mathematically demanding on a Pi | Medium | Last stage; performance budget set in the SRS |

## 11. Build Stages

The stages order the work; they are not separate releases. The first release follows stage 4.

1. **Core foundations** — C1–C5 and C7, proved by sending pulses to the INDI simulator.
2. **Basic guiding** — single star, calibration, hysteresis and resist-switch, stop/start, the Guider screen, session blocks.
3. **Robustness** — dither and settle, multi-star, Library dark subtraction and bad-pixel map, recovery, meridian flip, guide log.
4. **Advanced** — backlash compensation, predictive periodic-error correction, Guiding Assistant, Calibration Assistant.

## 12. Decisions

| # | Decision |
|---|---|
| D1 | The name shown to users is **Internal Guider** |
| D2 | Guide darks are matched as preview darks are (C7); no stricter rule |
| D3 | The first release waits for all four build stages |
| D4 | Testing includes real hardware |

Still open: which mount and guide camera the trials use.

## 13. References

- [Galileo Core PSD](../../PSD.md), [SRS](../../SRS.md) §4.13 `GUIDE`, [SDD](../../SDD.md) §4.14
- PHD2 (algorithm reference): https://github.com/OpenPHDGuiding/phd2
