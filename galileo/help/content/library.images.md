<!-- order: 71 -->
# Images

Images lists every file in the Library as a tree: a row for each object (or date, or filter) which expands to show its frames, with the type, date, exposure, filter, telescope, camera, sensor temperature, whether the file is held locally and in the cloud, and the file name.

**Double-click** a frame to open it in your FITS viewer (set the viewer in Options › Library; otherwise the system default is used). **Right-click** a frame or object for more actions.

Select several frames with **Shift**-click (a range) or **Ctrl**-click (individual frames). With more than one row selected, right-click offers only **Delete**, which hides all the selected frames, and **Hard Delete**, which removes their files; each asks once for the whole selection.

## Regenerate

Brings the Library database up to date with the files already in your repository. It adds new files and updates those that have changed or moved. It removes no records, so hidden frames stay hidden and notes and sessions are kept; if a recorded file can no longer be found, you are told how many. The repository's `Archive` folder is not scanned. It does *not* move or rename any file. You are asked to confirm first. To remove the record of a frame you no longer want, use **Hard Delete**.

Each file Galileo catalogs is given a permanent ID in its header (`GALUID`), which it keeps if you rename or move it. Only the header changes, never the image. A read-only file is cataloged without one.

## Load New

Imports new FITS (and XISF) files from your incoming folder: it converts XISF to FITS, creates the folder structure, and moves and renames each file according to its metadata. You are warned before it starts because it moves files.

## Download

Fetches images from a smart telescope (for example a Seestar) over the network and imports them. Sessions are updated afterwards.

## Search

Type part of an object's name and press Enter or this button to show only matching objects.

## Clear

Clears the search and shows everything again.

## Sort by

How the tree is organised: by **Object**, **Date** or **Filter**.

## Show

Which kinds of frame appear: **Light Frames Only** (the default), **All Frames** (including darks, flats and bias), or **Calibration Frames Only**.

## Show Hidden

Reveals hidden frames: those you have deleted, lights replaced by their calibrated copies, and calibration frames already stacked into a master. Hiding never removes a file: it is moved to the repository's `Archive` folder, and **Restore** brings it back. Frames removed with **Hard Delete** are gone and are not listed.

## Add Variable Star

Right-click menu: adds the object to your list of variable-star targets, used by the variable-star photometry tools. Not offered for darks, flats and bias.

## View

Right-click menu on a frame: opens it in the external viewer, as double-click does.

## Delete

Right-click menu on a frame: hides the frame and moves its file, unchanged, to the same place under the repository's `Archive` folder. You are asked to confirm unless you ticked "Do not ask again".

## Restore

Right-click menu on a hidden frame (turn on **Show Hidden**): shows it again and moves its file back out of `Archive`. If you restore an uncalibrated original whose calibrated copy now has its name, the two change places: the copy is hidden and moved to `Archive`.

## Hard Delete

Right-click menu on a frame: permanently deletes the file from disk and removes it from the Library. It cannot be undone, so you are always asked to confirm, even if you turned delete warnings off. Use it on a frame shown by **Show Hidden** to remove one you deleted earlier. After deleting a calibrated frame you are asked whether to show its uncalibrated original again. A copy already in cloud storage is not removed.

## Retrieve

Right-click menu on a frame that is stored on the Master (its icon in the "Local" column shows a computer instead of a disk, and the tooltip says "On the Master"): fetches the file back over Connect Link, checks it is exactly the file the catalogue describes, and keeps it on this computer again. Double-clicking such a frame does the same and then opens it. The frame's place in the catalogue, its thumbnail and its quality measurements are there either way; only the pixels are on the other computer. If the Master cannot be reached you are told so and the frame stays where it is.

