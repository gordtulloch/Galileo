<!-- order: 33 -->
# Rotator

The Rotator page controls a camera rotator, which turns the camera so that your framing stays as planned. The panel below the connection line shows its position, direction and backlash.

Set-up: choose the **Driver**, **Server**, press **Scan**, pick the rotator, **Connect**. Each change is saved as you make it, under the Pier selected in the top bar; there is no Save button.

**If an INDI device does not connect** and it uses a serial port, Galileo turns on the driver's **Auto Search**, has it scan the serial ports and connects again. The status bar and a progress window say what is being tried and which port answered. The search can take up to a minute and a half.

## Startup Sequence

A number from 1 to 10 that sets the order devices are connected in: **1 connects first**, 10 last, and 5 is the value until you change it. Give a power box or USB hub (a Wanderer Box, for example) a lower number than the devices plugged into it. It applies when Galileo starts, when you switch Pier and when you press **Connect** in the top bar; devices with the same number have no set order among themselves. Galileo pauses between one number and the next (Options > Equipment > Startup settle delay). Connecting a single device with its own button ignores it.

## Backlash

Mechanical slack in the rotator's gears, in steps (0 to 100). If the driver supports it, the slider sets how many steps the rotator overshoots and returns on a move, so it always arrives from the same direction. Greyed out when the driver has no backlash setting. Move the slider and press **OK** to apply it.

## Backlash OK

Applies the backlash value chosen on the slider to the rotator.

## Virtual Mechanical Position

The rotator's current position in degrees, in large type, with the mechanical and sky angles beneath. "Mechanical" is where the rotator hardware is; "sky" is the position angle on the sky after your zero point and reversal are applied.

## Goto position

The angle, 0–359.99°, to turn the rotator to. Type it and press **Goto**.

## Goto

Turns the rotator to the angle entered beside it.

## Reverse

Reverses the rotator's direction of travel.

## Set Current Position as Zero

Declares the rotator's present physical position to be 0°. Use it once the camera is square to the sky (for example, after aligning with a known star-field orientation), so angles you enter mean something. Not available for rotators that cannot be synced.

## Delete

Disconnects the rotator and forgets its saved settings for the selected Pier, after asking. The page goes back to blank defaults, so you can set up a different device.
