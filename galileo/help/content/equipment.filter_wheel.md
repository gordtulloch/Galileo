<!-- order: 32 -->
# Filter Wheel

The Filter Wheel page connects Galileo to the motorised filter wheel and shows its current filter. The filter names read from the wheel appear on the right; the Imaging screen, the Flats Assistant and sessions use them when they change filter.

Set-up: choose the **Driver**, enter the **Server**, press **Scan**, pick the wheel in **Device**, press **Connect**. Each change is saved as you make it, under the Pier selected in the top bar; there is no Save button.

**If an INDI device does not connect** and it uses a serial port, Galileo turns on the driver's **Auto Search**, has it scan the serial ports and connects again. The status bar and a progress window say what is being tried and which port answered. The search can take up to a minute and a half.

## Startup Sequence

A number from 1 to 10 that sets the order devices are connected in: **1 connects first**, 10 last, and 5 is the value until you change it. Give a power box or USB hub (a Wanderer Box, for example) a lower number than the devices plugged into it. It applies when Galileo starts, when you switch Pier and when you press **Connect** in the top bar; devices with the same number have no set order among themselves. Galileo pauses between one number and the next (Options > Equipment > Startup settle delay). Connecting a single device with its own button ignores it.

## Name

The filter wheel's name as reported by its driver.

## Description

The driver's description of the filter wheel.

## Current filter

The filter currently in the light path. Choose another from the list and press **Change** to move the wheel.

## Change

Rotates the wheel to the filter chosen in the box to its left. Galileo waits for the wheel to stop. If the focuser has a saved offset for that filter (see Focus › Filter Offsets), it is applied by sequences when they change filter.

## Filters

The slots of the wheel in order, with the name each is given by the driver. Names come from the wheel's own configuration (in the ASCOM driver or INDI properties), not from Galileo.

## Filter name

The list of filter names, one per wheel position, starting from position 1.

## Settings

Filter-wheel-specific driver settings. None are available.

## Delete

Disconnects the filter wheel and forgets its saved settings for the selected Pier, after asking. The page goes back to blank defaults, so you can set up a different device.
