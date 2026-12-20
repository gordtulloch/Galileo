<!-- order: 93 -->
# Imaging settings

Settings for how the Imaging screen saves frames.

## Desired BITPIX

The pixel format frames are written in when you use Save Frame, Auto-Save to Library or Save Stack on the Imaging screen. **Auto (recommended)** picks the smallest format that holds each frame without losing data. A fixed choice — 8, 16 or 32-bit integer, or −32 floating point — writes every frame in that one format, for downstream software that expects it; values outside its range are clipped and floats are rounded to whole numbers. Galileo never writes 64-bit FITS, because ASTAP and Tenmon refuse it.

It does not affect frames taken for plate solving, which always use whichever format suits the solver. It applies at once.

## Local save folder

The folder **Save Local** and **Both** (the Imaging screen's **Save Mode**) write frames to. Leave it empty to use the `captures` folder in Galileo's data folder, shown in grey. It is used from the next exposure.

## Browse…

Pick the local save folder.

## Mosaic pane overlap

How much neighbouring panes of a mosaic overlap, as a percentage of the frame, used when the Framing Assistant lays out a mosaic and when a Session Image block is given a mosaic. 10 % is a sensible starting point; more overlap makes the panes easier to stitch at the cost of more panes. It is shared with the Overlap box in the Framing Assistant, and applies at once.

## Mosaic settle time

How long Galileo waits after the mount reports a mosaic re-slew finished, before the next exposure starts. A mount stops saying it is slewing while it is still settling, so a frame begun straight away is blurred. The default is 5 seconds; raise it if the first frame of each pane is smeared, or set 0 to start at once. The wait applies only when the mosaic moves to a new pane (not between repeat exposures of the same pane), is cut short by Stop, and is read at the start of each mosaic capture.
