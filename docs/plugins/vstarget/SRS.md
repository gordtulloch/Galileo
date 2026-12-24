# VSTarget Plugin — SRS (Software Requirements Specification)

| | |
|---|---|
| **Project** | Galileo — VSTarget Plugin |
| **Document** | SRS (Software Requirements Specification), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-09-23 (revised 2026-12-16: `VST-AN-110`) |
| **Upstream document** | [PSD (Project Scope Document)](PSD.md) |
| **Downstream documents** | SDD ([SDD.md](SDD.md)), RTM ([RTM.md](RTM.md)) |
| **Parent project** | [Galileo Core SRS](../../SRS.md) |

---

## 1. Introduction

### 1.1 Purpose

This SRS decomposes the requirement domains identified in [this plugin's PSD](PSD.md) (Section 8) into individually numbered, verifiable requirements, structurally parallel to [Galileo core's own SRS](../../SRS.md). `VST`/`VST-AN` IDs are unchanged from their original core-embedded form — only the document they live in moved.

### 1.2 Scope

Covers the `VST` and `VST-AN` domains plus one plugin-scoped external-interface requirement (`VST-EXT-010`, AAVSO API access) that has no other consumer in Galileo core and so does not belong in core's own `EXT` domain. Everything else this plugin depends on (device abstraction, the plugin framework, visibility computation, plate solving, Simbad lookup, remote-telescope FTP/FTPS/SFTP retrieval, Scheduler submission) is an existing core requirement, listed in [PSD.md Section 7](PSD.md#7-dependencies-on-galileo-core) and cited by ID below rather than redefined here.

### 1.3 Requirement ID Convention

Unchanged from core: `<DOMAIN>-<###>`, numbered in increments of 10. `VST-EXT-010` follows the same convention with a plugin-local `EXT` sub-prefix, distinguishing it from core's own `EXT-*` numbering rather than colliding with it.

### 1.4 Priority Convention

Identical to [core SRS Section 1.4](../../SRS.md#14-priority-convention): MVP / P2 / P3.

### 1.5 Definitions, Acronyms, Abbreviations

See [this plugin's PSD Glossary](PSD.md#13-glossary) and [core PSD's Glossary](../../PSD.md#15-glossary).

### 1.6 References

- [This plugin's PSD](PSD.md)
- [Galileo Core SRS](../../SRS.md)
- AAVSO Target Tool API / VSP: https://www.aavso.org/

---

## 2. Overall Description

### 2.1 Product Perspective

This plugin is not a standalone product — it is a first-party plugin against Galileo core's plugin architecture (core `PLUG` domain), distributed as a downloadable ZIP from galileo-imaging.com and installed by the user through the Options > Plugins screen (core `PLUG-090`/`PLUG-110`). Once installed, it is independently enabled/disabled by the user (core `PLUG-060`).

### 2.2 Product Functions (Summary)

AAVSO variable-star target planning (catalog sync, observation-plan editing, Session creation, direct Scheduler submission) and photometric analysis (remote-image retrieval, plate solving via core, registered mean-stacking, aperture photometry, AAVSO WebObs reporting, transformation-coefficient calibration, exposure-time calculation).

### 2.3 User Classes and Characteristics

See [core PSD Section 10](../../PSD.md#10-stakeholders-and-primary-personas) and [this plugin's PSD Section 9](PSD.md#9-stakeholders-and-primary-persona) — the Variable Star Observer (AAVSO contributor) persona.

### 2.4 Operating Environment

Identical to core (Windows/macOS/Linux) — this plugin introduces no additional platform constraint.

### 2.5 Design and Implementation Constraints

- Distributed as a ZIP installable via core `PLUG-090`/`PLUG-110`; loaded exclusively through core's plugin extension points (`PLUG-010`–`PLUG-120`); no direct import of core adapter internals (mirrors core SRS Section 2.5's `ARCH-010` constraint, applied to this plugin specifically).
- No bundled device control of its own — image capture is performed by core (`EQP-CAM-*`) or the image is retrieved pre-captured from a remote-telescope network.

### 2.6 Assumptions and Dependencies

See [this plugin's PSD Section 7](PSD.md#7-dependencies-on-galileo-core) (core capabilities consumed) and Section 10 (PC1–PC3, licensing/dependency assumptions).

---

## 3. External Interface Requirements (Plugin-Scoped)

| ID | Requirement | Priority |
|---|---|---|
| VST-EXT-010 | The system shall retrieve variable-star target data from the AAVSO Target Tool API and comparison-star data from the AAVSO VSP API. | MVP |

Every other external interface this plugin uses is an existing core requirement: Simbad lookup (core `EXT-110`) — see [PSD.md Section 7](PSD.md#7-dependencies-on-galileo-core). Remote-telescope image retrieval (FTP/FTPS/SFTP) is core's alone, owned by the Library (`EXT-080`/`EXT-120`); this plugin takes its images from the library (`VST-AN-100`). `VST-AN-010`, which had the plugin retrieve images itself, is retired (left as a gap, matching this document's ID-stability convention).

---

## 4. Functional Requirements

### 4.1 `VST` — Variable Star Target Planning

Delivered as a first-party, pre-loaded, independently disableable plugin (core `PLUG-060`), not a core-compiled module — enabling it is functionally equivalent to having it built into core. Presented in the Science section of the left menu (`panel_level = "science"`, core `PLUG-070`), separate from the Sky Atlas/Targets screen (core `SKY`), when enabled.

| ID | Requirement | Priority |
|---|---|---|
| VST-010 | The system shall synchronize variable-star target data from the AAVSO Target Tool API (traces to `VST-EXT-010`), filterable by observing section (e.g. Alerts, Cataclysmic Variables, Eclipsing Variables, Long Period Variables). | MVP |
| VST-020 | The system shall display a sortable, searchable variable-star target list with priority indication and solar-conjunction warnings. | MVP |
| VST-030 | The system shall filter the variable-star target list to targets observable from the configured observing location during the current/next night, reusing the visibility computation shared with core `SKY-030`. | MVP |
| VST-040 | The system shall support manual import of a variable-star target list from a delimited text file as an alternative to the AAVSO API. | P2 |
| VST-050 | The system shall provide an observation-plan editor allowing per-target filter, exposure count, exposure interval, and binning configuration. | MVP |
| VST-060 | *Retired.* ACP observing-script generation for a remote-telescope network: the plugin's main use case is creating a Galileo Session (`VST-100`). The ID is left unused rather than renumbered. | — |
| VST-070 | The system shall persist observation plans across application restarts. | MVP |
| VST-080 | The system shall look up a target's coordinates/magnitude via a Simbad query (traces to core `EXT-110`) when not already present in the synced AAVSO catalog data. | MVP |
| VST-090 | The system shall allow a variable-star target, with its observation-plan parameters, to be submitted directly to core's `SCHED` job queue (core `SCHED-010`) from within this plugin's own interface, without switching to the Scheduler UI first (traces to core `PLUG-080`). | MVP |
| VST-100 | The system shall create a core `SES` session from the observation plan, with targets ordered by right ascension, each contributing a Target block and one Image block per configured filter, plus optional plate-solve/autofocus/guiding blocks, chosen per target by tick boxes in the plan table and saved with the plan. Creating a session is the planning panel's main use case. | MVP |
| VST-130 | All of the plugin's settings (AAVSO and Target Tool API keys, observer code, solver, observing limits and capture defaults) shall be edited on its page under Options > Plugins, saved as they are changed. | P2 |
| VST-120 | While enabled, the plugin shall add two catalogs to the Star Atlas: the AAVSO Target Tool targets of the chosen observing sections, and the VSX variables at least as bright as a magnitude the user sets. | P2 |
| VST-110 | The system shall take the telescope from the Pier selected in Galileo (core `PLUG-230`) and the observing location from its Observatory (core `PLUG-160`), keeping no telescope or location setting of its own; minimum target altitude and dusk/dawn Sun altitude remain plugin settings. | MVP |

### 4.2 `VST-AN` — Variable Star Analysis & Photometry

Delivered as a first-party, pre-loaded, independently disableable plugin (core `PLUG-060`), paired with but separable from `VST` — a user can run `VST` for planning/scheduling without `VST-AN`'s analysis pipeline, or vice versa.

| ID | Requirement | Priority |
|---|---|---|
| VST-AN-020 | The system shall plate-solve retrieved or captured variable-star images via core's existing solver integration (traces to core `PLT-010`) to add WCS coordinates, with the solver chosen as in `VST-AN-120`. A session of several frames shall be solved on its stack (`VST-AN-030`), made first if there is no up-to-date one, and a session of one frame on that frame; photometry and exposure calibration shall measure the same image, a stack being dated at the mean of its frames' times. | MVP |
| VST-AN-030 | The system shall produce a registered, mean-stacked image from a set of same-target, same-filter frames for photometric signal-to-noise improvement. This is a bounded photometric-analysis operation, distinct from general-purpose deep-sky image stacking, which remains out of scope. | MVP |
| VST-AN-040 | The system shall perform aperture photometry on a target star against AAVSO VSP comparison stars, using ensemble linear-regression differential photometry. | MVP |
| VST-AN-050 | The system shall generate an AAVSO WebObs Extended-format measurement report from photometry results. | MVP |
| VST-AN-060 | The system shall compute transformation coefficients (Tbv, Tv_bv, Tvr and the other Henden two-colour transforms) from library sessions of a standard field (M67, NGC 7790, M11, NGC 1252, NGC 3532, Melotte 111 or a Landolt field), one session per filter, on a Transforms screen of its own, with interactive rejection of outlier stars, and shall save them for the selected Pier. | P2 |
| VST-AN-070 | The system shall apply stored transformation coefficients to multi-filter observations prior to report generation. | P2 |
| VST-AN-080 | The system shall provide an exposure-time calculator calibrated to the configured telescope/filter throughput. | P2 |
| VST-AN-090 | The system shall generate an AAVSO-style finder chart image for a variable-star field, given a target name or coordinates, showing comparison stars and their magnitudes. | P2 |
| VST-AN-100 | The system shall take its analysis input images from Galileo's image library rather than a filesystem folder, listing every catalogued session (core `LIB-040`) of every target the user has designated a variable star, and shall run photometry over the frames of the selected session(s), preferring a session's calibrated frames where it has them. | MVP |
| VST-AN-110 | The analysis screen shall present one row per session (no per-image marking), showing object, plate-solve (WCS) state and whether it has been stacked (each a green or red light, the stack openable from its light), frame type, filter, frame count, exposure, binning, UT of the first frame, telescope, instrument, calibrated frame count and CCD temperature, plus whether it has been analyzed (a light, remembered between runs: red not analyzed, yellow analyzed without transforms, green analyzed and transformed). Analyzed sessions, yellow or green, can be hidden, and a hidden session is never acted on; a box heading the selection column ticks or unticks every listed session. It shall offer these operations on whole ticked sessions: Stack (`VST-AN-030`, one output per session), Delete (soft delete in the library, after confirmation; files stay on disk), Header (view the FITS headers of one session), Plate Solve (`VST-AN-020`, each session's stack or only frame), Analyze (`VST-AN-040`), Transform (`VST-AN-070`, offered only when the selected Pier has saved transforms; sessions of a covered filter pair from one telescope, each filter averaged per night) and Calibrate Exposure (`VST-AN-080`, one session). Long operations shall run off the UI thread and be stoppable. | MVP |
| VST-AN-120 | The plugin shall offer, on a page under Options reached from the gear on its Plugins tile (core `PLUG-170`), the choice of plate solver: ASTAP (the default) or any solver an enabled plugin has registered (core `PLUG-220`), saved in Galileo's database. For a plugin solver the plugin shall pass the position and field height from the frame's header as hints and write the returned solution into the file as a TAN WCS. A solution without a CD matrix, or a solver that is missing or not ready, shall be reported as a failure for the frame; another solver shall not be substituted. | MVP |
| VST-AN-130 | While light frames are being captured, the system shall measure the chosen variable star in each new frame, calibrated with the matching dark and flat, against AAVSO VSP comparison stars, and show its magnitude, uncertainty, mid-exposure time and a light curve of the run in a dockable pane, without delaying capture; a frame that arrives while one is being measured may replace one still waiting. A colour camera's green pixels shall be reported as `TG`. | P2 |
| VST-AN-140 | A live reading shall be withheld, with the reason shown, when it cannot be trusted: a saturated or too faint target, fewer than two usable comparison stars (saturated ones being left out), or a field that cannot be located. The uncertainty shall include the noise on the target as well as the scatter of the comparison stars. | P2 |
| VST-AN-150 | Live readings shall be labelled as quick-look values, be exportable as CSV, and not be entered into an AAVSO report. | P2 |
| VST-AN-160 | The system shall supply the imaging tab's Photometry labels (core `IMG-270`): every variable star in AAVSO VSX (or, when its server does not answer, VizieR's copy of VSX, saying so) within the frame down to magnitude 16 (the brightest 60 when there are more), and the AAVSO VSP comparison stars with their V magnitudes. A failed lookup shall be said, not shown as an empty field. | P2 |

---

## 5. Requirement Summary Counts (for RTM Seeding)

| Domain | Requirement Count | MVP | P2 | P3 |
|---|---|---|---|---|
| VST-EXT | 1 | 1 | 0 | 0 |
| VST | 12 | 9 | 3 | 0 |
| VST-AN | 15 | 7 | 8 | 0 |
| **Total** | **28** | | | |

---

## 6. Path to SDD / Traceability Matrix

1. **SDD** — [SDD.md](SDD.md), one component section per domain above, describing how this plugin's modules satisfy the requirements and which core ports/services they consume.
2. **Traceability Matrix** — [RTM.md](RTM.md), a row per requirement ID here, mapped to its SDD component(s) and a test case ID.

---

*This document is a living draft, structurally parallel to and subordinate to [Galileo core's SRS](../../SRS.md).*
