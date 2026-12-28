# Calibration Update: plan

**Status:** phases 1 to 4 implemented on 2026-12-27 (`LIB-320` to `LIB-370`); phase 5 is a proposal.

As built: hidden state is **not** written into any header (decided 2026-12-27), so hiding and restoring never rewrite a file; an occupied `Archive` destination gets a numbered name instead of stopping the operation; and frames held On Master are marked hidden without being moved.
**Scope:** how the Library records calibrated frames, masters and their source frames; where those files live; and how Regenerate rebuilds the catalog. Cloud sync is deferred from this release (`galileo/features.py`), so it is not part of this work; section 9 records what it will need.

## 1. Goals

1. **No frame is ever lost.** No calibration, stacking, Regenerate or tidy-up step removes a file, or the only record of one, unless the user asked for that file to be hard deleted in the Images screen only.
2. **Regenerate loses nothing and resurrects nothing.** It keeps everything the catalog knows, and it never brings a hidden frame back into view.
3. **The files can rebuild the catalog.** If the database is lost, calibration state, lineage and hidden state are recovered from the FITS headers and the folder layout.

## 2. What happens today

Found by reading the code; none of it has been reproduced by running it.

### 2.1 The reported bug: session counts

The Sessions tree counts every row in a session, including soft-deleted ones. The code says so: `ui/library/sessions_tree.py`, `_fetch_sessions_data`, *"includes soft-deleted rows"*. So the source frame and its `cal_` copy both count. The same unfiltered query is used by the session's file list (`sessions_widget.py`), the calibration frame counts and bias/dark/flat check-out, `registrar.get_sequence_sessions` and `fitsSession.get_session_file_count`.

### 2.2 Regenerate loses data

**Images > Regenerate** deletes every `fitsFile` and `fitsSession` row and then rescans the whole repository folder, `Archive` included. `galileo-sync-repo -n` does the same.

| Lost or wrong after Regenerate | Why |
|---|---|
| Hidden frames come back as visible | The files are still where they were, and hidden state is only in the database |
| Frames held *On Master* disappear from the catalog | Their rows are deleted and there is no local file to rescan |
| Calibrated frames can come back marked uncalibrated | Registration only treats iTelescope, Seestar downloads and `DARKMAST` as calibrated; it does not read `CALIBRAT` |
| The link to the original frame and its cloud address | Only stored in the deleted rows |
| Observer, notes, quality metrics | Only stored in the deleted rows |

### 2.3 Other risks found on the way

| # | Risk | Where |
|---|---|---|
| R1 | Registration never reads `GAIN`, `OFFSET` or `OBSERVER` from the header, so those columns stay empty, although sessions and master matching use gain and offset | `file_processing.submitFileToDB` |
| R2 | A frame the user deleted (a bad dark, say) is still stacked into a master | `master_manager.create_master_from_session` does not filter soft-deleted rows |
| R3 | Session creation also picks up soft-deleted frames | `session_processing` |
| R4 | Rescanning the Masters folder can repoint one master's record at another file with the same camera, exposure and binning | `_register_master_file` uses `find_matching_master` |

## 3. The proposed rules

| # | Your rule | Recommendation |
|---|---|---|
| 1 | A calibrated frame gets a new record, and header fields carry forward | **Agree.** The new record exists today. Make the copy complete: every column, plus the header fields registration currently skips (R1) |
| 2 | The source becomes *Hidden*; its filename is stored on the calibrated record | **Agree with Hidden.** Store the link in a lineage table instead of on the record (rule 4) |
| 3 | Hidden files move to `Archive`, which Regenerate never scans | **Agree.** The source keeps its own record, and that record holds the Archive path |
| 4 | A `sourceFiles` table matching sources to results | **Agree.** It also covers masters, which have many sources |
| 5 | Keep the same filename and use a Calibrated flag | **Agree, with safeguards** (section 4.4). The `fitsFileCalibrated` column already exists |
| 6 | WCS and Compressed tags, shown as traffic lights | **Agree** |
| 7 | Important state is reflected in the FITS header | **Agree.** This is what makes recovery possible |

## 4. Design

### 4.1 Hidden replaces soft delete

`fitsFileSoftDelete` becomes **`fitsFileHidden`**, with a new **`fitsFileHiddenReason`**:

| Reason | Set when | Can be restored |
|---|---|---|
| `calibrated` | A calibrated copy has replaced the frame | Yes |
| `stacked` | The frame has been combined into a master | Yes |
| `user` | The user chose **Hide** (today's **Delete**) | Yes |

`Masters.soft_delete` becomes `Masters.hidden`. In the UI, **Delete** becomes **Hide**, **Show Deleted** becomes **Show Hidden**, and **Hard Delete** stays as the only way to remove a file.

Hidden never means disposable.

One query helper, `visible()`, is used by every list, count, session builder, master stack and statistic. This fixes section 2.1, R2 and R3 in one place. A session whose frames are all hidden (a stacked dark session, for instance) stays, shown as `0 (+20 hidden)`, because its master refers to it.

### 4.2 The `sourceFiles` lineage table

One row per source-to-result pair:

| Column | Meaning |
|---|---|
| `resultId` | GALUID of the calibrated frame, master or stack |
| `sourceId` | GALUID of the frame that went into it |
| `relation` | `calibrated_from`, `stacked_from` or `calibrated_with` (the master applied to a light) |
| `sourceName` | Filename at the time, for messages when the source is gone |

Rows refer to GALUIDs, not paths or row numbers, so moving, renaming or re-cataloging a file does not break them. Neither side is cascade-deleted: after a Hard Delete the row remains and says which source is gone.

`fitsFileOriginalFile` and `fitsFileOriginalCloudURL` are migrated into this table and then no longer used.

**Recreate Master** takes its source frames from this table. Today it looks them up through the source session, which session regeneration replaces.

### 4.3 A permanent identity in the header

Every FITS file Galileo catalogs gets a `GALUID` card, the same value as its `fitsFileId` (masters gain a column for it). The cards below are rewritten whenever the state they record changes:

| Card | Content |
|---|---|
| `GALUID` | This file's permanent ID |
| `CALIBRAT`, `CALDATE` | Already written |
| `GSRC0001`… | GALUIDs of the source frames (one for a calibrated light, many for a master) |
| `GAIN`, `OFFSET`, `OBSERVER`, `FILTER`… | Carried from the source |

Compression needs no custom card, because a tile-compressed file declares itself. WCS is present when the header holds a celestial WCS.

**Decision needed (D1):** adding `GALUID` modifies the raw file once, and changes its content hash. The alternative is to identify sources by content hash and leave raw files untouched, but the identity then breaks when a file is compressed or a header is corrected. **Recommended: write `GALUID`**, and store the new hash at the same moment.

Cards are written to a copy, verified and swapped in, never edited in place on the only copy.

### 4.4 File layout and the calibration step

A hidden file moves to the same relative path under `Archive`:

```
Light/M31/Scope/Camera/20261227/frame.fits            <- calibrated frame
Archive/Light/M31/Scope/Camera/20261227/frame.fits    <- raw source
```

Calibrating keeps the filename, so the order of operations matters:

1. Calibrate into a temporary file beside the source.
2. Verify it: it opens, has the right shape and carries its cards.
3. Write a journal entry giving the intended moves.
4. Move the source to `Archive`. Stop if the destination exists with different content; never overwrite.
5. Rename the temporary file to the original name.
6. In one database transaction: update the source (new path, hidden), insert the calibrated record and the lineage rows.
7. Clear the journal entry.

At start-up, an unfinished journal entry is completed or rolled back. The raw file exists in full at every step.

Recalibrating reads the source from `Archive` and replaces the calibrated file by the same temporary-file route.

Masters work the same way: once the master is written and verified, its bias, dark and flat sources are hidden and moved.

Consequences of keeping the name:

- **Outside Galileo**, a raw and a calibrated file now look alike by name. The header and the folder tell them apart.
- **On Master frames** cannot be moved from a spoke. Calibration retrieves them first; the Master applies the same move.
- **Merge, mapping and repository tidy-up tools** move files into `Light/…`. They must keep hidden files under `Archive`.
- **Duplicate removal** must never treat a hidden file as a disposable copy.

**Hard Delete** of a calibrated frame asks whether to restore its source as well. **Restore** (new) moves a hidden file back; if the name is taken by its calibrated copy, the user chooses which one to keep visible.

### 4.5 Regenerate becomes reconcile

Regenerate stops deleting rows. For each FITS file under the repository, **excluding `Archive`**:

1. Match it to a record by `GALUID`, then content hash, then path.
2. Matched: refresh header-derived columns and the path. Keep everything else (notes, hidden state, lineage, cloud address, location).
3. Not matched: add it, reading calibration state and lineage from the header.
4. A record whose file was not found is marked **Missing**, not deleted. Records under `Archive` are checked for existence only; records *On Master* are left alone.

A file found outside `Archive` whose record says Hidden (restored by hand, or a move that failed) stays hidden and is reported.

It ends with a report: added, updated, moved, missing and conflicting. Masters follow the same rules, which removes R4. Sessions are rebuilt from visible frames; hidden frames keep their session membership.

**Recover catalog** (new, separate, for a lost or new database) is the only scan that reads `Archive`. Everything it finds there is registered as Hidden, the location being what says so; the reason is worked out from the `GSRC` cards (a source of a calibrated frame or of a master, else hidden by you), which also rebuild the lineage. Without it, a lost database could not recover the hidden sources.

Recovery restores calibration state, lineage and hidden state. It cannot restore notes, quality metrics or cloud addresses, so the database still needs backing up.

### 4.6 Traffic lights

Two new columns, `fitsFileWCS` and `fitsFileCompressed`, shown with Calibrated on **Library > Images** and summarised per session on **Library > Sessions**, using the red, yellow and green dot of VS Target's session table:

| Light | Green | Yellow | Red |
|---|---|---|---|
| Calibrated | All visible frames | Some | None |
| WCS | All | Some | None |
| Compressed | All | Some | None |

A single frame shows only green or red. Each light has a tooltip with the count, for example "12 of 20 frames plate solved", so colour is not the only cue. WCS means a solved celestial WCS; capture metadata such as mount RA and Dec does not count.

## 5. Moving existing libraries

Database changes are new migrations (`048_…` onward). Migrations do not move files.

A separate **Update Library** step does the file work, with a dry-run report first:

1. Back up the database.
2. Turn soft-deleted rows into Hidden, inferring the reason: it has a `cal_` copy, it is a master's source, or otherwise `user`.
3. Build `sourceFiles` from `fitsFileOriginalFile`, each master's source session and the master references in calibrated headers (`DARKREF`, `FLATREF`, `BIASREF`).
4. Add `GALUID` to files and read the skipped header fields (R1).
5. Move hidden files to `Archive`, journalled as in 4.4.
6. Set the WCS and Compressed columns.

**Decision needed (D2):** rename existing `cal_frame.fits` files to `frame.fits`? **Recommended: yes**, during step 5, so there is one naming rule. External scripts that look for `cal_` would break.

**Regenerate must stay disabled until Update Library has run**, or the reconcile would see hidden files still outside `Archive`.

As built: Regenerate is not disabled before Update Library has run. It removes nothing and leaves hidden frames hidden wherever their files are, and reports those outside `Archive`. The Missing mark is held in its own node-local table, so one computer's missing drive is not replicated to others. Sessions are not created by Regenerate; new frames are grouped from the Sessions screen as before.

## 6. Delivery in phases

| Phase | Content | Why this order |
|---|---|---|
| 1 | Stop the damage: filter hidden rows from counts, session creation and master stacking; exclude `Archive` from scans; disable the row wipe in Regenerate | Fixes the reported bug and the main loss risks without moving any file |
| 2 | Migrations: Hidden, reason, `sourceFiles`, new columns; read all header fields; write `GALUID` | Foundation |
| 3 | Archive moves with journal, same-name calibration, masters, Restore | Depends on 2 |
| 4 | Reconcile Regenerate, Recover catalog, Update Library | Depends on 3 |
| 5 | Traffic lights and UI renaming | Cosmetic; depends on 2 |

In phase 1, Regenerate keeps adding and refreshing files and no longer removes rows.

Phase 1 also needed one column from phase 2, `fitsFileHiddenReason`: master stacking must leave out frames the user hid but still use those hidden by an earlier stack, or **Recreate** would find nothing.

Each phase carries its own changelog, inline help, wiki, SRS/SDD/RTM and AstroFiler back-propagation entries.

## 7. Tests that prove the goals

- Calibrate a session: the visible count is unchanged and each raw file is byte-for-byte present in `Archive` (apart from the `GALUID` card).
- Kill the process after each step of 4.4: after restart no file is missing or overwritten.
- Calibrate, add notes, Regenerate twice: the catalog is identical and nothing hidden is visible.
- Delete the database, Recover catalog: calibration, lineage and hidden state match the originals.
- Regenerate with an On Master frame and a missing file: both records survive.
- Create a master with a hidden bad frame: it is not stacked.
- Update Library on a copy of an existing AstroFiler database, dry run and real.

## 8. Decisions needed

| # | Question | Recommendation |
|---|---|---|
| D1 | Write `GALUID` into raw files? | Yes |
| D2 | Rename existing `cal_` files? | Yes |
| D3 | Should user-hidden frames also move to `Archive`? | Yes. Otherwise Regenerate and Recover need a second rule for them |
| D4 | Should stacks record their sources in `sourceFiles` too? | Yes for the table; do not hide the lights a stack was made from |

## 9. Before cloud sync is released

The cloud code stays in the tree, so these must be settled before `cloud_sync` is taken off the deferred list:

- **Overwriting raw frames.** Objects are keyed by path relative to the repository. A calibrated frame keeps its source's path, so uploading it would overwrite the raw object unless the bucket keeps versions. The cloud object has to follow the file to `Archive` first.
- **Matching by filename.** `cloud_sync_analysis.py` must match by `GALUID` or hash.
- **On Demand Sync** deletes hidden files locally after uploading them, which would include raw lights. Freeing disk space should be an explicit choice, off by default.
