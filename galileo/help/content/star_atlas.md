<!-- order: 10 -->
# Star Atlas

The Star Atlas is a planetarium: a live map of the sky as seen from your observatory, with stars, deep-sky objects, the Sun, Moon and planets, and the position of each telescope. Use it to see what is up, find an object, and send your mount to it.

**Left:** the time, site and display options (hide them with **Hide Controls**). **Rest of the screen:** the sky map. Right-click an object and choose **Info** for its details.

**On the map:** click an object to identify it; double-click to centre and track it; drag to pan; scroll to zoom. Right-click an object for *Info*, *Goto*, *Sync*, *Add to Session*, *Save to Targets* or *Park*/*Unpark* the mount, or right-click empty sky to Goto that point.

The site follows the Observatory selected in the top bar; edit it there for a permanent change.

## Sky View

The controls on the left that change what the map shows and when.

## Sky map

The sky as seen from the site at the chosen time. Click to select, double-click to centre and track, drag to pan, scroll to zoom. Right-click for the Goto / Sync / Add to Session / Save to Targets / Park-Unpark menu. Every object on your Targets list is always plotted, in orange with its name, whatever catalogs, magnitude limit and Show choices are set; saving or removing a target updates the map at once. The current object of each Pier (what you chose with **Select** on Search or What's Up Tonight, or by clicking an object here) is plotted the same way, in yellow, so an object from a catalog that is switched off, such as an IC object, is not an empty patch of sky; it does not have to be saved as a target first.

## Find

Type the name of a star, planet or deep-sky object (for example Vega, Jupiter or M31) and press Enter. The whole catalog is searched, whatever catalogs are switched on, and spaces don't matter (ngc281 is NGC 281). If you type an object's exact number, longer numbers that start with it (NGC 2810 for NGC 281) are not matched. Every object the text could mean is plotted on the map as an object of its type, in yellow with its name, however faint it is and whatever catalogs are switched on, so you can see which is which. The best match is centred and selected; click any other yellow object to select it instead, and use its buttons (Add to Session, Save, set as the current object) to designate the one you meant. Searching again replaces them, and pressing Enter on an empty box clears them. If nothing matches, the status bar says so; if the best match is below the horizon at the chosen time and place, it tells you that too.

## Time (Local)

The date and time shown, in your local time. Editing it turns **Live** off so the map stays where you put it.

## Step time

Moves the time by minus one day, minus one hour, plus one hour or plus one day. Handy for watching an object rise or for checking tomorrow night.

## Live (follow the clock)

When ticked, the map follows the computer's clock and moves with the sky. Untick it (or edit the time) to freeze on a particular moment.

## Latitude

The latitude of the viewing site, in degrees (north positive). It comes from the Observatory selected in the top bar, but you can look from anywhere by editing it here.

## Longitude

The longitude of the viewing site, in degrees (east positive).

## Star magnitude limit

How faint the stars drawn can be. Lower numbers show only the brightest stars; higher show more. 6 is roughly what the unaided eye sees from a dark site.

## Deep-sky magnitude limit

How faint the deep-sky objects (galaxies, nebulae, clusters) drawn can be. Objects with no listed magnitude, such as NGC 281 (the Pacman Nebula), are always drawn when their catalog is switched on.

## Sky survey

Draws real sky behind the map: Axel Mellinger's all-sky Milky Way photo-mosaic, one continuous picture so the background is even across the sky, with more detail as you zoom in. Zoomed in past a 3° field it downloads nothing new and shows what it already has, so panning stays smooth. Tiles are downloaded as they come into view and kept on this computer, up to 1 GB. A blurry patch sharpens when its tile arrives, and offline you see whatever has been seen before. It fades out as a daylight sky brightens. Credit: Mellinger color optical survey - (c) Axel Mellinger, via CDS.

## Coordinate grid

Draws lines of right ascension and declination.

## Constellation boundaries

Draws the official borders between constellations. Off by default.

## Constellation outlines

Draws the stick-figure patterns that join the main stars of each constellation.

## Abbreviate constellation names

Uses the standard three-letter abbreviations (Ori, UMa…) instead of full names, to reduce clutter.

## Deep-sky objects

Shows galaxies, nebulae and star clusters from the catalogs listed below.

## Sun, Moon & planets

Shows the Sun, the Moon (with its phase) and the planets.

## Labels

Shows names beside objects on the map.

## Ground

Hides everything below 0° altitude behind a landscape, as if you were standing outside: no stars, photographs, grid or labels show through. The landscape is made up, not your site, and gets lighter with a daylight sky. Your selected object and telescope markers still show, so you can tell where they are. Turn this off to see the sky below the horizon.

## Daylight sky

Brightens the sky background when the Sun is up (or twilight), as the real sky would look. Off by default, so the background stays dark.

## Horizon

Fills what the horizon profile for this Observatory blocks, from 0° up to the profile, in transparent red. The profile is set in Options › Star Atlas; with none set there is nothing to fill.

## Field of view

Draws the field of view of the selected Pier's camera and telescope as a rectangle on the sky, centred on the current object, so you can see how a target would frame.

## Comets

Shows comets on the map. Their orbital elements are downloaded the first time you turn this on and refreshed when stale.

## Asteroids

Shows asteroids on the map, from downloaded orbital elements that are cached and refreshed when stale.

## Satellites

Shows Earth satellites (including the space station) for the Observatory's location and the time on the map.

## Telescope markers

Draws a marker for where each Pier's telescope is pointing right now, so you can see where your mounts are looking.

## Catalogs

Which catalogs are drawn, with the number of objects in each: Messier, Caldwell, NGC and IC, and any a plugin adds. Press **+** to add one, or **×** beside a catalog to remove it.

With the VSTarget plugin enabled there are two variable star catalogs, drawn as orange ringed dots (plain dots when more than a thousand are in view, and named when 150 or fewer are). They are not affected by the magnitude sliders. Click one, or search for it, to go to it, add it to a session or save it as a target.

- **AAVSO targets**: the AAVSO Target Tool's list for the observing sections ticked on Science > VS Targets. It needs your Target Tool API key (Options > Plugins > VSTarget), and is downloaded again when more than a day old.
- **VSX variables**: every star in AAVSO's Variable Star Index at least as bright as **VSX faintest magnitude** (Options > Plugins > VSTarget, 8 by default), from VizieR's copy. It is downloaded again after 30 days.

A catalog is downloaded the first time you add it and shows "loading…" until it arrives. If it cannot be downloaded it shows "not loaded": hover over that for the reason (a failed search says it too). It is tried again when you come back to the Star Atlas, or when you remove it and add it again.

## Add catalog

Choose another catalog to draw on the map.

## Remove catalog

Stops drawing this catalog's objects on the map.

## Hide Controls

Hides the Sky View controls on the left so the map fills nearly the whole screen. The button then reads **Show Controls**.

## Info

Right-click an object and choose Info to open a dialog with its name (and catalog designation), type, magnitude, constellation, RA and Dec (J2000), and its altitude and azimuth at the time shown (altitude is negative below the horizon).

## Goto

Slews the current Pier's mount to the object. Greyed out while the mount is parked. The mount must be connected and unparked, and the target above any limits set on the Mount page. The object becomes the Pier's current object.

## Goto and Centre

Slews the current Pier's mount to the object (or the sky point you right-clicked), and when the slew has finished and tracking is on, starts a capture-and-solve on the Solve screen. The solve uses that screen's settings, so the action chosen there (sync, or slew back to the target until close enough) is what actually centres the object. Needs the same mount conditions as Goto, plus a connected camera; if the mount never settles, no solve is started. The object becomes the Pier's current object.

## Sync

Tells the current Pier's mount that it is pointing at the selected object. Use it after centring the object by eye or plate solve, to correct the mount's pointing model.

## Add to Session

Creates a new session on Planning › Sessions that already contains a Target block for the selected object.

## Park

The right-click menu entry parks or unparks the current Pier's mount, whichever is next: it reads **Park** while the mount is unparked and **Unpark** while it is parked, and updates every few seconds. It does not depend on the selected object. Disabled when no mount is connected.

## Save to Targets

Keeps the selected star or deep-sky object on Planning › Targets. A saved target is always plotted on the map (orange, with its name) whatever catalogs and magnitude limit are set, and on the mobile apps' atlases. Greyed out for planets, comets, asteroids and satellites, which move, so a saved position would be wrong.

## Remove from Targets

Shown instead of Save to Targets when the object is already on the Targets list; takes it off the list and off the map's always-plotted objects.
