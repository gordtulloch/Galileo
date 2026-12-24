# Common controls

Controls that appear on many screens. A screen's own help takes precedence over
this page, so a screen can describe its version of a control in more detail.

## Driver

Which protocol Galileo uses to talk to this device: **Alpaca** (ASCOM Alpaca over HTTP, which is how Windows ASCOM drivers, ASCOM Remote and many smart telescopes such as the Seestar are reached) or **INDI** (an INDI server, typically running on a Raspberry Pi, StellarMate or similar).

Changing the driver also resets **Port** to that protocol's usual value.

## Server

The network name or IP address of the computer running the Alpaca bridge or INDI server, for example `seestar.local` or `192.168.1.50`. On Equipment pages it starts as `localhost` (a server on this computer) until you enter something else or a server you entered on another page is filled in. If you replicate settings between Galileo nodes, enter the computer's real name or LAN address instead, because `localhost` means a different computer on each node.

## Port

The TCP port of the Alpaca or INDI server. INDI almost always uses **7624**. Alpaca has no single standard: 32323 for a Seestar's bridge, 11111 for ASCOM Remote and the ASCOM simulators, or whatever your device's own documentation says. A wrong port shows up as a "connection refused" message in the log.

## Scan

Asks the server at **Server**:**Port** which devices of this type it offers and fills the **Device** list with them. The result (or the reason it failed) is written to Galileo's log (use **View Log**).

## Device

The specific device to use, chosen from the list filled by **Scan**. You can also type a device name directly if you know it. Choosing a device shows its driver details without connecting it.

## Connect

Connects to the selected **Device**. The button only affects this device; the **Connect** button in the top bar connects every device configured for the current Pier at once.

## Disconnect

Closes the connection to this device. The top-bar button disconnects every device on the current Pier (but not the Observatory's safety devices, which have their own Disconnect on the Safety page).

## Remove

Removes this extra device panel. The saved settings for it are deleted straight away. The first (primary) panel cannot be removed.

## Add another device

Adds another panel for a second device of the same type that shares this page's Driver / Server / Port connection, for example a second focuser on the same INDI server.

## Save

Stores this page's settings so they are restored the next time you open Galileo. Nothing is remembered until you press Save. (The Equipment screens have no Save button: they store each change as soon as you leave the field, under the Observatory and Pier selected in the top bar. If no Pier exists yet, create one from the top bar first.)

## Driver info

The description string the driver reports about itself (its manufacturer and model, as far as the driver says). Shown once the device is selected or connected.

## Driver version

The version number the driver reports. Useful when reporting a problem or checking that a driver update took effect.

## Event notices

Small panels that appear over the top-right corner of the window whenever something significant happens: an exposure starts, a slew begins or ends, a plate solve resolves or fails, an autofocus finishes, equipment connects or disconnects, guiding changes state, a session starts or ends, conditions turn unsafe, or a slew is requested to a target below the horizon or inside your horizon obstructions. Each closes itself after 10 seconds, or click the **×** in its corner. Only the Pier selected in the top bar is announced (messages that concern no particular Pier always show), so check the Dashboard or **View Log** for what the others are doing. They replace the log panes the screens used to have; nothing is announced while Galileo is still starting up. For full detail use **View Log**.

## Fit

Zooms the picture so the whole frame fits in its window.

## 1:1

Shows the frame at actual size — one image pixel per screen pixel. The best view for judging star shapes and noise.

## Zoom in

Enlarges the picture by 25%. The mouse wheel also zooms.

## Zoom out

Shrinks the picture by 20%.

## Help

Opens this help window on the current screen. **F1** does the same for the control that has focus. For help on any single control, press **Shift+F1** (or "Point at a control…" in this window) and click it. Hovering a control also shows a short description.

## View Log

The page-of-text button at the bottom of the sidebar opens a window showing this run's full log file (`galileo_<date>.log`, reset each time Galileo starts), including debugging detail and error tracebacks. Choose how much to show with the level box (Debug, Info, Warnings or Errors only; a traceback stays with its error line), type in the search box to show only matching lines, and leave **Auto-refresh** ticked to follow new lines as they are written. **Copy** puts the lines shown on the clipboard, handy when reporting a problem, and **Open Folder** opens the folder holding the log files.

## Community & support

The speech-bubble button at the bottom of the sidebar, beside Help, opens a menu of community links in your web browser: **Ask the community** (a new question in GitHub Discussions), **Browse discussions**, **Suggest a feature**, and **Report a problem**. Report a problem opens the bug-report form with your Galileo version, operating system, Python version and the screen you were on already filled in. Nothing is sent from Galileo itself; you review and submit the form in your browser.

## Acknowledge safety stop

In the banner under the top bar after a protective stop. It confirms you have seen what happened so that things may be started again. The button is greyed out while conditions are unsafe or have not been safe for long enough (the **Safe for** time on Equipment > Safety); the banner says why and roughly how long is left. The wait starts again if Galileo is restarted. Turning off **Park and stop when unsafe** does not clear a stop already in force. Acknowledging starts nothing by itself. The banner also says what could not be secured. With no safety device registered there is no safety system: no stop, no banner, and a stop left over from a removed device is cleared.
