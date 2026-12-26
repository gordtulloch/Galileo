<!-- order: 40 -->
# Focus

The Focus screen finds best focus. It takes a series of short exposures while moving the focuser in equal steps, measures how large the stars are in each (their **HFR**, half-flux radius — smaller is sharper), fits a V-shaped curve through the results, and moves the focuser to the bottom of the V.

The screen *shows* a run; it does not own one. A run started by a sequence's autofocus trigger or block appears here too, in exactly the same way, and the last run's picture and curve stay on screen until the next run starts or you press **Clear**.

**Left:** the focuser and camera settings and the buttons that start things. **Right:** the frame being measured, its star statistics, and the V-curve. **Bottom:** the log.

Before you start: connect a focuser (Equipment › Focuser) and a camera, and put the telescope on a star field that is roughly in focus — the sweep is centred on wherever the focuser is now.

## Status

A one-line summary of what the screen is doing: idle, which exposure of the sweep is being taken, or the result of the last run.

## Focuser

The settings for an automatic focus run, and the live focuser readout. Changes to Step size, Points, Backlash, Exp and Binning are remembered and used by sequences too.

## Focuser device

The focuser this screen drives: the one associated with the **Optics** selected in the top bar (set on Equipment › Optics). If that tube has none associated, the Pier's first connected focuser is used. Shows its name and whether it is connected.

## Focuser position

The focuser's current position, in steps, read live from the device.

## Focuser temp.

The focuser's temperature sensor, in °C — useful for noticing that the night has cooled enough to need refocusing. Shows — if the focuser has no sensor.

## Step size

How many focuser steps to move between one exposure and the next. Choose it so that the sweep reaches clearly out of focus on both sides of best focus: too small and the V-curve never gets steep enough to fit; too large and too few points land near the bottom.

## Points

The number of exposures taken across the sweep, centred on the current position (3 to 41). More points give a more reliable fit but take longer. The total travel is roughly Step size × (Points − 1).

## Backlash

Mechanical slack in the focuser's gears. Galileo always arrives at a position moving outward: it goes this many steps below the target, then out to it. Set it to at least the number of steps it takes for the image to start changing after reversing direction. At 0, autofocus and filter offsets use twice the **Step size**, and manual moves go straight to the position.

## Auto Focus

Starts a run with the settings shown: the focuser moves to the start of the sweep, takes an exposure at each point, fits the curve and moves to the best position. Each exposure waits until the focuser has stopped and the settle time (Options › Focus) has passed. The sweep is shifted if needed to stay inside the focuser's travel; if the travel is too short for it, nothing moves and the reason is given. If no sensible minimum can be found (for example, clouds or no stars), or anything goes wrong during the run, the focuser returns to where it began and the reason is logged.

## Focuser stop

Stops the run that was started from this screen, halting the focuser if it is moving, and then returns it to the position it had when the run began. An INDI focuser whose driver has no abort command finishes its current move first.

## Filter Offsets

Opens the filter-offset tool. Different filters bring light to focus at slightly different positions. Here you measure each filter's best focus relative to a **Primary** filter once; afterwards, when a sequence changes filter, Galileo shifts the focuser by that filter's offset instead of running a full autofocus. An offset is the filter's best position minus the Primary's, and all of them are recalculated when you measure a filter or choose another Primary. Nothing moves for a filter that has not been measured. If offsets saved by an earlier version could not be recalculated, this tool lists them for you to measure again.

## Camera

The camera used for the focus exposures: the one chosen in the top bar's **Camera** selector, shown by its device name and whether it is connected. To use a different one, change the Optics / Camera selectors at the top of the window.

## Binning

The camera binning (the same on both axes, 1 to 4) for the focus exposures: autofocus, **Capture** and **Loop**. 1 is unbinned. Binning 2 or more gives brighter stars and quicker downloads, which helps with faint fields or long focal lengths. HFR and FWHM are measured in binned pixels, so compare readings only at the same binning. It is saved for the Pier, and used by autofocus started from a session. A camera that refuses the value exposes with its current binning.

## Gain

The camera gain used for the focus exposures. It starts at the camera's **Default gain** from Equipment › Camera whenever you choose a camera or Pier, and you can change it here; the change applies to this screen's exposures only and is not saved back to the camera. **—** leaves the camera's own setting alone.

## Offset

The camera offset used for the focus exposures. It starts at the camera's **Default offset** from Equipment › Camera and behaves like **Gain**.

## Subtract dark

Subtracts the Library's dark master from the frame shown here, when one exists for this camera and optics at the same exposure and binning. It applies to frames taken after you tick it, and the status line says which master was used or why none was. This box only changes the picture: the star measurements (HFR) subtract a matching dark master whenever there is one, ticked or not.

## Exp

The exposure time of each frame in the sweep. Choose it long enough to show plenty of stars well above the noise but short enough that bright stars do not saturate — a saturated star's measured size stops changing with focus.

## Manual Focus

Tools for focusing by hand, watching the HFR number change, without running a full automatic sweep.

## Manual Focus position

The focuser position to move to, in steps. Type a value and press **Move**.

## Manual Focus move

Moves the focuser to the position in the box beside it. The status line shows **Moving** until the focuser has stopped; Move, Capture and Auto Focus are unavailable meanwhile.

## Set Emergency

Remembers the focuser's current position as its **emergency focus** — a known-good position to come back to if you are ever wildly out of focus (a filter or camera change, a bumped focuser, a failed autofocus). Set it when focus is good. Applies to the primary focuser. Needs a connected focuser whose settings have been saved on Equipment > Focuser; the position is kept with those settings and survives a restart.

## Go to Emergency

Moves the focuser back to the saved emergency focus position, the same way **Move** does. Greyed out until one has been set, and while an autofocus run is in progress.

## Emergency position

The saved emergency focus position, or — if none has been set for this focuser.

## Capture

Takes one exposure (using **Exp**) and measures the stars in it, updating the picture and the statistics line.

## Loop

Takes exposures one after another, updating the picture and HFR each time, so you can adjust focus (with the Move box, or the focuser's hand controller) and watch the number fall. Press **Stop** beside it to end the loop.

## Manual Focus stop

Ends the exposure loop started with **Loop**. It is greyed out when no loop is running.

## Frame

The last frame measured, stretched so faint stars show. Stars used for measurement are those the software detected; this is a preview only and is not saved to the image library.

## V-Curve

A graph of star size against focuser position. Blue points are the measured HFR at each position; the orange line is the fitted V-curve; the green marker is the best-focus position the fit found. A clean, symmetric V with the green marker at the bottom means a trustworthy result. A flat or ragged curve means the sweep range, exposure or seeing needs adjusting. If the lowest point of the fitted curve lies outside the positions sampled (best focus is further off than the sweep reached, or the curve is nearly flat), the run fails and the focuser returns to where it started: move it towards the side the message names, or widen the step size. A frame whose stars cannot be measured has no HFR, so it gets no dot and takes no part in the fit. A reading with very few stars and a low HFR is also left out of the fit, though its dot is still drawn, and the log says which; if too few readings remain the run fails, and a longer exposure or smaller step size usually cures it.

## Statistics

The number of stars detected, their HFR and the equivalent FWHM (2 × HFR) for the frame on screen. HFR and FWHM are in pixels. **--** means the frame has no value, and the status line says why (no stars, or too few usable ones).

The HFR is the radius holding half of a star's light, taken as the median of up to 60 of the best stars. Stars that are saturated (at the camera's own maximum), cut off by the edge, overlapping or elongated are not used, hot pixels are removed, and a matching dark master from the Library is subtracted. At least 3 usable stars are needed. A colour camera is measured by combining each 2×2 colour cell into one pixel, so its values are comparable with a mono camera's; with stars only about two pixels wide they read high.

## Clear

Forgets the last run's picture, statistics and curve, returning the screen to idle.

## Exposure progress

Shows how far through the current exposure the camera is, as elapsed / total seconds. It fills during each autofocus sample and each manual Capture or Loop exposure, and holds full while the frame downloads and is measured. Empty (—) when no exposure is running.

## Portrait / Landscape

On the row with **Fit**. Switches the screen to the other arrangement; the button names the one you will get. By default the screen follows the shape of the frame: a portrait frame (taller than it is wide) gets a full-height column, about a third of the screen wide, with everything else beside it. Switching back to the frame's own shape resumes following it.
