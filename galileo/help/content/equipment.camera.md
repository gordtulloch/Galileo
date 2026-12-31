<!-- order: 30 -->
# Camera

The Camera page connects Galileo to the camera (or cameras) that take your images and records what Galileo needs to know about its sensor. Imaging, Focus, Plate Solve and sessions all use the cameras connected here.

The first row (Driver, Server, Port, Scan) is shared by every camera panel. Below it each camera has its own panel with its own Device and Connect button. A one-shot-colour camera, a mono guide camera, or a telescope with two cameras (such as a Seestar's wide and tele cameras) each get a panel.

Typical set-up: choose the **Driver**, enter the **Server**, press **Scan**, pick the camera in **Device**, press **Connect**, and check the sensor details below; each change is saved as you make it. While a device is connected its button reads **Disconnect** (also when it was connected from the top bar or at start-up); press it to disconnect that device.

**If an INDI device does not connect** and it uses a serial port, Galileo turns on the driver's **Auto Search**, has it scan the serial ports and connects again. The status bar and a progress window say what is being tried and which port answered. The search can take up to a minute and a half.

## Startup Sequence

A number from 1 to 10 that sets the order devices are connected in: **1 connects first**, 10 last, and 5 is the value until you change it. Give a power box or USB hub (a Wanderer Box, for example) a lower number than the devices plugged into it. It applies when Galileo starts, when you switch Pier and when you press **Connect** in the top bar; devices with the same number have no set order among themselves. Galileo pauses between one number and the next (Options > Equipment > Startup settle delay). Connecting a single device with its own button ignores it.

## Pixel size

The size of one sensor pixel, in micrometres. Together with the telescope's focal length it gives the image scale (arcseconds per pixel), which plate solving and framing depend on. **Download Info** fills it in for most cameras; otherwise copy it from the sensor's datasheet.

## Sensor width

The sensor's width in pixels.

## Sensor height

The sensor's height in pixels.

## Sensor name

The sensor model, read-only, when the driver reports it.

## One-shot colour (OSC)

Tick this for a colour camera. The Imaging screen's **Filter** is then fixed at **OSC**, the filter name its frames and flats are recorded under, so that they are matched. It does not move a filter wheel; leave it unticked if you change filters in front of a colour camera and want their names recorded.

## Bayer pattern

The arrangement of the colour filters on a one-shot-colour sensor, read from the top-left 2×2 pixels (RGGB is the most common). It is recorded in the frames Galileo saves (the BAYERPAT header). The Imaging, Focus and Solve screens work out for themselves whether the camera is colour and which pattern it uses, and show its frames debayered; this setting does not change that. It is ignored for a monochrome camera.

## Max well depth

The sensor's full-well capacity in electrons, from its datasheet. The Flats Assistant uses it to calculate a safe target brightness (ADU) for flat frames. Leave at — (0) if you do not know it.

## Default gain

The gain the Imaging screen's Gain field is set to whenever this camera is selected in the top bar, the Pier changes, or you change a setting on this page. Leave at — to keep the Imaging screen's own default.

## Default offset

The offset the Imaging screen's Offset field is set to, under the same conditions as Default gain. Leave at — to keep the Imaging screen's own default.

## Cool on connect

When ticked, the camera's cooler is switched on as soon as the camera connects (with **Connect**, at start-up, on a Pier switch, or from a remote client), so it can be cooling while you set up everything else. It cools to the **Cooling temperature** beside the box, and **Cooler on** is ticked in the Imaging screen's **Cooling** window. The setting is saved as you tick it; ticking it does not start the cooler of a camera that is already connected. Unticked by default. A camera without a cooler stays connected and the log says cooling could not be started.

## Cooling temperature

The sensor temperature, in °C, that **Cool on connect** cools to (-10 °C until you change it). It is the same value as the **Target** in the Imaging screen's **Cooling** window: change either and the other follows. It is saved when you leave the field; saving does not retarget a cooler that is already running.

## Download Info

Asks the connected camera for its pixel size and sensor dimensions and fills in those fields. Works for Alpaca/ASCOM cameras; for INDI it depends on what the driver reports.

## Add another device

Adds a panel for another camera sharing the same connection, for example a second wide-field camera on a smart telescope. The first panel is the *Primary Camera*.

## Delete

Disconnects the camera and forgets its saved settings for the selected Pier, after asking. The page goes back to blank defaults, so you can set up a different device. Every camera or focuser tab on the page is cleared.
