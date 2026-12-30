<!-- order: 37 -->
# Dome

The Dome page controls an observatory dome or roll-off roof shutter, shows its state, and reports whether the whole observatory is ready to image. Sessions use it to open the shutter at the start of the night and close it at the end or when conditions turn unsafe.

Set-up: choose the **Driver**, **Server**, press **Scan**, pick the dome, **Connect**. Each change is saved as you make it, under the Pier selected in the top bar; there is no Save button.

**If an INDI device does not connect** and it uses a serial port, Galileo turns on the driver's **Auto Search**, has it scan the serial ports and connects again. The status bar and a progress window say what is being tried and which port answered. The search can take up to a minute and a half.

## Startup Sequence

A number from 1 to 10 that sets the order devices are connected in: **1 connects first**, 10 last, and 5 is the value until you change it. Give a power box or USB hub (a Wanderer Box, for example) a lower number than the devices plugged into it. It applies when Galileo starts, when you switch Pier and when you press **Connect** in the top bar; devices with the same number have no set order among themselves. Galileo pauses between one number and the next (Options > Equipment > Startup settle delay). Connecting a single device with its own button ignores it.

## Shutter

The shutter's state in large type: Open, Closed, Opening, Closing or Error. — means unknown or not connected.

## Azimuth

Where the dome slit is pointing, in degrees from north through east. A dome that follows the telescope keeps this in step with the mount; a roll-off roof has no azimuth.

## Motion

Opens and closes the shutter. An INDI roll-off roof with no separate shutter is opened by unparking it and closed by parking it; the state reads Closed only once the roof has finished closing. While a roof or dome command is running, **Open**, **Close** and **Park** are greyed out; **Abort** still works.

## Open

Opens the dome shutter. Only do this when the weather is safe; if a safety monitor is connected and reports unsafe, sequences will refuse to open it.

## Close

Closes the dome shutter. Use it when you are done, or whenever rain, wind or cloud threaten.

## Park

Moves the dome to its park position.

## Abort

Stops the dome moving immediately, whatever it was doing.

## Park status

Whether the dome is at its park position.

## Slaving

Makes the dome follow the telescope. Once a dome and a mount are both connected, the dome is slewed to the mount's azimuth whenever the mount is tracking and the dome has fallen more than a couple of degrees behind. Nothing moves while the mount is parked, slewing or not tracking.

## Slave dome to mount

Turns azimuth slaving on or off for this Pier. Leave it off for a dome run by independent third-party slaving hardware or software, so the two never fight over the dome.

## Open/close dome with sessions

When ticked, a session opens the shutter as it starts and closes the shutter and parks the dome as it ends (even if it was stopped or failed). Before closing, every mount under the roof is parked and confirmed parked; if one cannot be confirmed (not connected, park failed, or no park status) the roof is **left open** and you are alerted. It is also left open while another Pier is imaging under it. The **Close** button on this page does none of these checks. Unsafe conditions also park and close by themselves: see the Safety page. The shutter also stays open through a meridian flip, and the dome re-follows the mount afterwards. Off by default; the Dome Open / Close / Sync blocks work either way.

## Slaving status

Whether slaving is off, waiting for a mount or for the mount to start tracking, or the azimuth the dome was last sent to.

## Sync to mount

Slews the dome to the mount's current azimuth once, even if slaving is off. The same thing the Dome Sync session block does.

## Observatory Status

A read-only summary of whether the observatory is safe to open and use.

## Dome

The dome's own status: connected, shutter state and any fault. The coloured square is green when fine, amber when something needs attention, red on a fault.

## Weather

The state of the safety device (weather station or safety monitor). Red means conditions are unsafe, and the dome will not be opened.

## Observatory Ready

An overall verdict: Ready only when the dome is connected and the weather is safe.

## Delete

Disconnects the dome and forgets its saved settings for the selected Pier, after asking. The page goes back to blank defaults, so you can set up a different device.
