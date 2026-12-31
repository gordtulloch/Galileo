<!-- order: 14 -->
# Search

Search searches Galileo's catalogs of stars, galaxies, nebulae and clusters, and shows each result as a tile you can act on. Fill in any of the criteria on the left and press **Search**; blank or "Any" criteria are ignored.

Each result tile shows a thumbnail, the object's name and type, its brightness, size, constellation and coordinates, when it rises, transits and sets, and a small chart of its altitude through tonight. The chart and times need the Observatory's latitude and longitude (top bar). Press **Save** on a tile to keep the object on the Targets screen. Click the thumbnail for a full-size view; it is read from the local image cache (see **Download Catalog Images** in Options > Planning) and only fetched from the survey service if it is not there.

## Search Criteria

The filters used by **Search**.

## Object name

Search by name, such as M31 or NGC 7000; spaces, capitals and leading zeros do not matter. When a name is entered the search ignores the other criteria and looks the name up (also in SIMBAD, if it is not in the local database and **Search SIMBAD** is ticked). An object found online is added to the database, so it is kept and always shown here, in What's Up Tonight and in the Star Atlas, whatever the catalog and magnitude settings.

## Search SIMBAD

When ticked (the default), a name that is not in the local database is looked up in SIMBAD, the online astronomical database. This needs an internet connection; if the main SIMBAD server does not answer, its Harvard mirror is tried. Untick it to search only the local database. The setting is remembered.

## Object type

Only objects of this kind: galaxy, nebula, cluster and so on. **Any** does not filter by type.

## Constellation

Only objects inside this IAU constellation.

## Catalog

Only objects in the ticked catalogs (Messier, Caldwell, NGC, IC). With none ticked, every catalog is searched.

## Max magnitude

Only objects at least this bright. Magnitude gets *larger* for fainter objects, so 10 excludes anything dimmer than 10th magnitude. The default of 99 means no limit.

## Min size

Only objects at least this large on the sky, in arcminutes. Useful to match your field of view.

## Max size

Only objects no larger than this, in arcminutes. **No max** means no limit.

## Visible tonight

Only objects that are up tonight at your observatory, using the next three criteria. Needs the Observatory's latitude and longitude; without them this is ignored and a message says so.

## Reach an altitude of

The altitude, in degrees, an object must reach tonight to count as visible. Used only when **Visible tonight** is ticked.

## for at least

How long, in hours, the object must stay above that altitude *continuously*. **Any moment** needs just a single moment above it.

## Min. Moon separation

Excludes objects closer to the Moon than this many degrees at local midnight tonight. **No minimum** turns it off. Needs the Observatory's latitude and longitude.

## Search

Runs the search and fills the list. A message shows how many objects were found.

## Cancel

On the progress window shown while a search runs. It stops the search at once; Esc does the same. Results already listed stay. A SIMBAD lookup that is cancelled adds nothing to the database.

## Add Object Manually

Appears when a search by name finds nothing. It opens a form to type in the object yourself. The object is saved in the database, so later searches find it, and it also shows in What's Up Tonight and the Star Atlas. A saved object cannot yet be edited or removed, so check the coordinates before pressing **OK**.

## Name

(Add Object Manually) The name to save the object under, filled in with what you searched for. It must not already be in the database.

## RA (J2000)

(Add Object Manually) Right ascension in **hours**, as hours, minutes and seconds (05 34 31.9 or 05:34:31.9) or a decimal number of hours.

## Dec (J2000)

(Add Object Manually) Declination in degrees, as degrees, minutes and seconds (+22 00 52) or a decimal number of degrees. Start with - for south.

## Magnitude

(Add Object Manually) Brightness. Leave at 99 if unknown.

## Size

(Add Object Manually) Size on the sky in arcminutes. Leave at 0 if unknown.

## Results

One tile per object found. Use the buttons on the right of a tile: **Select**, **Slew To**, **Goto and Centre** or **Add to Session**.

## Save

The button on a tile that adds the object to Planning › Targets, your list of saved targets. Saving an object that is already there does nothing.

## Select

Makes this the Pier's current object: captured frames are named after it and the Solve screen's Slew to Target slews to it. It is also added to the target list.

## Slew To

Immediately slews the connected mount to this object. Needs a connected mount and the Observatory's location set. The object becomes the Pier's current object.

## Goto and Centre

Slews the connected mount to this object, then plate-solves and re-centres on it once the slew has finished. Needs a connected mount, a solver and the Observatory's location set. The object becomes the Pier's current object.

## Add to Session

Creates a new session on Planning › Sessions that already contains a Target block for this object.
