# astrometry.net Solver Plugin — RTM (Requirements Traceability Matrix)

| | |
|---|---|
| **Project** | Galileo — astrometry.net Solver Plugin |
| **Document** | RTM (Requirements Traceability Matrix), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-12-07 |
| **Upstream documents** | [PSD](PSD.md), [SRS](SRS.md), [SDD](SDD.md) |
| **Parent project** | [Galileo Core RTM](../../RTM.md) |

---

Test Case IDs follow `TC-<requirement ID>`. Tests are in `Galileo-Plugins/astrometry_solver/tests/test_astrometry.py`; they run with no network and no external program.

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `AST-010` | P2 | SDD §2 `backend` | Test | `TC-AST-010` |
| `AST-020` | P2 | SDD §2 `backend` | Test | `TC-AST-020` |
| `AST-030` | P2 | SDD §2 `settings`, `ui` | Test | `TC-AST-030` |
