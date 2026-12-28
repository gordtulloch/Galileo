# Code review: Galileo 0.9.14alpha

| | |
|---|---|
| Date | 2026-12-28 |
| Range | `v0.9.13alpha..0698803` |
| Size | 458 files, about 27,800 lines added and 5,900 removed (272 files under `galileo/`) |
| Focus | Library data safety, hardware safety, concurrency, calibration and stacking |
| Changes since | All findings are dealt with in the working tree (not yet committed or released): nine are fixed, and finding 5 turned out not to be a fault. |

## Summary

The most serious problems are in the new hidden-frame handling (`galileo/library/core/archive.py`). **In 0.9.14alpha, restoring a hidden frame can swap the raw and calibrated files, or delete one of them.** Both were reproduced on scratch files and are now fixed, but the released version still has them.

Of the [static checks](#static-checks), those that block CI all pass. `mypy` and `vulture`, which are informational, report findings; `mypy`'s count has risen since 0.9.13alpha.

| # | Severity | Area | Problem | How checked |
|---|---|---|---|---|
| 1 | High, **fixed** | Library | Undoing a restore can swap raw and calibrated files | Reproduced |
| 2 | High, **fixed** | Library | A failed restore can delete a frame | Reproduced |
| 3 | High, **fixed** | Imaging | Live stacking can save the stack in place of a sub | Reproduced |
| 4 | High, **fixed** | Dome, mount | Roof and unpark operations freeze the window, including Abort | Code reading |
| 5 | Not a fault | Dome safety | A second Close may stop a moving roof | Disproved from INDI 2.2.6.1 source |
| 6 | Medium, **fixed** | Library | A frame can be calibrated twice | Code reading |
| 7 | Medium, **fixed** | Library | A Stack block can race session creation | Code reading |
| 8 | Low, **fixed** | Library | A second master can overwrite the first (predates this release) | Code reading |
| 9 | Low, **fixed** | Library | A processed file can be left out of the catalog | Code reading |
| 10 | Low, deferred feature, **fixed** | Cloud | Calibrated frames are reported backed up but are not | Code reading |

## Findings

### 1. Undoing a restore can swap raw and calibrated files

[`archive.py:124`](../galileo/library/core/archive.py#L124), `_undo`; used by [`restore`](../galileo/library/core/archive.py#L230).

Restoring a raw frame over its calibrated copy is three moves: raw to a holding folder, copy to the raw's Archive place, raw to the visible place. `_undo` does not know which moves ran. It infers this from which files exist. When none ran, the source and destination of the second and third moves look like completed moves, so `_undo` performs the swap itself.

This happens in two cases:

- The program ends just after the journal row is written, and `recover_pending` runs at the next start.
- The first move raises without leaving a holding file (for example, the copy fallback fails). `operation` then calls `_undo` immediately, with no crash involved.

**Result:** the raw file is at the visible path and the calibrated file is in `Archive`, while the catalog still describes them the other way round. Calibration and stacking then read the wrong file.

**Reproduced:** with a raw file in `Archive` and a calibrated file visible, calling `_undo` with the three planned moves and none made exchanged their contents.

**Fixed.** The journal now records each move as it starts (migration 052), and undo touches only those. A swap journalled by 0.9.14alpha whose state cannot be told apart is left alone and logged. Covered by `TC-LIB-350` tests.

### 2. A failed restore can delete a frame

[`archive.py:247`](../galileo/library/core/archive.py#L247).

The holding folder is a `TemporaryDirectory`, which is deleted with its contents when the block exits, even when it exits because of an error. If a move fails and `_undo` also fails (a locked file, permissions, a drive that drops), the raw frame is still in that folder and is deleted. The journal row then refers to a file that no longer exists.

**Reproduced:** after the first two moves, raising out of the block left only the calibrated file. The raw file was gone.

**Fixed.** The folder is made with `mkdtemp` and removed only when empty; a frame left in it is put back at the next start. Covered by a `TC-LIB-350` test.

### 3. Live stacking can save the stack in place of a sub

[`imaging.py:1045`](../galileo/ui/imaging.py#L1045), [`imaging.py:799`](../galileo/ui/imaging.py#L799), [`imaging.py:907`](../galileo/ui/imaging.py#L907).

`capture_and_preview` sets `self.current_frame = data`, then awaits `_announce_frame_taken`. The caller then saves `self.current_frame`. The background `_stack_frame` task for the previous sub assigns the stack to `self.current_frame`, and can do so during that await.

It needs live stacking, a subscriber to `FrameTakenEvent` (the VSTarget live photometry pane is one) and camera queries that really yield. Alpaca's do; the INDI adapter's return without yielding.

**Result:** the file saved and cataloged for sub N+1 contains the stack, and the raw sub is not written anywhere.

**Fixed.** `capture_and_preview` puts the captured frame back in `current_frame` after that await. A `TC-IMG-160` test reproduces the ordering; before the fix, three of its four saved subs were wrong.

### 4. Roof and unpark operations freeze the window

[`_dome_page.py:432`](../galileo/ui/app_window/_dome_page.py#L432), [`device_ops.py:99`](../galileo/device_ops.py#L99), [`mount_ops.py:48`](../galileo/mount_ops.py#L48).

The Dome page handlers call `asyncio.run` on the Qt thread. In this release `open_shutter` and `close_shutter` on a roll-off roof now wait for the movement to finish, up to 180 s. The window, including the **Abort** button, does not respond during that time, and safety actions that need the Qt thread wait too.

Mount Unpark has the same pattern, now waiting up to 60 s, from the Equipment and Imaging screens.

**Fixed.** The Dome page and all three Unpark controls run on a worker thread. A `TC-EQP-DOME-010` test checks that Abort works while the roof moves.

### 5. A second Close may stop a moving roof: not a fault

The review raised this because the mount adapter avoids repeating a park request. The dome does not behave that way. In INDI 2.2.6.1, `Dome::ISNewSwitch` returns without doing anything when `PARK` arrives while the dome is already parking, and the roll-off roof driver passes switches straight to it. A third-party dome driver could differ; none was checked. No change was made.

### 6. A frame can be calibrated twice

[`light_calibration.py:384`](../galileo/library/core/light_calibration.py#L384).

`calibrate_catalogued_light` decides what to do from a record loaded earlier, and nothing holds a lock across that decision and the file moves. The processing service's lock covers only the calibration itself. A queued stack job and a manual **Calibrate** on the same session can therefore both process a frame. The second run can read the first run's output as its source, calibrate it again, and archive it as a second original.

**Fixed** as suggested, with a `TC-LIB-350` test.

### 7. A Stack block can race session creation

[`session_exec.py:1073`](../galileo/session_exec.py#L1073), [`batch.py:108`](../galileo/processing/batch.py#L108).

When Stack is the last block, the stack queue's thread and the ending session both call `create_new_sessions()` over the same unassigned frames, with no lock. This can create duplicate Library sessions, leave one empty, or send the stack job to the wrong one.

**Fixed** as suggested, with a `TC-LIB-160` test.

### 8. A second master can overwrite the first

[`master_manager.py:279`](../galileo/library/core/master_manager.py#L279).

The master filename has date, exposure, binning and temperature, but not gain or offset. Two same-day dark sessions that differ only in gain produce the same name, and the second file replaces the first. The naming is the same in `v0.9.13alpha`.

**Fixed.** A master writes over an existing file only when it is its own session's; otherwise it takes an unused name. `TC-LIB-040` test.

### 9. A processed file can be left out of the catalog

[`reconcile.py:152`](../galileo/library/core/reconcile.py#L152), `_Frames._match`.

A found file that matches a record whose own file still exists is reported as a copy without comparing contents. If an external tool processes a raw frame, keeps its ID and saves the result in the repository while the raw is in `Archive`, **Update Library** and **Recover Catalog** report "a copy of a hidden frame" and never add it.

**Fixed** as suggested, with a `TC-LIB-360` test.

### 10. Cloud backup skips calibrated frames

[`gcs.py:79`](../galileo/library/services/gcs.py#L79).

A calibrated frame now takes its raw frame's path. Upload skips any object name that already exists, so after a raw frame has been backed up, its calibrated copy is recorded as backed up without being uploaded.

The same name check also guarded deleting the local copy of a hidden file after backup.

**Fixed.** Size and MD5 are compared, and a file that differs is uploaded under a name carrying its digest. `TC-LIB-130` test, against a stand-in bucket. Cloud sync is switched off in this release (`galileo/features.py`), so users were not affected.

## Release housekeeping

- [`docs/changelog/0.9.14alpha.md`](changelog/0.9.14alpha.md) says the version shipped as `v0.9.14alpha`, but no such tag was found locally or on `origin`.
- The same file has two `### Added` and two `### Changed` headings, and its opening note about corrected tests sits outside any section.

## Next step

Release the fixes. The static check results below have not been acted on.

## Static checks

Run on a clean export of `0698803`, with the commands CI uses (`.github/workflows/quality.yml`). The restore fix is not included.

| Check | CI treats it as | Result | 0.9.13alpha |
|---|---|---|---|
| `ruff` 0.16.10 | blocking | **Pass**, no findings | not compared |
| `bandit` 1.9.4, High | blocking | **Pass**, none | none |
| `bandit`, Medium and Low | informational | 32 Medium, 57 Low | 30 Medium, 45 Low |
| `pip-audit` 2.10.1 | blocking | **Pass** on a fresh install, one advisory ignored | not compared |
| `radon` 6.0.1, rank F | blocking | **Pass**, none | |
| `radon`, rank E or worse | printed | 13 functions | 11 |
| `radon`, average complexity | | A (3.48), 6,700 blocks | A (3.43), 5,936 blocks |
| `vulture` 2.16, confidence 80+ | informational | 8 candidates | 11 lines of output |
| `mypy` 2.4.0 | informational | 358 errors in 107 of 494 files | 278 errors in 92 of 442 files |

CI installs the newest version of each tool, so its counts can differ.

### bandit

No `# nosec` markers are used. None of these was reviewed one by one.

| Severity | Test | Count | Where |
|---|---|---|---|
| Medium | B608 SQL built from strings | 21 | migrations, `replication/`, `ui/schedule.py` |
| Medium | B310 `urlopen` | 10 | network fetches in `planning/`, `net.py`, `safety.py`, `variable_star_photometry.py` |
| Medium | B104 binds all interfaces | 1 | `connect_link/service.py` (a phone has to reach it) |
| Low | B101 `assert` | 23 | |
| Low | B404, B603, B606, B607 subprocess and process start | 22 | |
| Low | B105, B107 possible hard-coded password | 8 | |
| Low | B110, B405, B406 | 4 | |

### pip-audit

A fresh resolution of the release's dependencies has no known vulnerabilities (`CVE-2026-137940` is ignored, as in CI). `tetra3` is not on PyPI in the local environment and cannot be audited.

**The local `.venv` is out of date.** It reports vulnerable `pillow` 12.3.0 (13.0.0 fixes it, and the release already requires 13), `pyasn1` 0.6.4, `soupsieve` 2.10 and `setuptools` 84.0.0. Reinstalling with `pip install -U -e ".[test,dev]"` should clear these. This does not affect a new install of the release.

### radon: rank E functions

| Complexity | Function | File |
|---|---|---|
| 38 | `SwitchProfile.validate` | `core/switches.py` |
| 38 | `MasterFrameManager.create_master_from_session` | `library/core/master_manager.py` |
| 38 | `_open_framing_dialog` | `ui/app_window/_framing.py` |
| 37 | `stack_sessions` | `ui/library/sessions_stacking.py` |
| 36 | `createCalibrationSessions` | `library/core/session_processing.py` |
| 35 | `run_panel_flats_all_filters` | `calibration.py` |
| 35 | `FileProcessor.submitFileToDB` | `library/core/file_processing.py` |
| 35 | `show_file_context_menu` | `ui/library/images_widget.py` |
| 35 | `calibrate_session` | `ui/library/sessions_stacking.py` |
| 34 | `_imaging_frame_context` | `ui/app_window/_imaging_support.py` |
| 33 | `_profile_channel` | `adapters/indi/switch_map.py` |
| 33 | `SmartTelescopeManager.find_telescope` | `library/services/telescope.py` |
| 31 | `main` | `commands/load_repo.py` |

Four modules score 0 to 1 on radon's maintainability index (rank C): `session_exec.py`, `ui/imaging.py`, `ui/sessions.py`, `ui/solve.py`; `ui/focus.py` is close behind.

### vulture

| Candidate | Location |
|---|---|
| unused variable `mode_unstacked` | `commands/stack.py:238` |
| unused variable `profile_manager` | `equipment/profiles.py:230` |
| unused import `winreg` | `library/core/master_manager.py:20` |
| unused `exc_val`, `exc_tb` | `library/exceptions.py:88`, `:110` (required by `__exit__`) |
| unused variable `datetime_utc` | `ui/skymap.py:30` |

### mypy

| Error code | Count |
|---|---|
| `attr-defined` | 91 |
| `arg-type` | 75 |
| `assignment` | 65 |
| `misc` | 30 |
| `has-type`, `func-returns-value` | 17 each |
| `union-attr` | 16 |
| all others | 47 |

Most errors in one file: `library/core/update_library.py` (21), `library/core/enhanced_quality.py` (17), `ui/help.py` (17).

The four `call-arg` errors were checked and are false positives: `update_library.py:285` passes the right arguments for each step, `engine/solve.py:185` calls a factory whose type alias omits `camera_slot`, and the two `_connect_device_adapter` errors come from a declaration in `ui/app_window/_state.py` that omits `slot`. The `operator` errors on values that may be `None` (`annotate.py`, `star_measure.py`, `ui/app_window/_threads.py`, `ui/schedule_canvas.py`) have not been checked.

## Scope and limits

- The review was by reading the code. The full test suite was not run. After the restore fix, the Library and command tests pass (211 passed, 2 expected failures).
- Findings 1 and 2 were reproduced with temporary files outside the repository. No real library or hardware was used.
- A range this large was not read line by line. Attention went to the focus areas above, so other areas may hold problems that are not listed.
- Plugin code in `Galileo-Plugins` was not reviewed.
