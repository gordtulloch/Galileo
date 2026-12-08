# tetra3 Solver Plugin — PSD (Project Scope Document)

| | |
|---|---|
| **Project** | Galileo — tetra3 Solver Plugin |
| **Document** | PSD (Project Scope Document), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-12-07 |
| **Parent project** | [Galileo Core PSD](../../PSD.md) |
| **Downstream documents** | SRS ([SRS.md](SRS.md)), SDD ([SDD.md](SDD.md)), RTM ([RTM.md](RTM.md)) |

---

## 1. Purpose

This document scopes the **tetra3 Solver Plugin**: a first-party, optional Galileo plugin that adds ESA's [tetra3](https://github.com/esa/tetra3) "lost in space" plate solver beside ASTAP, with an Options > Tetra3 page to choose a star-pattern database and to build ones matched to each Pier's field of view. tetra3 used to be built into Galileo; extracting it keeps its git-pinned, non-PyPI dependency out of core and lets users who never use it skip it.

## 2. Goals

| # | Goal |
|---|---|
| G1 | Offer tetra3 as a selectable solver under Options > Solve and on the Solve screen once installed and enabled (`T3S-010`, `T3S-020`). |
| G2 | Keep the key `tetra3`, so a solver choice saved before extraction works again after installing the plugin (`T3S-020`). |
| G3 | Pick the built database that suits the frame (`T3S-030`). |
| G4 | Keep all configuration in Galileo's database (`T3S-040`). |
| G5 | Build databases matched to each Pier's optics (`T3S-050`, formerly core `PLT-090`). |

## 3. Non-Goals

- Settings from the old built-in tetra3 (the per-Pier database path) are not migrated; the old `solver_settings.tetra3_database` column stays in the schema, unused.
- tetra3 itself is not vendored: the plugin declares it as a pinned requirement (`plugin.toml` `requires`, `PLUG-200`) installed into the plugin's own folder.

## 4. Dependencies on Galileo Core

| Core capability | Core requirement | Use |
|---|---|---|
| Solver backend registration | `PLUG-220` | `Tetra3Backend` |
| Plugin settings in the database | `PLUG-150` | All configuration |
| Plugin Options page | `PLUG-170` | Options > Tetra3 |
| Plugin requirements | `PLUG-200` | tetra3 package |
| Plate-solve result semantics | `PLT-010`–`PLT-060` | `SolveResult` |
| Pier, optical tube and camera records | `PROF`, `OBS` | Field-of-view planning |

## 5. Functional Requirement Domains

| ID Prefix | Domain | Priority |
|---|---|---|
| `T3S` | tetra3 Solver backend(s) and Options page | P2 |
