# Live photometry on the Imaging screen — plan

Status: **built** (not yet tried on a real sky). Requirements: `VST-AN-130` to `VST-AN-150` in [SRS.md](SRS.md).

## What it does

While frames of a variable star are being taken, a dockable VSTarget pane shows the star's magnitude for the latest frame and a light curve of the night so far. These are quick-look values, for deciding whether to carry on, change the exposure or look closer. Reports to AAVSO still come from the analysis screen.

## Why VSTarget and not Siril

Siril's `psf` measures one selected star, and its `light_curve` works on a whole sequence. VSTarget already measures apertures, fetches AAVSO comparison stars and solves the differential magnitude on an image in memory. Live photometry then works with or without Siril.

## Design

| Step | What happens |
|---|---|
| Frame arrives | The plugin gets the raw frame and its exposure, filter, binning, time and Pier, and queues it. Only the newest waiting frame is kept, so it never falls behind or delays an exposure. |
| Target | The Imaging screen's current object, or a name typed in the pane, looked up as the analysis screen does. |
| Calibrate | Matching master dark and flat from core's `galileo.dark_master`. Colour frames keep the green pixels only, reported as `TG`. |
| Locate | The first frame is solved with the plugin's chosen solver (`VST-AN-120`). Later frames follow the measured star drift. It solves again after a lost match, a large jump, a meridian flip or a change of target. |
| Compare | AAVSO VSP stars fetched once per target and filter, and kept for the night. |
| Measure | `AperturePhotometryEngine`, with the aperture set from the frame's star size. |
| Show | Magnitude, uncertainty, mid-exposure time, check star, warnings and the light curve. CSV export. Nothing is written to the database. |

## Work

1. **Core: announce every frame.** `FrameCapturedEvent` is published only for frames taken by a session, not by the Imaging screen's own capture buttons. Add a separate event published for both, so existing listeners (the Imaging screen, Control Surface and connection plugins) behave as before. Needs a core requirement, test and changelog entry.
2. **Engine: make the numbers trustworthy.** Sky from the median of the annulus rather than its sum, so a neighbouring star does not bias it. Uncertainty from sky noise, gain and the target's counts, combined with the comparison scatter. Refuse fewer than two comparison stars. Saturation detection. This also changes the analysis screen's results, so check it against synthetic stars of known brightness first.
3. **Live pipeline** without Qt: the steps above from frame to reading.
4. **Pane:** readout, light curve, warnings, export, inline help, wiki.
5. **Release:** rebuild the plugin zip.

Step 2 is worth doing even if the live view is not.

## Tests

Synthetic star fields with known magnitudes, dithered and drifting: accuracy against the truth; a saturated target; too few comparison stars; a lost field and recovery; a slow solver with frames still arriving. Comparison-star and position lookups are faked. Then one night on a known star, compared with the analysis screen.

## Decisions, with the default proposed

| Question | Default |
|---|---|
| Keep readings between runs of Galileo? | No; export to CSV. |
| Saturation limit | A peak above 90 % of the camera's full scale. |
| Frames taken by a session as well as by hand? | Both. |
| Headless engine and mobile apps? | Not in this version. |

## Unknowns

- Time per frame has not been measured, including on a Raspberry Pi.
- The first frame needs a plate solve and, for the comparison stars, an internet connection.
