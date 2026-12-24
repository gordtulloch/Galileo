# Task: make polar alignment accurate near the pole

Polar alignment (`PLT-080`, `CSURF-145`: `galileo/polaralign.py`, `galileo/engine/polar.py`, `galileo/control_surface/polar.py`, the Solve screen) seems to get less accurate the closer the mount gets to aligned. Fix that in three phases. After each phase run the checks, summarise, and stop for review. Do not commit or push unless asked. Follow `CLAUDE.md` for documentation.

## Why it happens

The error is measured once, from three solves. Every live reading after that is that measurement moved by the knob turns seen since. **The measurement's own error is therefore carried into every live reading.** The user turns the knobs until the screen reads zero, and what is left is the measurement error, which the screen cannot show.

Figures below come from a simulation using the functions in `polaralign.py` (latitude 50°, several pointings). The real solve noise of a given rig is unknown; 20″ per solve stands for a poor night or some flexure, 5″ for a good one.

| Finding | Effect |
|---|---|
| Three points, 30° apart: solve noise is magnified about 9 times | 5″ → 0.8′ axis error; 20″ → 3.2′; 60″ → 9′ |
| Adjusting until the display reads zero | True error left is about the figures above |
| Figures are shown to 0.1°, and an axis is ticked up to 0.15° | "Aligned" at up to 9′ per axis |
| Anything that is not rotation about the RA axis (Dec moving, flexure) | 30″ on the middle point gives 3.7′. Three points leave no residual, so it cannot be detected |
| Aberration and nutation are ignored (only precession is applied) | About 22″ per solve; 12″ on the axis in the case tried |

Better geometry helps (20″ noise, RMS axis error):

| Positions, span, frames at each | Error |
|---|---|
| 3, 60°, 1 (today) | 3.2′ |
| 4, 60°, 3 | 1.7′ |
| 4, 90°, 1 | 1.3′ |
| 4, 90°, 3 | 0.75′ |

**Leave alone:** the knob model (`knob_adjustment`, `axis_after_adjustment`). With no noise it converges to zero error, including with the tripod tilted 1°. Using each frame's rotation angle in the fit is not worth it: it gives no gain at a wide span.

## Phase 1: show small errors properly

- Distances as text: 1° and over `1.2°`; from 1′ `12.4′`; below that `45″`. Never `60.0′` or `60″` from rounding. Use it in `AxisGuide.amount`.
- A **target accuracy** setting on the Solve screen's Polar Alignment tab, saved through the common settings store (database, no JSON). Default 60″, range 30″ to 600″.
- An axis is `done` when its distance is at most target ÷ √2, so two ticks always mean the total is within target. A guide that is not done always has a `direction`.
- `aligned` is true only for a measured total within target, never for a live estimate alone (see Phase 3).
- Replace `ALIGNED_DEG` and update the `PLT-080` tests and requirement text.

## Phase 2: a better measurement, with an uncertainty

- Measure **4 positions** over the widest span up to **90°** that does not cross the meridian or take the camera too low to solve. Fall back to narrower spans and say which was used and why. `step_deg` stays as an argument.
- Take **3 frames at each position** and average their horizon vectors, allowing for the time of each. A failed frame is dropped; a position needs at least one.
- Estimate the noise per solve from the scatter within positions and from the residual of the 4-point fit, take the larger, with a floor of 2″. Propagate it through the fit to `uncertainty_arcsec`.
- A residual well above the scatter means something other than the RA axis moved. Say so, and do not report the run as within target.
- Convert solved positions to apparent place (precession, nutation, annual aberration; `astropy` is already a dependency) and use matching apparent sidereal time, in both directions (`target_geometry` too).
- Tests: simulated noise gives an uncertainty consistent with the actual spread; a shifted middle point is detected.

## Phase 3: Verify, and the client contract

Verify is a fresh measurement during a run, which is the only way to remove the first measurement's error.

- It runs the Phase 2 measurement again, sweeping back from where the mount is, after checking the meridian again. The result replaces the axis, the anchor and the uncertainty. Adjusting then continues.
- It is **recommended** when the live total is within the larger of target and uncertainty, and the current axis has not been verified.
- `aligned` becomes true when a fresh measurement (first or Verify) has a total within target. It stays true while later frames show the knobs untouched (field within max(3 × noise, 10″) of where tracking alone would put it) and turns false once they move.

Add to `polar.state`, removing and renaming nothing. Include them in the blank state.

| Field | Meaning |
|---|---|
| `error.guides[].amount` | Distance as text, ready to show |
| `error.guides[].within_error` | Distance below the uncertainty; false if unknown |
| `error.uncertainty_arcsec` | Or null |
| `target_arcsec` | The target in force for this run |
| `verify` | `recommended`, `reason`, `total_arcsec`, `measured_at` (the last two: latest measurement, first or Verify, else null) |
| `measuring_for` | `"start"` or `"verify"` |

- No new `phase` value: Verify publishes `"measuring"`.
- Old apps show `message`, so while Verify is recommended the engine adds to **every** published message: stop, then start polar alignment again. Set it at publish time, because each workflow log line replaces the message.
- `polar.start` takes an optional `target_arcsec`, defaulting to the saved setting.
- `polar.verify`: same class and lease as `polar.stop`; available only while a run is adjusting, with a reason otherwise (including a Verify already pending).
- A Verify button on the Solve screen's Polar Alignment tab.
- Update `CSURF-145` (SRS, SDD, RTM), its tests, the module docstring, help, wiki and changelog.

Apps already installed work out arrow distances from `arcsec` themselves, so they show small errors as `0.0°` until updated. Their totals and written advice are correct.
