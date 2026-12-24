# Siril as Galileo's processing engine: Phase 0 plan

Status: **approved**. Phase 1 (processing service, internal engine, defect fixes) is done. Phase 2 (Siril discovery, self-test, fallback rules, Options > Processing) is done. Phase 3 (masters and light calibration on Siril) is done. Phase 4 (stacking on Siril, one Stack action) is done. Phase 5 (live stacking) is built; it aligns with Siril's `register` and not `livestack`, whose normalisation corrupted star fluxes on 1.4.6. Phase 6 needed no code: frame quality and photometry stay internal, and the Siril plate solver was dropped. Phase 7 (finishing recipes, dual-band stacking, Stack block, automatic stacking, Open in Siril) is built.

Probes ran on Windows 11 with `siril-cli` 1.4.6 and small synthetic frames, on Python 3.11.

## 1. Read this first: the code disagrees with the brief

### 1.1 Defects in today's processing

Phase 1 is meant to pin current results. Several current results are wrong, so I propose pinning **correct** values and listing each change in the changelog.

| # | Defect | Evidence |
|---|---|---|
| D1 | `light_calibration.py` with a bias master subtracts `dark − bias`, which leaves the bias in the light, then divides by the flat. | Probe: true sky 1000 everywhere; got 1357 at the centre, 1534 in the corner. Without the bias master the result is flat and correct. |
| D2 | `sessions_stacking.py` subtracts the bias **and** the dark (which already holds the bias). | Probe of its arithmetic: got 450 at the centre, 274 in the corner, for a true 1000. |
| D3 | The calibrated flag is set on the original, and `cal_…` is never catalogued, so `galileo-stack` stacks uncalibrated originals. | Reproduced with a temporary database: stack candidate median 1600, calibrated value 1000. |
| D4 | `light_calibration.py` writes `BZERO` to record a shift that lifts negative pixels. astropy drops the card, so the shift stays in the data, unrecorded and different for every frame. | Probe: true minimum −600, file minimum 100, no `BZERO`. |
| D5 | `sessions_stacking.py` subtracts an ADU flat-dark from a master flat that is normalised to about 1. The mean goes negative and flat correction is skipped. | By reading. |
| D6 | Colour (OSC) stacking and live stacking register the raw Bayer mosaic, which mixes colours. | By reading: no debayer on either path. |
| D7 | Stack outputs keep the first frame's header, including `IMAGETYP = LIGHT`, and sit beside the frames. A rescan can catalogue them as lights. | By reading. |
| D8 | Photometric stacking reads only HDU 0, so tile-compressed frames fail. | By reading. |
| D9 | Found in Phase 1: master-flat clipping compares normalised flats with limits from the raw ones, rejects every pixel and writes a plain ADU median. So flats were **not** normalised to 1, contrary to 1.2 below. | By test. Fixed. |

Users may already hold wrongly calibrated `cal_…` files. The originals are only soft-deleted, so they can be recalibrated. The changelog and wiki should say so.

### 1.2 Statements in the brief that do not match

| Brief | Actual |
|---|---|
| Galileo's masters are float ADU. | Bias, dark and flat-dark are **uint16** ADU (clipped and truncated). Flats are float32 **normalised to about 1**. |
| `../Galileo-Plugins/siril_processing` may exist. | Not in the working tree, any branch history, or the installed plugins here. There is nothing to bring over unless you have a copy elsewhere. |
| "There are two implementations" of light calibration. | Confirmed. They also differ in output type, catalog records, soft-delete, master matching and flat normalisation. |
| Stacking callers are in core. | The VSTarget plugin has a third stacker (`vstarget/analysis/stack.py`). |
| One Siril stack per mosaic pane. | Mosaic capture takes one exposure at **every** pane in turn. One Siril process holds one live stack, so this needs one process per pane (see 6.3). |
| One long-lived `siril-cli` process. | A live stack occupies its process all night, so a plate solve or a Library job would wait for it (see 6.2). |

## 2. Siril facts, reconfirmed on 1.4.6 for Windows

**Confirmed**

- A failing script exits 1; the reason is in the `log:` lines above.
- A missing `-i` file stops start-up. An empty one works, and Siril writes its own settings into it.
- **Named pipes work on Windows**, both the default names and our own names with `-r`/`-w`. The script-per-job fallback is not needed. Ready in 0.16 s.
- `livestack` replies `status: error` on success. In **script** mode that aborts the script, so live stacking needs pipe mode.
- `start_ls -dark -flat -32bits` writes `live_stack_00001.fit` as float32 with `STACKCNT` and `LIVETIME`. Without `-32bits` it wrote 16-bit.
- Scaling: bias and dark masters came back at exactly 500 and 600 ADU after ×65535. Master headers are sparse.
- A working directory with a space and a non-ASCII character worked. A calibrate, register and stack run on 800×600 frames took about 1 s.
- Windows location: `C:\Program Files\Siril\bin\siril-cli.exe`.

**New**

- Siril normalises a flat by the mean of the **central ninth**. Galileo uses the full-frame median (command line) or mean (screen). On the synthetic vignetting that is a 9 % difference in calibrated level. `SirilEngine` must rescale to Galileo's convention (the median), or calibrated frames from the two engines cannot be stacked together.
- `findstar` reports FWHM x/y, magnitude and saturation per star. No HFR, no SNR. Its default roundness filter drops elongated stars, so an eccentricity from it would be biased.
- `platesolve` may flip an image unless `-noflip` is given.

**Not yet checked:** Siril 1.2.x, macOS, Flatpak and AppImage, tile-compressed input, colour channel order, progress-bar parsing, the lost-early-frame behaviour, 12-megapixel timing, local star catalogues.

## 3. Inventory

"Internal stays" means the current code remains as the fallback inside `InternalEngine`.

| Function | Decision | Note |
|---|---|---|
| Master bias, dark, flat, flat-dark; recreate master | **Replace** | Internal stays |
| Light calibration (both copies) | **Replace** | Merged into one first |
| Session stacking and registration | **Replace** | Internal stays, gaining debayer (D6) |
| Photometric stacking | **Replace, behind the accuracy gate** | |
| Live stacking, single target | **Replace** | |
| Live mosaic stacking | **Keep internal** (recommended) | See 6.3 |
| Library frame quality | **Keep internal** | See section 4 |
| Aperture and variable-star photometry | **Keep internal** (recommended) | See 6.4 |
| Plate solving | **Keep** the existing solvers (dropped 2026-12-24) | The user solves with Skyshot; no Siril solver is added. Finishing steps that need a solution (Phase 7) take it from the chosen solver |
| VSTarget session stacking | **Route through the service** | Missing from the brief. Separate repository; zip rebuilt |
| Autofocus HFR | Keep | Agreed: needs HFR, must not depend on a process |
| Per-frame statistics on Imaging and Focus | Keep | Agreed |
| Display debayer and stretch | Keep | Agreed |
| Dark subtraction for display and solving | Keep | Siril live stacking must get **raw** frames plus the dark, or the dark is taken off twice |
| Guiding, polar alignment | Keep | Agreed |
| Flats Assistant ADU measurement, mosaic compositing, derotation, annotate, thumbnails, XISF conversion, master matching and validation | Keep | Not engine work |

Callers to move: `ui/library/sessions_stacking.py`, `ui/library/masters_widget.py`, `ui/library/sessions_menu.py`, `commands/stack.py`, `commands/auto_calibration.py`, `commands/variable_star_photometry.py`, `commands/photometry.py`, `library/core/auto_calibration.py`, `library/core/__init__.py`, `library/core/master_actions.py`, `ui/imaging.py`, `engine/imaging.py`, `control_surface/frames.py`.

## 4. HFR recommendation

**Use the internal analyser for all of `LIB-070`.** Siril would add only FWHM and roundness, which Galileo already measures, and no HFR or SNR. A split would put two different star selections in one row, make a library's numbers depend on whether Siril was installed when each frame was ingested, and need an engine column and ranking rules. `best_hfr_reference_path` already depends on HFR. No schema change is needed.

Siril still uses its own FWHM for weighting and rejecting frames during a stack. Those values stay inside the job and are not stored.

## 5. Design

### 5.1 Package

```
galileo/processing/          no Qt
    types.py           requests, results, progress, cancellation
    engine.py          ProcessingEngine
    service.py         ProcessingService: selection, queue, fallback
    internal.py        InternalEngine (wraps existing code)
    siril/engine.py    SirilEngine
    siril/process.py   process, pipes, state machine
    siril/staging.py   sequences, decompression, scaling, headers
    capabilities.py    version -> features
```

- The engine is chosen once per job. A fallback reruns the whole job from the originals.
- Siril works only in a work folder, on hard links or copies. Compressed and data-in-extension frames are written out as plain FITS.
- Outputs are written under a temporary name and renamed at the end, so a cancelled job leaves nothing behind.
- Catalog writes, master matching, soft-delete and header keys stay in Galileo, outside both engines, so results are identical in shape whichever engine ran.
- Each process gets its own `-i` file and pipe names, and sets 32-bit, extension and compression explicitly.
- No orphans: a Windows job object, and a parent-death signal on Linux. macOS needs a test.
- Settings live in the settings store (namespace `processing`), never in a file.

### 5.2 Merged light calibration

- Subtract the dark. With no dark, subtract the bias. Never both.
- Flat normalised by its median. Subtract flat-dark or bias from a flat only if it has no `FLATCORR`.
- Output float32 ADU, negatives kept. No per-frame shift, which would break an unnormalised photometric stack.
- Catalogue the `cal_…` file as its own record and soft-delete the source, as the Library screen does today. Precalibrated and `DARKMAST` rules unchanged.
- Trust `CALIBRAT` / `CALMETOD` / `DARKMAST` over the flag when picking frames.
- New bias, dark and flat-dark masters are float32 ADU. Old uint16 masters still read. Flats stay normalised to 1.

## 6. Where I would do it differently

1. **Masters in float32** (5.2). uint16 throws away the precision stacking gains.
2. **Three kinds of Siril process, not one:** a long-lived one for queued Library jobs, one for the live stack while it runs, The one-heavy-job rule still applies to the queue.
3. **Mosaic live stacking stays internal.** One process per pane could mean a dozen Siril processes on a Raspberry Pi. The alternative is to cap the process count and use internal above it.
4. **Photometry stays internal for good.** Galileo measures hundreds of sources at chosen positions in one image; `psf` works star by star and `light_curve` is for time series. The gate would take effort to pass for no user gain. I will still run it in Phase 6 if you want.
5. **Frame type `STACK` needs ingest support.** Today ingest rejects any type it cannot name, so Phase 4 must teach it to skip or file stacks.

## 7. Document changes for approval

### 7.1 PSD §5, replacing "No deep post-processing suite"

> **No manual image editor.** Galileo calibrates, registers and stacks its own frames, and can apply a fixed set of finishing steps saved as named recipes (plate solve, background extraction, colour calibration, filter combination, dual-band extraction, denoise, stretched preview). Siril, a separate program the user installs, is the recommended engine; Galileo drives it and neither bundles nor links it. Without Siril, built-in functions cover calibration, stacking, live stacking and measurement. Interactive editing (masks, curves, layers, hand-tuned processing) stays out of scope.

Risk row "Scope creep toward full post-processing suite": mitigation becomes "Fixed recipe steps only; no interactive editing tools (§5)".

New risk rows:

| Risk | Impact | Mitigation |
|---|---|---|
| Siril's commands or log text change between versions | High | One capability table; fake and real CLI tests; self-test per version; internal fallback |
| Results differ between the two engines | Medium | Shared tests on known synthetic values; engine and version recorded in every output |
| Siril competes with capture for CPU and memory on small computers | Medium | Low priority, one heavy job, thread limit, live-stack queue limit |

### 7.2 SRS non-goal line

> - No interactive image editor, and no planetary or lucky-imaging pipeline (scope document Section 5). Stacking and fixed finishing recipes are in scope (`PROC`).

### 7.3 New domain `PROC` (component `galileo.processing`)

| ID | Requirement | Priority | Test |
|---|---|---|---|
| PROC-010 | All processing shall go through one processing service; callers shall not depend on which engine ran. | MVP | TC-PROC-010 |
| PROC-020 | The Siril engine is loaded only when `siril-cli` is found, is 1.2.0 or later, answers on its command pipe and passes a calibrate-and-stack self-test. A pass is cached per path and version. | MVP | TC-PROC-020 |
| PROC-030 | When Siril cannot be loaded, internal functions shall do the work. Every function that works without Siril today shall keep working. | MVP | TC-PROC-030 |
| PROC-040 | If Siril crashes during a job, it shall be restarted once and the job rerun from its inputs; if it will not restart, the whole job shall run internally. | MVP | TC-PROC-040 |
| PROC-050 | A job that fails on a healthy engine shall report the engine's reason and offer the internal engine; it shall not switch silently. | MVP | TC-PROC-050 |
| PROC-060 | A missing feature shall use the internal function where one exists, else disable its control with the reason. One job shall never mix engines. | MVP | TC-PROC-060 |
| PROC-070 | The user can select Internal only, in which case Siril is never started. | MVP | TC-PROC-070 |
| PROC-080 | The engine shall load in the background without delaying start-up. Galileo shall notify once per run when using the fallback, show the active engine on Options and Library screens, and offer Retry. | MVP | TC-PROC-080 |
| PROC-090 | Every output file and the log shall record the engine and version. | MVP | TC-PROC-090 |
| PROC-100 | Results from both engines shall share units, shape, orientation, naming, catalog rows and header keys, and a master from either shall calibrate correctly in the other. | MVP | TC-PROC-100 |
| PROC-110 | Original frames shall never be modified; a cancelled or failed job shall leave no partial output. | MVP | TC-PROC-110 |
| PROC-120 | Siril shall run as a separate process, be shut down when idle and on exit, and leave no orphan. | MVP | TC-PROC-120 |
| PROC-130 | One heavy job shall run at a time, at low priority, with a configurable thread count and work folder, after a free-space check. | MVP | TC-PROC-130 |
| PROC-140 | Named finishing recipes shall be applicable to a stack, keeping the linear stack. Siril only. | P2 | TC-PROC-140 |
| PROC-150 | Optional automatic stacking once every Pier has been idle for a set time, off by default. | P3 | TC-PROC-150 |
| PROC-160 | A Stack session block shall queue a stack and return at once. | P2 | TC-PROC-160 |
| PROC-170 | A stack can be opened in Siril. | P2 | TC-PROC-170 |

### 7.4 Changes to existing requirements

| ID | Change |
|---|---|
| LIB-050 | Add: through the processing service (`PROC-010`); masters are float ADU except flats, which are normalised. |
| LIB-060 | Add: dark or bias, never both; calibrated frames are catalogued as their own records. |
| LIB-070 | Unchanged (measured by the internal analyser with either engine). |
| LIB-240 | Unchanged. |
| LIB-250 (new) | One Stack action shall register and stack light frames from one or more nights, with mixed exposures and their own masters, using percentile clipping below 6 frames and winsorized sigma from 6, reporting frames left out, in deep or photometric mode, and marking the result `IMAGETYP = STACK`, which a rescan never treats as a light. |
| IMG-160 | Add: calibration with matching masters; capture is never delayed; frames skipped are counted; an engine failure restarts the stack and says so; colour frames are debayered. |
| IMG-180 | Unchanged if mosaic stacking stays internal. |
| EXT-160 (new) | Galileo shall interoperate with Siril 1.2.0 or later through `siril-cli`'s command pipe and scripts. |

### 7.5 SDD: ADR-006, Siril as an external processing engine

- **Decision:** Siril is the primary engine behind a `ProcessingEngine` port, with the existing functions as `InternalEngine`. `ProcessingService` is the only entry point.
- **Why:** mature calibration, registration and rejection, colour handling and finishing steps that Galileo would otherwise have to write.
- **Process boundary:** started as a child process, spoken to through named pipes; never imported, linked or bundled. No new Python dependency. `astroalign`, `sep`, `photutils` and `reproject` stay.
- **Fallback:** the table in the brief, held in one place (`ProcessingService`), one test per row.
- **Rejected:** `sirilpy` in-process (ties Galileo to Siril 1.4 and its Python); script-per-job only (cannot live stack); bundling Siril (size, per-platform builds).
- **Costs:** two implementations to keep in step; work-folder disk use; log-text parsing.

RTM rows follow the table in 7.3, plus `LIB-250` and `EXT-160`.

## 8. Risks

| Risk | Response |
|---|---|
| Live stacking is driven by log text | Fake CLI replaying real 1.4.6 logs; a timeout treats silence as failure |
| 1.2 behaves differently and is untested here | A Linux CI job on a distribution that packages 1.2 (to verify), plus 1.4 locally |
| Siril not available as `siril-cli` inside Flatpak or AppImage | Check in Phase 2; until then the user sets the path |
| Phase 1 changes results because of D1 to D8 | Each fix gets its own failing test first and a changelog line |
| Disk use (7× mono, 15× colour) on a Pi | Free-space check before the job; staging cleared after it |
| Qt exit crashes from Python 3.11 test runs | Repeat runs and check exit codes |

## 9. Phase order

As in the brief. Phase 1 fixes D1 to D5, D7 and D8 as it merges and moves code. D6 (colour) changes output shape, so it lands with stacking in Phases 4 and 5.

## 10. Decisions needed

1. Pin correct values and fix D1 to D8, not today's results? (Recommended: yes.)
2. HFR: internal analyser for all of `LIB-070`? (Recommended: yes.)
3. New masters in float32 ADU? (Recommended: yes.)
4. Separate Siril processes for queue and live stack? (Recommended: yes.)
5. Mosaic live stacking stays internal? (Recommended: yes.)
6. Photometry stays internal, or run the accuracy gate anyway? (Recommended: stays.)
7. Route VSTarget's stacking through the service? (Recommended: yes, in Phase 4.)
8. Do you have a `siril_processing` plugin or its Astro Pixel Processor export elsewhere? If not, the "Existing plugin" section is dropped.
9. Approve the text in section 7.
