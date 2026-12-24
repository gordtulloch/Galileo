# VSTarget Plugin — RTM (Requirements Traceability Matrix)

| | |
|---|---|
| **Project** | Galileo — VSTarget Plugin |
| **Document** | RTM (Requirements Traceability Matrix), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-09-23 |
| **Upstream documents** | [PSD](PSD.md), [SRS](SRS.md), [SDD](SDD.md) |
| **Parent project** | [Galileo Core RTM](../../RTM.md) |

---

## 1. Purpose and Method

This RTM maps every numbered requirement in [this plugin's SRS](SRS.md) to the SDD component(s) that satisfy it and to a Test Case ID, structurally parallel to [Galileo core's own RTM](../../RTM.md). **Test Case ID convention:** `TC-<requirement-ID>` (e.g. `TC-VST-010` verifies `VST-010`). The plugin's own suite lives beside its package (`tests/test_vst.py`, `tests/test_vst_an.py`), one file per domain as in core; an ID with no test yet is the reserved identifier that test must use.

**Verification Method:** `Test` (automated/manual functional test) unless noted otherwise.

**Coverage:** 21 requirements, 100% mapped to an SDD component.

---

## 2. Traceability Matrix

### `VST-EXT` — External Interface Requirements (Plugin-Scoped)

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `VST-EXT-010` | MVP | SDD 3.1 `galileo.plugins.vstarget.planning` | Test | `TC-VST-EXT-010` |

### `VST` — Variable Star Target Planning

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `VST-010` | MVP | SDD 3.1 `galileo.plugins.vstarget.planning` | Test | `TC-VST-010` |
| `VST-020` | MVP | SDD 3.1 `galileo.plugins.vstarget.planning` | Test | `TC-VST-020` |
| `VST-030` | MVP | SDD 3.1 `galileo.plugins.vstarget.planning` | Test | `TC-VST-030` |
| `VST-040` | P2 | SDD 3.1 `galileo.plugins.vstarget.planning` | Test | `TC-VST-040` |
| `VST-050` | MVP | SDD 3.1 `galileo.plugins.vstarget.planning` | Test | `TC-VST-050` |
| `VST-060` | — | Retired; superseded by `VST-100` | — | — |
| `VST-070` | MVP | SDD 3.1 `galileo.plugins.vstarget.planning` | Test | `TC-VST-070` |
| `VST-080` | MVP | SDD 3.1 `galileo.plugins.vstarget.planning` | Test | `TC-VST-080` |
| `VST-090` | MVP | SDD 3.1 `galileo.plugins.vstarget.planning` | Test | `TC-VST-090` |
| `VST-100` | MVP | SDD 3.1 `galileo.plugins.vstarget.planning` | Test | `TC-VST-100` |
| `VST-130` | P2 | SDD 3.1 `vstarget.options_page` | Test | `TC-VST-130` |
| `VST-120` | P2 | SDD 3.1 `vstarget.atlas` | Test | `TC-VST-120` |
| `VST-110` | MVP | SDD 3.1 `galileo.plugins.vstarget.planning` | Test | `TC-VST-110` |

### `VST-AN` — Variable Star Analysis & Photometry

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `VST-AN-020` | MVP | SDD 3.2 `galileo.plugins.vstarget.analysis` | Test | `TC-VST-AN-020` |
| `VST-AN-030` | MVP | SDD 3.2 `galileo.plugins.vstarget.analysis` | Test | `TC-VST-AN-030` |
| `VST-AN-040` | MVP | SDD 3.2 `galileo.plugins.vstarget.analysis` | Test | `TC-VST-AN-040` |
| `VST-AN-050` | MVP | SDD 3.2 `galileo.plugins.vstarget.analysis` | Test | `TC-VST-AN-050` |
| `VST-AN-060` | P2 | SDD 3.2 `galileo.plugins.vstarget.analysis` | Test | `TC-VST-AN-060` |
| `VST-AN-070` | P2 | SDD 3.2 `galileo.plugins.vstarget.analysis` | Test | `TC-VST-AN-070` |
| `VST-AN-080` | P2 | SDD 3.2 `galileo.plugins.vstarget.analysis` | Test | `TC-VST-AN-080` |
| `VST-AN-090` | P2 | SDD 3.2 `galileo.plugins.vstarget.analysis` | Test | `TC-VST-AN-090` |
| `VST-AN-100` | MVP | SDD 3.2 `galileo.plugins.vstarget.analysis` | Test | `TC-VST-AN-100` |
| `VST-AN-110` | MVP | SDD 3.2 `galileo.plugins.vstarget.analysis` | Test | `TC-VST-AN-110` |
| `VST-AN-120` | MVP | SDD 3.2 `galileo.plugins.vstarget.analysis` | Test | `TC-VST-AN-120` |
| `VST-AN-130` | P2 | SDD 3.3 `vstarget.live` | Test | `TC-VST-AN-130` |
| `VST-AN-140` | P2 | SDD 3.3 `vstarget.live` | Test | `TC-VST-AN-140` |
| `VST-AN-150` | P2 | SDD 3.3 `vstarget.live` | Test | `TC-VST-AN-150` |
| `VST-AN-160` | P2 | SDD 3.3 `vstarget.live.labels` | Test | `TC-VST-AN-160` |

---

## 3. Summary by Domain

| Domain | Requirements | MVP | P2 | P3 |
|---|---|---|---|---|
| `VST-EXT` | 1 | 1 | 0 | 0 |
| `VST` | 13 | 10 | 3 | 0 |
| `VST-AN` | 10 | 6 | 4 | 0 |
| **Total** | **22** | **15** | **7** | **0** |

---

## 4. Cross-Reference to Core

Requirements this plugin's own rows trace to but do not define (see [PSD.md Section 7](PSD.md#7-dependencies-on-galileo-core) and [Galileo core's own RTM](../../RTM.md) for their coverage): core `PLUG-010`–`PLUG-120` (plugin framework, enable/disable, install from ZIP, marketplace download, and remove), `SKY-030`, `EXT-080`, `EXT-110`, `EXT-120`, `PLT-010`, `SCHED-010`, `LIB-040` (the catalogued sessions `VST-AN-100` lists), `NFR-PERF-020` (the UI-responsiveness rule its run obeys).
