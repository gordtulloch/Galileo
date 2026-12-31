# Galileo — RTM (Requirements Traceability Matrix)

| | |
|---|---|
| **Project** | Galileo — Cross-Platform Astrophotography Imaging Suite |
| **Document** | RTM (Requirements Traceability Matrix), v0.1, draft |
| **Status** | Draft — for review |
| **Date** | 2026-09-16 |
| **Upstream documents** | [PSD (Project Scope Document)](PSD.md), [SRS (Software Requirements Specification)](SRS.md), [SDD (Software Design Description)](SDD.md) |

---

## 1. Purpose and Method

This RTM maps every numbered SRS requirement to the SDD component(s) that satisfy it (per SDD Section 8's construction method: `Satisfies` lines in Section 4, or Section 7 for cross-cutting non-functional requirements) and to a Test Case ID. It was generated directly from the current SRS/SDD text, not hand-transcribed, so it reflects exactly what those documents say as of this revision — regenerate it after any SRS/SDD change rather than hand-editing rows out of sync.

**Test Case ID convention:** `TC-<requirement-ID>` (e.g. `TC-ARCH-010` verifies `ARCH-010`). No test suite exists yet (the project has no implementation beyond `docs/` and prior-turn scaffolding) — these IDs are the reserved identifiers a future test suite should use, not evidence that tests exist.

**Verification Method:** `Test` (automated/manual functional test) unless noted otherwise — `Inspection` for pure documentation deliverables, `Demonstration` for installer/build-pipeline artifacts verified by producing and running them rather than a unit/integration test.

**Coverage (2026-10-30 addendum: Section 3 now totals 411 rows (`PLUG-220`, solver backend registration, since added; 396 before the generic power-device rows `EQP-SW-020`–`EQP-SW-140`, covering INDI and Alpaca, and `PLUG-210` were added), including the `CSURF`, `LEASE`, `PREV`, `SKYSTR` and `REPL` domains and the expanded `LINK` domain added for the Connect plugins; every SRS requirement ID has a row here and every row has an SRS requirement, checked by script):** 283 requirements (267 counted in the SRS's own domain-summary total as of that count's last update — see Section 6's own note on rows that have since drifted ahead of it — the 14 `EXT` external-interface requirements are excluded from that summary by the SRS's own convention but are fully covered here), 100% mapped to an SDD component (0 orphans, verified by cross-check script against SDD Section 4 `Satisfies` lines + Section 7). `VST`/`VST-AN` (19 requirements, including their own `VST-EXT-010`) are the VSTarget plugin's own and are traced separately: [`docs/plugins/vstarget/RTM.md`](../plugins/vstarget/RTM.md). `KASA` (5 requirements), `RELAY` (5 requirements), `SBOT` (5 requirements), `ASC` (9 requirements) and `WBOX` (10 requirements, the Wanderer switch profiles) are likewise traced in their own plugins' RTMs, not counted here: [`docs/plugins/wandererbox/RTM.md`](plugins/wandererbox/RTM.md), [`docs/plugins/kasa_switch/RTM.md`](plugins/kasa_switch/RTM.md), [`docs/plugins/generic_relay/RTM.md`](plugins/generic_relay/RTM.md), [`docs/plugins/switchbot_bot/RTM.md`](plugins/switchbot_bot/RTM.md), [`docs/plugins/allskycam/RTM.md`](plugins/allskycam/RTM.md). The `SKY` domain (7 requirements, the Skyshot solver plugin) is traced in [`docs/plugins/skyshot_solver/RTM.md`](plugins/skyshot_solver/RTM.md).

**`EQP-WX-020`/`EQP-SAFE-020` added:** this revision adds per-reading Weather-Station safety configuration (Equipment > Weather screen) and its read-only, trend-graphed surfacing on the Equipment > Safety Monitor screen — tracing to SDD 4.16 `galileo.safety` (the rule model/evaluation) and SDD 4.4b `galileo.ui.app_window` (the two new Equipment pages).

**`IMG-050` removed:** the star-overlay toggle had no on-preview overlay renderer behind it; the checkbox and `ImagingService.set_star_overlay`/`star_overlay_enabled` were removed together, and the row below no longer appears.

**`WUT` added:** this revision adds the `WUT` ("What's Up Tonight") domain (SRS Section 4.7a, 10 requirements — 8 MVP core-ranking, 1 P2 arbitrary-date refinement `WUT-090`, and 1 P3 aurora/smoke-advisory refinement `WUT-100`), tracing to the new SDD Sections 4.8a (`galileo.planning.recommend`) and 4.8b (`galileo.ui.whats_up`).

**`CAL-070` added:** Sky Flats — the Flats Assistant's twilight check, East-vantage-point slew/tracking-off, and adaptive exposure convergence against the camera's configured Max Well Depth — tracing to SDD 4.10 `galileo.calibration` alongside `CAL-010`–`CAL-050`.

**`CAL-080` added:** Darks Assistant — the Imaging tab's Darks… button (zoom toolbar in landscape, Tools panel in portrait) opening a dialog that captures one dark frame at each user-supplied exposure length in sequence, with optional filter selection, auto-saving each frame to the Library — tracing to SDD 4.5 `galileo.ui.imaging` (same component as `CAL-060`; the dialog itself lives in `galileo.ui.app_window._darks`).

**`CAL-100` added:** the Darks and Flats Assistants are modeless and hideable while running (Imaging button marks the run and reopens the dialog; a Pier change hides it) — tracing to SDD 4.5 `galileo.ui.imaging` (the shared behaviour lives in `galileo.ui.app_window._assistant_dialog`).

**`CAL-140` added:** the Darks and Flats Assistants can create masters from the run's frames — `galileo.library.core.run_masters`, run on a worker thread by `galileo.ui.app_window._assistant_dialog.start_masters` — tracing to SDD 4.10 and 4.5.

**`SEQ`/`SEQ-ADV` → `SES`:** this revision replaces the former `SEQ`/`SEQ-ADV` domains with the unified `SES` ("Sessions") domain end to end (SRS Sections 4.5/4.5a/4.6). Every row below uses `SES-*` IDs; there is no `SEQ`/`SEQ-ADV` row remaining in this matrix.

---

## 2. Traceability Matrix

### `EXT` — External Interface Requirements

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `EXT-010` | MVP | SDD Sec 7: Architectural given from ADR-001 (Section 2.1) — Galileo is a PySide6 desktop application by construction, not a per-module design choice | Test | `TC-EXT-010` |
| `EXT-020` | MVP | SDD 4.2 `galileo.adapters.indi`; SDD 4.3 `galileo.adapters.alpaca` | Test | `TC-EXT-020` |
| `EXT-030` | MVP | SDD 4.2 `galileo.adapters.indi`; SDD 4.3 `galileo.adapters.alpaca` | Test | `TC-EXT-030` |
| `EXT-040` | MVP | SDD 4.12 `galileo.platesolve` | Test | `TC-EXT-040` |
| `EXT-050` | MVP | SDD 4.14 `galileo.guiding` | Test | `TC-EXT-050` |
| `EXT-060` | MVP | SDD 4.18 `galileo.metadata` | Test | `TC-EXT-060` |
| `EXT-070` | P3 | SDD 4.19 `galileo.notify` | Test | `TC-EXT-070` |
| `EXT-080` | MVP | SDD 4.23 `galileo.library` | Test | `TC-EXT-080` |
| `EXT-090` | P2 | SDD 4.23 `galileo.library` | Test | `TC-EXT-090` |
| `EXT-110` | MVP | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-EXT-110` |
| `EXT-120` | MVP | SDD 4.23 `galileo.library` | Test | `TC-EXT-120` |
| `EXT-130` | P2 | SDD 4.8 `galileo.planning.sky_atlas`; SDD 4.16 `galileo.safety` | Test | `TC-EXT-130` |
| `EXT-140` | P2 | SDD 4.23 `galileo.library` | Test | `TC-EXT-140` |
| `EXT-150` | P2 | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-EXT-150` |
| `EXT-160` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-EXT-160` |

### `ARCH` — Protocol & Device Abstraction Layer

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `ARCH-010` | MVP | SDD 4.1 `galileo.core.devices`; SDD 4.2 `galileo.adapters.indi`; SDD 4.3 `galileo.adapters.alpaca` | Test | `TC-ARCH-010` |
| `ARCH-020` | MVP | SDD 4.1 `galileo.core.devices`; SDD 4.2 `galileo.adapters.indi`; SDD 4.3 `galileo.adapters.alpaca` | Test | `TC-ARCH-020` |
| `ARCH-030` | MVP | SDD 4.1 `galileo.core.devices`; SDD 4.2 `galileo.adapters.indi`; SDD 4.3 `galileo.adapters.alpaca` | Test | `TC-ARCH-030` |
| `ARCH-040` | MVP | SDD 4.1 `galileo.core.devices` | Test | `TC-ARCH-040` |
| `ARCH-050` | P2 | SDD 4.1 `galileo.core.devices`; SDD 4.2 `galileo.adapters.indi`; SDD 4.3 `galileo.adapters.alpaca` | Test | `TC-ARCH-050` |
| `ARCH-060` | MVP | SDD 4.1 `galileo.core.devices` | Test | `TC-ARCH-060` |
| `ARCH-070` | P2 | SDD 4.1 `galileo.core.devices` | Test | `TC-ARCH-070` |
| `ARCH-080` | MVP | SDD 4.1 `galileo.core.devices`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-ARCH-080` |
| `ARCH-090` | MVP | SDD 4.1a `galileo.settings_store`; SDD Sec 5 Data Design | Test | `TC-ARCH-090` |

### `EQP` — Equipment Control

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `EQP-010` | MVP | SDD 4.1 `galileo.core.devices` | Test | `TC-EQP-010` |
| `EQP-020` | MVP | SDD 4.1 `galileo.core.devices` | Test | `TC-EQP-020` |
| `EQP-030` | MVP | SDD 4.1 `galileo.core.devices` | Test | `TC-EQP-030` |
| `EQP-040` | MVP | SDD 4.1 `galileo.core.devices` | Test | `TC-EQP-040` |
| `EQP-050` | MVP | SDD 4.1 `galileo.core.devices` | Test | `TC-EQP-050` |
| `EQP-060` | P2 | SDD 4.1 `galileo.core.devices` | Test | `TC-EQP-060` |
| `EQP-070` | MVP | SDD 4.1 `galileo.core.devices` | Test | `TC-EQP-070` |
| `EQP-080` | P2 | SDD 4.4b `galileo.ui.app_window` (`galileo.autoconfigure`) | Test | `TC-EQP-080` |
| `EQP-090` | P2 | SDD 4.2 `galileo.adapters.indi`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-EQP-090` |
| `EQP-100` | P2 | SDD 4.4b `galileo.ui.app_window` (`galileo.observatory`, `galileo.engine.devices`) | Test | `TC-EQP-100` |
| `EQP-CAM-010` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-CAM-010` |
| `EQP-CAM-020` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-CAM-020` |
| `EQP-CAM-030` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-CAM-030` |
| `EQP-CAM-040` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-CAM-040` |
| `EQP-CAM-050` | P2 | SDD 4.2 `galileo.camera_cooling` | Test | `TC-EQP-CAM-050` |
| `EQP-CAM-060` | P2 | SDD 4.2 `galileo.core.devices` | Test | `TC-EQP-CAM-060` |
| `EQP-CAM-070` | P2 | SDD 4.3 `galileo.adapters.alpaca` | Test | `TC-EQP-CAM-070` |
| `EQP-MNT-010` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-MNT-010` |
| `EQP-MNT-020` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-MNT-020` |
| `EQP-MNT-030` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-MNT-030` |
| `EQP-MNT-040` | P2 | SDD 4.1 `galileo.core.devices` | Test | `TC-EQP-MNT-040` |
| `EQP-MNT-050` | MVP | SDD 4.1 `galileo.core.devices` / `galileo.tracking`; SDD 4.4b `galileo.ui.app_window` (per-Pier slew guard) | Test | `TC-EQP-MNT-050` |
| `EQP-MNT-060` | P2 | SDD 4.1 `galileo.core.devices` / `galileo.mount_limits`; `galileo.meridianflip` | Test | `TC-EQP-MNT-060` |
| `EQP-MNT-070` | P2 | SDD 4.1 `galileo.core.devices` / `galileo.mount_limits`; `galileo.core.slew_guard` | Test | `TC-EQP-MNT-070` |
| `EQP-FW-010` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-FW-010` |
| `EQP-FW-020` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-FW-020` |
| `EQP-FOC-010` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-FOC-010` |
| `EQP-FOC-020` | P2 | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-FOC-020` |
| `EQP-FOC-030` | MVP | SDD 4.1 `galileo.core.devices` | Test | `TC-EQP-FOC-030` |
| `EQP-FOC-040` | P2 | SDD 4.2 `galileo.adapters.indi`; `galileo.focuser_settings` | Test | `TC-EQP-FOC-040` |
| `EQP-FOC-050` | P2 | SDD 4.1 `galileo.focuser_settings`; SDD 4.2 `galileo.adapters.indi` / `galileo.adapters.alpaca` | Test | `TC-EQP-FOC-050` |
| `EQP-ROT-010` | P2 | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-ROT-010` |
| `EQP-GDR-010` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-GDR-010` |
| `EQP-SW-010` | P2 | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-SW-010` |
| `EQP-FP-010` | MVP | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-FP-010` |
| `EQP-WX-010` | P2 | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-WX-010` |
| `EQP-WX-020` | MVP | SDD 4.16 `galileo.safety`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-EQP-WX-020` |
| `EQP-DOME-010` | P2 | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-DOME-010` |
| `EQP-SAFE-010` | P2 | SDD 4.2 `galileo.adapters.indi` | Test | `TC-EQP-SAFE-010` |
| `EQP-SAFE-020` | P2 | SDD 4.16 `galileo.safety`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-EQP-SAFE-020` |
| `EQP-AUX-010` | P2 | SDD 4.1 `galileo.core.devices`; SDD 4.2 `galileo.adapters.indi`; SDD 4.3 `galileo.adapters.alpaca`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-EQP-AUX-010` |
| `EQP-AUX-020` | P2 | SDD 4.1 `galileo.core.devices` (`AuxServerPanel`); SDD 4.2 `galileo.adapters.indi` (`IndiServerPanel`); SDD 4.4b `galileo.ui.app_window` | Test | `TC-EQP-AUX-020` |
| `EQP-SW-020` | P2 | SDD 4.2 `galileo.adapters.indi` (`IndiSwitchAdapter` discovery) | Test | `TC-EQP-SW-020` |
| `EQP-SW-030` | P2 | SDD 4.2a `galileo.adapters.indi.switch_map` (standard mapper) | Test | `TC-EQP-SW-030` |
| `EQP-SW-040` | P2 | SDD 4.2a `galileo.adapters.indi.switch_map` (readings and global controls) | Test | `TC-EQP-SW-040` |
| `EQP-SW-050` | P2 | SDD 4.2 `galileo.adapters.indi` (`IndiSwitchAdapter` writes); SDD 4.3 `galileo.adapters.alpaca` (`AlpacaSwitchAdapter` writes); SDD 4.2a | Test | `TC-EQP-SW-050` |
| `EQP-SW-060` | P2 | SDD 4.2a `galileo.adapters.indi.switch_map` (scale and clamping) | Test | `TC-EQP-SW-060` |
| `EQP-SW-070` | P2 | SDD 4.2a `galileo.adapters.indi.switch_map` ("Other" group, via the Aux conversion) | Test | `TC-EQP-SW-070` |
| `EQP-SW-080` | P2 | SDD 4.1 `galileo.core.devices` (`SwitchProfile`); SDD 4.2a (signature resolution) | Test | `TC-EQP-SW-080` |
| `EQP-SW-090` | P2 | SDD 4.2a Switches page (`galileo.ui.app_window._switch_page`) | Test | `TC-EQP-SW-090` |
| `EQP-SW-100` | P2 | SDD 4.1 `galileo.core.devices` (`SwitchController`); SDD 4.3 `galileo.adapters.alpaca` | Test | `TC-EQP-SW-100` |
| `EQP-SW-110` | P2 | SDD 4.2a Switches page (confirmation guard) | Test | `TC-EQP-SW-110` |
| `EQP-SW-120` | P2 | SDD 4.2 `galileo.adapters.indi`; SDD 4.2a (dynamic properties, degraded panel) | Test | `TC-EQP-SW-120` |
| `EQP-SW-130` | P2 | SDD 4.3 `galileo.adapters.alpaca` (`AlpacaSwitchAdapter` panel mapping); SDD 4.2a (shared page) | Test | `TC-EQP-SW-130` |
| `EQP-SW-140` | P2 | SDD 4.1 `galileo.core.devices` (`"value"` channel kind); SDD 4.3 `galileo.adapters.alpaca`; SDD 4.2a (rendering) | Test | `TC-EQP-SW-140` |
| `EQP-SW-150` | P2 | SDD 4.2a Switches page and Imaging **More** menu; `galileo.imaging_switches`; SDD 4.29 `galileo.control_surface` (`switch.*`, `imaging.controls`) | Test | `TC-EQP-SW-150` |

### `PROF` — Equipment Profiles (Piers)

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `PROF-010` | MVP | SDD 4.4 `galileo.equipment.profiles` | Test | `TC-PROF-010` |
| `PROF-020` | MVP | SDD 4.4 `galileo.equipment.profiles` | Test | `TC-PROF-020` |
| `PROF-030` | MVP | SDD 4.4 `galileo.equipment.profiles` | Test | `TC-PROF-030` |
| `PROF-040` | MVP | SDD 4.4 `galileo.equipment.profiles` | Test | `TC-PROF-040` |
| `PROF-050` | P2 | SDD 4.4 `galileo.equipment.profiles` | Test | `TC-PROF-050` |
| `PROF-060` | MVP | SDD 4.4 `galileo.equipment.profiles` | Test | `TC-PROF-060` |
| `PROF-070` | MVP | SDD 4.4 `galileo.equipment.profiles` | Test | `TC-PROF-070` |
| `PROF-080` | MVP | SDD 4.4 `galileo.equipment.profiles` | Test | `TC-PROF-080` |
| `PROF-090` | MVP | SDD 4.4 `galileo.equipment.profiles` | Test | `TC-PROF-090` |
| `PROF-100` | MVP | SDD 4.4 `galileo.equipment.profiles` | Test | `TC-PROF-100` |
| `PROF-110` | MVP | SDD 4.4 `galileo.equipment.profiles` | Test | `TC-PROF-110` |
| `PROF-120` | MVP | SDD 4.4 `galileo.equipment.profiles`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-PROF-120` |
| `PROF-130` | MVP | SDD 4.4 `galileo.equipment.profiles` (`_common.ServerEdit`) | Test | `TC-PROF-130` |
| `PROF-140` | P2 | SDD 4.4 `galileo.equipment.profiles`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-PROF-140` |

### `OBS` — Multi-Mount Observatory Management (exceeds EKOS, Section 6.6)

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `OBS-010` | P2 | SDD 4.4a `galileo.observatory` | Test | `TC-OBS-010` |
| `OBS-020` | P2 | SDD 4.4a `galileo.observatory`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-OBS-020` |
| `OBS-030` | P2 | SDD 4.4a `galileo.observatory`; SDD 4.4b `galileo.ui.app_window` (`_weather_page.py`) | Test | `TC-OBS-030` |
| `OBS-040` | MVP | SDD 4.4a `galileo.observatory` | Test | `TC-OBS-040` |
| `OBS-050` | P2 | SDD 4.4a `galileo.observatory` | Test | `TC-OBS-050` |
| `OBS-060` | P2 | SDD 4.4a `galileo.observatory` | Test | `TC-OBS-060` |
| `OBS-070` | P2 | SDD 4.4a `galileo.observatory` | Test | `TC-OBS-070` |
| `OBS-080` | P2 | SDD 4.4a `galileo.observatory`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-OBS-080` |
| `OBS-090` | P2 | SDD 4.4a `galileo.observatory` | Test | `TC-OBS-090` |
| `OBS-100` | P2 | SDD 4.4a `galileo.observatory`; `galileo.sequencer.session_exec` | Test | `TC-OBS-100` |
| `OBS-110` | P2 | SDD 4.4a `galileo.observatory`; `galileo.sequencer.session_exec` | Test | `TC-OBS-110` |
| `OBS-120` | P2 | SDD 4.4a `galileo.observatory`; `galileo.sequencer.session_exec` | Test | `TC-OBS-120` |
| `OBS-130` | P2 | SDD 4.4a `galileo.observatory`; `galileo.sequencer.session_exec` | Test | `TC-OBS-130` |
| `OBS-140` | P2 | SDD 4.4b `galileo.ui.app_window`; SDD 4.9b `galileo.scheduler` (`galileo.ui.session_runner`) | Test | `TC-OBS-140` |
| `OBS-150` | P2 | SDD 4.4a `galileo.dashboard_timeline`; SDD 4.4b `galileo.ui.dashboard` | Test | `TC-OBS-150` |

### `IMG` — Imaging Tab

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `IMG-010` | MVP | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-010` |
| `IMG-020` | MVP | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-020` |
| `IMG-030` | MVP | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-030` |
| `IMG-040` | MVP | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-040` |
| `IMG-060` | MVP | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-060` |
| `IMG-070` | MVP | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-070` |
| `IMG-080` | P2 | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-080` |
| `IMG-090` | MVP | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-090` |
| `IMG-100` | P2 | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-100` |
| `IMG-110` | MVP | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-110` |
| `IMG-120` | P2 | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-120` |
| `IMG-130` | P2 | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-130` |
| `IMG-140` | P2 | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-140` |
| `IMG-150` | P2 | SDD 4.5 `galileo.ui.imaging`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-IMG-150` |
| `IMG-160` | P2 | SDD 4.5 `galileo.ui.imaging` / `galileo.livestack` | Test | `TC-IMG-160` |
| `IMG-170` | P2 | SDD 4.5 `galileo.ui.imaging` / `galileo.metadata` | Test | `TC-IMG-170` |
| `IMG-180` | MVP | SDD 4.5 `galileo.ui.imaging` / SDD 4.9 `galileo.planning.framing` | Test | `TC-IMG-180` |
| `IMG-190` | P2 | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-190` |
| `IMG-200` | P2 | SDD 4.5a `galileo.annotate` / SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-200` |
| `IMG-210` | P2 | SDD 4.5a `galileo.annotate` / SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-210` |
| `IMG-220` | MVP | SDD 4.5a `galileo.annotate` / SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-220` |
| `IMG-230` | P2 | SDD 4.5 `galileo.ui.imaging` / `galileo.refocus` | Test | `TC-IMG-230` |
| `IMG-240` | P2 | SDD 4.5 `galileo.ui.imaging` | Test | `TC-IMG-240` |
| `IMG-250` | P2 | SDD 4.5 `galileo.ui.imaging` / `galileo.adapters.indi` / `galileo.imaging_settings` / `galileo.autofocus` / `galileo.platesolve` | Test | `TC-IMG-250` |
| `IMG-260` | P2 | SDD 4.1 `galileo.bus`, imaging service | Test | `TC-IMG-260` |
| `IMG-270` | P2 | SDD 4.5 `galileo.ui.imaging`, `galileo.annotate` | Test | `TC-IMG-270` |
| `IMG-280` | P2 | SDD 4.5 `galileo.annotate`, Options > General | Test | `TC-IMG-280` |

### `SES` — Sessions (formerly `SEQ`/`SEQ-ADV`; SRS Sections 4.5/4.5a/4.6)

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `SES-010` | MVP | SDD 4.6 `galileo.session_exec` | Test | `TC-SES-010` |
| `SES-020` | MVP | SDD 4.6 `galileo.session_exec` | Test | `TC-SES-020` |
| `SES-030` | MVP | SDD 4.6 `galileo.session_exec` | Test | `TC-SES-030` |
| `SES-040` | MVP | SDD 4.6 `galileo.session_exec` | Test | `TC-SES-040` |
| `SES-050` | MVP | SDD 4.6 `galileo.session_exec` | Test | `TC-SES-050` |
| `SES-060` | MVP | SDD 4.6 `galileo.session_exec` | Test | `TC-SES-060` |
| `SES-065` | MVP | SDD 4.6 `galileo.session_exec`; SDD 4.9 `galileo.ui.sessions` | Test | `TC-SES-065` || `SES-070` | MVP | SDD 4.6 `galileo.session_exec` | Test | `TC-SES-070` |
| `SES-080` | MVP | SDD 4.6 `galileo.session_exec` | Test | `TC-SES-080` |
| `SES-090` | P3 | SDD 4.6 `galileo.session_exec` | Test | `TC-SES-090` |
| `SES-100` | MVP | SDD 4.6a `galileo.ui.sessions` | Test | `TC-SES-100` |
| `SES-110` | MVP | SDD 4.6a `galileo.ui.sessions` | Test | `TC-SES-110` |
| `SES-115` | MVP | SDD 4.6a `galileo.ui.sessions`, `galileo.ui.session_runner` | Test | `TC-SES-115` |
| `SES-120` | MVP | SDD 4.6a `galileo.ui.sessions` | Test | `TC-SES-120` |
| `SES-130` | MVP | SDD 4.6a `galileo.ui.sessions` | Test | `TC-SES-130` |
| `SES-140` | P2 | SDD 4.6a `galileo.ui.sessions` | Test | `TC-SES-140` |
| `SES-150` | P3 | SDD 4.6a `galileo.ui.sessions`; SDD 4.19 `galileo.notify` | Test | `TC-SES-150` |
| `SES-160` | MVP | SDD 4.6a `galileo.ui.sessions` | Test | `TC-SES-160` |
| `SES-170` | MVP | SDD 4.6a `galileo.ui.sessions` | Test | `TC-SES-170` |
| `SES-180` | P2 | SDD 4.6a `galileo.ui.sessions` | Test | `TC-SES-180` |
| `SES-190` | P2 | SDD 4.6a `galileo.ui.sessions` | Test | `TC-SES-190` |
| `SES-200` | MVP | SDD 4.6a `galileo.ui.sessions`; SDD 4.9b `galileo.scheduler` | Test | `TC-SES-200` |
| `SES-210` | MVP | SDD 4.6a `galileo.ui.sessions`; SDD 4.9b `galileo.scheduler` | Test | `TC-SES-210` |
| `SES-220` | MVP | SDD 4.6a `galileo.ui.sessions` | Test | `TC-SES-220` |
| `SES-230` | P2 | SDD 4.6a `galileo.ui.sessions` / SDD 4.9 `galileo.planning.framing` | Test | `TC-SES-230` |
| `SES-240` | MVP | SDD 4.6a `galileo.ui.sessions` / `galileo.session_estimate` | Test | `TC-SES-240` |
| `SES-300` | P2 | SDD 4.7 `galileo.session_exec` / `galileo.ui.sessions` | Test | `TC-SES-300` |
| `SES-310` | P2 | SDD 4.7 `galileo.session_exec` / `galileo.ui.sessions` | Test | `TC-SES-310` |
| `SES-320` | P2 | SDD 4.7 `galileo.session_exec` / `galileo.ui.sessions` | Test | `TC-SES-320` |
| `SES-330` | P2 | SDD 4.7 `galileo.session_exec` / `galileo.ui.sessions` | Test | `TC-SES-330` |
| `SES-340` | P2 | SDD 4.7 `galileo.session_exec` / `galileo.ui.sessions` | Test | `TC-SES-340` |
| `SES-350` | P2 | SDD 4.7 `galileo.session_exec` / `galileo.ui.sessions` | Test | `TC-SES-350` |
| `SES-360` | P3 | SDD 4.7 `galileo.session_exec` / `galileo.ui.sessions` | Test | `TC-SES-360` |
| `SES-370` | MVP | SDD 4.6 `galileo.ui.sessions` | Test | `TC-SES-370` |
| `SES-380` | MVP | SDD 4.6 `galileo.session_exec` | Test | `TC-SES-380` |

### `SKY` — Sky Atlas / Targets

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `SKY-010` | MVP | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-010` |
| `SKY-020` | MVP | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-020` |
| `SKY-030` | MVP | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-030` |
| `SKY-040` | P2 | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-040` |
| `SKY-050` | MVP | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-050` |
| `SKY-060` | MVP | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-060` |
| `SKY-070` | MVP | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-070` |
| `SKY-080` | MVP | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-080` |
| `SKY-090` | P2 | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-090` |
| `SKY-100` | MVP | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-100` |
| `SKY-110` | P2 | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-110` |
| `SKY-120` | P2 | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-SKY-120` |
| `SKY-130` | P2 | SDD 4.8 `galileo.planning.saved_targets` | Test | `TC-SKY-130` |
| `SKY-140` | P2 | SDD 4.8 `galileo.planning.sky_atlas`, `galileo.ui.add_object_dialog` | Test | `TC-SKY-140` |

### `WUT` — What's Up Tonight

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `WUT-010` | MVP | SDD 4.8a `galileo.planning.recommend`; SDD 4.8b `galileo.ui.whats_up` | Test | `TC-WUT-010` |
| `WUT-020` | MVP | SDD 4.8a `galileo.planning.recommend`; SDD 4.8b `galileo.ui.whats_up` | Test | `TC-WUT-020` |
| `WUT-030` | MVP | SDD 4.8a `galileo.planning.recommend`; SDD 4.8b `galileo.ui.whats_up` | Test | `TC-WUT-030` |
| `WUT-040` | MVP | SDD 4.8a `galileo.planning.recommend` | Test | `TC-WUT-040` |
| `WUT-050` | MVP | SDD 4.8a `galileo.planning.recommend`; SDD 4.8b `galileo.ui.whats_up`; SDD 4.8c `galileo.library.integration_time` | Test | `TC-WUT-050` |
| `WUT-060` | MVP | SDD 4.8b `galileo.ui.whats_up` (reusing SDD 4.8 `galileo.planning.sky_atlas`, 4.9a `galileo.ui.skymap`, 4.6a `galileo.ui.sessions` entry points) | Test | `TC-WUT-060` |
| `WUT-070` | MVP | SDD 4.8b `galileo.ui.whats_up`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-WUT-070` |
| `WUT-080` | MVP | SDD 4.8a `galileo.planning.recommend` / `galileo.planning.visibility` (`HorizonProfile`, `SKY-040`) | Test | `TC-WUT-080` |
| `WUT-090` | P2 | SDD 4.8a `galileo.planning.recommend`; SDD 4.8b `galileo.ui.whats_up` | Test | `TC-WUT-090` |
| `WUT-100` | P3 | SDD 4.8a `galileo.planning.recommend`; SDD 4.8b `galileo.ui.whats_up`; SDD 4.16 `galileo.safety` | Test | `TC-WUT-100` |
| `WUT-110` | MVP | SDD 4.8b `galileo.ui.whats_up` (`galileo.planning.visibility.day_night_bands`) | Test | `TC-WUT-110` |
| `WUT-120` | P3 | SDD 4.8b `galileo.ui.whats_up` (`galileo.planning.astrospheric`, `galileo.planning.settings`) | Test | `TC-WUT-120` |
| `WUT-130` | P3 | SDD 4.8b `galileo.ui.whats_up` (`galileo.planning.darksky`, `galileo.planning.settings`) | Test | `TC-WUT-130` |

### `FRAME` — Framing Assistant

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `FRAME-010` | MVP | SDD 4.9 `galileo.planning.framing` | Test | `TC-FRAME-010` |
| `FRAME-020` | MVP | SDD 4.9 `galileo.planning.framing` | Test | `TC-FRAME-020` |
| `FRAME-030` | MVP | SDD 4.9 `galileo.planning.framing` | Test | `TC-FRAME-030` |
| `FRAME-040` | P2 | SDD 4.9 `galileo.planning.framing` | Test | `TC-FRAME-040` |
| `FRAME-050` | P2 | SDD 4.9 `galileo.planning.framing` | Test | `TC-FRAME-050` |
| `FRAME-060` | P2 | SDD 4.9 `galileo.planning.framing` | Test | `TC-FRAME-060` |
| `FRAME-070` | MVP | SDD 4.9 `galileo.planning.framing` | Test | `TC-FRAME-070` |
| `FRAME-080` | P2 | SDD 4.9 `galileo.planning.framing` | Test | `TC-FRAME-080` |
| `FRAME-090` | P2 | SDD 4.9 `galileo.planning.framing` | Test | `TC-FRAME-090` |
| `FRAME-100` | P2 | SDD 4.9 `galileo.planning.framing` | Test | `TC-FRAME-100` |

### `SKYMAP` — Interactive Star Map / Planetarium (KStars/EKOS-informed)

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `SKYMAP-010` | MVP | SDD 4.9a `galileo.ui.skymap` | Test | `TC-SKYMAP-010` |
| `SKYMAP-020` | MVP | SDD 4.9a `galileo.ui.skymap` | Test | `TC-SKYMAP-020` |
| `SKYMAP-030` | MVP | SDD 4.9a `galileo.ui.skymap` | Test | `TC-SKYMAP-030` |
| `SKYMAP-040` | P2 | SDD 4.9a `galileo.ui.skymap` | Test | `TC-SKYMAP-040` |
| `SKYMAP-050` | P2 | SDD 4.9a `galileo.ui.skymap` | Test | `TC-SKYMAP-050` |
| `SKYMAP-060` | P2 | SDD 4.9a `galileo.ui.skymap` | Test | `TC-SKYMAP-060` |
| `SKYMAP-070` | P2 | SDD 4.9a `galileo.ui.star_atlas` / `galileo.planning.visibility` | Test | `TC-SKYMAP-070` |
| `SKYMAP-080` | P2 | SDD 4.9a `galileo.core.slew_guard` | Test | `TC-SKYMAP-080` |
| `SKYMAP-090` | P2 | SDD 4.9a `galileo.ui.star_atlas` | Test | `TC-SKYMAP-090` |
| `SKYMAP-100` | P2 | SDD 4.9a `galileo.planning.sky_survey`, `galileo.ui.star_atlas` | Test | `TC-SKYMAP-100` |
| `SKYMAP-110` | P2 | SDD 4.9a `galileo.ui.star_atlas` | Test | `TC-SKYMAP-110` |
| `SKYMAP-120` | P2 | SDD 4.9a `galileo.ui.star_atlas`, `galileo.planning.saved_targets` | Test | `TC-SKYMAP-120` |
| `SKYMAP-130` | P2 | SDD 4.9a `galileo.ui.star_atlas` | Test | `TC-SKYMAP-130` |
| `SKYMAP-150` | P2 | SDD 4.9a `galileo.ui.star_atlas`, `galileo.planning.sky_atlas` | Test | `TC-SKYMAP-150` |
| `SKYMAP-140` | MVP | SDD 4.9a `galileo.core.slew_guard`, `galileo.notices` | Test | `TC-SKYMAP-140` |

### `SCHED` — Observatory Scheduler (KStars/EKOS-informed)

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `SCHED-010` | MVP | SDD 4.9b `galileo.scheduler` | Test | `TC-SCHED-010` |
| `SCHED-020` | MVP | SDD 4.9b `galileo.scheduler` | Test | `TC-SCHED-020` |
| `SCHED-030` | MVP | SDD 4.9b `galileo.scheduler` | Test | `TC-SCHED-030` |
| `SCHED-040` | MVP | SDD 4.9b `galileo.scheduler` | Test | `TC-SCHED-040` |
| `SCHED-050` | MVP | SDD 4.9b `galileo.scheduler` | Test | `TC-SCHED-050` |
| `SCHED-060` | MVP | SDD 4.9b `galileo.scheduler` | Test | `TC-SCHED-060` |
| `SCHED-070` | P2 | SDD 4.9b `galileo.scheduler` | Test | `TC-SCHED-070` |
| `SCHED-080` | P2 | SDD 4.9b `galileo.scheduler` | Test | `TC-SCHED-080` |
| `SCHED-090` | MVP | SDD 4.9b `galileo.scheduler` | Test | `TC-SCHED-090` |
| `SCHED-100` | MVP | SDD 4.9b `galileo.scheduler` | Test | `TC-SCHED-100` |
| `SCHED-110` | MVP | SDD 4.9c `galileo.ui.schedule` | Test | `TC-SCHED-110` |
| `SCHED-120` | MVP | SDD 4.9c `galileo.ui.schedule` | Test | `TC-SCHED-120` |
| `SCHED-130` | MVP | SDD 4.9c `galileo.ui.schedule` | Test | `TC-SCHED-130` |
| `SCHED-140` | MVP | SDD 4.9c `galileo.ui.schedule` | Test | `TC-SCHED-140` |
| `SCHED-150` | MVP | SDD 4.6a `galileo.ui.sessions` / 4.9c `galileo.ui.schedule` | Test | `TC-SCHED-150` |
| `SCHED-160` | P3 | SDD 4.9c `galileo.ui.schedule` | Test | `TC-SCHED-160` |
| `SCHED-100` | MVP | SDD 4.9b `galileo.scheduler` | Test | `TC-SCHED-100` |

### `CAL` — Calibration / Flat Wizard

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `CAL-010` | MVP | SDD 4.10 `galileo.calibration` | Test | `TC-CAL-010` |
| `CAL-020` | MVP | SDD 4.10 `galileo.calibration` | Test | `TC-CAL-020` |
| `CAL-030` | MVP | SDD 4.10 `galileo.calibration` | Test | `TC-CAL-030` |
| `CAL-040` | MVP | SDD 4.10 `galileo.calibration` | Test | `TC-CAL-040` |
| `CAL-050` | P2 | SDD 4.10 `galileo.calibration` | Test | `TC-CAL-050` |
| `CAL-060` | MVP | SDD 4.5 `galileo.ui.imaging` | Test | `TC-CAL-060` |
| `CAL-070` | MVP | SDD 4.10 `galileo.calibration` | Test | `TC-CAL-070` |
| `CAL-080` | MVP | SDD 4.5 `galileo.ui.imaging` | Test | `TC-CAL-080` |
| `CAL-090` | MVP | SDD 4.10 `galileo.calibration` | Test | `TC-CAL-090` |
| `CAL-110` | MVP | SDD 4.10 `galileo.calibration`; SDD 4.5 `galileo.ui.imaging` | Test | `TC-CAL-110` |
| `CAL-100` | MVP | SDD 4.5 `galileo.ui.imaging` | Test | `TC-CAL-100` |
| `CAL-130` | P2 | SDD 4.10 `galileo.calibration`; SDD 4.5 `galileo.ui.imaging` | Test | `TC-CAL-130` |
| `CAL-120` | P2 | SDD 4.10 `galileo.calibration`; SDD 4.5 `galileo.ui.imaging` | Test | `TC-CAL-120` |
| `CAL-140` | P2 | SDD 4.10 `galileo.calibration`; SDD 4.5 `galileo.ui.imaging` | Test | `TC-CAL-140` |

### `FOC` — Autofocus

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `FOC-010` | MVP | SDD 4.11 `galileo.autofocus` | Test | `TC-FOC-010` |
| `FOC-020` | MVP | SDD 4.11 `galileo.autofocus` | Test | `TC-FOC-020` |
| `FOC-030` | MVP | SDD 4.11 `galileo.autofocus` | Test | `TC-FOC-030` |
| `FOC-040` | P2 | SDD 4.11 `galileo.autofocus` | Test | `TC-FOC-040` |
| `FOC-050` | MVP | SDD 4.11 `galileo.autofocus` | Test | `TC-FOC-050` |
| `FOC-060` | P2 | SDD 4.11 `galileo.autofocus` | Test | `TC-FOC-060` |
| `FOC-070` | MVP | SDD 4.11 `galileo.autofocus` | Test | `TC-FOC-070` |
| `FOC-080` | P2 | SDD 4.11 `galileo.autofocus` | Test | `TC-FOC-080` |
| `FOC-090` | MVP | SDD 4.11 `galileo.autofocus`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-FOC-090` |
| `FOC-100` | MVP | SDD 4.11 `galileo.autofocus` | Test | `TC-FOC-100` |
| `FOC-110` | MVP | SDD 4.11 `galileo.autofocus`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-FOC-110` |
| `FOC-120` | MVP | SDD 4.11 `galileo.autofocus`; SDD 4.29 `galileo.control_surface` | Test | `TC-FOC-120` |
| `FOC-130` | MVP | SDD 4.11 `galileo.autofocus`; SDD 4.29 `control_surface.holds` | Test | `TC-FOC-130` |
| `FOC-140` | MVP | SDD 4.11 `galileo.focuser_motion`, `galileo.adapters.indi` / `.alpaca` | Test | `TC-FOC-140` |
| `FOC-150` | MVP | SDD 4.11 `galileo.star_measure` | Test | `TC-FOC-150` |

### `PLT` — Plate Solving

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `PLT-010` | MVP | SDD 4.12 `galileo.platesolve` | Test | `TC-PLT-010` |
| `PLT-020` | MVP | SDD 4.12 `galileo.platesolve` | Test | `TC-PLT-020` |
| `PLT-030` | MVP | SDD 4.12 `galileo.platesolve` | Test | `TC-PLT-030` |
| `PLT-040` | MVP | SDD 4.12 `galileo.platesolve` | Test | `TC-PLT-040` |
| `PLT-050` | MVP | SDD 4.12 `galileo.platesolve` | Test | `TC-PLT-050` |
| `PLT-060` | P2 | SDD 4.12 `galileo.platesolve` | Test | `TC-PLT-060` |
| `PLT-070` | MVP | SDD 4.12 `galileo.platesolve`; SDD 4.4b `galileo.ui.app_window` | Test | `TC-PLT-070` |
| `PLT-100` | P2 | SDD 4.12 `galileo.platesolve`; `galileo.ui.solve` | Test | `TC-PLT-100` |
| `PLT-090` | — | Retired; moved to the `tetra3_solver` plugin as `T3S-050` | — | — |
| `PLT-080` | P2 | SDD 4.12 `galileo.polaralign`; `galileo.ui.solve` | Test | `TC-PLT-080` |
| `PLT-095` | P2 | SDD 4.12 `galileo.platesolve` | Test | `TC-PLT-095` |

### `MFLIP` — Meridian Flip

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `MFLIP-010` | P2 | SDD 4.13 `galileo.meridianflip` | Test | `TC-MFLIP-010` |
| `MFLIP-020` | P2 | SDD 4.13 `galileo.meridianflip` | Test | `TC-MFLIP-020` |
| `MFLIP-030` | P2 | SDD 4.13 `galileo.meridianflip` | Test | `TC-MFLIP-030` |
| `MFLIP-040` | P2 | SDD 4.13 `galileo.meridianflip` | Test | `TC-MFLIP-040` |

### `GUIDE` — Guiding Integration

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `GUIDE-010` | MVP | SDD 4.14 `galileo.guiding` | Test | `TC-GUIDE-010` |
| `GUIDE-020` | MVP | SDD 4.14 `galileo.guiding` | Test | `TC-GUIDE-020` |
| `GUIDE-030` | MVP | SDD 4.14 `galileo.guiding` | Test | `TC-GUIDE-030` |
| `GUIDE-040` | P2 | SDD 4.14 `galileo.guiding` | Test | `TC-GUIDE-040` |
| `GUIDE-050` | MVP | SDD 4.14 `galileo.guiding` | Test | `TC-GUIDE-050` |
| `GUIDE-060` | P2 | SDD 4.14 `galileo.guiding` (reference precedent for SDD 4.4b `galileo.ui.app_window`) | Test | `TC-GUIDE-060` |
| `GUIDE-070` | MVP | SDD 4.14 `galileo.guiding` | Test | `TC-GUIDE-070` |
| `GUIDE-080` | MVP | SDD 4.14 `galileo.guiding` | Test | `TC-GUIDE-080` |
| `GUIDE-090` | MVP | SDD 4.14 `galileo.guiding` | Test | `TC-GUIDE-090` |
| `GUIDE-100` | MVP | SDD 4.14 `galileo.guiding`; SDD 4.32 `replication.LoopbackGuard` | Test | `TC-GUIDE-100` |
| `GUIDE-110` | P2 | SDD 4.14 `galileo.guiding` | Test | `TC-GUIDE-110` |

### `DOME` — Dome Control

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `DOME-010` | P2 | SDD 4.15 `galileo.dome` | Test | `TC-DOME-010` |
| `DOME-020` | P2 | SDD 4.15 `galileo.dome` | Test | `TC-DOME-020` |
| `DOME-030` | P2 | SDD 4.15 `galileo.dome` | Test | `TC-DOME-030` |

### `SAFE` — Safety & Weather Monitoring

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `SAFE-010` | MVP | SDD 4.16 `galileo.safety` | Test | `TC-SAFE-010` |
| `SAFE-020` | P3 | SDD 4.16 `galileo.safety` | Test | `TC-SAFE-020` |
| `SAFE-030` | P2 | SDD 4.16 `galileo.safety` | Test | `TC-SAFE-030` |
| `SAFE-040` | MVP | SDD 4.16 `galileo.safety` | Test | `TC-SAFE-040` |
| `SAFE-050` | P2 | SDD 4.16 `galileo.safety` | Test | `TC-SAFE-050` |
| `SAFE-060` | MVP | SDD 4.16 `galileo.safety` | Test | `TC-SAFE-060` |
| `SAFE-070` | P2 | SDD 4.16 `galileo.safety` | Test | `TC-SAFE-070` |
| `SAFE-080` | MVP | SDD 4.16 `galileo.safety` | Test | `TC-SAFE-080` |
| `SAFE-090` | P3 | SDD 4.16 `galileo.safety` | Test | `TC-SAFE-090` |
| `SAFE-100` | P3 | SDD 4.16 `galileo.safety` | Test | `TC-SAFE-100` |
| `SAFE-110` | MVP | SDD 4.16 `galileo.roof`, `galileo.session_exec`, `galileo.safety` | Test | `TC-SAFE-110` |
| `SAFE-120` | MVP | SDD 4.16 `galileo.session_exec`, `galileo.session_context`, `galileo.ui.session_runner` | Test | `TC-SAFE-120` |
| `SAFE-130` | MVP | SDD 4.16a `galileo.safety_supervisor` | Test | `TC-SAFE-130` |
| `SAFE-140` | MVP | SDD 4.16a `galileo.safety_supervisor` | Test | `TC-SAFE-140` |
| `SAFE-150` | MVP | SDD 4.16a `galileo.safety_supervisor` | Test | `TC-SAFE-150` |
| `SAFE-160` | MVP | SDD 4.16a `galileo.safety_supervisor` | Test | `TC-SAFE-160` |
| `SAFE-170` | MVP | SDD 4.16a `galileo.safety_supervisor` | Test | `TC-SAFE-170` |
| `SAFE-180` | MVP | SDD 4.16a `galileo.safety_supervisor` | Test | `TC-SAFE-180` |

### `HIST` — Session History & Statistics

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `HIST-010` | P2 | SDD 4.17 `galileo.history` | Test | `TC-HIST-010` |
| `HIST-020` | P2 | SDD 4.17 `galileo.history` | Test | `TC-HIST-020` |
| `HIST-030` | P2 | SDD 4.17 `galileo.history` | Test | `TC-HIST-030` |
| `HIST-040` | P3 | SDD 4.17 `galileo.history` | Test | `TC-HIST-040` |
| `HIST-050` | MVP | SDD 4.17 `galileo.history` | Test | `TC-HIST-050` |
| `HIST-060` | MVP | SDD 4.17 `galileo.history` / `galileo.ui.history` | Test | `TC-SES-380` |
| `HIST-070` | P2 | SDD 4.17 `galileo.history` / `galileo.ui.history` | Test | `TC-HIST-070` |

### `META` — Image Metadata

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `META-010` | MVP | SDD 4.18 `galileo.metadata` | Test | `TC-META-010` |
| `META-020` | P2 | SDD 4.18 `galileo.metadata` | Test | `TC-META-020` |
| `META-030` | MVP | SDD 4.18 `galileo.metadata` | Test | `TC-META-030` |
| `META-040` | MVP | SDD 4.18 `galileo.metadata` | Test | `TC-META-040` |
| `META-050` | P3 | SDD 4.18 `galileo.metadata` | Test | `TC-META-050` |

### `NOTIF` — Notifications

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `NOTIF-010` | P2 | SDD 4.19 `galileo.notify` | Test | `TC-NOTIF-010` |
| `NOTIF-020` | P3 | SDD 4.19 `galileo.notify` | Test | `TC-NOTIF-020` |
| `NOTIF-030` | P3 | SDD 4.19 `galileo.notify` | Test | `TC-NOTIF-030` |
| `NOTIF-040` | P3 | SDD 4.19 `galileo.notify`; SDD 4.4a `galileo.observatory` | Test | `TC-NOTIF-040` |
| `NOTIF-050` | P3 | SDD 4.19 `galileo.notify`, `galileo.notify_settings`; `galileo.ui.app_window._notifications_page` | Test | `TC-NOTIF-050` |

### `PLUG` — Plugin Framework

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `PLUG-010` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-010` |
| `PLUG-020` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-020` |
| `PLUG-030` | P2 | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-030` |
| `PLUG-040` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-040` |
| `PLUG-050` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-050` |
| `PLUG-060` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-060` |
| `PLUG-070` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-070` |
| `PLUG-080` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-080` |
| `PLUG-090` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-090` |
| `PLUG-100` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-100` |
| `PLUG-110` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-110` |
| `PLUG-120` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-120` |
| `PLUG-130` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-130` |
| `PLUG-140` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-140` |
| `PLUG-150` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-150` |
| `PLUG-160` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-160` |
| `PLUG-170` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-170` |
| `PLUG-180` | P2 | SDD 4.20 `galileo.plugins`; SDD 4.4b `galileo.ui.dashboard` | Test | `TC-PLUG-180` |
| `PLUG-190` | MVP | SDD 4.20 `galileo.plugins`; `galileo.ui.app_window` | Test | `TC-PLUG-190` |
| `PLUG-200` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-200` |
| `PLUG-210` | P2 | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-210` |
| `PLUG-210` | P2 | SDD 4.20 `galileo.plugins` (profile registration); SDD 4.2a | Test | `TC-PLUG-210` |
| `PLUG-220` | P2 | SDD 4.20 `galileo.plugins` (solver backend registration); SDD 4.12 `galileo.platesolve` | Test | `TC-PLUG-220` |
| `PLUG-230` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-230` |
| `PLUG-240` | MVP | SDD 4.20 `galileo.plugins` | Test | `TC-PLUG-240` |
| `PLUG-250` | MVP | SDD 4.20 `galileo.plugins`; `galileo.observatory`; `galileo.ui.app_window` | Test | `TC-PLUG-250` |
| `PLUG-260` | MVP | SDD 4.20 `galileo.features`; `galileo.plugins`; `galileo.ui.app_window`; `galileo.help` | Test | `TC-PLUG-260` |
| `PLUG-270` | P2 | SDD 4.20 `galileo.thumbnail_processing`; `galileo.plugins`; `galileo.library`; `galileo.ui.thumbnail_progress` | Test | `TC-PLUG-270` |

### `LINK` — Connect Link

`LINK-010`–`090` and `LINK-220`–`270` are specified in full (L1–L8, delegation, the shared relay and pipeline, audit, Options, secrets, disable) but their design in SDD 4.28 is at component level; `LINK-100`–`210` specify the outreach event facility (L9).

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `LINK-010` | MVP | SDD 4.28 `galileo.connect_link` | Test | `TC-LINK-010` |
| `LINK-020` | MVP | SDD 4.28 `galileo.connect_link` | Test | `TC-LINK-020` |
| `LINK-030` | MVP | SDD 4.28 `galileo.connect_link` | Test | `TC-LINK-030` |
| `LINK-040` | MVP | SDD 4.28 `galileo.connect_link` | Test | `TC-LINK-040` |
| `LINK-050` | MVP | SDD 4.28 `galileo.connect_link` | Test | `TC-LINK-050` |
| `LINK-060` | MVP | SDD 4.28 `galileo.connect_link` | Test | `TC-LINK-060` |
| `LINK-070` | MVP | SDD 4.28 `galileo.connect_link` | Test | `TC-LINK-070` |
| `LINK-080` | MVP | SDD 4.28 `galileo.connect_link` | Test | `TC-LINK-080` |
| `LINK-090` | MVP | SDD 4.28 `galileo.connect_link` | Test | `TC-LINK-090` |
| `LINK-100` | MVP | SDD 4.28 `outreach.OutreachFacility` | Test | `TC-LINK-100` |
| `LINK-110` | MVP | SDD 4.28 `outreach.OutreachOptions` | Test | `TC-LINK-110` |
| `LINK-120` | MVP | SDD 4.28 `outreach.SecretVault` | Test | `TC-LINK-120` |
| `LINK-130` | MVP | SDD 4.28 `outreach.Enrolment`, `GuestRegistry` | Test | `TC-LINK-130` |
| `LINK-140` | MVP | SDD 4.28 `outreach.SubnetGuard` | Test | `TC-LINK-140` |
| `LINK-150` | MVP | SDD 4.28 `outreach.GuestAllowlist` | Test | `TC-LINK-150` |
| `LINK-160` | MVP | SDD 4.28 `outreach.LiveImageFeed`, `GuestPreviewRenderer` | Test | `TC-LINK-160` |
| `LINK-170` | MVP | SDD 4.28 `outreach.GuestLimits` | Test | `TC-LINK-170` |
| `LINK-180` | MVP | SDD 4.28 `outreach.OutreachAudit` | Test | `TC-LINK-180` |
| `LINK-190` | MVP | SDD 4.28 `outreach.EventDisplay`, `OutreachFacility` | Test | `TC-LINK-190` |
| `LINK-200` | MVP | SDD 4.28 `outreach.SurfaceRegistry` | Test | `TC-LINK-200` |
| `LINK-210` | MVP | SDD 4.28 `outreach.OutreachFacility`, `GuestRegistry` | Test | `TC-LINK-210` |
| `LINK-220` | MVP | SDD 4.28 `galileo.connect_link.relay` | Test | `TC-LINK-220` |
| `LINK-230` | MVP | SDD 4.28 `galileo.connect_link.gateway` | Test | `TC-LINK-230` |
| `LINK-240` | MVP | SDD 4.28 `connect_link.audit` | Test | `TC-LINK-240` |
| `LINK-250` | MVP | SDD 4.28 `galileo.ui.connect_link` | Test | `TC-LINK-250` |
| `LINK-260` | MVP | SDD 4.28 `galileo.connect_link` | Test | `TC-LINK-260` |
| `LINK-270` | MVP | SDD 4.28 `galileo.connect_link` | Test | `TC-LINK-270` |

### `CSURF` — Control Surface (with operation events and held motion)

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `CSURF-010` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-010` |
| `CSURF-020` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-020` |
| `CSURF-030` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-030` |
| `CSURF-040` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-040` |
| `CSURF-050` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-050` |
| `CSURF-060` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-060` |
| `CSURF-070` | MVP | SDD 4.29 `control_surface.events` | Test | `TC-CSURF-070` |
| `CSURF-080` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-080` |
| `CSURF-100` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-100` |
| `CSURF-110` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-110` |
| `CSURF-120` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-120` |
| `CSURF-130` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-130` |
| `CSURF-140` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-140` |
| `CSURF-145` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-145` |
| `CSURF-150` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-150` |
| `CSURF-160` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-160` |
| `CSURF-170` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-170` |
| `CSURF-180` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-180` |
| `CSURF-185` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-185` |
| `CSURF-186` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-186` || `CSURF-190` | P2 | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-190` |
| `CSURF-200` | P2 | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-200` |
| `CSURF-205` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-205` || `CSURF-210` | P2 | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-210` |
| `CSURF-220` | MVP | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-220` |
| `CSURF-230` | P2 | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-230` |
| `CSURF-240` | P2 | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-240` |
| `CSURF-250` | P3 | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-250` |
| `CSURF-260` | P3 | SDD 4.29 `galileo.control_surface` | Test | `TC-CSURF-260` |
| `CSURF-300` | MVP | SDD 4.29 `control_surface.emergency` | Test | `TC-CSURF-300` |
| `CSURF-310` | P2 | SDD 4.29 `control_surface.node`, `galileo.node_health` | Test | `TC-CSURF-310` |
| `CSURF-330` | MVP | SDD 4.29 `control_surface.mounthold`, `engine.main` | Test | `TC-CSURF-330` |
| `CSURF-320` | P2 | SDD 4.29 `control_surface.catalogue`, `engine.devices` | Test | `TC-CSURF-320` |
| `CSURF-340` | MVP | SDD 4.29 `control_surface.autofocus`, `engine.autofocus` | Test | `TC-CSURF-340` |
| `CSURF-350` | P2 | SDD 4.29 `control_surface.flips`, `engine.flips`, `mount_limits.FlipDeferrals` | Test | `TC-CSURF-350` |
| `CSURF-360` | P2 | SDD 4.29 `control_surface.sessions`, `engine.sessions`, `engine.runner`, `session_exec.SessionExecutor.skip` | Test | `TC-CSURF-360` |
| `CSURF-400` | MVP | SDD 4.29 `control_surface.holds` | Test | `TC-CSURF-400` |
| `CSURF-410` | MVP | SDD 4.29 `control_surface.holds` | Test | `TC-CSURF-410` |
| `CSURF-420` | MVP | SDD 4.29 `control_surface.holds` | Test | `TC-CSURF-420` |

### `LEASE` — Control Lease

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `LEASE-010` | MVP | SDD 4.29 `control_surface.lease` | Test | `TC-LEASE-010` |
| `LEASE-020` | MVP | SDD 4.29 `control_surface.lease` | Test | `TC-LEASE-020` |
| `LEASE-030` | MVP | SDD 4.29 `control_surface.lease` | Test | `TC-LEASE-030` |
| `LEASE-040` | MVP | SDD 4.29 `control_surface.lease` | Test | `TC-LEASE-040` |
| `LEASE-050` | MVP | SDD 4.29 `control_surface.lease` | Test | `TC-LEASE-050` |
| `LEASE-060` | MVP | SDD 4.29 `control_surface.lease` | Test | `TC-LEASE-060` |
| `LEASE-070` | MVP | SDD 4.29 `control_surface.lease` | Test | `TC-LEASE-070` |
| `LEASE-080` | MVP | SDD 4.29 `control_surface.lease` | Test | `TC-LEASE-080` |

### `PREV` — Preview Service

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `PREV-010` | MVP | SDD 4.30 `galileo.preview` | Test | `TC-PREV-010` |
| `PREV-020` | MVP | SDD 4.30 `galileo.preview` | Test | `TC-PREV-020` |
| `PREV-030` | MVP | SDD 4.30 `galileo.preview` | Test | `TC-PREV-030` |
| `PREV-040` | MVP | SDD 4.30 `galileo.preview` | Test | `TC-PREV-040` |
| `PREV-050` | MVP | SDD 4.30 `galileo.preview` | Test | `TC-PREV-050` |
| `PREV-060` | P2 | SDD 4.30 `galileo.preview` | Test | `TC-PREV-060` |
| `PREV-070` | MVP | SDD 4.30 `galileo.preview`, `galileo.control_surface.frames` | Test | `TC-PREV-070` |

### `SKYSTR` — Sky Data Streaming

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `SKYSTR-010` | MVP | SDD 4.31 `galileo.skystream` | Test | `TC-SKYSTR-010` |
| `SKYSTR-020` | MVP | SDD 4.31 `galileo.skystream` | Test | `TC-SKYSTR-020` |
| `SKYSTR-030` | MVP | SDD 4.31 `galileo.skystream` | Test | `TC-SKYSTR-030` |
| `SKYSTR-040` | MVP | SDD 4.31 `galileo.skystream` | Test | `TC-SKYSTR-040` |
| `SKYSTR-050` | MVP | SDD 4.31 `galileo.skystream` | Test | `TC-SKYSTR-050` |
| `SKYSTR-060` | MVP | SDD 4.31 `galileo.skystream` | Test | `TC-SKYSTR-060` |
| `SKYSTR-070` | MVP | SDD 4.31 `galileo.skystream` | Test | `TC-SKYSTR-070` |
| `SKYSTR-080` | MVP | SDD 4.31 `galileo.skystream` | Test | `TC-SKYSTR-080` |

### `REPL` — Replication Support

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `REPL-010` | MVP | SDD 4.32 `replication.tracking` | Test | `TC-REPL-010` |
| `REPL-020` | MVP | SDD 4.32 `replication.tracking` | Test | `TC-REPL-020` |
| `REPL-030` | MVP | SDD 4.32 `replication.registry` | Test | `TC-REPL-030` |
| `REPL-040` | MVP | SDD 4.32 `replication.registry` | Test | `TC-REPL-040` |
| `REPL-050` | MVP | SDD 4.32 `replication.events` | Test | `TC-REPL-050` |
| `REPL-060` | MVP | SDD 4.32 `replication.busy` | Test | `TC-REPL-060` |
| `REPL-070` | MVP | SDD 4.32 `replication.syncstore` | Test | `TC-REPL-070` |
| `REPL-080` | MVP | SDD 4.32 `replication.tracking` | Test | `TC-REPL-080` |

### `HEAD` — Headless Engine and the Desktop as a Client

| ID | Priority | SDD component | Verification | Test case |
|---|---|---|---|---|
| `HEAD-010` | MVP | SDD 4.33 `engine.main` | Test | `TC-HEAD-010` |
| `HEAD-020` | MVP | SDD 4.33 `engine.lock` | Test | `TC-HEAD-020` |
| `HEAD-030` | MVP | SDD 4.33 `engine.service` | Test | `TC-HEAD-030` |
| `HEAD-040` | MVP | SDD 4.33 `engine.devices` | Test | `TC-HEAD-040` |
| `HEAD-050` | MVP | SDD 4.33 `engine.runner` | Test | `TC-HEAD-050` |
| `HEAD-060` | MVP | SDD 4.33 `engine.helpers` | Test | `TC-HEAD-060` |
| `HEAD-070` | MVP | SDD 4.33 `engine.client` | Test | `TC-HEAD-070` |
| `HEAD-080` | MVP | SDD 4.33 `engine.channel` | Test | `TC-HEAD-080` |
| `HEAD-090` | MVP | SDD 4.33 `engine.embedded` | Test | `TC-HEAD-090` |
| `HEAD-100` | P2 | SDD 4.33 `engine.client` | Test | `TC-HEAD-100` |
| `HEAD-110` | MVP | SDD 4.33 `engine.client` | Test | `TC-HEAD-110` |
| `HEAD-120` | MVP | SDD 4.33 `engine.client` | Test | `TC-HEAD-120` |
| `HEAD-130` | MVP | SDD 4.33 `engine.config` | Test | `TC-HEAD-130` |
| `HEAD-140` | MVP | SDD 4.33 `engine.config` | Test | `TC-HEAD-140` |
| `HEAD-150` | P2 | SDD 4.33 `engine.service` | Test | `TC-HEAD-150` |
| `HEAD-160` | MVP | SDD 4.33 `engine.main` | Test | `TC-HEAD-160` |
| `HEAD-170` | P2 | SDD 4.33 `engine.main` | Test | `TC-HEAD-170` |
| `HEAD-180` | MVP | SDD 4.33 `engine.channel` | Test | `TC-HEAD-180` |

### `UI` — Customization & Theming

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `UI-010` | P2 | SDD 4.21 `galileo.ui.theme` | Test | `TC-UI-010` |
| `UI-011` | P2 | SDD 4.21 `galileo.ui.theme` | Test | `TC-UI-011` |
| `UI-020` | P2 | SDD 4.21 `galileo.ui.theme` | Test | `TC-UI-020` |
| `UI-030` | P3 | SDD 4.21 `galileo.ui.theme` | Test | `TC-UI-030` |
| `UI-040` | P2 | SDD 4.21 `galileo.ui.fonts` / `galileo.ui.screen_fit` | Test | `TC-UI-040` |
| `UI-050` | P2 | SDD 4.21 `galileo.ui.shutdown` | Test | `TC-UI-050` |
| `HELP-010` | P2 | SDD 4.27 `galileo.help` / `galileo.ui.help` | Test | `TC-HELP-010` |
| `HELP-020` | P2 | SDD 4.27 `galileo.help` / `galileo.ui.help` | Test | `TC-HELP-020` |
| `HELP-030` | P2 | SDD 4.27 `galileo.help` / `galileo.ui.help` | Test | `TC-HELP-030` |
| `HELP-040` | P2 | SDD 4.27 `galileo.help` / `galileo.ui.help` | Test | `TC-HELP-040`, `TC-HELP-050` |
| `HELP-050` | P2 | SDD 4.27 `galileo.help` / `galileo.ui.help` | Test | `TC-HELP-060` |
| `HELP-060` | P3 | SDD 4.27 `galileo.help` / `galileo.ui.help` | Test | `TC-HELP-040`, `TC-HELP-050` |

### `SUP` — Community & Support

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `SUP-010` | P2 | SDD 4.27a `galileo.community` | Test | `TC-SUP-010` |
| `SUP-020` | P2 | SDD 4.27a `galileo.community` | Test | `TC-SUP-020` |
| `SUP-030` | P3 | SDD 4.27a `galileo.community` | Test | `TC-SUP-030` |

### `LOG` — Diagnostics & Logging

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `LOG-010` | MVP | SDD 4.22 `galileo.diagnostics` | Test | `TC-LOG-010` |
| `LOG-020` | MVP | SDD 4.22 `galileo.diagnostics` | Test | `TC-LOG-020` |
| `LOG-030` | MVP | SDD 4.22 `galileo.diagnostics` | Test | `TC-LOG-030` |
| `LOG-040` | P2 | SDD 4.22 `galileo.diagnostics` | Test | `TC-LOG-040` |
| `LOG-050` | MVP | SDD 4.22 `galileo.diagnostics` | Test | `TC-LOG-050` |
| `LOG-060` | — | Retired; superseded by `NOTE-010` | — | — |
| `LOG-070` | MVP | SDD 4.22 `galileo.diagnostics` / `galileo.crashreport` | Test | `TC-LOG-070` |
| `LOG-080` | P2 | SDD 4.22 `galileo.diagnostics` / `galileo.capture_log` | Test | `TC-LOG-080` |
| `LOG-090` | P2 | SDD 4.22 `galileo.diagnostics` | Test | `TC-LOG-090` |
| `LOG-100` | P2 | SDD 4.22 `galileo.diagnostics` (`galileo.ui.stall_monitor`) | Test | `TC-LOG-100` |

### `NOTE` — Event Notices

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `NOTE-010` | MVP | SDD 4.22a `galileo.ui.notice_toast` | Test | `TC-NOTE-010` |
| `NOTE-020` | MVP | SDD 4.22a `galileo.notices` / `galileo.adapters` | Test | `TC-NOTE-020` |
| `NOTE-030` | MVP | SDD 4.22a `galileo.notices` | Test | `TC-NOTE-030` |
| `NOTE-040` | MVP | SDD 4.22a `galileo.control_surface.feed` | Test | `TC-NOTE-040` |
| `NOTE-050` | P2 | SDD 4.22a `galileo.notices` | Test | `TC-NOTE-050` |
| `NOTE-060` | MVP | SDD 4.22a `galileo.notices` / `galileo.app` | Test | `TC-NOTE-060` |
| `NOTE-070` | MVP | SDD 4.22a `galileo.notices` / `galileo.session_exec` | Test | `TC-SES-380` |
| `NOTE-080` | MVP | SDD 4.22a `galileo.notices` / `galileo.ui.notice_toast` | Test | `TC-NOTE-080` |
| `NOTE-090` | P2 | SDD 4.4a `galileo.observatory` (`galileo.notices.connecting_devices`) | Test | `TC-NOTE-090` |

### `LIB` — Image Library & Repository Management (merged from AstroFiler)

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `LIB-010` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-010` |
| `LIB-020` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-020` |
| `LIB-030` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-030` |
| `LIB-040` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-040` |
| `LIB-050` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-050` |
| `LIB-060` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-060` |
| `LIB-070` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-070` |
| `LIB-090` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-090` |
| `LIB-100` | — | Retired; iTelescope downloads no longer work | — | — |
| `LIB-110` | P3 | SDD 4.23 `galileo.library` | Test | `TC-LIB-110` |
| `LIB-120` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-120` |
| `LIB-130` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-130` |
| `LIB-140` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-140` |
| `LIB-150` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-150` |
| `LIB-160` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-160` |
| `LIB-170` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-170` |
| `LIB-180` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-180` |
| `LIB-190` | P3 | SDD 4.23 `galileo.library` | Test | `TC-LIB-190` |
| `LIB-200` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-200` |
| `LIB-210` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-210` |
| `LIB-220` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-220` |
| `LIB-230` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-230` |
| `LIB-240` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-240` |
| `LIB-300` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-300` |
| `LIB-310` | P2 | SDD 4.23 `galileo.library` / 4.34 `galileo.processing` | Test | `TC-LIB-310` |
| `LIB-320` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-320` |
| `LIB-330` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-330` |
| `LIB-340` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-340` |
| `LIB-350` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-350` |
| `LIB-360` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-360` |
| `LIB-370` | MVP | SDD 4.23 `galileo.library` | Test | `TC-LIB-370` |
| `LIB-380` | P2 | SDD 4.23 `galileo.library` / 4.34 `galileo.processing` | Test | `TC-LIB-380` |
| `LIB-390` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-390` |
| `LIB-250` | P2 | SDD 4.34 `galileo.processing` / 4.23 `galileo.library` | Test | `TC-LIB-250` |
| `LIB-260` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-260` |
| `LIB-290` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-290` |
| `LIB-280` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-280` |
| `LIB-270` | P2 | SDD 4.23 `galileo.library` | Test | `TC-LIB-270` |

### `PROC` — Image Processing Engine

| Req ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `PROC-010` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-010` |
| `PROC-020` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-020` |
| `PROC-030` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-030` |
| `PROC-040` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-040` |
| `PROC-050` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-050` |
| `PROC-060` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-060` |
| `PROC-070` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-070` |
| `PROC-080` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-080` |
| `PROC-090` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-090` |
| `PROC-100` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-100` |
| `PROC-110` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-110` |
| `PROC-120` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-120` |
| `PROC-130` | MVP | SDD 4.34 `galileo.processing` | Test | `TC-PROC-130` |
| `PROC-140` | P2 | SDD 4.34 `galileo.processing` | Test | `TC-PROC-140` |
| `PROC-150` | P3 | SDD 4.34 `galileo.processing` | Test | `TC-PROC-150` |
| `PROC-160` | P2 | SDD 4.34 `galileo.processing` | Test | `TC-PROC-160` |
| `PROC-170` | P2 | SDD 4.34 `galileo.processing` | Test | `TC-PROC-170` |
| `PROC-180` | P2 | SDD 4.34 `galileo.processing` | Test | `TC-PROC-180` |

### `VST` / `VST-AN` — Moved

Variable Star Target Planning and Variable Star Analysis & Photometry are the VSTarget plugin's own requirements and are traced in its own RTM: [`docs/plugins/vstarget/RTM.md`](../plugins/vstarget/RTM.md).

### `KASA` / `RELAY` — Plugin-Owned, Not Core

Kasa smart-plug/power-strip control and generic HTTP relay-board control are, likewise, not core requirements — they are the Kasa Switch and Generic Relay plugins' own, traced in their own RTMs: [`docs/plugins/kasa_switch/RTM.md`](plugins/kasa_switch/RTM.md) and [`docs/plugins/generic_relay/RTM.md`](plugins/generic_relay/RTM.md). Both consume core's `EQP-SW-010` Switch device-port contract and the `PLUG` framework by reference rather than redefining either here. The AllSkyCam plugin's requirements (`ASC`, an indi-allsky all-sky camera viewer) are likewise its own: [`docs/plugins/allskycam/RTM.md`](plugins/allskycam/RTM.md); it is the consumer of `PLUG-130`–`PLUG-160`.

### `NFR-PERF` — Performance

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `NFR-PERF-010` | MVP | SDD Sec 7: `galileo.ui.imaging` (Section 4.5) rendering pipeline; verified by performance test, not a design-time guarantee any single module line can assert | Test | `TC-NFR-PERF-010` |
| `NFR-PERF-020` | MVP | SDD Sec 2.3 `Concurrency Model` | Test | `TC-NFR-PERF-020` |
| `NFR-PERF-030` | MVP | SDD Sec 7: Cross-cutting outcome of the `ProcessPoolExecutor` CPU-work isolation (Section 2.3) and per-session progress persistence (`galileo.session_exec`, Section 4.6) not leaking state across long runs; verified by soak test | Test | `TC-NFR-PERF-030` |
| `NFR-PERF-040` | MVP | SDD 4.5 `galileo.ui.imaging` (`galileo.frame_display`) | Test | `TC-NFR-PERF-040` |
| `NFR-PERF-050` | MVP | SDD 2.3 concurrency model (`galileo.ui.app_window._threads`) | Test | `TC-NFR-PERF-050` |

### `NFR-REL` — Reliability

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `NFR-REL-010` | MVP | SDD Sec 2.3 `Concurrency Model` | Test | `TC-NFR-REL-010` |
| `NFR-REL-020` | MVP | SDD Sec 2.3 `Concurrency Model` | Test | `TC-NFR-REL-020` |
| `NFR-REL-030` | MVP | SDD Sec 7: Cross-cutting outcome of `NFR-REL-010`/`020`'s device-error/stall handling (Section 2.3) plus the Watchdog (`galileo.safety`, Section 4.16, `SAFE-060`); verified by soak test, not a single module's responsibility | Test | `TC-NFR-REL-030` |
| `NFR-REL-040` | P2 | SDD 4.6 `galileo.session_exec` | Test | `TC-NFR-REL-040` |

### `NFR-PORT` — Portability

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `NFR-PORT-010` | MVP | SDD Sec 7: ADR-001 (Section 2.1) and the layered/ports-and-adapters architecture (Section 2.2) as a whole — this is the architecture's central premise, not one module's property | Test | `TC-NFR-PORT-010` |
| `NFR-PORT-020` | MVP | SDD Sec 7: `galileo.core.devices`' `DeviceCapabilities` model (Section 4.1) — the mechanism the UI already uses to decide what to render is the same mechanism that lets it disable rather than hide an unavailable control | Test | `TC-NFR-PORT-020` |

### `NFR-EXT` — Extensibility

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `NFR-EXT-010` | P2 | SDD 4.20 `galileo.plugins` | Test | `TC-NFR-EXT-010` |

### `NFR-USE` — Usability

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `NFR-USE-010` | P2 | SDD Sec 7: `galileo.equipment.profiles`/`galileo.observatory` (Sections 4.4/4.4a) own the underlying flow; the guided-wizard UI itself has no dedicated module, it's a UI-layer composition of existing equipment/connection screens | Test | `TC-NFR-USE-010` |
| `NFR-USE-020` | MVP | SDD 4.10 `galileo.calibration` | Test | `TC-NFR-USE-020` |

### `NFR-I18N` — Localization

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `NFR-I18N-010` | MVP | SDD Sec 7: A cross-cutting implementation convention (Qt's `tr()`/`.ts` translation-file mechanism) applied across every `galileo.ui.*` module, not owned by any one of them | Test | `TC-NFR-I18N-010` |

### `NFR-SEC` — Security

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `NFR-SEC-010` | MVP | SDD Sec 7: A cross-cutting constraint on every adapter that talks to an external service (`galileo.adapters.*`, `galileo.plugins.vstarget.*`, `galileo.library`'s cloud-sync adapter, Open-Meteo clients) — enforced by code review/security review, not one module | Test | `TC-NFR-SEC-010` |
| `NFR-SEC-020` | P2 | SDD Sec 7: A documentation deliverable (user-facing docs), not a code module — tracked here so it isn't lost, not because it traces to a component | Inspection | `TC-NFR-SEC-020` |
| `NFR-SEC-030` | P2 | SDD Sec 7: `galileo.library.config`'s `get_sftp_password`/`set_sftp_password`, wrapping `keyring` | Test | `TC-NFR-SEC-030` |

### `NFR-OFFLINE` — Offline Operation

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `NFR-OFFLINE-010` | MVP | SDD 4.8 `galileo.planning.sky_atlas` | Test | `TC-NFR-OFFLINE-010` |
| `NFR-OFFLINE-020` | MVP | SDD Sec 7: `galileo.platesolve` (Section 4.12) — already satisfies `PLT-020`, which this NFR directly restates as a non-functional guarantee rather than a new capability | Test | `TC-NFR-OFFLINE-020` |

### `NFR-INSTALL` — Installability

| SRS ID | Priority | SDD Component | Verification | Test Case |
|---|---|---|---|---|
| `NFR-INSTALL-010` | MVP | SDD Sec 7: Section 2.4's packaging/build-target table — a build-pipeline deliverable, not a `galileo.*` module | Demonstration | `TC-NFR-INSTALL-010` |
| `NFR-INSTALL-020` | MVP | SDD Sec 7: Section 2.4's packaging/build-target table — a build-pipeline deliverable, not a `galileo.*` module | Demonstration | `TC-NFR-INSTALL-020` |
| `NFR-INSTALL-030` | MVP | SDD Sec 7: Section 2.4's packaging/build-target table — a build-pipeline deliverable, not a `galileo.*` module | Demonstration | `TC-NFR-INSTALL-030` |

---

## 3. Summary by Domain

| Domain | Requirements | MVP | P2 | P3 |
|---|---|---|---|---|
| `EXT` | 15 | 10 | 4 | 1 |
| `ARCH` | 8 | 6 | 2 | 0 |
| `EQP` | 41 | 19 | 22 | 0 |
| `PROF` | 13 | 12 | 1 | 0 |
| `OBS` | 9 | 0 | 9 | 0 |
| `IMG` | 21 | 10 | 11 | 0 |
| `SES` (formerly `SEQ`/`SEQ-ADV`) | 30 | 17 | 10 | 3 |
| `SKY` | 12 | 8 | 4 | 0 |
| `WUT` | 10 | 8 | 1 | 1 |
| `FRAME` | 9 | 4 | 5 | 0 |
| `SKYMAP` | 10 | 3 | 7 | 0 |
| `SCHED` | 10 | 8 | 2 | 0 |
| `CAL` | 6 | 5 | 1 | 0 |
| `FOC` | 13 | 10 | 3 | 0 |
| `PLT` | 7 | 6 | 1 | 0 |
| `MFLIP` | 4 | 0 | 4 | 0 |
| `GUIDE` | 10 | 8 | 2 | 0 |
| `DOME` | 3 | 0 | 3 | 0 |
| `SAFE` | 18 | 12 | 3 | 3 |
| `HIST` | 5 | 1 | 3 | 1 |
| `META` | 5 | 3 | 1 | 1 |
| `NOTIF` | 5 | 0 | 1 | 4 |
| `PLUG` | 23 | 21 | 2 | 0 |
| `LINK` | 27 | 27 | 0 | 0 |
| `CSURF` | 28 | 22 | 5 | 1 |
| `LEASE` | 8 | 8 | 0 | 0 |
| `PREV` | 6 | 5 | 1 | 0 |
| `SKYSTR` | 8 | 8 | 0 | 0 |
| `REPL` | 8 | 8 | 0 | 0 |
| `HEAD` | 18 | 15 | 3 | 0 |
| `UI` | 3 | 0 | 2 | 1 |
| `LOG` | 5 | 4 | 1 | 0 |
| `NOTE` | 6 | 5 | 1 | 0 |
| `LIB` | 22 | 14 | 6 | 2 |
| `PROC` | 17 | 13 | 3 | 1 |
| `NFR-PERF` | 3 | 3 | 0 | 0 |
| `NFR-REL` | 4 | 3 | 1 | 0 |
| `NFR-PORT` | 2 | 2 | 0 | 0 |
| `NFR-EXT` | 1 | 0 | 1 | 0 |
| `NFR-USE` | 2 | 1 | 1 | 0 |
| `NFR-I18N` | 1 | 1 | 0 | 0 |
| `NFR-SEC` | 3 | 1 | 2 | 0 |
| `NFR-OFFLINE` | 2 | 2 | 0 | 0 |
| `NFR-INSTALL` | 3 | 3 | 0 | 0 |
| **Total** | **462** | **318** | **125** | **19** |
