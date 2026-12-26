# Soak test, 2026-12-25 (macOS)

**Run:** 8 hours, 21:39 on 2026-12-25 to 05:40 on 2026-12-26
**Result:** no crashes and no hangs, and Galileo quit cleanly. **Imaging ran for only the first 1.7 hours** (565 frames): a fault in the test harness left a safety stop unacknowledged, so every later session was refused. The other 6.3 hours exercised screens, equipment connections and settings. This run is not an 8-hour imaging soak.

## Set-up

| Part | Used |
|---|---|
| Galileo | 0.9.13alpha from source (68bfe0f plus uncommitted work in the tree), Python 3.11, macOS, with a throw-away home folder and database |
| Plugins | All 13, built from current Galileo-Plugins source and installed from zips. WebConnect carried a test-only fix (see below) |
| INDI server | Started by the INDI Server plugin, simulators only (camera, guide camera, mount, filter wheel, focuser, rotator, roll-off roof, light panel, weather) |
| Guiding | PHD2 on the same computer, simulator camera and mount |
| Frames | 1280 x 1024, 16-bit; deleted about two minutes after saving. No screenshots |

## Sessions before the safety stop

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

## What ran for the whole 8 hours

Screen tour, theme switching, imaging and mount controls, focus and solve, equipment controls, Library screens, and 25 disconnect and reconnect cycles (camera and guider reconnected every time). WebConnect's web server served its home page when probed by hand.

## Defects found (both fixed after the run, not yet re-soaked)

- **Unpark Mount does not wait for the mount.** The INDI adapter's `unpark()` (`galileo/adapters/indi/mount.py`) sends the command and returns, so a following Slew To can be refused with "The mount is parked". This ended three sessions (one of them the probe). A block in between, such as Cool Camera, hides it only when that block takes a while. Alpaca was not tested.
- **WebConnect's web server does not start from a clean install.** `webconnect/supervisor.py` (Galileo-Plugins) imports `gevent` before adding the plugin's dependency folder to `sys.path`, in a process started with `-I`. It fails with `ModuleNotFoundError`. Adding the path first fixed it in the test copy.

## Open observations

- **Memory grew steadily:** 816 MB at 1.5 hours, 924 MB at 4 hours, 1,199 MB at 7.6 hours, peak 1,337 MB (resident). That is roughly 60 to 90 MB an hour, mostly with no imaging. Threads (about 97), file descriptors and child-process memory did not grow. The data does not show which action is responsible.
- **Changing theme freezes the window,** typically 5 to 7 s and up to 39 s. Times crept up from about 4.8 s to 6.6 s during the run, which fits widgets accumulating (some may be the harness's). Other pauses were under 5 s.
- **Installing plugins can freeze the window** while pip fetches dependencies: 31 s and 48 s in the short trial runs.
- **Autofocus failed with "HFR curve is inverted"** repeatedly, as in the previous run.
- **Guide Start timed out once** waiting for PHD2 to settle. Cause not established.
- **VSTarget's online lookups failed every time:** VSX 504, VizieR 404, AAVSO VSP 403. Not investigated.
- **The built plugin zips in Galileo-Plugins are older than the source** for allskycam, mobileconnect, nodeconnect, skyshot_solver, vstarget and webconnect.

## Harness faults that limited this run

- The weather rule it saved did not set `safety_related`, so Galileo rightly ignored it. The stop came only after the harness deleted the rule and the default wind rule applied to the reading still showing 40 km/h.
- It never acknowledged that stop. Galileo correctly refused 259 later session starts, and all 24 later scheduled sessions failed for the same reason.
- An earlier attempt hung in the harness's own stack dump (`faulthandler.dump_traceback_later`) and was restarted.

## Not covered

- Calibration blocks (flats, darks, meridian flip, binning, stacking, notification, warm-up): their session came after the safety stop.
- Stopping a session during imaging, and recovery after acknowledging a safety stop.
- The Guiding screen's buttons after the first pass (unavailable to the harness; cause not established).
- MobileConnect and NodeConnect connections, real hardware, and services needing an API key.

---

# Overnight imaging soak test

**Run:** 8 hours, 00:41 to 08:43 on 2026-12-20
**Result:** no crashes and no hangs. 13 sessions and 1,602 frames. The 8-hour run and its follow-ups found four defects, all fixed; a few observations are still open.

## Set-up

| Part | Used |
|---|---|
| Galileo | 0.9.13alpha from source, Python 3.11, Windows 11, with a fresh throw-away database |
| INDI server | `SPAO-Master.local:7624`, all simulators (camera, guide camera, mount, filter wheel, focuser, rotator, roll-off roof, light panel, weather) |
| Guiding | PHD2 2.6.12 on `SPAO-Master.local`, simulator camera and mount, calibrating at the start of every session |
| Frames | 4144 × 2822, 16-bit, saved on the Galileo computer and added to the Library |

Sessions rotated through four kinds: **LRGB** (80 × 30 s with dithers), **Short** (400 × 2 s), **Narrowband** (45 × 60 s with dithers) and **Objects** (four targets, opening the roof first). Each began with unpark, cooling, slew, guide start and autofocus. While a session ran, the harness moved between screens every five minutes and took screenshots every hour.

## Sessions

| # | Session | Result | Frames | Minutes |
|---|---|---|---|---|
| 1 | LRGB M 81 | Completed | 80 | 56.5 |
| 2 | Short M 52 | Completed | 400 | 34.4 |
| 3 | Narrowband NGC 281 | Completed | 45 | 57.6 |
| 4 | Objects IC 342 | Error: roof did not open | 0 | 3.8 |
| 5 | LRGB NGC 6946 | Completed | 80 | 55.6 |
| 6 | Short M 101 | Error: one autofocus failed | 400 | 32.5 |
| 7 | Narrowband M 81 | Completed | 45 | 58.1 |
| 8 | Objects M 52 | Error: roof did not open | 0 | 4.4 |
| 9 | LRGB NGC 281 | Completed | 80 | 55.7 |
| 10 | Short IC 342 | Completed | 400 | 33.2 |
| 11 | Narrowband NGC 6946 | Error: one autofocus failed | 45 | 57.7 |
| 12 | Objects M 101 | Error: autofocus and roof | 0 | 3.7 |
| 13 | LRGB M 81 | Stopped cleanly at the 8-hour mark | 27 | 23.4 |

Guide Start waited for PHD2 every time (the first, with calibration, took 3 min 43 s), none of the 80 dither blocks failed, and no guide star was lost.

## Resource use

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

## Defects found and fixed

The first two came from the 8-hour run and an earlier short one. The last two came from the follow-up runs, once the roof could move.

**A session could image unguided.** Guide Start gave up after 60 s and treated that as success, while PHD2 was still calibrating. It now waits through calibration and fails the block if guiding does not settle. Stop and Skip interrupt the wait. Found by an earlier, shorter run; this 8-hour run was made with the fix.

**An INDI roll-off roof could not be opened or closed.** The roof driver moves the roof by parking and has no shutter property, so every Objects session failed at Dome Open. The same applied to Dome Close, the watchdog and the safety stop. Open now unparks and Close parks, and the roof reads Closed only after it has stopped moving.

**A session stopped its own mount park, so the roof stayed open.** INDI takes a park request made while the mount is already parking to mean *abort*. Dome Close parks every mount under the roof before closing, straight after the session's Park Mount, so the second request stopped the first. Dome Close then waited 3 minutes and left the roof open. Galileo no longer repeats a park that is under way.

**A mount read as parked as soon as parking began.** INDI turns the park switch on at the start of the move. The roof could therefore have closed on a telescope that was still moving. A mount now counts as parked only when parking has finished.

## Follow-up runs on the roof

All used Objects sessions, with fewer frames than the 8-hour run.

| Run | What happened |
|---|---|
| 1 | The Galileo process ended 3.5 minutes in, during guide calibration, with exit code 127. See below. |
| 2 | Roof opened and 53 frames were captured. Dome Close failed because of the park defect. Galileo then exited cleanly. |
| 3 | After the fixes: Dome Open, imaging, Park Mount and Dome Close all worked, and the roof closed 25 s after the park command. The session ended with PHD2 dither errors and one frame timeout. |

## Open observations

- **Worker processes outlive a killed Galileo.** The harness force-ended the 8-hour run (the one-time About box held up its quit), and four of Galileo's image-processing workers were still running more than four hours later. A crash would probably leave them too. A normal quit was checked separately in follow-up runs 2 and 3 and exited cleanly.
- **One unexplained process exit** (follow-up run 1). It left no traceback, crash dump or Windows error report, so it may have been ended from outside rather than crashed. The same run, repeated twice, did not do it again.
- **Frame download timed out twice** in the follow-ups ("Timed out after 110s"), both on the second exposure after a slew, and not once in the 1,602 frames of the 8-hour run. The full test suite was running on the same computer both times. The cause is not known.
- **Restarting Galileo during a guide calibration** leaves PHD2 calibrating. The next session's Guide Start is refused ("guide is in progress") and the session images unguided. Stopping PHD2 clears it.
- **PHD2 dithers failed in follow-up run 3** (settle timeout and "Dither error") while its simulator was losing the guide star. All 80 dithers in the 8-hour run succeeded.
- **Autofocus failed 3 times in 22** with "HFR curve is inverted". The simulator's focus curve is almost flat (HFR 1.67 to 1.83), so this may not happen with real optics. The focuser returned to its starting position each time and the session carried on.
- **Indented blocks in the session editor** show clipped text ("Imag", "Dithe") to the left of the block inside a FOR Object loop. Cosmetic.
- **Guiding calibration fills the corner with notifications**, one per calibration step, covering the Histogram, Portrait and Fit buttons on Imaging while they show.
- **A missing `psutil` package** is logged as a warning. It did not affect the run.

## Not covered

- Real hardware: everything was simulated.
- A meridian flip, notifications, sync and any service needing an API key.
- Running unattended longer than 8 hours.

## Screenshots

In [`assets/screenshots/soak/`](../assets/screenshots/soak/), named by time into the run: Imaging, Guiding, Planning > Sessions, Dashboard, Focus, Equipment and Library, once an hour. The hourly Imaging shots fell during guide calibration, so none of them shows a captured frame; [`imaging-frame-arriving.png`](../assets/screenshots/soak/imaging-frame-arriving.png), from a follow-up run, does.
