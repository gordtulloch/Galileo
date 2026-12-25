# INDI Server Plugin — RTM (Requirements Traceability Matrix)

| | |
|---|---|
| **Document** | RTM, v0.5, draft |
| **Date** | 2026-11-29 |
| **Upstream** | [PSD](PSD.md), [SRS](SRS.md), [SDD](SDD.md) |
| **Parent** | [Galileo Core RTM](../../RTM.md) |

Maps each [SRS](SRS.md) requirement to its SDD component and test case. Test IDs are `TC-<requirement-ID>`.

**Status:** plugin test cases are in `indi_server/tests/` in the [Galileo Plugins repository](https://github.com/gordtulloch/Galileo-Plugins) (`test_packages.py`, `test_server.py`, `test_ui.py`). They use stand-ins for the operating system and a throwaway signing key; none runs a real `indiserver` (two Pier servers were also run by hand with the real 2.2.6 server and simulators on macOS; Linux has not been tried). `ISRV-DRV-050`, `ISRV-PIER-*` and `ISRV-UI-040` are in `test_ui.py` and `test_server.py`. Automated: `ISRV-BIN-010`, `-040`, `-050`, `-080`, `-090`, `-100`, `-110`, `-130`, `-140`; `ISRV-DISC-010`, `-020`; `ISRV-PROC-010`–`070`; `ISRV-DRV-010`, `-020`, `-040`; `ISRV-SUP-020`–`040`; `ISRV-UI-010`–`030`; `ISRV-PERM-010`; `ISRV-NFR-010`–`040`. `ISRV-DRV-030`, `ISRV-SUP-010` and `ISRV-DISC-030` are exercised by those tests without a test ID of their own. `ISRV-BIN-020`–`070`, `ISRV-BIN-120` and `ISRV-BLD-*` are implemented by scripts in `scripts/`; building and installing need a Debian 12 or 13 or Ubuntu 26.04 machine (`ISRV-BLD-120`: a Mac). For `ISRV-BLD-120`, the library bundling and relocation step, the macOS installer and uninstaller, packaging and the index entry were run by hand against a stand-in build tree and Homebrew `Cellar` (the program ran from the installed copy with the build folders removed); a full build of INDI and its drivers has not yet been run. `ISRV-BLD-130` (publishing) was run by hand against a local stand-in for the server and a throwaway key: a first publish, a replacing publish, the previous pair kept, and a tampered server index refused before any upload. Slot selection, the macOS package and the mismatch messages are automated in `test_packages.py` (`ISRV-BIN-040`, `-050`, `-060`, `-090`). `ISRV-BIN-120`, `ISRV-BLD-100` and `ISRV-BLD-110` were checked by hand with a throwaway key. The installer's two modes (`--user` and `--system --user`) were checked by hand with a stand-in package; the relocatable build (`ISRV-BLD-050`, `-070`) has not yet been run, and needs a rebuild on a Debian or Ubuntu machine.

**Coverage:** 65 requirements, 100% mapped to an SDD component.

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `ISRV-BIN-010` | MVP | SDD 2 `settings`, 1.2 | Test | `TC-ISRV-BIN-010` |
| `ISRV-BIN-020` | MVP | SDD 3.3, 1.3 | Test | `TC-ISRV-BIN-020` |
| `ISRV-BIN-030` | MVP | SDD 4 build script | Inspection | `TC-ISRV-BIN-030` |
| `ISRV-BIN-040` | MVP | SDD 2 `packages`, 3.2, 5 | Test | `TC-ISRV-BIN-040` |
| `ISRV-BIN-050` | MVP | SDD 2 `packages`, 5 | Test | `TC-ISRV-BIN-050` |
| `ISRV-BIN-060` | MVP | SDD 4 `install.sh` | Test | `TC-ISRV-BIN-060` |
| `ISRV-BIN-070` | MVP | SDD 4 `uninstall.sh` | Test | `TC-ISRV-BIN-070` |
| `ISRV-BIN-080` | MVP | SDD 2 `packages` | Test | `TC-ISRV-BIN-080` |
| `ISRV-BIN-090` | MVP | SDD 2 `packages` | Test | `TC-ISRV-BIN-090` |
| `ISRV-BIN-100` | P2 | SDD 2 `packages`, `ui` | Test | `TC-ISRV-BIN-100` |
| `ISRV-BIN-110` | MVP | SDD 1.5, 2 `packages`, 5 | Test | `TC-ISRV-BIN-110` |
| `ISRV-BIN-120` | MVP | SDD 1.5, 4 `verify_indi_package.sh` | Test | `TC-ISRV-BIN-120` |
| `ISRV-BIN-130` | MVP | SDD 1.7, 2 `packages`, `ui` | Test | `TC-ISRV-BIN-130` |
| `ISRV-BIN-140` | MVP | SDD 1.7, 2 `packages`, 4 `install.sh` | Test | `TC-ISRV-BIN-140` |
| `ISRV-BLD-010` | MVP | SDD 4 step 1–2 | Demonstration | `TC-ISRV-BLD-010` |
| `ISRV-BLD-020` | MVP | SDD 4 step 3 | Test | `TC-ISRV-BLD-020` |
| `ISRV-BLD-030` | MVP | SDD 4 step 5 | Demonstration | `TC-ISRV-BLD-030` |
| `ISRV-BLD-040` | MVP | SDD 4 step 5 | Inspection | `TC-ISRV-BLD-040` |
| `ISRV-BLD-050` | MVP | SDD 4 step 6 | Test | `TC-ISRV-BLD-050` |
| `ISRV-BLD-060` | MVP | SDD 4 step 8 | Demonstration | `TC-ISRV-BLD-060` |
| `ISRV-BLD-070` | MVP | SDD 4 step 7 | Demonstration | `TC-ISRV-BLD-070` |
| `ISRV-BLD-080` | MVP | SDD 4 step 9, 3.3 | Test | `TC-ISRV-BLD-080` |
| `ISRV-BLD-090` | P2 | SDD 4 publishing | Demonstration | `TC-ISRV-BLD-090` |
| `ISRV-BLD-100` | MVP | SDD 1.5, 4 `sign_indi_index.sh` | Test | `TC-ISRV-BLD-100` |
| `ISRV-BLD-110` | MVP | SDD 1.6, 4 step 3 | Test | `TC-ISRV-BLD-110` |
| `ISRV-BLD-120` | MVP | SDD 3.2, 3.3, 4 macOS build | Demonstration | `TC-ISRV-BLD-120` |
| `ISRV-BLD-130` | MVP | SDD 3.2, 4 `build_indi_package.sh` | Demonstration | `TC-ISRV-BLD-130` |
| `ISRV-DISC-010` | MVP | SDD 2 `discovery` | Test | `TC-ISRV-DISC-010` |
| `ISRV-DISC-020` | MVP | SDD 2 `discovery` | Test | `TC-ISRV-DISC-020` |
| `ISRV-DISC-030` | MVP | SDD 2 `discovery`, `ui` | Test | `TC-ISRV-DISC-030` |
| `ISRV-PROC-010` | MVP | SDD 2 `server`, `plugin` | Test | `TC-ISRV-PROC-010` |
| `ISRV-PROC-020` | MVP | SDD 2 `server`, 1.3 | Test | `TC-ISRV-PROC-020` |
| `ISRV-PROC-030` | MVP | SDD 2 `server` | Test | `TC-ISRV-PROC-030` |
| `ISRV-PROC-040` | MVP | SDD 2 `server` | Test | `TC-ISRV-PROC-040` |
| `ISRV-PROC-050` | MVP | SDD 2 `server`, `supervisor` | Test | `TC-ISRV-PROC-050` |
| `ISRV-PROC-060` | P2 | SDD 2 `server` | Test | `TC-ISRV-PROC-060` |
| `ISRV-PROC-070` | MVP | SDD 2 `ui` | Test | `TC-ISRV-PROC-070` |
| `ISRV-DRV-010` | MVP | SDD 2 `catalogue` | Test | `TC-ISRV-DRV-010` |
| `ISRV-DRV-020` | MVP | SDD 2 `server` | Test | `TC-ISRV-DRV-020` |
| `ISRV-DRV-030` | MVP | SDD 2 `settings`, 3.1 | Test | `TC-ISRV-DRV-030` |
| `ISRV-DRV-040` | MVP | SDD 2 `catalogue` | Test | `TC-ISRV-DRV-040` |
| `ISRV-DRV-050` | MVP | SDD 2 `ui` | Test | `TC-ISRV-DRV-050` |
| `ISRV-PIER-010` | MVP | SDD 2.1 `service`, `ui` | Test | `TC-ISRV-PIER-010` |
| `ISRV-PIER-020` | MVP | SDD 2.1 `settings` | Test | `TC-ISRV-PIER-020` |
| `ISRV-PIER-030` | MVP | SDD 2.1 `settings`, 3.1 | Test | `TC-ISRV-PIER-030` |
| `ISRV-PIER-040` | MVP | SDD 2.1 `supervisor`, `ui` | Test | `TC-ISRV-PIER-040` |
| `ISRV-PIER-050` | MVP | SDD 2.1 `plugin`, `service` | Test | `TC-ISRV-PIER-050` |
| `ISRV-GSC-010` | MVP | SDD 2.2 `starcatalogue`, `ui` | Test | `TC-ISRV-GSC-010` |
| `ISRV-GSC-020` | MVP | SDD 2.2 `starcatalogue` | Test | `TC-ISRV-GSC-020` |
| `ISRV-GSC-030` | MVP | SDD 2.2 `supervisor` | Test | `TC-ISRV-GSC-030` |
| `ISRV-GSC-040` | MVP | SDD 2.2 `ui` | Test | `TC-ISRV-GSC-040` |
| `ISRV-GSC-050` | MVP | SDD 2.2, 4 `gsc.sh` | Demonstration | `TC-ISRV-GSC-050` |
| `ISRV-SUP-010` | MVP | SDD 2 `supervisor` | Test | `TC-ISRV-SUP-010` |
| `ISRV-SUP-020` | MVP | SDD 2 `supervisor` | Test | `TC-ISRV-SUP-020` |
| `ISRV-SUP-030` | MVP | SDD 2 `supervisor` | Test | `TC-ISRV-SUP-030` |
| `ISRV-SUP-040` | MVP | SDD 2 `supervisor` | Test | `TC-ISRV-SUP-040` |
| `ISRV-UI-010` | MVP | SDD 2 `ui` | Manual | `TC-ISRV-UI-010` |
| `ISRV-UI-020` | MVP | SDD 2 `ui` | Manual | `TC-ISRV-UI-020` |
| `ISRV-UI-030` | MVP | SDD 2 `help/` | Inspection | `TC-ISRV-UI-030` |
| `ISRV-UI-040` | MVP | SDD 2 `ui` | Test | `TC-ISRV-UI-040` |
| `ISRV-PERM-010` | P2 | SDD 2 `permissions` | Test | `TC-ISRV-PERM-010` |
| `ISRV-NFR-010` | MVP | SDD 2 `plugin` | Test | `TC-ISRV-NFR-010` |
| `ISRV-NFR-020` | MVP | SDD 2 `settings`, 3.1 | Test | `TC-ISRV-NFR-020` |
| `ISRV-NFR-030` | MVP | SDD 2 `ui` | Test | `TC-ISRV-NFR-030` |
| `ISRV-NFR-040` | MVP | SDD 6 | Inspection | `TC-ISRV-NFR-040` |

| Domain | Requirements | MVP | P2 | P3 |
|---|---|---|---|---|
| `ISRV-BIN` | 14 | 13 | 1 | 0 |
| `ISRV-BLD` | 13 | 12 | 1 | 0 |
| `ISRV-DISC` | 3 | 3 | 0 | 0 |
| `ISRV-PROC` | 7 | 6 | 1 | 0 |
| `ISRV-DRV` | 5 | 5 | 0 | 0 |
| `ISRV-PIER` | 5 | 5 | 0 | 0 |
| `ISRV-GSC` | 5 | 5 | 0 | 0 |
| `ISRV-SUP` | 4 | 4 | 0 | 0 |
| `ISRV-UI` | 4 | 4 | 0 | 0 |
| `ISRV-PERM` | 1 | 0 | 1 | 0 |
| `ISRV-NFR` | 4 | 4 | 0 | 0 |
| **Total** | **65** | **61** | **4** | **0** |

**Cross-reference to core:** `PLUG-010`–`PLUG-060`, `PLUG-070` (panel placement), `PLUG-120`, `PLUG-150`, `PLUG-170`, `EXT-020`/`EXT-030`, `NFR-PORT-010`, `NFR-SEC-020`.
