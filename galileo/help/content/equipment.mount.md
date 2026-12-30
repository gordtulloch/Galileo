<!-- order: 31 -->
# Mount

The Mount page connects Galileo to your telescope mount and shows where it is pointing, with manual controls for slewing, tracking, jogging, parking and safety limits.

Set-up: choose the **Driver**, enter the **Server**, press **Scan**, pick the mount in **Device**, press **Connect**. Each change is saved as you make it, under the Pier selected in the top bar; there is no Save button. Once connected the readouts refresh continuously. While a device is connected its button reads **Disconnect** (also when it was connected from the top bar or at start-up); press it to disconnect that device.

The left side is status and safety (what the mount reports, meridian flip, limits); the right side is control (coordinates to slew to, tracking, and the N/S/E/W pad).

**If an INDI device does not connect** and it uses a serial port, Galileo turns on the driver's **Auto Search**, has it scan the serial ports and connects again. The status bar and a progress window say what is being tried and which port answered. The search can take up to a minute and a half.

## Startup Sequence

A number from 1 to 10 that sets the order devices are connected in: **1 connects first**, 10 last, and 5 is the value until you change it. Give a power box or USB hub (a Wanderer Box, for example) a lower number than the devices plugged into it. It applies when Galileo starts, when you switch Pier and when you press **Connect** in the top bar; devices with the same number have no set order among themselves. Galileo pauses between one number and the next (Options > Equipment > Startup settle delay). Connecting a single device with its own button ignores it.

## Name

The mount's name as reported by its driver.

## Description

The driver's own description of the mount.

## Site latitude

The latitude the mount believes it is at, in degrees (north positive). Pointing and meridian calculations depend on it, so check that it matches your observatory.

## Site longitude

The longitude the mount believes it is at, in degrees (east positive).

## Site elevation

The site height above sea level, in metres, as configured in the mount.

## Sidereal time

The local sidereal time at the mount's site — the right ascension currently on your meridian. An object whose RA equals this is due south (north in the southern hemisphere).

## Epoch

The coordinate system the mount reports in (for example J2000 or "local topocentric"). Coordinates you type are interpreted by the driver in this system.

## Meridian in

How long until the mount's current right ascension crosses the meridian, as hours:minutes:seconds. While it counts down the target is still east of the meridian; once it has passed, the target is west and a meridian flip may be due.

## Right Ascension

Where the mount is pointing in right ascension, in hours, minutes and seconds.

## Declination

Where the mount is pointing in declination, in degrees, minutes and seconds.

## Altitude

How high the mount is pointing above the horizon, in degrees.

## Azimuth

The compass direction the mount is pointing, in degrees from north through east.

## Side of pier

Which side of the pier the telescope is on (East or West), and which way it is pointing. A meridian flip changes the pier side.

## Tracking

Whether the mount is currently tracking the sky, and at what rate.

## Meridian Flip

When a telescope on a German equatorial mount tracks past the meridian, it must swing over to the other side of the pier. This group controls whether Galileo does that for you. The line beneath shows whether the flip is inactive, armed or done, and the pier side.

## Flip if HA >

Tick to let Galileo flip the mount. While the mount is tracking and still on the west side of the pier, Galileo flips it once the hour angle passes the number of degrees in the box beside it (5° is a common choice: it lets the telescope track a little past the meridian first), then resumes tracking. Make sure the cables and the telescope can clear the pier before relying on this. A flip the mount did not perform is not retried for 10 minutes.

## Limits

Safety limits that stop the mount if it points somewhere it should not. They apply on every page and while sequences run. Slew commands whose target is outside the limits are refused with a message in the status bar.

## Enable Alt limits

Turns on the minimum and maximum altitude limits below. If the mount is tracking or slewing outside them, Galileo stops it and says which limit was hit.

## Tracking only

Only enforce the altitude limits while the mount is tracking; a slew in progress is not interrupted. A slew whose target is outside the limits is still refused.

## Min. Alt

The lowest altitude, in degrees, the mount may point at — keeps the telescope away from the horizon, trees or a wall.

## Max. Alt

The highest altitude, in degrees, the mount may point at — useful when the telescope would hit the pier or a dome near the zenith.

## Enable HA limits

Turns on the hour-angle limit: the mount is stopped if it tracks further than the limit from the meridian.

## Max. HA (hours)

How far from the meridian, in hours, the mount may track before being stopped. Set it to protect against the telescope hitting the pier, or a cable wrap.

## Manual Coordinates

Slew the mount to a position typed in. Enter hours/minutes/seconds for right ascension and degrees/minutes/seconds for the others, then press the **Slew** button on that row.

## Target RA

The right ascension to slew to, in hours, minutes and seconds (0–23 h). Press **Slew** on this row or the Target Dec row; both slew to the RA and Dec together.

## Target Dec

The declination to slew to, in degrees, minutes and seconds. A negative degrees value means south; the minutes and seconds are added in that direction.

## Target Alt

The altitude to slew to, in degrees, minutes and seconds. Press **Slew** on this row or the Target Az row.

## Target Az

The azimuth to slew to, in degrees from north through east. Press **Slew** on this row or the Target Alt row.

## Slew

Moves the mount to the coordinates in this row (together with its partner row). Tracking starts automatically when the slew ends. The mount must be connected and unparked; if the target is outside a limit, or blocked, Galileo says so in the status bar instead of moving.

## Manual control

Direct control of tracking, the jog pad, and parking.

## Set tracking rate

Applies the rate chosen in the box beside it to the mount.

## Tracking rate

How fast the mount tracks: **Sidereal** for stars, **Lunar** for the Moon, **Solar** for the Sun, **King** for sidereal corrected for atmospheric refraction. Press **Set tracking rate** to apply it.

## Tracking On

Starts the mount tracking at the chosen rate.

## Tracking Off

Stops the mount's tracking; the sky then drifts across the field. Use it for balancing, or when you do not want the mount following the sky.

## Rate

How fast the N/S/E/W buttons move the mount, from **1** (slowest) to **9** (fastest). On an OnStep mount, level *n* uses OnStep's own slew rate *n*, and 9 is its maximum. Other mounts use the nearest speed they offer. The Imaging page's Mount Nudge has its own Fine / Medium / Coarse speeds.

## N S E W

Hold an arrow button to move the mount north (↑), south (↓), east (→) or west (←), or diagonally (↖ ↗ ↙ ↘, which drive both axes) at the chosen **Rate**; it stops when you release the button (or if the window loses focus). **Stop** also halts it. Directions can be flipped with the *reversed* options below.

## Stop

Stops all jog movement and abandons any slew in progress.

## Home

Sends the mount to its home position, if the driver supports it. Home is the mount's mechanical reference position and is **not** the park position. Where the driver has a homing sensor this searches for home; on mounts such as LX200 OnStep it slews to the stored home position.

## Set Home Position

Makes wherever the mount is pointing right now its home reference (OnStep: reset home). Use it only when the mount really is at its home position, because the mount's alignment is measured from it. Separate from **Set Park Position**. Unavailable while parked, and only on drivers that offer it.

## Park

Moves the mount to its park position and, where the driver supports it, stops tracking. A parked mount refuses slews until it is unparked.

## Unpark

Releases the mount from its parked state so it can slew and track again. The button is greyed out until the mount answers, which can take a few seconds; the rest of the window stays usable.

## Set Park Position

Makes wherever the mount is pointing right now its park position, so the next **Park** returns here. A confirmation dialog appears when the position has been set. Slew the mount to the position you want first. Unavailable while the mount is parked, and only works where the driver supports setting a park position. If the driver or mount refuses, its reason is shown in the status bar, with the mount firmware (where the driver reports it) and the INDI driver version.

On a **ZWO AM3/AM5** over INDI this needs mount firmware 1.3.0 or later and INDI AM5 driver 1.6 or later (added upstream in October 2026; older drivers answer "Parking is not supported" and do not report the firmware). The mount must be in equatorial mode, homed since power-up and not moving. The mount holds only one park position and refuses a second; clear the existing one with ZWO's own software first. Without a stored position, **Park** sends the mount home.

## Park status

Whether the mount is parked.

## Primary reversed

Reverses the east/west buttons. Tick this if pressing E moves the image the wrong way for your optical set-up (for example with a mirror in the light path).

## Secondary reversed

Reverses the north/south buttons, for the same reason as **Primary reversed**.

## Delete

Disconnects the mount and forgets its saved settings for the selected Pier, after asking. The page goes back to blank defaults, so you can set up a different device.
