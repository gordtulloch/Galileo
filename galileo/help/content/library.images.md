<!-- order: 71 -->
# Images

Images lists every file in the Library as a tree: a row for each object (or date, or filter) which expands to show its frames, with the type, date, exposure, filter, telescope, camera, sensor temperature, whether the file is held locally and in the cloud, and the file name.

The list updates by itself within a few seconds of a frame being added, whether it was captured here, downloaded or received from another computer. The groups you have open, your selection and your place in the list are kept. It waits while a dialog or menu is open.

**Double-click** a frame to open it in your FITS viewer (set the viewer in Options › Library; otherwise the system default is used). **Right-click** a frame or object for more actions.

Select several frames with **Shift**-click (a range) or **Ctrl**-click (individual frames). With more than one row selected, right-click offers only **Delete**, which hides all the selected frames, and **Hard Delete**, which removes their files; each asks once for the whole selection.

## Regenerate

Brings the Library database up to date with the files already in your repository. Each file is matched to its record by the ID in its header, then by its content, then by where it was. New files are added; changed and moved files are updated. No record is removed, so hidden frames stay hidden and notes and sessions are kept. A recorded file that cannot be found is marked **Missing** in the **Local** column until a later scan finds it. A copy of a file that is already cataloged is not added twice. The repository's `Archive` folder is not scanned, and no file is moved or renamed. You are asked to confirm first, and a report lists what was added, updated, moved, missing and conflicting (**Show Details** names the files). To remove the record of a frame you no longer want, use **Hard Delete**.

Each file Galileo catalogs is given a permanent ID in its header (`GALUID`), which it keeps if you rename or move it. Only the header changes, never the image. A read-only file is cataloged without one.

## Update Library

Brings a Library made by an earlier version up to date. It first shows what would change and asks before doing it: raw frames that have calibrated copies are hidden, the links between results and their source frames are recorded, files are given their ID, hidden files are moved to the `Archive` folder, and `cal_` files get their plain names. The database is backed up first, and no file is deleted. Run it again at any time; if there is nothing to do, it says so.

## Recover Catalog

For when the database has been lost or replaced. It does what **Regenerate** does and also adds every file under `Archive` as a hidden frame, reading calibration state and the links between frames back from the files. Notes, quality measurements and cloud addresses are only in the database, so keep a backup of it.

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

