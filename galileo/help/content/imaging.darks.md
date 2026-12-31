<!-- order: 22 -->
# Darks Assistant

The Darks Assistant captures dark frames — exposures with the lens or mirror covered — which record the sensor's heat noise and hot pixels so they can be subtracted from your lights. Open it from the Imaging screen's **Darks…** button. Each dark appears in the Imaging screen's preview, histogram and statistics as it is captured (while the Pier it is running on is the one shown). Cover the telescope (or close the dust cover) *before* you press Start, and keep the camera at the same temperature and gain as for your lights.

Each frame is saved to the Library.

## Filter

The filter the wheel is moved to before the first exposure (the run waits for the wheel to settle). Leave at (none) for unfiltered darks, or when no filter wheel is connected. A dark does not depend on the filter, but this keeps the wheel position consistent with the matching lights.

## Exposures (s)

A comma-separated list of exposure lengths in seconds. The number of darks set in **Darks per exposure** is captured at each value, in the order given. For example `10,20,30,60`. Match the lengths of the lights you want to calibrate.

## Darks per exposure

How many dark frames to capture at *each* exposure length in the list. With `10,20,30,60` and 10 darks per exposure, the run captures 40 frames (10 at each length).

## Park Flat Panel

Closes the cover of the connected flat panel, so no light reaches the sensor before you capture darks. Needs a flat panel connected on Equipment > Flat Panel.

## Create masters after the run

When ticked, Galileo stacks master calibration frames as soon as the run finishes, from the frames this run added to the Library: one master dark for each exposure length. Older frames are not included. The status line shows the progress, and the dialog cannot be closed (only hidden) until the masters are done. As with masters made in the Library, the frames that went into a master are moved to the Archive folder. A master needs at least 2 frames, and a stopped or failed run makes none.

## Start

Starts capturing the darks. The dialog does not block the rest of Galileo, so you can keep working on other Piers. While a run is going its Close button becomes **Hide** (as do Esc and the window's X): the dialog goes away but the run carries on, and the Imaging screen's **Darks…** button shows "(running)" — press it to bring the dialog back with its live progress. Switching Pier also hides it. Once the run has ended, Close closes the dialog.

## Stop

Abandons the run in progress.
