<!-- order: 21 -->
# Flats Assistant

The Flats Assistant captures a set of flat frames — evenly lit exposures that record dust, vignetting and uneven illumination so they can be divided out of your light frames. Open it from the Imaging screen's **Flats…** button. It needs a connected camera; set the camera's *Max well depth* on Equipment › Camera — every flat method needs it to know the target brightness, and Start refuses without it.

Do flats with the same optical train, focus and camera angle as your lights. Pick a method, set the options, and press **Start**.

## Flat Method

Starts on the kind of flat panel set up on Equipment › Flat Panel (Flat Panel or Observatory Panel; a Flat Panel only when it is connected), otherwise Sky Flats. How the light source is provided. **Sky Flats**: Galileo waits for twilight, points the mount at a star-poor patch of sky and adjusts each exposure to the right brightness. **Observatory Panel**: a fixed light panel or dome screen you have already pointed the scope at; Galileo only adjusts the exposure towards 50% of the max well depth. **Flat Panel**: a motorised cover with a built-in light (Equipment › Flat Panel); Galileo opens it, switches the light on, tunes the exposure (and the panel brightness if the exposure alone cannot reach the target) and closes it afterwards. Flat Panel is greyed out unless a flat panel is connected. If the target brightness cannot be reached, the run stops and says why.

## Initial Exposure

The exposure the run starts from, saved for this Pier and flat method. For a panel (Flat Panel or Observatory Panel) the exposure is never allowed to climb above **5 times** this: if the target brightness needs more, a Flat Panel is made brighter instead, and an Observatory Panel run stops and says so. Coming back down is not limited. After a successful run the final exposure is saved here, so the next run starts from a value that worked; a stopped or failed run saves nothing. Flats exposures vary with the light, so start near what normally works.

## Initial LED Level

Flat Panel only (greyed out for the other methods): the panel brightness, 1 to 255, that the run starts at. Galileo closes the cover, sets this level, switches the light on, waits 2 seconds for it to come up and checks it reports being lit before the first exposure, switching it on again if not. The level is raised or lowered during the run when the exposure alone cannot reach the target. After a successful run the final level is saved here for this Pier.

## Cover Close Delay

Flat Panel only (greyed out for the other methods): an extra pause, in seconds, after the cover is reported closed and before Galileo switches the light on and starts the first exposure. Some panels report "closed" while the cover is still moving; raise this if the first frame is taken before it is fully shut. Saved for this Pier each time you press Start.

## Number of Frames

How many flat frames to capture per filter.

## Filter

Which filter to take flats with. **All** repeats the run for every filter in the wheel in turn. With no filter wheel connected the run is unfiltered.

## Method

How the brightness (ADU) of a flat is measured when hunting for the right exposure: **Average** of all pixels, or the **Median**, which ignores stray bright stars.

## Take dark flats afterwards

When ticked, once every filter's flats are done Galileo takes the same number of **dark flats** per filter: dark frames at that filter's final flat exposure, with the same gain and binning and at the sensor's temperature at that moment. They are filed in the Library as flat darks and linked to their flats by exposure and temperature, so the flats can have their bias offset and thermal signal removed before they calibrate your lights. The sensor must see no light: with **Flat Panel** the panel is switched off and its cover stays closed; with any other method Galileo asks you to confirm that the scope is capped (or that the camera's shutter closes for dark frames) before it starts. For Sky Flats the exposures differ from frame to frame, so the dark flats use the last one for each filter.

## Create masters after the run

When ticked, Galileo stacks master calibration frames as soon as the run finishes, from the frames this run added to the Library: one master flat for each filter, and, with **Take dark flats afterwards**, the master flat darks first so the flats can be corrected with them. Older frames are not included. The status line shows the progress, and the dialog cannot be closed (only hidden) until the masters are done. As with masters made in the Library, the frames that went into a master are moved to the Archive folder. A master needs at least 2 frames, and a stopped or failed run makes none.

## Start

Starts capturing; the status line shows which filter and frame it is on. Notices announce the start, the mount or flat panel preparation, each filter, every exposure adjustment, each frame captured and the end (or why it failed). Every exposure appears in the Imaging preview, and the Imaging status line says how many flats have been added to the Library (test exposures are shown but not saved). The dialog does not block the rest of Galileo, so you can keep working on other Piers. While a run is going its Close button becomes **Hide** (as do Esc and the window's X): the dialog goes away but the run carries on, and the Imaging screen's **Flats…** button shows "(running)" — press it to bring the dialog back with its live progress. Switching Pier also hides it, and a failed run brings it back with the reason on its status line. Once the run has ended, Close closes the dialog.

## Stop

Abandons the run in progress.
