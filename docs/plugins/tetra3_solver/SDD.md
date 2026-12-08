# tetra3 Solver Plugin — SDD (Software Design Description)

| | |
|---|---|
| **Project** | Galileo — tetra3 Solver Plugin |
| **Document** | SDD (Software Design Description), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-12-07 |
| **Upstream documents** | [PSD](PSD.md), [SRS](SRS.md) |
| **Parent project** | [Galileo Core SDD](../../SDD.md) |
| **Downstream document** | RTM ([RTM.md](RTM.md)) |

---

## 1. Overview

The plugin (`Galileo-Plugins/tetra3_solver`, entry class `Tetra3SolverPlugin`) registers its solver backend(s) with `PluginContext.register_solver_backend` (`PLUG-220`) and an Options page with `build_options_page` (`PLUG-170`). It imports core only through `galileo.platesolve` (`SolverBackend`, `SolveResult`, `SolverParams`) and helpers in `galileo.platesolve_solvers`, `galileo.net` and `galileo.platform`.

## 2. Modules

- **`backend`** — `Tetra3Backend(SolverBackend)`: `solve` runs `_solve` on a worker thread (the library cannot be interrupted, so a stopped solve is abandoned) with a timeout; centroids via `tetra3.get_centroids_from_image`, then `solve_from_centroids`. `patch_numpy_for_tetra3` restores `np.math` for NumPy 2. Satisfies `T3S-010`, `T3S-020`.
- **`settings`** — `Tetra3Settings` over `PluginSettings`: `database` (a path set by hand) and `databases` (built ones with their `min_fov`/`max_fov`); `choose_database` implements `T3S-030`. Satisfies `T3S-030`, `T3S-040`.
- **`database`** — moved from core's `galileo.tetra3_db`. `plan_databases` derives each Pier's image-width field of view from its tubes and cameras, groups Piers with the same range and picks the catalogue; `DatabaseBuilder` runs `build_databases` in a spawned child process so a build that can take hours is cancellable and does not compete with the UI, reporting through a queue polled from a timer. The catalogue is kept in `<data dir>/tetra3/` and tetra3 is pointed at it by temporarily re-pointing its module's `__file__`. Satisfies `T3S-050`.
- **`ui`** — `SettingsPage` (Options > Tetra3): database path, Pier picker, Save, Generate and Cancel, polling the builder and recording each finished database with `add_database`. Help: `help/plugin.Tetra3SolverPlugin.md`.
