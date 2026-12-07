# astrometry.net Solver Plugin — PSD (Project Scope Document)

| | |
|---|---|
| **Project** | Galileo — astrometry.net Solver Plugin |
| **Document** | PSD (Project Scope Document), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-12-07 |
| **Parent project** | [Galileo Core PSD](../../PSD.md) |
| **Downstream documents** | SRS ([SRS.md](SRS.md)), SDD ([SDD.md](SDD.md)), RTM ([RTM.md](RTM.md)) |

---

## 1. Purpose

This document scopes the **astrometry.net Solver Plugin**: a first-party, optional Galileo plugin that adds astrometry.net plate solving beside ASTAP as two solvers: a local `solve-field` installation, and the nova.astrometry.net web service. Both used to be built into Galileo.

## 2. Goals

| # | Goal |
|---|---|
| G1 | Offer both solvers under Options > Solve and on the Solve screen once installed and enabled (`AST-010`). |
| G2 | Keep the keys `astrometry_local` and `astrometry_web`, so a choice saved before extraction works again after installing the plugin (`AST-020`). |
| G3 | Keep all configuration in Galileo's database (`AST-030`). |

## 3. Non-Goals

- The old per-Pier solve-field path and API key are not migrated; the old `solver_settings` columns stay in the schema, unused. The settings are now the same for every Pier.
- The plugin does not install `solve-field` or its index files.

## 4. Dependencies on Galileo Core

| Core capability | Core requirement | Use |
|---|---|---|
| Solver backend registration | `PLUG-220` | `LocalBackend`, `NovaBackend` |
| Plugin settings in the database | `PLUG-150` | All configuration |
| Plugin Options page | `PLUG-170` | Options > Astrometry.net |
| Plate-solve result semantics | `PLT-010`–`PLT-060` | `SolveResult`, search hint and parameters |

## 5. Functional Requirement Domains

| ID Prefix | Domain | Priority |
|---|---|---|
| `AST` | astrometry.net Solver backend(s) and Options page | P2 |
