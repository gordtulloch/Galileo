# astrometry.net Solver Plugin — SRS (Software Requirements Specification)

| | |
|---|---|
| **Project** | Galileo — astrometry.net Solver Plugin |
| **Document** | SRS (Software Requirements Specification), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-12-07 |
| **Upstream document** | [PSD](PSD.md) |
| **Parent project** | [Galileo Core SRS](../../SRS.md) |
| **Downstream documents** | SDD ([SDD.md](SDD.md)), RTM ([RTM.md](RTM.md)) |

---

## 1. Conventions

`<DOMAIN>-<###>` in increments of 10. Priority MVP / P2 / P3 as in [core SRS §1.4](../../SRS.md#14-priority-convention).

## 2. Requirements — `AST`

| ID | Requirement | Priority |
|---|---|---|
| AST-010 | The plugin shall register two solver backends (`PLUG-220`). The local one shall run `solve-field` on the frame with the field-of-view, downsample and position hints, in a scratch folder removed afterwards, and read the solution from the WCS file it writes. The web one shall log in to nova.astrometry.net with the API key, upload the frame privately with the hints, poll the submission and job, and read the job's WCS file (uploaded with a central reference pixel) so the CD matrix is reported, falling back to the job's calibration, without one, if the file cannot be fetched. Each shall report failure with a reason (no solution, missing program or key, timeout, network error) rather than raising. | P2 |
| AST-020 | The backends shall use the keys `astrometry_local` and `astrometry_web` saved by earlier versions of Galileo. The local one shall work offline and be available only when `solve-field` is set or on `PATH`; the web one shall be marked as needing internet and be available only with an API key. | P2 |
| AST-030 | The `solve-field` path and API key shall be stored in the shared database through plugin settings (`PLUG-150`), set on an Options > Astrometry.net page, and be the same for every Pier. | P2 |
