# tetra3 Solver Plugin — SRS (Software Requirements Specification)

| | |
|---|---|
| **Project** | Galileo — tetra3 Solver Plugin |
| **Document** | SRS (Software Requirements Specification), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-12-07 |
| **Upstream document** | [PSD](PSD.md) |
| **Parent project** | [Galileo Core SRS](../../SRS.md) |
| **Downstream documents** | SDD ([SDD.md](SDD.md)), RTM ([RTM.md](RTM.md)) |

---

## 1. Conventions

`<DOMAIN>-<###>` in increments of 10. Priority MVP / P2 / P3 as in [core SRS §1.4](../../SRS.md#14-priority-convention).

## 2. Requirements — `T3S`

| ID | Requirement | Priority |
|---|---|---|
| T3S-010 | The plugin shall register a solver backend (`PLUG-220`) that, when selected, centroids the frame and solves it in-process with tetra3 against the chosen database, using the field-of-view hint (the frame's height, converted to width) and ignoring the position hint, and shall report the image centre, roll and scale (field of view over image width), and the CD matrix fitted to the matched catalogue stars, which also tells a mirrored image apart. The database shall be loaded once per file and reused. | P2 |
| T3S-020 | The backend shall use the key `tetra3` saved by earlier versions of Galileo, work with no internet connection, report itself unavailable with an install instruction when the tetra3 package is missing, and report failure with a reason (no match, too few stars, timeout, no image) rather than raising. | P2 |
| T3S-030 | The database to solve with shall be, in order: one the user set by hand; the built database whose range of fields of view holds the frame's (or lies nearest it), skipping files no longer on disk; otherwise tetra3's own. | P2 |
| T3S-040 | All plugin configuration shall be stored in the shared database through plugin settings (`PLUG-150`); stored values that are malformed shall be ignored rather than raise. | P2 |
| T3S-050 | The plugin shall build tetra3 star-pattern databases matched to the fields of view of the Piers' optical tubes and cameras, for one Pier chosen on its Options page or for all Piers of all Observatories. The build shall run in the background in a separate process, shall be cancellable, shall reuse an existing database and a downloaded star catalogue (Hipparcos for fields of 3° and wider, Tycho below), shall write each database under a temporary name and rename it when complete, and shall remember each database it builds with the range of fields it covers so `T3S-030` can choose it. | P2 |
