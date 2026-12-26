# Soak tests

Four 8-hour runs against INDI simulators, newest first. The harness is in [`scripts/soak/`](../scripts/soak/README.md).

---

## 2026-12-26: re-run after the fixes

**Run:** 8 h 23 m, 22:07 on 2026-12-25 to 06:30
**Result:** no crash and no hang, and Galileo exited cleanly. 32 sessions and 1,739 frames. Ten of the twelve defects of the previous run did not recur; the two freezes are shorter but still there. **Three new problems found**, one of which can drive the focuser to the end of its travel.

### Set-up

The same as [the previous run](#2026-12-25-whole-application-soak), at commit `b38b2f0`, with the same harness. No captured image was stored and no screenshot taken. Three measurements were added: how long Stop and a weather abort take to end a session, a safety acknowledge sent through the remote channel, and PHD2's state after an unguided session with a meridian flip.

### Results

| | Previous run | This run |
|---|---|---|
| Harness steps passed | 1,988 of 2,084 | 2,083 of 2,141 |
| Sessions | 30 | 32: 12 completed, 8 stopped on purpose, 12 ended with errors (7 guiding, 5 roof sync) |
| Frames that never arrived | 2 | 0 |
| Manual, looped and remote live-stack captures | 5 of 5 each | 5 of 5 each |
| Scheduled sessions started and finished | 4 of 4 | 5 of 5 |
| Safety stop: new session refused, then acknowledged | 4 of 4 | 4 of 4, acknowledged remotely |
| Polar alignment started, emergency stop, emergency park and roof close | 4 of 4 | 4 of 4 |
| Library ingest and auto-calibration | ingest 4 of 4, command exited 1 | 5 of 5 each |

The remaining failed steps are the harness pressing controls that were disabled or not shown (Star Atlas, Imaging Park and Photometry, Solve Stop), or asking for something that did not apply (connecting a connected guider, dithering before guiding had settled).

### The previous run's defects

| # | Defect | This run |
|---|---|---|
| 1 | Abort does not end the wait | **Fixed.** Stop ended a session within 0.5 s, four times (was 95 to 103 s) |
| 2 | Protective stop reports "NOT complete" | **Fixed.** Four weather aborts, sessions ended within 1.2 to 2.6 s, every stop completed |
| 3 | Safety stop cannot be acknowledged remotely | **Fixed.** 4 of 4 |
| 4 | Meridian flip starts guiding | **Fixed.** PHD2 stayed stopped, 5 of 5 |
| 5 | Theme change freezes the window | **Still open.** 10.4 to 11.9 s, 15 changes out of 15 (was 18.5 to 19.5 s) |
| 6 | Rank Tonight freezes the window | **Still open.** Two pauses, up to 6 s and 3 s (was one of 10 to 11 s). The first run of the day paused for less |
| 7, 8, 9 | Remote filter, camera temperature, flat panel state | **Fixed.** 25, 5 and 5 calls |
| 10 | Flat Panel flats with no dust cover | **Fixed.** 5 of 5 |
| 11 | Auto-calibration exits 1 | **Fixed.** 5 of 5 |
| 12 | Slew after Unpark refused | **Not seen** |

### New problems

| # | Problem | Effect | Cause |
|---|---|---|---|
| 1 | **Fixed after the run** (unit test; not re-soaked). **Autofocus can move the focuser far outside the range it swept** | Twice (in a session and on the Focus screen) it moved to 0 after sampling around 50,000, failed with "stopped at ... instead of 0", and in the session could not return to its start. On real optics this could drive a focuser to the end of its travel | `_sweep` in `galileo/autofocus.py` takes the vertex of the fitted parabola wherever it falls, limited only by the focuser's travel. A nearly flat curve, as the simulator gives, puts it far away. The target of 0 is in the log; the fit values are not |
| 2 | An aborted exposure is logged as an error | Each of the 4 emergency stops logged "Control Surface operation failed" with a traceback | A remote capture that is stopped now raises "the exposure was aborted" (a result of fix 1), and `galileo/control_surface/registry.py` logs any exception as a failure |
| 3 | Opening or using the Solve screen can freeze the window | 3 to 12 s, growing later in the night. Not seen in the previous run | Not established |

### Resource use

| | Start | Hour 2 | Hour 4 | Hour 6 | End |
|---|---|---|---|---|---|
| Private memory (MB, hourly average) | 788 | 959 | 1,012 | 1,044 | 1,080 |
| Handles | 1,565 | 1,768 | 1,755 | 1,753 | 1,733 |
| GDI objects | 30 | 69 | 81 | 91 | 93 |
| Python threads | 17 | 37 | 36 | 35 | 30 |

Much the same as before. **Memory was still rising** by about 17 MB an hour over the last three hours, and **GDI objects rose** from 30 to 93. Handles and threads levelled off.

### Open observations

- **Guiding still often failed to settle:** 31 settles succeeded and 39 failed. Cause unknown, as before.
- **Devices connect on the UI thread:** each reconnect again froze the window about eight times for 2.6 to 3.7 s.
- **Stop does not stop guiding.** A guided session stopped by the user left PHD2 running.
- **Capture & Solve with the mount parked** logs "Plate-solve workflow failed" with a traceback when it tries to sync.
- Autofocus also failed three times with "HFR curve is inverted".
- Dome Sync on a roll-off roof, the VSX and VizieR errors, and the `psutil` warning are unchanged.

### Not covered

The same as the previous run.

---

## 2026-12-25: macOS soak

**Run:** 8 hours, 21:39 on 2026-12-25 to 05:40 on 2026-12-26
**Result:** no crashes and no hangs, and Galileo quit cleanly. **Imaging ran for only the first 1.7 hours** (565 frames): a fault in the test harness left a safety stop unacknowledged, so every later session was refused. The other 6.3 hours exercised screens, equipment connections and settings. This run is not an 8-hour imaging soak.

### Set-up

| Part | Used |
|---|---|
| Galileo | 0.9.13alpha from source (68bfe0f plus uncommitted work in the tree), Python 3.11, macOS, with a throw-away home folder and database |
| Plugins | All 13, built from current Galileo-Plugins source and installed from zips. WebConnect carried a test-only fix (see below) |
| INDI server | Started by the INDI Server plugin, simulators only (camera, guide camera, mount, filter wheel, focuser, rotator, roll-off roof, light panel, weather) |
| Guiding | PHD2 on the same computer, simulator camera and mount |
| Frames | 1280 x 1024, 16-bit; deleted about two minutes after saving. No screenshots |

### Sessions before the safety stop

| Session | Result | Frames | Minutes |
|---|---|---|---|
| LRGB M 81 | Error: autofocus failed | 80 | 46.3 |
| Short M 52 | Error: guide settle timed out, autofocus failed | 400 | 16.8 |
| Narrowband NGC 281 | Error: slew refused, mount still parked | 0 | 0.0 |
| Close roof, Park, Unpark under closed roof | Completed | 0 | |
| Unpark then slew | Error: slew refused, mount still parked (a deliberate probe) | 0 | 0.0 |
| Objects NGC 6946 | Completed | 32 | 12.8 |
| Stop during imaging | Error: slew refused, mount still parked | 0 | 0.0 |
| Skip test | Completed | 1 | 1.7 |
| Scheduled | Completed | 5 | 0.2 |
| Safety stop | Stopped | 47 | 8.6 |

### What ran for the whole 8 hours

Screen tour, theme switching, imaging and mount controls, focus and solve, equipment controls, Library screens, and 25 disconnect and reconnect cycles (camera and guider reconnected every time). WebConnect's web server served its home page when probed by hand.

### Defects found (both fixed after the run, not yet re-soaked)

- **Unpark Mount does not wait for the mount.** The INDI adapter's `unpark()` (`galileo/adapters/indi/mount.py`) sends the command and returns, so a following Slew To can be refused with "The mount is parked". This ended three sessions (one of them the probe). A block in between, such as Cool Camera, hides it only when that block takes a while. Alpaca was not tested.
- **WebConnect's web server does not start from a clean install.** `webconnect/supervisor.py` (Galileo-Plugins) imports `gevent` before adding the plugin's dependency folder to `sys.path`, in a process started with `-I`. It fails with `ModuleNotFoundError`. Adding the path first fixed it in the test copy.

### Open observations

- **Memory grew steadily:** 816 MB at 1.5 hours, 924 MB at 4 hours, 1,199 MB at 7.6 hours, peak 1,337 MB (resident). That is roughly 60 to 90 MB an hour, mostly with no imaging. Threads (about 97), file descriptors and child-process memory did not grow. The data does not show which action is responsible.
- **Changing theme freezes the window,** typically 5 to 7 s and up to 39 s. Times crept up from about 4.8 s to 6.6 s during the run, which fits widgets accumulating (some may be the harness's). Other pauses were under 5 s.
- **Installing plugins can freeze the window** while pip fetches dependencies: 31 s and 48 s in the short trial runs.
- **Autofocus failed with "HFR curve is inverted"** repeatedly, as in the previous run.
- **Guide Start timed out once** waiting for PHD2 to settle. Cause not established.
- **VSTarget's online lookups failed every time:** VSX 504, VizieR 404, AAVSO VSP 403. Not investigated.
- **The built plugin zips in Galileo-Plugins are older than the source** for allskycam, mobileconnect, nodeconnect, skyshot_solver, vstarget and webconnect.

### Harness faults that limited this run

- The weather rule it saved did not set `safety_related`, so Galileo rightly ignored it. The stop came only after the harness deleted the rule and the default wind rule applied to the reading still showing 40 km/h.
- It never acknowledged that stop. Galileo correctly refused 259 later session starts, and all 24 later scheduled sessions failed for the same reason.
- An earlier attempt hung in the harness's own stack dump (`faulthandler.dump_traceback_later`) and was restarted.

### Not covered

- Calibration blocks (flats, darks, meridian flip, binning, stacking, notification, warm-up): their session came after the safety stop.
- Stopping a session during imaging, and recovery after acknowledging a safety stop.
- The Guiding screen's buttons after the first pass (unavailable to the harness; cause not established).
- MobileConnect and NodeConnect connections, real hardware, and services needing an API key.

---

## 2026-12-25: whole-application soak

**Run:** 8 h 05 m, 02:31 to 10:36
**Result:** no crash and no hang, and Galileo exited cleanly. 30 sessions and 1,537 frames. **Twelve defects found; all addressed afterwards, 5 only in part.** The fixes have unit tests but the soak has not been re-run. An earlier attempt of 2 h 23 m the same night was abandoned because of two faults in the test harness.

### Set-up

| Part | Used |
|---|---|
| Galileo | 0.9.13alpha from source, Python 3.11, Windows 11, the real desktop window, engine hosted in the desktop |
| Configuration | A throw-away copy of a real one, holding only the INDI Test observatory and INDI Pier |
| INDI server | All simulators: camera, guide camera, mount, filter wheel, focuser, rotator, roll-off roof, light panel, weather |
| Guiding | PHD2 2.6.12 on the INDI server's computer |
| Images | **None stored.** Each captured frame was built as FITS in memory and discarded. Solver and Siril work files were temporary. No screenshots |

Differences from the real configuration: PHD2 was added as the Pier's guider, the weather simulator as the Observatory's safety device (stop at wind 30 kph or more), and the time of safe weather needed before acknowledging was 5 minutes instead of 15.

The harness ran five cycles. Each drove every screen and the window controls, the Imaging, Focus, Guiding and Solve screens, the remote-control operations over the engine's local channel, LRGB, short, narrowband, roof and plate-solve sessions, a scheduled session, a session stopped part-way, a weather abort, polar alignment, emergency stop, disconnect and reconnect, and Library ingest and auto-calibration on generated noise frames.

### Results

| | |
|---|---|
| Harness steps | 2,084, of which 1,988 passed |
| Sessions | 10 completed, 8 stopped on purpose (weather or Stop), 12 ended with errors (8 guiding, 4 flats and roof sync) |
| Manual, looped and remote live-stack captures | 5 of 5 each |
| Scheduled sessions started and finished | 4 of 4 |
| Safety stop: new session refused, then acknowledged | 4 of 4 |
| Polar alignment started, emergency stop, emergency park and roof close | 4 of 4 |
| Library ingest and session creation | 4 of 4 |

### Resource use

| | Start | Hour 2 | Hour 4 | Hour 6 | End |
|---|---|---|---|---|---|
| Private memory (MB, hourly average) | 792 | 967 | 1,018 | 1,073 | 1,096 |
| Handles | 1,564 | 1,740 | 1,763 | 1,757 | 1,751 |
| GDI objects | 30 | 66 | 72 | 81 | 97 |
| Python threads | 17 | 36 | 40 | 38 | 48 |

Handles level off after the first hour and threads go up and down. **Memory was still rising** by about 10 MB an hour at the end, and **GDI objects rose steadily**. Neither would matter in one night, but both deserve a longer run.

### Defects

Each was seen in the run; the cause given was checked against the source unless it says otherwise.

| # | Defect | Effect | Cause |
|---|---|---|---|
| 1 | **Fixed.** Aborting an exposure does not end the wait for it (INDI) | Stop took 95 to 103 s to end a session with 20 s exposures, four times out of four | `get_image_array` in `galileo/adapters/indi/camera.py` waits for a frame or an alert for exposure + 90 s; an abort gives neither |
| 2 | **Fixed with 1** (not yet re-run). A protective stop reports "NOT complete" | Seen at all four weather aborts, with "a session did not end" | Follows from 1: the session ends after about 100 s, and the stop allows 25 s |
| 3 | **Fixed.** A safety stop cannot be acknowledged remotely from a desktop Master | A paired phone or browser has no `safety.events` or `safety.acknowledge` | `galileo/engine/main.py` registers them only when the engine is not embedded |
| 4 | **Fixed.** Meridian Flip starts guiding in a session that was not guiding | An unguided session ran a 3-minute PHD2 calibration and left PHD2 guiding afterwards | `_do_MeridianFlipBlock` in `galileo/session_exec.py` restarts guiding whenever a guider is connected |
| 5 | **Improved.** Changing theme freezes the window for 18 to 19 s | 12 changes out of 12 | `_toggle_theme` restyles every screen on the UI thread |
| 6 | **Fixed.** Planning > What's Up Tonight > Rank Tonight freezes the window for 10 to 11 s | Five times out of five | Ranking runs on the UI thread (inferred from the freeze) |
| 7 | **Fixed.** Remote filter selection fails | `filter.select` raises `AttributeError` | `galileo/control_surface/catalogue.py` calls `move_to_filter` on the raw adapter, which has `move_to` |
| 8 | **Fixed.** Remote camera temperature fails | `camera.set_temperature` raises `AttributeError` | Same file: calls `set_target_temperature`; the adapter has `set_temperature` |
| 9 | **Fixed.** The remote Imaging screen gets no flat panel state | `coroutine 'IndiFlatPanelAdapter.get_status' was never awaited` | `imaging_controls` in the same file does not await it |
| 10 | **Fixed.** Flat Panel flats fail on a panel with no dust cover | `no 'CAP_PARK' property`, four times out of four | `galileo/calibration.py` always closes the cover |
| 11 | **Fixed.** The auto-calibration command always exits 1 | Fails after calibrating every frame | `runAutoCalibrationWorkflow` returns `status`; the command tests `success` |
| 12 | **Fixed.** A slew straight after Unpark Mount can be refused as "parked" | Seen once, in a trial run; the session skipped to its shutdown blocks | `unpark()` in `galileo/adapters/indi/mount.py` does not wait for the driver, unlike `park()` |

### Open observations

- **Guiding often failed to settle.** PHD2 reported 24 settles that succeeded and 40 that failed, with more than 3,000 lost-star events across the runs logged. Calibration did complete. The run on 2026-12-20 had no failed dithers in 80. Whether the simulator or something Galileo does loses the star is not known.
- **Two frames of about 1,500 never arrived** (timed out after 105 s and 150 s), as in the earlier run below. Cause unknown.
- **Devices connect on the UI thread:** each reconnect froze the window about eight times for 2.6 to 3.7 s.
- **Autofocus failed five times** with "HFR curve is inverted"; the simulator's focus curve is almost flat.
- **Roof sessions report Dome Sync as an error** on a roll-off roof, which has no azimuth.
- **The variable star services** (VSX, VizieR) failed during Photometry and Annotate with 504 and 404.
- A missing `psutil` package is still logged as a warning.

### Not covered

Real hardware, ASCOM Alpaca, more than one Pier, paired phones and pairing, Connect Link peers, replication and cloud sync, notification delivery, saving and exporting through file dialogs, plugin installation, mosaics, sky flats and the dark library assistant. The Imaging screen's Photometry button was disabled whenever the harness reached it. Library screens were opened and refreshed, but merge, mappings and duplicate removal were not run.

---

## 2026-12-20: overnight imaging soak

**Run:** 8 hours, 00:41 to 08:43 on 2026-12-20
**Result:** no crashes and no hangs. 13 sessions and 1,602 frames. The 8-hour run and its follow-ups found four defects, all fixed; a few observations are still open.

### Set-up

| Part | Used |
|---|---|
| Galileo | 0.9.13alpha from source, Python 3.11, Windows 11, with a fresh throw-away database |
| INDI server | `SPAO-Master.local:7624`, all simulators (camera, guide camera, mount, filter wheel, focuser, rotator, roll-off roof, light panel, weather) |
| Guiding | PHD2 2.6.12 on `SPAO-Master.local`, simulator camera and mount, calibrating at the start of every session |
| Frames | 4144 × 2822, 16-bit, saved on the Galileo computer and added to the Library |

Sessions rotated through four kinds: **LRGB** (80 × 30 s with dithers), **Short** (400 × 2 s), **Narrowband** (45 × 60 s with dithers) and **Objects** (four targets, opening the roof first). Each began with unpark, cooling, slew, guide start and autofocus. While a session ran, the harness moved between screens every five minutes and took screenshots every hour.

### Sessions

| # | Session | Result | Frames | Minutes |
|---|---|---|---|---|
| 1 | LRGB M 81 | Completed | 80 | 56.5 |
| 2 | Short M 52 | Completed | 400 | 34.4 |
| 3 | **Fixed.** Narrowband NGC 281 | Completed | 45 | 57.6 |
| 4 | **Fixed.** Objects IC 342 | Error: roof did not open | 0 | 3.8 |
| 5 | **Improved.** LRGB NGC 6946 | Completed | 80 | 55.6 |
| 6 | **Fixed.** Short M 101 | Error: one autofocus failed | 400 | 32.5 |
| 7 | **Fixed.** Narrowband M 81 | Completed | 45 | 58.1 |
| 8 | **Fixed.** Objects M 52 | Error: roof did not open | 0 | 4.4 |
| 9 | **Fixed.** LRGB NGC 281 | Completed | 80 | 55.7 |
| 10 | **Fixed.** Short IC 342 | Completed | 400 | 33.2 |
| 11 | **Fixed.** Narrowband NGC 6946 | Error: one autofocus failed | 45 | 57.7 |
| 12 | **Fixed.** Objects M 101 | Error: autofocus and roof | 0 | 3.7 |
| 13 | LRGB M 81 | Stopped cleanly at the 8-hour mark | 27 | 23.4 |

Guide Start waited for PHD2 every time (the first, with calibration, took 3 min 43 s), none of the 80 dither blocks failed, and no guide star was lost.

### Resource use

| | Start | End |
|---|---|---|
| Private memory (hourly average) | 848 MB | 947 MB (peak 986 MB) |
| Resident memory | 502 MB | 597 MB |
| Handles | 1,561 | about 1,590 |
| Threads | 40 to 43 throughout | |
| GDI objects | 33 throughout | |
| Temporary files left behind | 0 | |

Memory rose by about 100 MB over the night, roughly 12 MB an hour. Handles, threads and temporary files did not grow. Eight hours is not enough to say whether the memory levels off, so it is worth a longer run.

The window occasionally stopped responding for more than a second. The longest pause was 1.9 s. It was most frequent on **Planning > Sessions** (10 of 60 samples), which is also where the harness builds each new session, so some of that is the harness's own work. Elsewhere it was 5 of 122 samples on Imaging and 3 or fewer of about 60 on the other screens.

### Defects found and fixed

The first two came from the 8-hour run and an earlier short one. The last two came from the follow-up runs, once the roof could move.

**A session could image unguided.** Guide Start gave up after 60 s and treated that as success, while PHD2 was still calibrating. It now waits through calibration and fails the block if guiding does not settle. Stop and Skip interrupt the wait. Found by an earlier, shorter run; this 8-hour run was made with the fix.

**An INDI roll-off roof could not be opened or closed.** The roof driver moves the roof by parking and has no shutter property, so every Objects session failed at Dome Open. The same applied to Dome Close, the watchdog and the safety stop. Open now unparks and Close parks, and the roof reads Closed only after it has stopped moving.

**A session stopped its own mount park, so the roof stayed open.** INDI takes a park request made while the mount is already parking to mean *abort*. Dome Close parks every mount under the roof before closing, straight after the session's Park Mount, so the second request stopped the first. Dome Close then waited 3 minutes and left the roof open. Galileo no longer repeats a park that is under way.

**A mount read as parked as soon as parking began.** INDI turns the park switch on at the start of the move. The roof could therefore have closed on a telescope that was still moving. A mount now counts as parked only when parking has finished.

### Follow-up runs on the roof

All used Objects sessions, with fewer frames than the 8-hour run.

| Run | What happened |
|---|---|
| 1 | The Galileo process ended 3.5 minutes in, during guide calibration, with exit code 127. See below. |
| 2 | Roof opened and 53 frames were captured. Dome Close failed because of the park defect. Galileo then exited cleanly. |
| 3 | After the fixes: Dome Open, imaging, Park Mount and Dome Close all worked, and the roof closed 25 s after the park command. The session ended with PHD2 dither errors and one frame timeout. |

### Open observations

- **Worker processes outlive a killed Galileo.** The harness force-ended the 8-hour run (the one-time About box held up its quit), and four of Galileo's image-processing workers were still running more than four hours later. A crash would probably leave them too. A normal quit was checked separately in follow-up runs 2 and 3 and exited cleanly.
- **One unexplained process exit** (follow-up run 1). It left no traceback, crash dump or Windows error report, so it may have been ended from outside rather than crashed. The same run, repeated twice, did not do it again.
- **Frame download timed out twice** in the follow-ups ("Timed out after 110s"), both on the second exposure after a slew, and not once in the 1,602 frames of the 8-hour run. The full test suite was running on the same computer both times. The cause is not known.
- **Restarting Galileo during a guide calibration** leaves PHD2 calibrating. The next session's Guide Start is refused ("guide is in progress") and the session images unguided. Stopping PHD2 clears it.
- **PHD2 dithers failed in follow-up run 3** (settle timeout and "Dither error") while its simulator was losing the guide star. All 80 dithers in the 8-hour run succeeded.
- **Autofocus failed 3 times in 22** with "HFR curve is inverted". The simulator's focus curve is almost flat (HFR 1.67 to 1.83), so this may not happen with real optics. The focuser returned to its starting position each time and the session carried on.
- **Indented blocks in the session editor** show clipped text ("Imag", "Dithe") to the left of the block inside a FOR Object loop. Cosmetic.
- **Guiding calibration fills the corner with notifications**, one per calibration step, covering the Histogram, Portrait and Fit buttons on Imaging while they show.
- **A missing `psutil` package** is logged as a warning. It did not affect the run.

### Not covered

- Real hardware: everything was simulated.
- A meridian flip, notifications, sync and any service needing an API key.
- Running unattended longer than 8 hours.

### Screenshots

In [`assets/screenshots/soak/`](../assets/screenshots/soak/), named by time into the run: Imaging, Guiding, Planning > Sessions, Dashboard, Focus, Equipment and Library, once an hour. The hourly Imaging shots fell during guide calibration, so none of them shows a captured frame; [`imaging-frame-arriving.png`](../assets/screenshots/soak/imaging-frame-arriving.png), from a follow-up run, does.
