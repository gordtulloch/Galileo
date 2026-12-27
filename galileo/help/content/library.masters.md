<!-- order: 72 -->
# Masters

Masters lists the master calibration frames (bias, dark, flat and flat-dark) in the Library. Select one to see its file, the session it was built from and how many of that session's frames are still on disk. You can open it, correct its details, build it again or delete it.

Masters are made on the **Calibration** screen, or registered when you import master files.

## Editing a value

Click a value in the list, type the correct one and press **Enter**. It is saved to the FITS header of the master file and to the Library; **Escape** leaves it as it was. Use this when a master arrives with wrong or missing information, as that information decides which frames the master is used to calibrate.

You can edit Type, Telescope, Camera, Filter, Exposure, Binning, Temp, Gain, Offset and Frames. **Created** and **File** cannot be edited.

- **Type** is Bias, Dark, Flat or Flat-dark. Changing it removes the master from the sessions that used it. The file is not renamed, so its name may still say the old type.
- **Binning** is written like 2x2; a single number means both directions.
- Temperature, gain, offset and exposure must be numbers. Clearing a cell removes the value from the header.

A value cannot be edited when the master's file is missing. **Recreate** keeps your corrections.

## Type

Show all masters, or only one type.

## Refresh

Reads the list again from the Library.

## View

Opens the selected master in your FITS viewer (set under Options > Library). Right-clicking a row and choosing **View** does the same. Double-clicking the **Created** or **File** column does the same. It is greyed out if the file is missing; the list then shows **(missing)** after the file name.

## Recreate

Stacks the selected master again from the frames of the session it was built from, after you confirm. It uses Siril when that is in use; if Siril cannot, its reason is shown and you can choose **Try with the internal engine**. The new file replaces the old one, and sessions that use this master go on using it. If stacking fails, the master's record is left as it was.

It is greyed out for an imported master, which has no source session, and when fewer than two of the source frames are still on disk. The reason is shown under the list.

## Delete

Permanently deletes the selected master's file and its Library entry, after you confirm, and removes it from the sessions that used it. The frames it was built from are not changed. You can make the master again with **Create masters** on the Calibration screen.
