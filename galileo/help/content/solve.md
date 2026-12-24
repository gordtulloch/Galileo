<!-- order: 60 -->
# Solve

Plate solving works out exactly where an image is pointing by matching the stars in it against a catalog. Galileo uses it to find out where the telescope really is, to correct the mount's pointing (**Sync**), to put a target dead-centre (**Slew to Target**), and to polar-align the mount.

**Left:** the solve controls, what to do with the answer, and the coordinates. **Right:** the frame, then two tabs — *Solution Results* (every solve) and *Polar Alignment* — and the log.

Before you start: connect a camera and a mount, pick the Optics and Camera in the top bar, and make sure ASTAP is installed (Options › Solve).

## Solver Control

Starts and stops a solve.

## Capture & Solve

Takes an exposure with the selected camera, solves it, and then performs the Solver Action chosen below. The exposure length is set in *Plate Solve Capture Options*.

## Load & Slew

Solves an existing image, then slews the mount to where that image points. Pressing the button offers two sources:

- **From the Library…** lists the Library's light frames, newest first (up to 500). Click a column header to sort by it, and again to reverse the order (sorting reorders the frames listed; use the search to reach older ones). The selected frame is shown in inverse colours. Type in the search box to narrow them by object, file name, filter, telescope or date, then pick one and press **Load & Slew** (or double-click it). A frame held on the Master is fetched back first; **Stop** cancels that too.
- **From disk…** opens a file chooser for any FITS file.

Useful for returning to a previous night's framing. Once the slew finishes, that position becomes the Pier's current object (named from the file's `OBJECT` card, or its coordinates if it has none), so later solves and captures aim at it rather than at the previously selected object.

## Stop

Stops the solve or the repeating slew-and-solve loop in progress.

## Busy

A moving bar that shows a solve is running.

## Exposure Progress

Shown under the buttons while the camera is exposing for a solve (including each exposure of a polar-alignment run): a bar filling over the exposure time with the seconds elapsed, then "downloading…" while the frame is read from the camera. Hidden otherwise.

## Solver Action

What to do once an image has been solved.

## Sync

Tells the mount where it is really pointing, correcting its pointing model. Use this to align the mount to the sky.

## Slew to Target

Slews to the target, then solves, syncs and slews again until the pointing is within the Accuracy set. The target is the Pier's current object (picked in the Star Atlas or Planning); with none, it is wherever the mount was pointing when Capture & Solve began.

## Nothing

Only solves. The mount is not touched.

## Target

What Slew to Target will aim at: the current object's name, or where the mount points when the run starts.

## Auto-Centre

Captures, solves and slews back onto the Pier's current object straight away, then repeats every **Auto-Centre Cadence**, to correct drift while you watch or leave it running. Each pass always uses **Slew to Target**, whichever Solver Action is chosen, so it needs a current object (pick one in the Star Atlas), a connected camera and mount, and a working solver. A pass is skipped, and logged, if the previous one is still running or the equipment is missing. It uses the camera and mount, so a pass is skipped, and logged, while a session is running or the Imaging screen is capturing on that Pier. While **guiding** is running the option is disabled and unticked, since slewing and exposing would wreck the guide; tick it again once guiding has stopped. **Stop**, or switching to another Pier, turns it off.

## Auto-Centre Cadence

Minutes between Auto-Centre passes, from 1 to 720. The default is 2. Changing it while Auto-Centre is on restarts the countdown.

## Telescope Coordinates (JNow)

Where the mount says it is pointing, in the coordinate system of the date ("JNow").

## Telescope RA
<!-- keys: telescope-coordinates-jnow-ra -->
The mount's current right ascension.

## Telescope DE
<!-- keys: telescope-coordinates-jnow-de -->
The mount's current declination.

## Accuracy

How close, in arcseconds, a solution must be to the target for **Slew to Target** to stop repeating. 30″ is fine for most framing; use a smaller number for a small field of view. The error plot's ring shows this size.

## Settle

How long to wait after a slew, in milliseconds, before taking the next frame, so vibrations die away. Polar alignment also waits for the mount to report it has stopped and never pauses less than 5 seconds, whatever this is set to.

## Solution Coordinates (JNow)

What the last solve found, again in coordinates of the date.

## Solution RA
<!-- keys: solution-coordinates-jnow-ra -->
The right ascension of the centre of the solved image.

## Solution DE
<!-- keys: solution-coordinates-jnow-de -->
The declination of the centre of the solved image.

## Err

How far the solved centre is from the target, in arcseconds.

## Pix

The image scale the solve found, in arcseconds per pixel.

## PA

The position angle: which way the image is rotated on the sky, in degrees east of north.

## FOV

The width and height of the solved field of view.

## R

The solved image scale divided by the scale your optics predicted. Close to 1.00 means your focal length and pixel size are right; a value far from 1 suggests the focal length entered on Equipment › Optics is wrong.

## FL

The focal length implied by the solve, in millimetres.

## F/

The focal ratio implied by the solve.

## Plate Solve Capture Options

Settings for the exposure taken by **Capture & Solve** and by polar alignment.

## Exp

The exposure length for solve frames, in seconds. Long enough to show plenty of stars; much longer than needed only slows things down.

## Bin

Camera binning for solve frames (1x1 to 4x4). Binning makes stars brighter and the frame smaller, so it solves faster.

## Gain/ISO

Gain for solve frames, or the ISO value for a DSLR. **Camera** leaves it as the camera is configured.

## Filter

The filter to solve through. The first entry reads **Current (*filter*)**, naming the filter in the beam now, and leaves the filter wheel where it is. Pick any other filter from the list — it comes from the connected filter wheel — and the wheel moves there before the solve exposure. With no wheel connected only **Current** is offered.

## Subtract dark

Takes the Library's dark master off each frame **before it is solved**, when one exists for the frame's telescope and camera at the same binning and an exposure within 1%. It applies to Capture & Solve, Auto-Centre, Polar Alignment and Load & Slew (a loaded file is matched by its own headers, and one already dark-subtracted is left alone). The line under the picture says which master was used, or why none was. Your own files are never changed; the subtraction is done on Galileo's working copy. A frame already solved with its dark removed is shown that way even if you then untick the box; the change applies from the next frame.

The label beside it reads **Dark available** or **No dark available** for the optics and camera selected at the top of the window and the **Exp** and **Bin** set above; hold the pointer over it to see which master matches. The box is ticked for you when one is available and unticked when none is. You can override it either way, and your choice is kept for that combination of optics, camera, exposure and binning until Galileo is closed.

## Solver Mode

Which solver to use. Galileo remembers the last one you pick here, for each Pier (it is the same setting as the solver in Options › Solve), so it is still selected next time. Solves started from the phone, a session's Plate Solve block, Imaging and the Star Atlas use it too. A solver added by a plugin, such as tetra3, astrometry.net or Skyshot, gets a button of its own here as soon as the plugin is installed and enabled, without restarting Galileo.

## ASTAP

The local ASTAP solver, which works with no internet connection. Its location and defaults are set in Options › Solve.

## Skyshot (blind, local)

Solves with **Skyshot**, a fast *blind* solver running on this computer: it works out where the camera points from the stars alone, so it also recovers when the mount's position is badly wrong. The button appears only when the Skyshot plugin is installed and enabled. The program and a star index must be downloaded first, on the plugin's page in Options. The *Search radius* and *Field-of-view hint* in Options › Solve do not apply to it.

## Frame

The frame most recently captured or loaded for solving, with a caption above it describing it. Use the zoom buttons to look closer.

## Solution Results

A table of every solve, from this screen or from elsewhere in Galileo: right ascension, declination, object name, result (success or failure), and the offset from the target in RA and Dec (dRA, dDE). Beside it, a plot shows where each solution fell relative to the target, with a ring of the Accuracy size.

## Error plot

Each solve's miss relative to the target. Points inside the ring are within the Accuracy.

## Clear

Removes every result from the table.

## Remove

Removes the selected results.

## Save

Saves the results to a CSV file.

## Polar Alignment

Helps you point the mount's polar axis at the celestial pole, in three steps shown at the top of the tab: **Set up**, **Measure**, **Adjust**. You need a camera, a mount and the Observatory's latitude and longitude.

1. **Set up** the mount as the checklist says, then press **Start Polar Alignment**.
2. **Measure.** Galileo turns the mount in RA to four positions and solves three frames at each, twelve in all. Wait; there is nothing to adjust yet.
3. **Adjust.** Follow the two arrows, turning one adjuster at a time, until both show a tick. The ticks come from a live estimate, so press **Verify** to measure again. When a measurement is within the **Target accuracy** the status reports **Polar alignment complete**; press **End Alignment**.

## Polar alignment steps

Which step the run is on (in bold): **1. Set up**, **2. Measure** or **3. Adjust**.

## Before you start

The set-up checklist, shown until a run starts: level the tripod, set the mount's altitude scale to your latitude (shown for your site), point the polar axis roughly at true north (south in the southern hemisphere), and unpark the mount with tracking on and clear sky. See **Slew from Zenith** for where the telescope should point.

## Start Polar Alignment

Begins the procedure (the exposure is the one under Plate Solve Capture Options). Press **End Alignment** (or **Stop**) to abort. It refuses a rotation that would carry the mount across the meridian.

## End Alignment

Aborts the polar alignment run immediately. Enabled only while a run is in progress.

## Verify

Measures the polar axis afresh without ending the run: four positions again, turning back the way the last measurement came. Available while adjusting. The live figures follow your adjustments from the first measurement and so carry its error; only a new measurement shows what is really left. Do not touch the adjusters while it runs. Its result replaces the figures. If it cannot measure (a frame will not solve, no room before the meridian, or something moved), the earlier figures are kept and adjusting goes on.

## Verify advice

Shown when **Verify** is worth pressing: the live figures are within the **Target accuracy**, or smaller than the measurement can resolve, or the last measurement could not be trusted.

## Rotate

How far the mount turns in RA between the four measuring positions, 10–30°. The default, 30°, turns 90° in all and is the most accurate. When that would cross the meridian or take the camera below 20° altitude, Galileo uses a narrower turn and says so; if none fits, it says why and does not move. Beside it you choose the direction.

## Direction

Which way the RA axis turns, **East** or **West**. Choose the side with clear sky and room before a mount limit.

## Target accuracy

How close to the pole you want the polar axis, from 30″ to 600″ (60″ by default). Remembered for each Pier, and also used when the run is started from a phone or browser. It takes effect at the next start. An adjuster is ticked within about 0.7 of this, so that two ticks together are always inside it; the circle in the aiming view has this radius. A tight target may be finer than one night's measurement can resolve.

## Refraction

Allows for the atmosphere lifting stars, so the mount is aimed where it must point to see them. On by default. The target stays the geometric pole.

## Slew from Zenith

Checked: Galileo slews to the zenith and solves there to confirm the mount's position (syncing it if it is wrong), then takes the first measuring frame there and turns in RA for the second and third. Unchecked (the default): Galileo solves right where the mount points now and syncs the mount to the solution if it is off, then turns in RA for the second and third frames, at the same declination. Nothing moves the mount first, so it must already be pointing at a good, clear, non-polar field away from the meridian.

## Polar alignment status

What the procedure is doing now, or why it stopped.

## Total error

How far the polar axis is from the pole, in arcminutes and arcseconds, followed by **±** the uncertainty of the measurement it rests on. A figure smaller than the ± cannot be told from zero, and an adjuster's distance smaller than it reads **within measurement error**, with no arrow. The uncertainty comes from how much the frames at each position disagree and how well the four positions fit a circle. If they fit far worse than the frames disagree, something other than the RA axis moved (a loose clamp, a dragging cable, movement in Dec): a warning says so and alignment is not reported complete. A slow, steady creep cannot be detected this way. The figure is followed with a rating in words: **Good** under 1′ (green), **Fair** under 5′ (amber), otherwise **Poor** (red). Aim for under a few arcminutes.

## Reading

Which reading the figures are and how old its frame is. The number goes up each time a solve updates the error, even if the error is unchanged, so after turning an adjuster wait for a reading taken after you finished. It starts **OUT OF DATE** when the latest attempt did not update the figures, followed by the reason (the frame did not solve, the camera gave no frame, or the picture moved in a way the adjusters cannot explain). Galileo keeps retrying; after ten minutes with no usable reading, or if the mount reports it is not tracking, adjusting ends and the status says why.

## Pointing warning

Shown when the measuring positions will end somewhere the live adjustment works badly: low in the east or west, where the altitude adjuster barely moves the picture; or near due east, due west or overhead, where altitude and azimuth movements are hard to tell apart and the figures can jump. The run carries on; to fix it, press **End Alignment** and start from a field further towards the south or north.

## Left / right

The azimuth adjuster: which way and how far to move the end of the polar axis that points at the pole, as you stand behind the mount facing the pole. **←** move it left, **→** move it right. The distance is in degrees, arcminutes or arcseconds, and it turns into a green **✓** once it is within the **Target accuracy** ÷ √2 (about 42″ for a 60″ target). Watch the next reading rather than the scale on the knob.

## Up / down

The altitude adjuster: **↑** raise the polar axis, **↓** lower it. It is ticked in the same way as **Left / right**. **Polar alignment complete** is shown only when a measurement is within the **Target accuracy**, not from the live ticks, which carry its error. It stays while later frames show nothing has been turned. Tightening the mount can move it: the message goes if it did, and **Verify** checks it again.

## Polar target

The aiming view that appears once the axis has been measured. The **circle** is where the mount's polar axis points now; the **X** is the celestial pole, drawn in the orientation of the camera frame. Turn the altitude and azimuth adjusters to bring the X into the circle: the circle turns green when the X is within the **Target accuracy**. It updates with every solve. Some solvers don't report the field geometry it needs, in which case it isn't drawn and the written corrections above are all you get.

## Portrait / Landscape

On the row with **Fit**. Switches the screen to the other arrangement; the button names the one you will get. By default the screen follows the shape of the frame: a portrait frame (taller than it is wide) gets a full-height column, about a third of the screen wide, with everything else beside it. In portrait, the Solution Results error plot (the bullseye) sits above the results table. Switching back to the frame's own shape resumes following it.
