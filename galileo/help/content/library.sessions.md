<!-- order: 72 -->
# Library Sessions

A **session** is a set of frames of one object taken on one night with one setup (telescope, camera, filter). The Library builds sessions automatically from the frames in the catalog, and links each light session to the bias, dark and flat sessions that can calibrate it. The tree lists objects, and under each its sessions, with a thumbnail of the latest stack, the date, telescope, camera, filter, the number of frames, and *Resources* — how much calibration data it has.

Sessions are updated automatically after you load or download images. **Right-click** one for the actions below. **Double-click** a session's thumbnail to open its stacked image in your viewer.

## Images

The number of frames in the session that are not hidden. Lights replaced by calibrated copies, frames stacked into a master and frames you deleted are not counted. A session whose frames are all hidden shows **0 (+*n* hidden)**.

## Regenerate

Rebuilds the sessions. You choose **All Sessions** (clear every session and recreate them from all the files, leaving out frames you deleted) or **New Only** (only add sessions for files that do not belong to one yet). The steps are: update light sessions, update calibration sessions, link calibration to lights. Session thumbnails are kept, and a session that has a stack but no thumbnail gets one. Master frames stay connected to their sessions, so **View Master** keeps working; ones disconnected by an earlier regeneration are reconnected where their equipment, settings and date identify the session.

## Resources

How much calibration data this session has available (dark, flat, and either flat-dark or bias). If you took flat-darks they take the place of the bias (**MasterFlatDark**, or **FlatDark: N** frames with no master yet); if not, the bias is listed (**MasterBias**, **Bias: N** or **Bias: None**). On an object's row it is a summary — for example 3/4 (75%) of its light sessions have calibration resources; hover for details.

## Copy Session ID

Right-click menu: copies the selected session's ID (or IDs) to the clipboard.

## Check out

Right-click menu: makes the session's files available in a folder you choose, as symbolic links so nothing is copied, for use by a stacking program. A dialog asks for the **Target directory** and has options: *Copy Files, Don't Link (Slower)*, *Decompress* and *Masters Only*. With several light sessions selected it checks them all out.

## View Full Size

Right-click a session (or an object with a color image): opens the full size JPG of the image in your computer's picture viewer. It is offered only when that JPG exists, which it does for stacks made while **Create full size Image JPG** was ticked under Options › Library › Processing.

## LRGB Color Image

Right-click an object's row: makes a color picture of the object from its Luminance, Red, Green and Blue sessions, of all nights. Each filter is calibrated if need be and stacked from its subs, then Siril aligns the four stacks, removes the sky gradient and combines them. If your plate solver and a star catalogue are available the color is calibrated against the stars; if not, you are told and the image is made without it.

The picture's thumbnail replaces those of the sessions it was made from, spanning their rows; double-click it to open the image. It is saved beside the frames as `color_<object>_LRGB_<dates>.fits`. To get full size JPGs of color images and stacks, tick **Create full size Image JPG** under Options › Library › Processing. Needs Siril.

## SHO Color Image

As **LRGB Color Image**, for narrowband sessions through SII, Ha and OIII filters, shown as red, green and blue (the Hubble palette). The color is not calibrated against stars.

## Show Filter Thumbnails

Right-click an object that shows a color image: goes back to each session's own thumbnail. The color image file is kept.

## Calibrate

Right-click menu: calibrates this session's light frames using the master bias, dark and flat frames that match it. It subtracts the dark, or the bias when there is no dark, then divides by the flat. Each calibrated frame keeps its original's file name and takes its place; the original is moved, unchanged, to the same place under the repository's `Archive` folder. If the session is already calibrated, the calibrated files are replaced with new ones made from the originals in `Archive` with the masters that match now; if a frame cannot be redone (its original is gone, say), its old file is kept. Frames that were already calibrated when you imported them are left alone. When Siril is in use it does the whole calibration with its own command; it levels the flat by the average of its middle rather than the whole frame's median, so the results can differ by a few percent in overall brightness from Galileo's own. If it cannot calibrate some frames, its reason is shown and you can choose **Try with the internal engine** for those.

## Stack

Right-click menu: stacks light frames into one image and opens it in your FITS viewer. The file is saved beside the frames and named after the object, filter and date. Select one session, or several (several nights, say) of the same object and filter. Each session that is not already calibrated is calibrated first, with its own masters. Siril does the alignment and combining when it is in use; otherwise Galileo does.

The frames are matched to the sharpest frame's exposure and sky level, and colour frames are debayered into a colour image. A frame that cannot be aligned (cloud, say, with too few stars) or is a different size is left out, and you are told which. The stack needs free disk space beside the frames and in the work folder: allow about 7 times the size of the raw frames for mono and 15 times for colour.

A colour stack made by Siril is then plate solved and photometrically colour calibrated, so the sky does not come out green. This needs your plate solver (Options > Solve) and a star catalogue, installed for Siril or online. Without them the stack is kept uncalibrated and you are told why; stack the session again to retry. Stacks made by Galileo's own engine, and stacks made earlier, are not calibrated.

The stack is marked as a stack (`IMAGETYP = STACK`), so scanning the repository does not add it as a light frame.

## Finishing recipe
<!-- deferred: finishing -->

Steps to apply to the stack, on a copy of it: background removal, colour calibration and so on, as set up under Options > Processing. Needs Siril. To combine filters, select the sessions of one object through all of them and choose a recipe that combines.

## Open stack in Siril

Right-click menu: opens this session's newest stack in Siril's own window, to carry on by hand. Shown when Siril and its window program are found.

## Method

*Deep* removes satellite trails, aircraft and cosmic-ray hits: percentile clipping for 3 to 5 frames, winsorized sigma clipping from 6 (nothing is rejected with only 2), with noisier frames counting for less. Use it for pictures. *Photometric* is a plain average with no rejection, which keeps star brightness true for measuring.

## Set Stretch

Right-click menu: shows the session's newest stack beside a histogram, so you can choose how it is stretched. The controls are the ones in the Imaging screen's Histogram window. **Save** remakes the session's thumbnail with your stretch. A colour calibrated stack starts with **Linked channels** ticked, which keeps its colours. The stack file is not changed. The stretch itself is not remembered: opening this again starts from the automatic stretch, and **Regenerate Thumbnail** or stacking again replaces your thumbnail.

## Save

In **Set Stretch**: remakes the thumbnail with the stretch shown.

## Cancel

In **Set Stretch**: closes it, leaving the thumbnail as it was.

## Regenerate Thumbnail

Right-click menu: recreates the session's thumbnail from the most recent stack file, stretched as the Histogram window's **Autostretch** does (in colour for a colour stack).

If a plugin that processes thumbnails is installed (such as SCUNet Denoise), the new thumbnail appears first as usual and is then replaced; the status bar shows the progress and a **Cancel** button.

## View Master

Right-click menu on a calibration session: opens its master frame in your FITS viewer.
