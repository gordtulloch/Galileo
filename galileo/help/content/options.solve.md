<!-- order: 95 -->
# Solve settings

How Galileo runs the plate solver on the current Pier. Plate solving works out exactly where an image is pointing by matching its stars against a catalog. Galileo has ASTAP built in; tetra3, astrometry.net (local and the nova.astrometry.net web service) and Skyshot are plugins you install under Options › Plugins. These are saved per Pier; each change is saved as you make it. They apply to solves from the Solve screen, the Imaging screen's Annotate, and sequences.

## Solver

Which solver Galileo uses by default: **ASTAP** (local, fast, needs its star database), or one a plugin has added: **tetra3 (ESA, local)** (Tetra3 plugin), **astrometry.net (local solve-field)** and **nova.astrometry.net (web)** (Astrometry.net plugin), or **Skyshot (blind, local)** (Skyshot Solver plugin). Each plugin sets itself up on its own page in Options, and its solver appears here once the plugin is installed and enabled. A solver you chose before it became a plugin shows as unavailable until you install its plugin. The Solve screen's *Solver Mode* can override this for a single run.

## ASTAP executable

The path to the ASTAP program. Leave blank to have Galileo find it on your PATH or in its usual install folder. Set it if ASTAP is somewhere unusual or you have more than one version.

## Browse

Choose the ASTAP program with a file dialog.

## Field-of-view hint

How wide a field the solver should expect, in degrees. Leave at **Auto (from optical train)** to have Galileo work it out from the selected optics' focal length and the camera's pixel size; set a number to override it.

## Search radius

How far from the hinted position, in degrees, the solver searches. A small radius solves quickly when you know roughly where you are pointing; a large one finds the answer when you do not. 

## Downsample

Shrinks the image by this factor before solving. Faster, slightly less precise. **Auto** lets the solver choose (ASTAP picks a factor itself, which is what ASTAP does when you open an image in it); **1** solves at full resolution; 2 or more force that factor. A forced factor can lose too many stars on a small or already-binned image, so if ASTAP solves an image on its own but not from Galileo, set this back to Auto.

## ASTAP options

Extra command-line options passed to ASTAP, after the ones Galileo adds (`-f`, `-update`, `-o`, and `-fov`, `-z`, `-ra`/`-spd`/`-r` from the settings above). Separate them with spaces, for example `-d /path/to/star/database -s 500`. An option you repeat here replaces Galileo's own, so `-z 4` or `-r 90` wins; `-f` and `-o` cannot be changed, because Galileo reads ASTAP's answer from them. Use it for ASTAP's star database (`-d`), the maximum star count (`-s`) or the tolerance (`-t`); see ASTAP's command-line documentation. Used only when the solver is ASTAP. If a solve with a position hint fails, Galileo retries once without its position hint, so ASTAP reads the position from the image header instead.
