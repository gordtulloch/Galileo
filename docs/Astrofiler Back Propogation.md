# AstroFiler Back Propagation

A running list of changes made to Galileo's vendored AstroFiler code (`galileo/library/`, `galileo/ui/library/`,
`galileo/commands/`) that should also be applied to the upstream AstroFiler project.

**Rule:** any change that touches Library code is added here in the same turn it is made (newest first).
Each entry says what changed, why, which Galileo files carry it, and anything Galileo-specific that must
be translated when applying it to AstroFiler (module paths, settings store, event bus, etc.).

Status values: `Pending` (not yet applied to AstroFiler), `Applied` (with the AstroFiler commit).

Everything up to 2026-12-31 was applied on 2027-01-01 by replacing AstroFiler's Library with Galileo's current code
(AstroFiler `V1.3.0`, commit `1f2bc0d`). Automatic stacking when idle was left out: it needs Galileo's camera control.

---

## 2026-12-31 — Light sessions show their flat-dark in place of the bias — Status: Applied (1f2bc0d)

- `library/core/master_manager.py`: new `find_flat_dark_master(flat_session)` (the linked flat-dark session's master,
  else any flat-dark master of the same telescope, camera and binning at one of the flats' exposures) and
  `flat_dark_master_for_light(light_session)`; `_find_flat_correction` now uses the first, so imported and unlinked
  masters are found everywhere.
- `library/core/light_calibration.py` and `ui/library/sessions/masters_resolver.py`: use `flat_dark_master_for_light`
  instead of their own linked-session-only lookups.
- `ui/library/sessions_tree.py`: a light session's Resources shows **MasterFlatDark** or **FlatDark: N** in place of
  the bias; without flat-darks the bias stays. The flat-dark counts as that third resource.
- `commands/auto_calibration.py`: the Analyze step counts flat-dark sessions.
- Nothing Galileo-specific to translate beyond module paths.

## 2026-12-30 — Images view follows the catalog — Status: Applied (1f2bc0d)

- `ui/library/images_widget.py`: a 2 s timer, running while the view is visible, reloads when the file counts change;
  it waits while a dialog or menu is open. Every reload keeps open groups, selection and scroll position.
- `ui/library/_worker.py`: each job first closes any connection an earlier job left open, which may be on another database.

## 2026-12-30 — Masters from one run's frames — Status: Applied (1f2bc0d)

- `library/core/run_masters.py` (new): calibration sessions, then one master per session from only the given frames.
  Used by Galileo's Flats/Darks Assistants; only the core function applies to AstroFiler.

## 2026-12-30 — Flat-darks match any exposure of a flat session — Status: Applied (1f2bc0d)

- `library/core/session_processing.py`: new `flat_exposures()`; `_find_matching_dark_session` uses it for `FlatDark`.
- `library/core/master_manager.py` `_find_flat_correction` uses it too, so sky flats (changing exposure) are calibrated
  with their flat-dark rather than the bias. Nothing Galileo-specific to translate.

## 2026-12-28 — Review follow-ups: waiting on locks, numbered masters, recovery — Status: Applied (1f2bc0d)

- `library/core/turn_lock.py` (new): a reentrant first-come lock that calls back while waiting. It replaces the two
  `RLock`s in `light_calibration` and `session_processing`, which froze the window and could be kept by a batch.
- `calibrate_catalogued_light(..., redo=, cancelled=)`: with `redo=False`, a frame calibrated while it waited is
  skipped; used by `ui/library/sessions_stacking.py`.
- `master_manager._free_master_path` gives a session its own numbered master again instead of adding `(3)`.
- `reconcile._recover_file` matches by contents first, so an archived raw frame whose ID a processed copy carries
  still gets its own record.
- `commands/cloud_sync.py` compares file contents before deleting a local copy (needs the `gcs.py` change below).
- Apply with the entry below; the lock's callbacks are Qt `processEvents` and need no translation.

## 2026-12-28 — Calibration and session races, master names, processed copies, cloud names — Status: Applied (1f2bc0d)

- `light_calibration.calibrate_catalogued_light` holds a lock and re-reads the record; `session_processing` makes
  sessions one thread at a time; `master_manager` never writes over another session's master file;
  `reconcile` catalogs a same-ID file whose contents differ; `services/gcs.py` and `ui/library/cloud_sync_backup.py`
  compare size and MD5 before treating a cloud object as the backup of a file.
- The gcs change applies upstream as it stands wherever upload skips existing names.

## 2026-12-28 — Undoing a restore could swap or delete frames — Status: Applied (1f2bc0d)

- `library/core/archive.py` records each move as it starts and undoes only those (`fileMoves.started`, migration
  `052_add_file_move_progress.py`); the restore swap's holding folder is removed only when empty, never by
  `TemporaryDirectory`.
- Apply with the 2026-12-27 `archive.py` entry; do not port that one without this.

## 2026-12-27 — Reconciling Regenerate, Recover Catalog, Update Library — Status: Applied (1f2bc0d)

- New `library/core/reconcile.py`, `library/core/update_library.py`, `library/models/missing_file.py`, migration
  `051_add_missing_files.py`; Images gets Update Library and Recover Catalog; `commands/sync_repo` uses `reconcile`.
- Fixes worth taking on their own: `_register_master_file` must identify a master by ID, content or path, never
  `find_matching_master`; `MasterFrameManager.masters_dir` must follow the configured repository; calibrated
  frames must store the same hash (SHA-256) as other frames.
- `lineage.masters_named_in` records only the masters a calibrated header says were applied.

## 2026-12-27 — Hidden frames move to Archive; calibrated frames keep the name — Status: Applied (1f2bc0d)

- New `library/core/archive.py` (journalled moves, hide, restore), `library/models/file_move.py`, migration
  `050_add_file_moves.py`; `init_db` recovers unfinished moves (`process_alive` is in Galileo's `platform.py`).
- `light_calibration` writes under the source's name and moves the source; `master_manager` moves its sources.
- `duplicates`, Merge and Mappings leave hidden and archived files alone; Images has Restore; the reset command
  restores instead of just unflagging. Hidden state is never written to headers.

## 2026-12-27 — Permanent file IDs, lineage table, hidden columns — Status: Applied (1f2bc0d)

- Migration `049_hidden_names_and_lineage.py`: `fitsFileSoftDelete` to `fitsFileHidden`, `Masters.soft_delete` to
  `hidden`; new `sourceFiles` table, `Masters.galuid`, `fitsFileOriginalHash`, `fitsFileWCS`, `fitsFileCompressed`.
- New `library/core/galuid.py` (header cards), `library/core/lineage.py`, `library/models/source_file.py`.
- Registration reads gain, offset and observer (they were never read) and `CALIBRAT`; `session_processing` links
  on gain/offset when equal or recorded on one side only.
- `light_calibration`, `master_manager`, `master_actions` write and read the links.

## 2026-12-27 — Hidden frames uncounted; Regenerate keeps the catalog — Status: Applied (1f2bc0d)

Session counts included soft-deleted rows, and Regenerate deleted every row then rescanned (hidden frames came back,
notes and original-file links were lost).

- New column `fitsFileHiddenReason` (`library/migrations/048_add_hidden_reason.py`) set by `light_calibration`,
  `master_manager` and `ui/library/images_widget.py`; `fitsFile.visible()` / `not_user_hidden()` in
  `library/models/fits_file.py`, used by `session_processing`, `master_manager`, `master_actions`,
  `ui/library/sessions_tree.py`, `sessions_widget.py`, `sessions/checkout_workflow.py`.
- `registerFitsImages(refresh=True)` in `library/core/__init__.py` and `file_processing.py` updates records in place.
  Neither `sync_repo` path deletes rows now; `--clear` is ignored with a warning (`commands/sync_repo.py`).
- `skip_archive` (`library/core/utils.py`) keeps scans out of `Archive`.

## 2026-12-27 — Show Deleted renamed to Show Hidden — Status: Applied (1f2bc0d)

The Images checkbox, its tooltip and the two delete messages that name it now say Show Hidden. Label change only,
in `ui/library/images_widget.py` (`show_deleted_checkbox` is now `show_hidden_checkbox`).

## 2026-12-26 — Masters survive Regenerate — Status: Applied (1f2bc0d)

`Masters.source_session_id` was orphaned when sessions were recreated. `_restore_master_sources` and
`_session_for_master` in `ui/library/sessions_regenerate.py` reconnect them by frames, else by settings and date.

## 2026-12-26 — Thumbnails survive Regenerate All — Status: Applied (1f2bc0d)

Regenerating every session gave each a new ID and orphaned its `<id>.png`. `_thumbnails_by_frames` /
`_restore_thumbnails` in `ui/library/sessions_regenerate.py` move each thumbnail to the new session holding its frames.

## 2026-12-26 — Colour calibrated stacks — Status: Nothing to port

Siril colour stacks are plate solved and colour calibrated by `galileo/processing/` (Galileo's own). In
`library/core/master_stacking.py`, `read_stretch_source` asks for linked channels when the header has `COLORCAL`.

## 2026-12-26 — Set Stretch on the Sessions tree — Status: Applied (1f2bc0d)

A light session's right-click menu has **Set Stretch**: the newest stack beside histogram and stretch controls; Save
remakes the thumbnail with that stretch (colour for a colour stack). `ui/library/stretch_dialog.py` (new),
`ui/library/sessions_menu.py` (also factors finding the stack into `_session_stack`), and `read_stretch_source` /
`_write_light_session_thumbnail` (now autostretched like the histogram tool, colour for colour stacks, replacing the
percentile and gamma stretch) in `library/core/master_stacking.py`. The dialog uses Galileo's
`galileo/histogram_stretch.py`, `galileo/ui/histogram_window.py` and help system, which AstroFiler would need.

## 2026-12-24 — Library settings save as they are edited — Status: Applied (1f2bc0d)

The settings screen has no Save button: text boxes save when editing finishes, check boxes, lists and number boxes
when changed. Reset to Defaults asks for confirmation, then saves, and also clears the temporary folder. The "Settings
saved successfully" message box is gone, and the keychain is written only when the SFTP password changed.
`galileo/ui/library/config_widget.py`. It uses Galileo's `galileo/ui/app_window/_autosave.py`, which AstroFiler
would need a copy of.

## 2026-12-24 — Grey backgrounds on Library screens — Status: Nothing to port

`galileo/ui/library/pages.py` restyles each screen when its page adopts it, so Galileo's background picture shows
through. This depends on Galileo's theme and main window, which AstroFiler does not have.

## 2026-12-23 — Calibration, master and stacking fixes; processing service — Status: Applied (1f2bc0d)

Port the fixes; the service itself (`galileo/processing/`, which wraps these functions) is Galileo's.

1. **Light calibration** (`light_calibration.py`): subtract the dark, or the bias only when there is no dark. Subtract
   flat-dark, else bias, from a flat only if it lacks `FLATCORR`. Write float32 with no positive shift. A master that
   cannot be applied is not recorded in the header; none applicable is an error.
2. **One implementation:** `calibrate_catalogued_light` catalogs the `cal_` file as its own record and soft-deletes
   the source; the Sessions screen's own `_calibrate_light_file`, `_load_master_arrays` and `_find_session_masters`
   are removed. A forced redo starts from `fitsFileOriginalFile`. `get_session_master_frames` ignores soft-deleted
   masters; statistics ignore soft-deleted files.
3. **`is_calibrated(record)`** (`utils.py`): distrust a calibrated flag that has a calibration date, no original file
   and no `CALIBRAT`/`CALMETOD`/`DARKMAST` in the file.
4. **Masters** (`master_stacking.py`): scale flats by their medians in *both* passes (every pixel was being rejected);
   bias/dark/flat-dark masters are float32. `_create_master_simple_average` (unused) removed.
5. **Stacks:** `IMAGETYP = STACK`, skipped at ingest (`file_processing.py`); photometric stacking reads the image
   from whichever HDU holds it.

## 2026-12-19 — Remove iTelescope downloading — Status: Applied (1f2bc0d)

**Change:** iTelescope downloads no longer work by any method, so the source is gone: the Download dialog entry, the
FTPS listing/download code and the certificate setting, the username/password settings and keychain functions, and the
command-line `-t iTelescope`, `-u` and `-p`. Downloaded files now always keep their telescope folder. Detection of
already-downloaded iTelescope frames as pre-calibrated (by `TELESCOP`) is deliberately kept.

**Galileo-specific to translate:** module paths, settings store; AstroFiler's keychain/ini handling may differ.
**Files:** `galileo/library/services/telescope.py`, `telescope_ftps.py` (deleted), `galileo/library/config.py`,
`galileo/library/adapters/ftp.py`, `galileo/commands/download.py`, `galileo/ui/library/download_dialog.py`,
`config_widget.py`.

---

## 2026-11-26 — Masters screen; unique master IDs — Status: Applied (1f2bc0d)

**Change:** New Library > Masters screen to view, recreate or delete a master. Recreation restacks from the source
session and moves the result into the existing record; deletion removes the file, the record and the session
references. Also fixes `Masters.create_master_record` raising on a duplicate `master_id` when two masters of one type
and telescope are made in the same second (a numeric suffix is added), and on a `None` telescope.

**Galileo-specific to translate:** module paths, the settings loader (`galileo.library.config`), `run_in_worker`.
**Files:** `galileo/library/core/master_actions.py`, `galileo/ui/library/masters_widget.py`,
`galileo/ui/library/pages.py`, `galileo/library/models/masters.py`.

---

## 2026-11-14 — Sessions view refreshes after Auto-Calibration — Status: Applied (1f2bc0d)

**Change:** `SessionsRegenerateMixin.run_auto_calibration` called `self.load_sessions_data()` only when
`AutoCalibrationDialog.exec()` returned `QDialog.DialogCode.Accepted`. The dialog never calls `accept()` (its Close
button and the window X both end as Rejected), so the Sessions tree never showed newly created masters until
sessions were regenerated. It now reloads unconditionally after the dialog closes (masters may also exist after a
cancelled run). The now-unused `QDialog` import is removed.

**Galileo-specific to translate:** none (module path only).
**Files:** `galileo/ui/library/sessions_regenerate.py`.

---

## 2026-12-26 — Hard Delete on the Images tab — Status: Applied (1f2bc0d)

**Change:** Library > Images right-click offers **Hard Delete** beside Delete, for one file or a multi-selection.
`_hard_delete_files(filenames)` always confirms (ignores `suppress_delete_warnings`, default No), then per file
`os.remove` (a missing file is fine) followed by deleting its `fitsFile` row; a file that cannot be removed keeps
its row and is reported. The list is reloaded once.

**Galileo-specific to translate:** the `FitsFileModel` alias.
**Files:** `galileo/ui/library/images_widget.py`.

---

## 2026-11-10 — Multi-select delete on the Images tab — Status: Applied (1f2bc0d)

**Change:** Library > Images lets you select several frames (Shift = range, Ctrl = toggle) and delete them
with one confirmation.
- `file_tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)` (import `QAbstractItemView`).
- `show_file_context_menu`: when more than one row is selected and the clicked row is among them, the menu is
  just `Delete (N files)`; only child (file) rows with a filename, and not flagged `on_master`
  (`item.data(8, UserRole) == "on_master"`), are included. Nothing eligible -> no menu.
- New `_delete_files(filenames)`: honours `suppress_delete_warnings`, confirms once, then one
  `fitsFile.update(fitsFileSoftDelete=True).where(fitsFileName.in_(...))`, reloads, and warns if fewer rows
  were updated than requested.
- `_show_delete_confirmation_with_checkbox(filename, count=1)`: title/wording switch to "Delete Files" /
  "these N files" when `count > 1`.

**Galileo-specific to translate:** `load_library_config`/`save_library_config` and the `FitsFileModel` alias.
**Files:** `galileo/ui/library/images_widget.py`.

---

## 2026-11-10 — Seestar frames are no longer treated as precalibrated — Status: Applied (1f2bc0d)

**Why:** Galileo also captures Seestar frames itself as raw BLOBs, which are not calibrated. Frames *downloaded*
from a Seestar (SMB/FTP) ARE calibrated, so the Seestar rule is kept for downloads only. Apply only if
AstroFiler ingests raw Seestar FITS by some other route; otherwise skip the removals below and just keep
AstroFiler's existing download behaviour.

**Change:** remove every `'seestar' in instrument` test from the precalibrated decision, leaving
`'itelescope' in telescope.lower()`:
- `fitsFile.isPrecalibrated()`-style check (`galileo/library/models/fits_file.py`).
- Ingest `fitsFileCalibrated` flag (`galileo/library/core/file_processing.py`).
- Sessions UI: `sessions_menu.py` (stack output dir), `sessions_stacking.py` (two places),
  `sessions_tree.py` (Resources cell no longer shows a Seestar source).

**Download exception (add to the above):** `registerFitsImage(root, file, moveFiles, precalibrated=False)` and
`submitFileToDB(..., precalibrated=False)` take the flag (also through the `fitsProcessing` facade in
`galileo/library/core/__init__.py`); `submitFileToDB` sets `fitsFileCalibrated=1` for iTelescope **or**
`precalibrated`. The download paths pass `precalibrated=(telescope_type == 'SeeStar')`:
`download_files()` in `galileo/commands/download.py` and `_register_download()` in
`galileo/ui/library/download_dialog.py`. Session-level labels (`sessions_tree`, `sessions_menu`,
`sessions_stacking`) stay iTelescope-only; per-frame calibrated flags skip re-calibration.

Existing rows keep their old calibrated flag until the calibration state is reset or the files re-imported.

---

## 2026-11-10 — Register masters from the Masters folder only — Status: Applied (1f2bc0d)

**Change:** `registerMasters(source_folder=...)` is now given `os.path.join(repoFolder, "Masters")` instead of
the whole repository, so ingest does not open every image's header looking for masters. Two call sites:
`fitsProcessing` ingest (`galileo/library/core/__init__.py`, `folder` + "Masters") and the Images tab
register-masters step (`galileo/ui/library/images_widget.py`, `repoFolder` + "Masters"). Assumes masters live
in the repository's `Masters` folder (true of Galileo's repository layout; confirm for AstroFiler's).

---

## 2026-11-10 — Faster SFTP downloads from smart telescopes — Status: Applied (1f2bc0d)

**Problem:** downloading images from a remote device over SFTP took far longer than the data warranted.

**Changes (three causes, all fixed):**

1. **One SSH connection per batch instead of one per file.** Opening an SSH connection (key exchange +
   login) is slow on a Raspberry Pi and was paid for every file downloaded or deleted.
   - `SftpMixin` (`galileo/library/services/telescope_sftp.py`) now keeps a per-host cache of open
     `SftpSession`s: class attributes `_sftp_sessions` (dict) and `_sftp_lock` (`threading.Lock`).
   - New methods: `_shared_sftp(host)` (returns the cached session, reopening it if `is_alive()` is false),
     `_drop_shared_sftp(host)`, `close_sftp_sessions()`.
   - `_download_file_sftp` and `_delete_file_sftp` use `_shared_sftp(host)`; on any non-cancel failure they
     call `_drop_shared_sftp(host)` so the next file reopens a fresh connection.
   - `atexit` hook `_close_all_at_exit()` closes anything left open. Listing (`_get_fits_files_sftp`) still
     uses its own `with` session — unchanged.
   - Callers end a batch with `close_sftp_sessions()`:
     `TelescopeDownloadWorker.run()` (`galileo/ui/library/download_dialog.py`, in a `finally:`) and
     `download_files()` (`galileo/commands/download.py`, before the final summary log/return).
2. **Wider SFTP window.** In `SftpSession.open()` (`galileo/library/adapters/sftp.py`) set
   `transport.default_window_size = _SFTP_WINDOW` (32 MiB; module constant) after `connect()` and *before*
   `client.open_sftp()`, so the prefetching reader keeps many 32 KB requests in flight. paramiko's default
   2 MB window stalls throughput on a LAN. (Must be set before `open_sftp()` — the channel takes the
   window size when it is created.)
3. **Skip agent/key probing when credentials are explicit.** When a password or `key_path` is configured,
   pass `allow_agent=False, look_for_keys=False` to `client.connect()` so paramiko does not try the SSH
   agent and every key in `~/.ssh` first (slow login).

   Also added `SftpSession.is_alive()` — true while the SSH transport is still active (used by the cache).

**Galileo-specific to translate:** `get_sftp_settings()` comes from `galileo.library.config`; AstroFiler
reads its own `.ini` equivalent. Tests in Galileo (`tests/test_lib.py`, `tests/test_commands.py`) needed
their fake sessions/managers extended with `get_transport`, `open_sftp` and `close_sftp_sessions`.

**Galileo files:** `galileo/library/adapters/sftp.py`, `galileo/library/services/telescope_sftp.py`,
`galileo/ui/library/download_dialog.py`, `galileo/commands/download.py`.

## 2026-12-13 — Master flats are calibrated with the flat-dark (or bias) before stacking — Status: Applied (1f2bc0d)

Flats were stacked as-is, so a master flat still carried its own bias and thermal signal. Port to AstroFiler:

1. **`MasterFrameManager._find_flat_correction(session)`** (`galileo/library/core/master_manager.py`): looks for a
   `flatdark` master of the same telescope/camera/binning whose exposure is within 0.001 s of the flat session's
   (newest first), else the newest `bias` master; returns `(path, kind)` or `None`.
2. **`_calibrated_flat_copies(paths, correction, work_dir)`**: writes each flat less the correction as a float32
   FITS in a temp dir; returns `None` (use the originals) if anything is unreadable or a shape differs, so a master
   is never half corrected. `create_master_from_session` stacks those copies for `cal_type == 'flat'`, removes the
   temp dir in a `finally`, and writes `FLATCORR` (`FLATDARK`/`BIAS`) and `FLATCORF` into the master's header.
3. **`_apply_flat_master`** (`light_calibration.py`): if the flat master has `FLATCORR`, do not subtract the
   flat-dark again when calibrating lights.
4. **`create_master_frames`** (`auto_calibration.py`): sessions are sorted so flats come last, since they need the
   flat-dark/bias masters to exist.

Not changed (noted): `_prepare_flat_dark` subtracts the bias from the flat-dark before it is subtracted from an
*uncorrected* flat, which leaves the bias in that flat. Masters made after this change avoid it.

**Galileo files:** `galileo/library/core/master_manager.py`, `light_calibration.py`, `auto_calibration.py`.

---

## 2026-12-23 — masters and light calibration can run on Siril — Status: Applied (1f2bc0d)

**What changed.** Master combining and light-calibration arithmetic can be done by an external `siril-cli` (Galileo's
`galileo/processing/`, not part of the Library). The Library changes that make that possible:

1. **`add_master_cards`** (`master_stacking.py`): the master header cards are written by one function, used by both
   engines.
2. **`calibrate_light_frame`** (`light_calibration.py`): takes `compute(light, subtrahend, divisor)` and `method`;
   choosing masters and writing the file are unchanged. `_subtract_master`/`_apply_flat_master` became
   `_read_subtrahend`/`_flat_divisor`, which return what to subtract or divide by rather than applying it.
3. **`calibrate_catalogued_light`**: an engine failure on one frame is returned as that frame's error.
4. Masters and Sessions screens offer to repeat a failed job internally; `auto_calibration` gained `--internal`.

**Back-port note.** Item 1 and the split in item 2 are harmless tidying upstream; 3 and 4 only matter with a second
engine.

**Galileo files:** `galileo/library/core/master_stacking.py`, `light_calibration.py`, `galileo/ui/library/`,
`galileo/commands/auto_calibration.py`.

---

## 2026-12-24 — one Stack action; light stacking moved out of the master stacker — Status: Applied (1f2bc0d)

**What changed.**

1. **One Stack action** (`ui/library/sessions_stacking.py`, `sessions_menu.py`) replaces Stack and Stack (photometric),
   and takes several sessions of one object and filter.
2. **Light stacking left `master_stacking.py`**: `register_light_frame`, `_create_light_stack_photometric_mean` and the
   light branches of `_create_master_sigma_clip` are gone. Their replacement is `galileo/processing/stacking.py`, which
   debayers colour frames before registering, matches exposure and sky, leaves out frames it cannot align, and rejects
   by frame count.

**Back-port note.** The colour fix (debayer before registration) and not stacking unaligned frames apply upstream too.

**Galileo files:** `galileo/library/core/master_stacking.py`, `galileo/processing/stacking.py`, `galileo/ui/library/`,
`galileo/commands/stack.py`, `variable_star_photometry.py`.


---

## 2026-12-26 — editable master details — Status: Applied (1f2bc0d)

**What changed.** The Masters screen edits a master's details in place (`master_actions.update_master` writes them to
the FITS header and the record). `_determine_master_type` now takes an `IMAGETYP` naming a master type over the
filename.

**Back-port note.** The header-over-filename rule applies upstream if it ever lets a master's type be edited.

**Galileo files:** `galileo/library/core/master_actions.py`, `file_processing.py`, `galileo/ui/library/masters_widget.py`.

---

## 2026-12-26 — Calibrate redoes a calibrated session — Status: Applied (1f2bc0d)

**What changed.** The session **Calibrate** action (`ui/library/sessions_stacking.py`, `replace=True` from the menu)
makes existing calibrated files again from their originals instead of skipping them.

**Back-port note.** Applies upstream if its Calibrate action skips calibrated frames.

---

## 2026-12-26 — Siril does light calibration; flats already calibrated are left alone — Status: Applied (1f2bc0d)

**What changed.** `calibrate_light_frame` takes a `calibrator` (Siril's `calibrate_single`) in place of `compute`,
and `_flat_parts` chooses the flat and what is still to come off it. A master flat no brighter than the flat-dark or
bias no longer has it subtracted (imported, normalised flats went negative).

**Back-port note.** The already-calibrated-flat rule applies upstream wherever the bias is taken off a master flat.

---

## 2026-12-26 — stack file names include the filter — Status: Applied (1f2bc0d)

**What changed.** `utils.stack_file_name` names stacks `<prefix>_<object>_<filter>_<date>`; finding a session's stack
takes only its own filter's (older names are checked by the `FILTER` header).

**Back-port note.** Applies upstream: without the filter, one night's filters overwrite each other.

---

## 2026-12-26 — LRGB and SHO color images — Status: Applied (1f2bc0d)

**What changed.** Object rows on Sessions can make an LRGB or SHO image with Siril (`ui/library/sessions_color.py`,
`library/core/color_image.py`, `processing/siril/finish.combine_color`). Calibrating from a stack no longer reloads the
tree while its rows are in use.

**Back-port note.** The reload fix applies upstream if calibrating during a multi-session stack refreshes the tree.
