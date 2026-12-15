<!-- order: 24 -->
# AutoConfigure

AutoConfigure finds the selected Pier's equipment on one INDI or Alpaca server, saves it as the Pier's device configuration and connects it. Where the server has more than one device of a kind you are asked which to use. Cancel at any point and nothing is changed.

## Driver

Whether the server speaks INDI or ASCOM Alpaca. Changing it fills in that protocol's usual port.

## Server

The name or address of the computer running the INDI server or Alpaca server.

## Port

The server's port (INDI usually 7624, Alpaca usually 32323).

## Camera

Tick if the server has the imaging camera. The device found is saved as the Pier's primary camera.

## Mount

Tick if the server has the mount.

## Filter Wheel

Tick if the server has a filter wheel.

## Focuser

Tick if the server has a focuser.

## Rotator

Tick if the server has a rotator.

## Dome

Tick if the server has a dome.

## Flat Panel

Tick if the server has a flat panel or dust cap.

## Switch

Tick if the server has a power box or switch device.

## Detect

Looks on the server for each ticked kind of equipment. A kind with one device is taken at once; a kind with several asks you to choose. When every kind has been looked at, the devices found are saved to the Pier and connected, and a summary lists what was found and what was not. A device already saved for the Pier is replaced by the one found.

## Cancel

Stops AutoConfigure. Nothing is saved or connected.
