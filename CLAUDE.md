# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this project is

Galileo is a cross-platform (Windows/macOS/Linux, including Raspberry Pi 5-class ARM) astrophotography imaging application, built on INDI and ASCOM Alpaca device protocols rather than Windows-only ASCOM/COM drivers. It consolidates three of the author's prior projects — AstroFiler (image library/calibration, merged directly into core) and Obsy (sky-atlas/framing logic, ported directly into core) — into one PySide6 desktop app, plus VSTarget (AAVSO variable-star planning/photometry), which ships as a first-party plugin against Galileo's own plugin architecture rather than a core-embedded merge.

**Note on repo state:** `README.md`'s Status section and `CHANGELOG.md` are kept up to date as of each change (see below) — check both for what's actually implemented versus still a placeholder. The design docs in `docs/` are the authoritative source for intended architecture, which is not the same thing as current implementation status. **Plugin documentation lives in its own parallel chain**: `docs/plugins/<plugin-name>/{PSD,SRS,SDD,RTM}.md`, structurally mirroring the core `docs/` chain at plugin scope — e.g. `docs/plugins/vstarget/`. A plugin's own requirements (`VST`/`VST-AN` for VSTarget) are not in the core SRS/SDD/RTM; they're in its own document chain, consuming core requirements (`PLUG`, and others) by reference.

## Changelog

**Every change to this repository — code, tests, or docs — must add an entry to [`CHANGELOG.md`](CHANGELOG.md) in the same turn the change is made**, under the `## [Unreleased]` heading, in the appropriate `Added`/`Changed`/`Fixed`/`Removed` subsection ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format). `CHANGELOG.md` holds only `[Unreleased]` and an index of releases; each release's entries live in `docs/changelog/<version>.md` (older ones in `YYYY-MM.md` and `0.9.02alpha-and-earlier.md`) — don't read those in full (they're large); grep them when you need history. When cutting a release, run `python scripts/archive_changelog.py <version>` to move `[Unreleased]` into that version's archive file and add it to the index. Write entries for someone who wasn't watching the session — state what changed and why it matters, not a diff summary. Don't batch this up for later; a change without a changelog entry is not done.

## Definition of done: documentation

**No code is complete until the documentation is updated, in the same turn as the change.** A change that adds, removes or alters behaviour a user or developer can see is not finished until every one of these that applies has been brought up to date:

1. **[`CHANGELOG.md`](CHANGELOG.md)** — see above. Always.
2. **Inline help** (`galileo/help/content/<screen_id>.md`) — the *detailed*, per-control reference. Any new, renamed or removed control, option, button, dialog field or screen needs its heading added, renamed or removed in that screen's file; a new screen also needs `tag_help_screen(page, "<id>")` where it is built. `python -m galileo.ui.help --audit` must report nothing, and `tests/test_help.py` enforces it.
3. **The wiki** (sibling repo `../Galileo.wiki`) — the *overview*: what each screen is for, the typical workflow, and the new capability in a sentence or a short table. Add a new function to the matching article (and to `Home.md` if it is a new article); fix anything the change made untrue. Wiki articles do **not** list every control — that is the inline help's job; link to it instead ("every control has built-in help").
4. **Design documents** (`docs/SRS.md`, `SDD.md`, `RTM.md`, and `docs/plugins/<name>/` for a plugin) — when requirements or architecture change; new requirement IDs also get an RTM row and a `TC-*` test.
5. **`README.md`** status section, if what is implemented changed.

**Division of labour:** the wiki is the overview, the inline help is the detail, the design docs are the intent, the changelog is the history. Don't duplicate one in another; cross-reference. The wiki is its own git repository: commit there separately when asked, but edit it as part of finishing the work.

If a change genuinely needs none of these (an internal refactor with no visible effect), say so in the changelog entry rather than skipping it silently.

## Plugins are installed by the user, from the zip

Galileo loads an installed copy of each plugin (`<config dir>/plugins/<name>-<version>/`, for example `~/Library/Application Support/Galileo/plugins/` on macOS), not the source in `../Galileo-Plugins`. **When plugin code changes and the running Galileo needs it, the user loads it from the plugin's zip through the UI (Options > Plugins). Do not copy, rsync or otherwise write files into that installed folder yourself.** **Whenever plugin code changes, rebuild that plugin's zip in the same turn, without asking** (`../Galileo-Plugins/build_plugins.py <name>`, or the plugin's `build_zip.py`), then tell the user which plugin changed, where the zip is, and that it needs reinstalling and Galileo restarting. This covers building only: installing it stays the user's step, and it does not permit dispatching or tagging builds on GitHub. When a phone or browser feature does nothing after a Master restart, suspect a stale installed copy and say so, rather than patching it.

## Design documents (read these before making architectural changes)

The `docs/` folder is a linked requirements → design → traceability chain, in this order of authority:

- [`docs/PSD.md`](docs/PSD.md) — Project Scope Document: goals, non-goals, requirement domains, constraints, licensing decisions.
- [`docs/SRS.md`](docs/SRS.md) — Software Requirements Specification: numbered, testable requirements (e.g. `ARCH-010`, `SES-090`) grouped into domains.
- [`docs/SDD.md`](docs/SDD.md) — Software Design Description: **the primary architecture reference**. Section 3 has the architecture diagram; Section 4 is a module-by-module design doc (one subsection per `galileo.*` module) each ending in a "Satisfies: <requirement IDs>" line; Section 2 covers the ADRs (tech stack, concurrency model, merge strategies for AstroFiler/Obsy/AstroLlama — VSTarget's own packaging ADR moved to `docs/plugins/vstarget/SDD.md`).
- [`docs/RTM.md`](docs/RTM.md) — Requirements Traceability Matrix: every SRS requirement ID mapped to its SDD component and a reserved `TC-*` test case ID.

Every requirement ID referenced in code/test comments (e.g. `ARCH-010`, `SEQ-ADV-040`, `LIB-160`) is traceable through this chain — grep the SRS/SDD for the ID if a comment references one you don't recognize.

## Commands

```bash
pytest                          # run the full suite (excludes nothing by default — see markers below)
pytest tests/test_arch.py       # run one test file
pytest -k test_tc_arch_010      # run one test by name
pytest -m "not soak and not hardware and not integration"   # fast local/CI run — skip long/external-dependency tests
ruff check .                    # lint (dev dependency)
mypy .                          # type check (dev dependency)
```

Install with `pip install -e ".[test,dev]"` (or `.[test]` for just the test deps). Requires Python >= 3.11.

**Develop and test on Python 3.11** (`.python-version`; the project `.venv` is 3.11) — the lowest supported version, because Raspberry Pi OS Bookworm ships 3.11. Developing on a newer Python lets 3.12+-only stdlib calls slip in unnoticed. `requires-python` stays `>=3.11` (not capped — Pi OS Trixie is 3.13); ruff's `target-version` and mypy's `python_version` are both pinned to 3.11 and move together with it when the floor is raised.

## Test architecture

Tests are organized **by SRS requirement domain, one file per domain**, not by source module — e.g. `tests/test_arch.py` covers `ARCH-*` requirements. `SEQ`/`SEQ-ADV` requirements are retired and renumbered `SES-*` (and the `galileo.sequencer` package is gone, replaced by `galileo.session_exec`) (`docs/SRS.md` Sections 4.5/4.5a/4.6); `tests/test_ses.py` covers the whole `SES` domain (execution engine, Sessions-screen authoring/lifecycle, and nested instruction/condition/trigger blocks) in one file, replacing the former `test_seq.py`/`test_seq_adv.py`. `VST-AN-*` requirements moved to the VSTarget plugin's own SRS (`docs/plugins/vstarget/SRS.md`); a `test_vst_an.py` file covers that plugin's requirements, not a core domain. The mapping from short test-file suffix to domain is in each file's module docstring (e.g. `test_eqp.py` → `EQP`, `test_foc.py` → `FOC`/Autofocus, `test_mflip.py` → `MFLIP`/Meridian Flip, `test_nfr.py` → cross-cutting non-functional requirements).

Every test function is tagged with the RTM test case ID it implements and its priority:

```python
@pytest.mark.requirement("TC-ARCH-010")
@pytest.mark.priority("MVP")   # MVP, P2, or P3
def test_tc_arch_010_device_abstraction_per_category():
    """ARCH-010: <restates the requirement text>"""
    ...
```

When adding a new test, follow this pattern: one `test_tc_<domain>_<nnn>_<description>` function per test case ID, decorated with `@pytest.mark.requirement(...)` and `@pytest.mark.priority(...)`, docstring starting with the requirement ID it verifies. Check `docs/RTM.md` for the requirement's already-reserved `TC-*` ID before inventing a new one.

Custom markers (declared in `tests/conftest.py` and `pyproject.toml`):
- `soak` — requires extended (hours-long) runtime; excluded from normal runs.
- `hardware` — requires physical INDI/Alpaca hardware reachable on the LAN.
- `integration` — requires a running external service (INDI server, PHD2, a solver, etc.).

Most device/hardware interaction is tested against `MagicMock`/`AsyncMock` fixtures defined in `tests/conftest.py` (`mock_indi_camera`, `mock_indi_mount`, `mock_filter_wheel`, `mock_focuser`, `mock_rotator`, `mock_flat_panel`, `mock_weather_station`, `mock_safety_monitor`, `mock_dome`, `mock_guider`, `mock_switch_device`, plus `minimal_sequence`/`minimal_profile` fixtures and an `event_bus` mock) rather than real hardware — real devices are only exercised by `hardware`-marked tests. A session-scoped autouse fixture pre-populates a synthetic 10K-object sky atlas catalog cache so offline catalog tests don't need network access.

`asyncio_mode = "auto"` is set, so `async def test_...` functions work without `@pytest.mark.asyncio`.

## Architecture

Galileo uses a **layered, ports-and-adapters (hexagonal) architecture** (SDD §2.2):

- **Domain core** (`galileo.core.devices`, `galileo.session_exec`, `galileo.autofocus`, `galileo.platesolve`, `galileo.calibration`, `galileo.meridianflip`, `galileo.safety`, `galileo.history`, `galileo.scheduler`, `galileo.observatory`, `galileo.bus`) is plain Python with **no direct dependency on INDI, Alpaca, Qt, or the filesystem**. It depends only on abstract port interfaces.
- **Adapters** (`galileo.adapters.indi`, `galileo.adapters.alpaca`, persistence, external-process, notification, `galileo.ui.*`) implement those port interfaces. The domain core and UI must never import `galileo.adapters.indi`/`galileo.adapters.alpaca` directly — only the port interfaces in `galileo.core.devices` — per SDD §6.1's module-boundary rule.
- **Plugins** register new adapters or new domain-core extensions (`SequencerNode` implementations) against the exact same port interfaces used internally — there is no separate "plugin API." `galileo.plugins.vstarget.planning`/`galileo.plugins.vstarget.analysis` are themselves shipped as first-party pre-loaded plugins (the reference implementation of this boundary), not special-cased core modules — and, correspondingly, their own requirements/design are specified in `docs/plugins/vstarget/`, not embedded in core `docs/SRS.md`/`SDD.md`.

**Cross-module communication goes through the event bus** (`galileo.bus.EventBus`, obtained via `get_bus()`), never direct calls between unrelated domain-core modules. E.g. the session executor publishes frame-written events; `galileo.library` and `galileo.history` subscribe rather than being called into directly. This is what keeps a safety-monitor "unsafe" event reaching a running session without a hard dependency, and what gives fault isolation between devices (`ARCH-060`). Handlers run synchronously on the publishing thread — Qt code must marshal onto the Qt event loop (`Qt.QueuedConnection`) before calling into the bus.

**Concurrency model** (SDD §2.3): the Qt UI thread owns the event loop and never blocks; async I/O (Alpaca HTTP, external solver/guider processes) runs via `asyncio` bridged through `qasync`; INDI I/O runs on a per-server reader thread in `galileo.adapters.indi_client` (a native INDI-protocol client — `pyindi-client` is not used because libindi can't be built on Windows), called via `asyncio.to_thread` so it works from any event loop; CPU-bound work that **holds the GIL** (SEP star detection, astroalign registration) goes to the shared `ProcessPoolExecutor` in `galileo.core.compute` via `await run_cpu(fn, *args)` (`run_cpu_sync` from a `QThread`, `imap_cpu` for an ordered, memory-bounded batch); in a thread it would still stall the UI for seconds. Pure-numpy work releases the GIL and uses `asyncio.to_thread` instead, which avoids copying frames between processes. Functions sent to the pool must be module-level and picklable. The test suite sets `GALILEO_CPU_WORKERS=0` (autouse fixture) so monkeypatched functions still take effect; only `test_nfr.py`'s TC-NFR-PERF-020 tests use the real pool.

**Multi-mount support**: device instances live in a `DevicePool` keyed per **Pier** (`galileo.core.devices`, `ARCH-080`) — not a single global registry — because `galileo.observatory` groups multiple Piers into an Observatory with shared or per-Pier resource scoping (dome/safety) on top, without the device layer itself needing to know about Observatories. Each Pier runs its own independent session/scheduler pair.

**Star detection uses SEP everywhere in core** (autofocus, imaging-tab stats, library quality metrics) — `photutils` is deliberately reintroduced only in the VSTarget plugin's `galileo.plugins.vstarget.analysis` for aperture photometry, a different problem SEP doesn't solve. Don't conflate the two or "unify" them; `docs/plugins/vstarget/SDD.md` §2.1 explains why they coexist (core SDD §2.6 is a pointer to that section, not the explanation itself, since this decision moved with the plugin's own docs).

**Persistence is unified**: one Peewee ORM database (`galileo.library`'s repository catalog, `galileo.history` session metrics, scheduler job queue, and VSTarget's variable-star data all share the same DB via `peewee-migrate`-managed schema) — not separate SQLite files per module. A schema change is a new numbered file in `galileo/library/migrations/` (never `create_tables` or hand-patched columns); `init_db` applies pending ones at start-up. The catalog models keep AstroFiler's names (`fitsFile`, `fitsSession`, …) and camelCase columns on purpose, so AstroFiler databases open unchanged.

**Firm rule — configuration lives in the database, never in JSON files.** All application and user configuration (Options pages, per-screen preferences, layouts, notification/watchdog/guiding/imaging/planning settings, equipment profiles, and any new setting) is stored in the shared Peewee database through the common settings store, with schema changes as numbered `galileo/library/migrations/` files. Do not add new `*.json` / `*.ini` config files under `get_config_dir()` or anywhere else, and do not write a new per-module settings file "for consistency" with an old one. The only exceptions are (a) user-chosen interchange/export files (e.g. `.gses` session files, CSV/JSON exports) that the user explicitly saves or loads, and (b) the minimal bootstrap pointer needed to locate the database itself. A change that adds config JSON is not done.

**FITS is the sole working image format** (project-wide constraint, SDD §4.18); XISF is accepted only on import via a best-effort converter in `galileo.library` and never read/written anywhere else in the codebase.

### Key modules at a glance

| Module | Responsibility |
|---|---|
| `galileo.core.devices` | Device-category port interfaces, `DeviceCapabilities`, `DevicePool` (per-Pier) |
| `galileo.adapters.indi` / `galileo.adapters.alpaca` | INDI / Alpaca implementations of every device port |
| `galileo.equipment.profiles` | Pier = one mount + one or more `OpticalTrain`s; JSON/pydantic persistence |
| `galileo.observatory` | Groups Piers into an Observatory; shared dome/safety resource scoping |
| `galileo.session_exec` | `SessionExecutor`: runs a Sessions-screen block list (nested via indent) against the Pier's devices; also holds the plugin `BlockRegistry` |
| `galileo.scheduler` | Multi-night job queue layered above the session executor (triggers, doesn't duplicate, `SessionExecutor`) |
| `galileo.autofocus`, `galileo.platesolve`, `galileo.calibration`, `galileo.meridianflip`, `galileo.guiding`, `galileo.dome`, `galileo.safety` | Domain-core workflow services, each behind its own adapter interface (`SolverAdapter`, `GuiderAdapter`, etc.) |
| `galileo.library` | Vendored AstroFiler: catalog models + `migrations/` (the schema — AstroFiler's `001`-`012`, then Galileo's), `core/` (ingest, sessions, master frames, calibration, quality, duplicates), `services/` (GCS, smart telescopes), `registrar` (session-executor hook), `config` (`library.ini`). Screens are `galileo.ui.library`; batch utilities are `galileo.commands` |
| `galileo.plugins.vstarget.planning` / `.analysis` | Vendored VSTarget: AAVSO planning and photometry, shipped as first-party plugins — requirements/design in `docs/plugins/vstarget/`, not core `docs/` |
| `galileo.planning.sky_atlas` / `.framing`, `galileo.ui.skymap` | Catalog/visibility, FOV/framing, and the live planetarium view — three distinct UIs sharing one bundled catalog DB |
| `galileo.plugins` | Entry-point-based plugin discovery/load, manifest/version checks, `PluginContext` callback surface |
| `galileo.help` / `galileo.ui.help` | In-app help: Markdown in `galileo/help/content/<screen_id>.md`, one `##` heading per control (matched to the control by its label/button text). **Adding or renaming a control means updating that screen's help file**; `python -m galileo.ui.help --audit` lists controls with no entry. A new screen needs `tag_help_screen(page, "<id>")` where it is built |
| `galileo.bus` | The `EventBus` / `Event` types used for all cross-module decoupling |
| `galileo.platform` | All OS-specific path resolution (config/data/cache/log dirs) — isolated here per `NFR-PORT-010` |

When changing a module's public behavior, check whether its SDD §4.x subsection's "Satisfies" line names requirement IDs you'd be affecting, and whether a corresponding `TC-*` test in `tests/` needs updating.
