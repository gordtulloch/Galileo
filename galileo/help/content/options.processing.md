# Processing

Galileo can use [Siril](https://siril.org), a free program you install yourself, to process images. Siril 1.2.0 or later is needed. Without it Galileo uses its own functions, and everything on the Library screens still works.

Siril builds master calibration frames, calibrates light frames, stacks them and aligns the frames of a live stack. A live stack of a mosaic still uses Galileo's own functions. Either way the files are laid out the same, and each records which engine made it (`PROCENG`, `PROCVER` in its header). Masters made by one engine work with the other.

If Siril stops during a job it is restarted and the job run again; if it will not restart, Galileo does the job itself. If Siril is working but cannot do a job, you are shown its reason and can choose **Try with the internal engine**; Galileo does not switch on its own.

## Engine

*Automatic* uses Siril for what it can, when it can be used. *Internal only* never starts Siril.

## Siril path

The `siril-cli` program. Leave it empty to have Galileo find it: on your PATH, or where Siril's installer puts it.

## Browse…

Picks the file or folder for the box beside it.

## Work folder

Where Siril's working files go. Leave it empty to use Galileo's cache folder. Choose a disk with plenty of room.

## Processor threads

How many processor threads Siril may use. *Automatic* leaves it to Siril.

## Status

Which engine is in use and, if Siril is not, why. Siril is loaded in the background when Galileo starts. It is used only if it starts, answers, and passes a short test that combines and calibrates small test frames. If Siril is not installed you are told once; after that, look here.

## Retry

Loads Siril again, without restarting Galileo. Use it after installing or updating Siril.

## Stack automatically when idle
<!-- deferred: auto_stack -->

Off unless you tick it. Once every Pier has been idle for the **Idle time** — no session running and no frame captured — Galileo stacks the light sessions of the last two days that it has not already stacked automatically, one stack per object and filter, calibrating them first. A notice says what was made. A session that gains more frames is stacked again.

## Idle time
<!-- deferred: auto_stack -->

How long nothing must have been captured before automatic stacking starts.

## Recipe for automatic stacks
<!-- deferred: finishing -->

The finishing recipe applied to those stacks, or none. Needs Siril.

## Recipe
<!-- deferred: finishing -->

A finishing recipe is a named set of steps applied to a finished stack. Pick one to change it, or type a new name, set the steps and save. Recipes need Siril. The linear stack is always kept: a recipe writes `…_finished.fits` (still linear) and, for the preview, `…_preview.jpg` beside it.

## Combine filters
<!-- deferred: finishing -->

Makes one colour image from stacks of one object through separate filters, matched by the first letter of the filter's name: R, G, B; or S, H, O for the Hubble palette; or H and O for HOO. Used from a **Stack** session block, automatic stacking, or by selecting the sessions of all the filters on the Sessions screen.

## Remove background
<!-- deferred: finishing -->

Takes off a sky gradient, such as from light pollution or the Moon.

## Calibrate colour
<!-- deferred: finishing -->

For colour images. The stack is plate solved with the solver set up under Options > Solve, then star colours are matched to a catalogue: one installed for Siril on this computer, or else Siril's online one. If it cannot be solved or no catalogue can be reached, this step is left out and you are told.

## Denoise
<!-- deferred: finishing -->

Siril's noise reduction. It is slow on large images.

## Stretched preview
<!-- deferred: finishing -->

Also writes a JPEG with a stretch applied, to look at or share.

## Save recipe
<!-- deferred: finishing -->

Saves the steps above under the name in **Recipe**.

## Delete recipe
<!-- deferred: finishing -->

Removes the named recipe.
