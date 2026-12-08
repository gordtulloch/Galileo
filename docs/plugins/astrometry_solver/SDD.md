# astrometry.net Solver Plugin — SDD (Software Design Description)

| | |
|---|---|
| **Project** | Galileo — astrometry.net Solver Plugin |
| **Document** | SDD (Software Design Description), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-12-07 |
| **Upstream documents** | [PSD](PSD.md), [SRS](SRS.md) |
| **Parent project** | [Galileo Core SDD](../../SDD.md) |
| **Downstream document** | RTM ([RTM.md](RTM.md)) |

---

## 1. Overview

The plugin (`Galileo-Plugins/astrometry_solver`, entry class `AstrometrySolverPlugin`) registers its solver backend(s) with `PluginContext.register_solver_backend` (`PLUG-220`) and an Options page with `build_options_page` (`PLUG-170`). It imports core only through `galileo.platesolve` (`SolverBackend`, `SolveResult`, `SolverParams`) and helpers in `galileo.platesolve_solvers`, `galileo.net` and `galileo.platform`.

## 2. Modules

- **`backend`** — `LocalBackend` and `NovaBackend` (`SolverBackend` subclasses) and `result_from_wcs`. Process start-up reuses core's `_start_process`; the web calls reuse `galileo.net`. Satisfies `AST-010`, `AST-020`.
- **`settings`** — `AstrometrySettings` over `PluginSettings`: `solve_field`, `api_key`. Satisfies `AST-030`.
- **`ui`** — `SettingsPage` (Options > Astrometry.net). Help: `help/plugin.AstrometrySolverPlugin.md`.
