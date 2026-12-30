<!-- order: 36 -->
# Flat Panel

The Flat Panel page controls an illuminated panel used to take flat frames: either a motorised dust cover with a built-in light (such as a Flip-Flat), or a light panel fixed in the observatory. The Flats Assistant on the Imaging screen and flat blocks in sessions use it automatically.

Set-up: choose the **Driver**, **Server**, press **Scan**, pick the panel, **Connect**. Each change is saved as you make it, under the Pier selected in the top bar; there is no Save button.

**If an INDI device does not connect** and it uses a serial port, Galileo turns on the driver's **Auto Search**, has it scan the serial ports and connects again. The status bar and a progress window say what is being tried and which port answered. The search can take up to a minute and a half.

## Startup Sequence

A number from 1 to 10 that sets the order devices are connected in: **1 connects first**, 10 last, and 5 is the value until you change it. Give a power box or USB hub (a Wanderer Box, for example) a lower number than the devices plugged into it. It applies when Galileo starts, when you switch Pier and when you press **Connect** in the top bar; devices with the same number have no set order among themselves. Galileo pauses between one number and the next (Options > Equipment > Startup settle delay). Connecting a single device with its own button ignores it.

## Panel Type

**Flat Panel**: a motorised cover plus a light (the Cover and Light controls both apply). **Observatory Panel**: a fixed, light-only panel with no cover, so the cover controls are hidden.

## Cover

Whether the dust cover is closed, open, moving or unknown, as reported by the device. Also the heading of the cover controls below.

## Light

Whether the panel's light is currently on or off.

## Park

Closes the dust cover over the telescope. Do this when you finish for the night, to keep the optics clean.

## Unpark

Opens the dust cover so the telescope can see the sky. When taking flats with the panel, the cover stays closed over the telescope and you use the light instead.

## Flat Light

The panel's light: use **Light On** and **Light Off**.

## Light On

Turns the panel's light on at the brightness set below.

## Light Off

Turns the panel's light off.

## Brightness

How bright the panel shines, from 0 to the device's maximum. Drag the slider or type a value, then press **Set**. For flats, the Flats Assistant chooses the brightness that gives the right exposure for you.

## Set

Applies the brightness chosen on the slider or in the box.

## Delete

Disconnects the flat panel and forgets its saved settings for the selected Pier, after asking. The page goes back to blank defaults, so you can set up a different device.
