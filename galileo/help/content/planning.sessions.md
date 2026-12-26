<!-- order: 15 -->
# Sessions

A session is a plan for a stretch of imaging, built from **blocks** laid out in order: slew to a target, change filter, autofocus, take 40 frames, park. You build sessions here, then **Run** them now or **Schedule** them for later. Sessions belong to a Pier and each Pier has its own list.

**To build one:** press **Add Session** (or use *Add to Session* on a target in the Star Atlas or Targets), then double-click blocks in the palette on the right, or drag them into the session. Drag a block within the session to reorder it. To change a block's settings, right-click it. To remove it, drag it out or use its right-click menu.

**Loops:** the *FOR Filter* and *FOR Object* blocks repeat everything indented beneath them — once per filter or once per object. Only indented blocks are inside the loop: to put a block in a loop's scope, drag it to the right until it is indented under the loop tile; to take a block out of the loop, drag it to the left. A block that is not indented runs once, after the loop finishes. A loop moves with its body.

**Running:** Galileo first checks the equipment each block needs is connected and the order is valid, and lists any problems rather than starting. While it runs, the card shows the block and frame in progress and a green ▶ on the executing block; it is locked against edits. A bad frame is logged and skipped (three in a row abandon that Image block); a failed slew, plate solve, park or dome-open ends the session so the equipment is not left in a bad state. If conditions turn unsafe, every session, however it was started, is stopped by the protective stop: the exposure in progress is abandoned, the mounts are parked and the roof closed. Blocks later in the session, including its Park and Dome Close, do not run; the protective stop does that itself. See the Safety page.

A scheduled session is outlined in red and read-only until it is descheduled.

## Camera

The camera this session belongs to, chosen from the Pier's configured cameras. A new session starts on the camera selected in the top bar. Every action of the session — exposures, plate solves, autofocus, flats, cooling — uses this camera, whatever the top bar's Camera selector is set to, so a session cannot silently switch cameras. The choice is saved with the session and is locked while the session is scheduled or running.

## Add Session

Adds a new empty session to this Pier's list.

## Add Session from Template

Lists your saved templates and adds a new session containing all of the chosen template's blocks. Its Target is the target the template was made from (a template saved by an older version has a placeholder Target instead: replace it with a real target before scheduling).

## Palette

The blocks you can add. Double-click one to put it at the end of the current session, or drag it to a particular place in any session. The current session is the one you last clicked or added; it is outlined when there is more than one. A block that needs a Target before it (Plate Solve) can only be dropped below one.

## Estimated total time

The line under each session's blocks: how long all of its operations are expected to take together — exposures and their download, loop repeats, and an allowance for each slew, filter change, autofocus, plate solve, cool-down and so on. It updates as you edit. These are planning figures, not measurements; retries, and any autofocus or meridian flip the session does not list, are not counted. **Schedule** uses it as the session's duration on the calendar.

## Save

Keeps this session. The first time, it asks for a **name** (it starts with the session's current one); if a saved session of that name already exists on this Pier it asks before replacing it. That name is what the saved session is called on a phone or tablet running MobileConnect, which lists the saved sessions of the Pier it is working on and can run one. A saved (or scheduled) session stays on this screen, with any later edits, even after you close Galileo, until it has completed or you delete it. A session you never saved or scheduled is not kept.

## Save as Template

Saves this session's blocks under a name you give it, to reuse in other sessions. A template captures a repeatable procedure, not a particular framing, so mosaic settings are not included.

## Load from Template

Fills this session from a saved template. The session must already contain a **Slew To** block with a real target: the template's own Slew To is not used, and your target takes its place. Templates are listed by name.

## Schedule
<!-- deferred: schedule -->

Puts this session on the Schedule calendar (Planning › Schedule) so it can be given a start time and run by itself. Its duration there is the **Estimated total time**. The card is then outlined in red and read-only. The button becomes **Deschedule**.

## Deschedule

Takes the session off the Schedule so it can be edited again.

## Run

Executes the session now, without putting it on the Schedule. If a scheduled session is already running on this Pier it is stopped to make way for this one (it is left on the Schedule marked as stopped). Like a scheduled run, it will not start while the safety monitor reports unsafe conditions. A session that completes is removed.

## Pause

Holds the session before the next block or frame. The button then reads **Resume**.

## Resume

Carries on after a pause.

## Stop

Stops the running session and abandons the current exposure or slew.

## Delete

Removes this session from the list, and from what Galileo keeps. A session that completes is removed the same way.

## Slew To

Slews the mount to a target and starts tracking. The name and coordinates are filled from a catalog search or from the object you added the session from. Plate Solve needs one earlier in the session.

## Image

Takes frames: exposure length, how many, which filter, binning, gain, offset and frame type. Frames are saved to the Library. It can also carry a mosaic definition, set under *Framing / Mosaic…* in its dialog; a mosaic block captures each pane in turn.

## Filter Change

Moves the filter wheel to a named filter. Any saved focus offset for that filter (from Focus › Filter Offsets) is applied too, so no full autofocus is needed.

## Cool Camera

Cools the camera's sensor to a set temperature before imaging.

## Warm Camera

Warms the sensor back up at the end of the night, using the camera's own warm-up routine, so it is not left cooled.

## Autofocus

Runs an autofocus sweep, using the settings in Options › Focus, optionally on a named filter.

## Plate Solve

Plate-solves an image and corrects the mount so the target is centred. Needs a Target block earlier in the session and a solver configured in Options › Solve.

## Guide Start

Starts autoguiding, optionally calibrating first. Needs PHD2 connected (Guiding screen).

## Guide Stop

Stops autoguiding.

## Dither

Nudges the guided position slightly between frames so noise and hot pixels do not line up.

## Flat Capture

Captures flat frames the way the Flats Assistant does: flat method, exposure (or calculate it), number of frames, filter, ADU method and exposure increment.

## Dark Capture

Captures dark frames the way the Darks Assistant does: one dark at each exposure length, optionally selecting a filter first.

## Close Cover

Closes the dust cover or flip-flat panel (if the Pier has one connected) before the darks and reopens it afterwards. With no cover connected the block carries on and notes it in the run log. Leave it off for cameras that darken the light path with a filter instead, such as a Seestar's dark cover filter: choose that in **Filter**.

## Park Mount

Parks the mount. Typically the last step of a night.

## Unpark Mount

Unparks the mount so it can slew and track.

## Meridian Flip

Flips the mount across the meridian. This block can still be loaded from older sessions but is no longer in the palette.

## Dome Open

Opens the dome shutter. Refused if the safety monitor says conditions are unsafe.

## Dome Close

Closes the dome shutter. First every mount under the roof (all this Observatory's Piers) is parked and confirmed parked; if one cannot be confirmed, for example because it is not connected, the roof is **left open**, you are alerted and the session ends in error.

## Dome Sync

Moves the dome slit to line up with the telescope.

## Stack

Stacks the light frames this run has taken so far, one stack per object and filter, calibrating them first. The work is queued and done in the background, so the session carries straight on; a notice says what was made. Edit the block to choose a **Finishing recipe**.

## Finishing recipe
<!-- deferred: finishing -->

The steps applied to each stack, as set up under Options > Processing, or none. Needs Siril.

## FOR Filter

Repeats the blocks indented beneath it once for each filter you choose. Right-click to pick filters from the active filter wheel, plus any others you type in.

## FOR Object

Repeats the blocks indented beneath it once for each object in its list. Right-click, search the catalog and pick results to add; each is saved with its coordinates so it can be slewed to without another lookup.

## Notification

Writes your message to the log as a notification when it is reached. Good for "imaging finished" or "target done".

## Name

The target's name. Type a name or designation (M31, NGC 7000, Veil) and click the magnifying glass beside it (or press Enter) to look it up: Galileo's own catalog is searched first, and SIMBAD (needs internet) only if the catalog has no match. A single match fills in the name, RA and Dec at once; several matches are listed for you to click one. A message under the field says when nothing was found. You can also just type a name and enter RA/Dec by hand.

## RA

The target's right ascension in degrees.

## Dec

The target's declination in degrees.

## Exposure

Length of each exposure in seconds. In a Flat Capture, leave it at Calculate to work it out from the camera's Max Well Depth.

## Count

How many frames to take with this block.

## Filter

The filter for this block. In an Image or Filter Change block the list comes from the active filter wheel; you can type one if no wheel is connected.

## Binning

Combines pixels in blocks (1×1 to 4×4) for more sensitivity at lower resolution.

## Gain

The camera gain for these frames. "(camera default)" leaves it as the camera is configured.

## Offset

The camera offset for these frames. "(camera default)" leaves it as the camera is configured.

## Frame type

Light, Dark, Flat or Bias.

## Framing / Mosaic

Opens a small dialog to define a mosaic for this Image block: the centre, and the number of columns and rows of panes with their overlap.

## Centre RA

The mosaic's centre right ascension in degrees.

## Centre Dec

The mosaic's centre declination in degrees.

## Mosaic cols

Number of panes across.

## Mosaic rows

Number of panes down.

## Overlap

How much neighbouring panes overlap, as a percentage.

## Setpoint

The sensor temperature to cool to, in °C.

## Focus on the current filter

Tick to autofocus with whichever filter is in place. Untick to name a filter to switch to first.

## Calibrate before guiding

Runs a guider calibration before guiding starts. Needed after changing the optics or rotating the camera; otherwise skip to save time.

## Flat Method

Sky Flats, Observatory Panel or Flat Panel — where the flat-field light comes from.

## Number of Frames

How many flats to take per filter.

## Method

How flat brightness is measured: Average or Median of the pixels.

## Exposure Increment

The smallest exposure step, in seconds, used while hunting for the right flat exposure.

## Exposures (s)

A comma-separated list of dark exposure lengths in seconds, one dark taken at each. For example 10,20,30,60.

## Message

The text to send in a Notification block.
