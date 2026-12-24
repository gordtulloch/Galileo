<!-- order: 94 -->
# Focus settings

The default values for an autofocus run on the current Pier. They seed the Focus screen's own controls, and are used by autofocus started from a sequence. Saved per Pier, so a different telescope can have different defaults. Each change is saved as you make it and applies from the next run.

See the Focus screen's help for what each setting does while a run is in progress.

## Step size

How many focuser steps to move between one exposure and the next during a sweep. The sweep should reach clearly out of focus on both sides of best focus.

## Number of points

How many exposures are taken across the sweep, centred on the current focuser position (3–41). More points give a more reliable fit but take longer.

## Exposure time

The exposure time of each frame measured during a sweep, in seconds.

## Binning

The camera binning (both axes, 1–4) of each sweep exposure. 1 is unbinned.

## Backlash compensation

How far below its target the focuser goes before moving out to it, so the gears always take up slack from the same side. At 0, autofocus and filter offsets use twice the step size.

## Settle time

How long to wait after the focuser stops before the next exposure, for vibration to die away. The default is 1 second.
