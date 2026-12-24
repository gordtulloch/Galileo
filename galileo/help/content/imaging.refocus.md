<!-- order: 23 -->
# Refocus

Refocus makes a running **Capture** or **Loop** on the Imaging screen run an autofocus between exposures when focus has probably drifted. Tick any of the three conditions below; whichever is met first triggers a refocus. The autofocus uses the step size, number of points and exposure from Options > Focus and the focuser connected on Equipment > Focuser, and the camera you are imaging with. Afterwards the counters start again from the new focus. Only Light frames are counted. Settings are saved per Pier and apply to the next Capture or Loop.

## Temperature change of

Refocus when the temperature from the device chosen beside it has moved by this many degrees from where it was at the last focus (or from the first reading of the run). Telescopes shrink and grow with temperature, so focus drifts as the night cools.

## from

Which device's temperature is watched: the camera sensor, the focuser or the weather station. Only devices that are connected and reporting a temperature are listed, each with its current reading. The camera sensor is cooled, so it is only a good choice if you want its change rather than the air's; the focuser or weather station follow the tube better.

## HFR above

The HFR (half-flux radius, in pixels) of the stars in **every** frame is measured as it arrives. When it climbs above this value (default 4) the sky has gone out of focus and a refocus runs. The HFR is measured the same way as on the Focus screen. Frames with no HFR, or fewer than 5 usable stars (for example through cloud), are ignored, and after a refocus the next few frames cannot trigger another, so a run of bad frames does not cause repeated autofocus runs.

## Every

Refocus after this many light exposures since the last focus, whatever the temperature or HFR.
