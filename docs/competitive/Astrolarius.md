# Competitive Analysis — Astrolarius (planning functions) and Galileo gaps

*Reviewed 2 December 2026. Purpose: record what Astrolarius does in the planning space, show how it looks, and list what Galileo's Planning module lacks, as input to future core enhancements.*

This is an analysis document, not a requirement set. Nothing here is committed scope. Per the project's docs-chain rule, anything adopted goes through PSD → SRS → SDD → RTM before it is built. The IDs in section 5 are **proposed labels only**; none are reserved in the SRS or RTM.

## 1. What Astrolarius is

[Astrolarius](https://astrolarius.app) is a free web app (installable as a PWA) for **planning** astrophotography nights. It does not control equipment. Its author builds it as a guide for hobbyists with a mix of rigs, including smart telescopes (Seestar, Dwarf, Vaonis) and conventional gear. It runs entirely in the browser, with an optional account for sync. It is in Spanish and English and is under active development; its changelog showed several releases a week in late November 2026.

| Attribute | Finding |
|---|---|
| Positioning | "Tell me whether to set up tonight, and what to shoot with the gear I own" |
| Audience | Beginners through veterans; an experience level tunes how much it explains |
| Gear model | Rigs = telescope + reducer + camera (+ filters), assigned to named mounts. Smart telescopes are first-class rigs |
| Data sources | Open-Meteo (forecast, air quality; CC BY 4.0), DSS2 imagery via CDS/STScI, OpenStreetMap, Astronomy Engine (MIT) for ephemerides |
| Sky model | Bortle class per site, user-drawn horizon, Moon phase and position, planets, comets, eclipses |
| Account | Optional (Google or email code); a backup file can be saved and restored; a demo mode (`?ver=ejemplo`) with sample gear |
| Out of scope for it | Device control, capture, calibration, library, plate solving |

**How this review was done.** Screens were captured from the live demo (`https://astrolarius.app/?ver=ejemplo`) with headless Chrome on a 1360 px wide viewport. The scheduling and scoring logic was read from the app's published JavaScript and its rules file (`datos/reglas.json`). Most threshold values there are marked by the author as "to be reviewed" and should be treated as unvalidated defaults. Screens that need user input or a signed-in account (for example the Alignments tool's results, History and the Copiloto task list) were not exercised end to end, so their descriptions come from the source and the changelog. The captures show a sample site (Alanís, Spain; Bortle 3.4) on 2 December 2026.

## 2. Function inventory

Each entry lists what it does, how the user meets it, and how Galileo compares. "Galileo has" statements come from a code search of `galileo/planning/`, `galileo/autoschedule.py`, `galileo/safety.py` and the What's Up Tonight screen. Where I could not confirm a claim, it is marked *unverified*.

### 2.1 Tonight: the verdict, best targets and plan

#### Home — "Set up tonight?" verdict

![Home](astrolarius/noche.jpg)

- One headline answer: **Yes, set up** / **Don't set up** / **No verdict** (beyond forecast range), with a one-line reason ("Clear most of the night, good transparency and good seeing").
- Supporting chips: hours of good dark time, Moon illumination, rain.
- A timeline bar of the night: best window highlighted, bad hours shaded, a "now" marker.
- An advisory box with a concrete instruction, for example a dew warning that names which optical surfaces on which of the user's telescopes need heater straps.
- Astro-dark window, Moon phase and Moon-up window, and the plan for the night in one sentence.
- The verdict is derived from the forecast, the user's dew-heater and cloud-tolerance settings, and Moon and darkness.
- **Galileo:** What's Up shows a day/night band and advisories, but no single go/no-go verdict. *Gap G1.*

#### Best tonight

![Best tonight](astrolarius/noche_mejor.jpg)

- Ranked cards, best to worst, for **each rig the user owns**, filterable by object type and rig, with an "Only good fits" toggle.
- Each card shows a DSS2 thumbnail, usable hours and the time span they fall in, a framing statement ("Just fits in the field", "Doesn't fit whole: the bright part", "Fits with room to spare"), Moon distance, a score, the recommended filter, and a mini altitude bar.
- "Why 7 h 26 min?" explains the number. "Add to plan" and "Target page" are on every card.
- **Galileo has:** a ranked list with FOV fit per optical train (`galileo/planning/recommend.py`, `rank_for_train`), Moon separation, an advisory layer and a confidence badge. **Missing:** the per-card "why this many hours" explanation, the filter recommendation, the partial-framing wording, and a combined thumbnail-card layout (Galileo has thumbnail support via `thumbnail_pack.py`; the layout was not checked).

#### Tonight's plan

![Tonight's plan](astrolarius/noche_plan.jpg)

- A chart per **mount**, each listing the rigs that can go on it. The user picks the main target for each mount, then fills the gaps ("Chain automatically").
- Suggestions come in two groups: "Your projects that fit tonight" (with hours still needed and season left) and "And tonight's best".
- A "Not tonight" line explains rejected targets ("it doesn't fit whole in your field: in Framing, pick an area or 'Frame just one part'").
- The automatic planner is a dynamic-programming search over 5-minute slots, per mount. It enforces a minimum block length, a cap on changes per mount, switch costs for filter, object and mount handoff, and no duplicate object across mounts. Planets get a 2–3 hour block centred on meridian passage.
- **Galileo has:** Autoschedule (`galileo/autoschedule.py`), a greedy earliest-slot placement in priority order. **Missing:** optimal chaining, per-mount handoff, switch cost, and plain-language reasons for rejection. *Gap G6.*

#### Copiloto (the night as a checklist)

![Copiloto](astrolarius/noche_copiloto.jpg)

- Turns the plan into phases: afternoon, setup (sunset minus 90 min), twilight, capture start, during the night (timed events), and wrap-up.
- Timed alerts name the object ("Elephant's Trunk: crosses the meridian", "M 42 will be behind your horizon in 15 min"), optionally spoken aloud or vibrating.
- Tracks tube acclimatisation per telescope and says when to refocus.
- Gives GOTO coordinates and a camera rotation angle for each framing.
- The screen switches to red mode automatically for night use.
- **Galileo:** the Session Executor automates these steps; Galileo has no human-facing manual-mode checklist. *Low relevance for an automated core, high for users without automation.*

### 2.2 Projects

#### Projects ("Deep sky")

![Projects](astrolarius/proyectos_en-curso.jpg)

- A project is an object plus a rig. The goal is **hours per filter or channel** (proposed per object type, editable). Hours accumulate from nights the user confirms, and re-confirming a night replaces it instead of adding twice.
- States: in progress, pending (visible now / later on), finished. A project in the off-season goes "on hold" and returns to "in progress" when its season opens, with a notice.
- **"Tonight's pick"** ranks projects by usable hours tonight, hours still missing, remaining days of season, and whether the rig is ready. It lists runners-up and says why others are rejected ("barely rises tonight, better on Thursday, Dec 10"). A recommendation only appears if the night gives at least 3 usable hours.
- Each project has "Add to tonight's plan", "Change goal", "Finish project" and "Altitude chart" actions.
- It supports mosaics, framing "just one part" of a large object, and a camera angle per project. Monochrome cameras track per-channel goals (Hα 6 h of 8 h, OIII 2 h of 6 h).
- High-contrast objects (bright cores, bright stars) get **separate exposure sets (HDR)**, up to four per object. The rules file lists a further 18 such objects added on 30 November.
- **Galileo has:** a library and history of acquired frames and sessions, so the hours-done side exists in data, but I found no goal, season or project object in the planning code. *Gap G3.*

#### Find a target

![Find a target](astrolarius/proyectos_buscar.jpg)

- Search by name or catalogue number (M, NGC, Sh2), plus curated lists: "Up tonight" (must-sees ranked by usable hours) and "Must-sees" grouped by galaxies, nebulae, clusters, and Moon and planets, each with a usable-tonight dot.
- Each target has a page saying what to set up tonight (rig, filter, exposure, and whether the Moon interferes), plus "When can you shoot it?" using a minimum-hours-per-night setting.
- **Galileo has:** a far larger searchable catalogue with criteria filters (`planning.search`), a framing tool and a star atlas. Astrolarius's strength is the curated, plain-language layer on top; Galileo's is breadth.

#### How long should I expose?

![Exposure advisor](astrolarius/proyectos_exponer.jpg)

- Answers "how long per sub, how many subs, over how many nights". Inputs are the rig, filter, target, guiding ability and hours wanted; everything else is pre-filled.
- Uses Robin Glover's sky-noise-versus-read-noise method (the same maths as SharpCap and the N.I.N.A. Optimal Exposure plugin). The output is the **smallest of four limits**, and the screen says which one is limiting: **sky** (50 s), **guiding** (300 s), **risk of losing a sub** (10 min), **plane and satellite rejection** (24 min).
- Adds a core-exposure suggestion for bright regions ("40 × 30 s for the core"), a file-count and storage estimate, and a "Balanced / Conservative" choice that never shows the underlying noise percentage.
- Offers a "upload a test sub and I'll measure your real sky" refinement.
- Reduces the sub to a length the user probably already holds darks for.
- **Galileo:** a code search found sub-exposure terms in `session_exec.py` and `ui/session_blocks.py`; I did not confirm whether they implement this calculation. *Unverified; Gap G5.*

### 2.3 Sky and conditions

#### Weather

![Weather](astrolarius/cielo_tiempo.jpg)

- A seven-night strip, each night with a verdict, a good/bad bar, usable hours, Moon and rain. Forecasts are flagged as reliable only 3–4 days out; later days say "No verdict".
- **"What's limiting the night":** a 0–100 night score and the named limiter ("Clouds from 10:00 PM on"). The score combines weather, darkness, Moon, Bortle and forecast distance; the limiter is the component that loses the most points.
- An hour-by-hour grid: good-for-imaging, cloud %, dew margin (°C above dew point), tap-for-detail, and a "Seeing: explain it" link.
- **Seeing estimate:** Open-Meteo has no seeing, so Astrolarius derives it from jet-stream wind at 250 hPa and the wind shear between 250/500/850 hPa.
- **Rain watch:** while the app is open it re-checks every 15 minutes and sounds an alarm if rain is expected within 45 minutes. The rules are: under 15% no warning; 15–39% "set up, but don't go to sleep"; 40–69% "only if you can pack up in time"; 70% or any thunderstorm "don't set up". The plan ends 30 minutes before a bad hour.
- **Galileo has:** a Weather page (`_weather_page.py`), Astrospheric seeing/cloud/transparency (`astrospheric.py`), aurora (Kp) and smoke rows (`sky_conditions.py`), and a safety monitor with weather and rain handling (`safety.py`). **Missing:** the night score with a named limiter, the multi-night verdict strip, the derived seeing fallback (Astrospheric needs a key), and the user-tunable verdict rules. *Gaps G1, G2, G4.*

#### Calendar

![Calendar](astrolarius/cielo_calendario.jpg)

- A month grid colour-coded by how much dark Moon-free time each night has, with icons for deep-sky night, narrowband night, mixed, Moon terminator and "mineral Moon" nights.
- Upcoming events: meteor showers, planetary oppositions and greatest elongations, Moon phases.
- A "What to do tonight" card tailored to the user's gear and projects.
- **Galileo:** the Schedule screen has an almanac shading band; a month-level "which nights are good for what" planner was not found. *Gap G8.*

#### Horizon

![Horizon](astrolarius/cielo_horizonte.jpg)

- Draw obstacles directly on an azimuth/altitude chart: trees, buildings, hills, and a "balcony wall". It reports "93% of the sky clear above 30°".
- Includes **roofs** (things overhead, such as a balcony above), which block from a height upward, the opposite of an obstacle. "I shoot from a balcony" is a one-tap preset.
- Each block can have a left/centre/right height curve for perspective, and horizons can be copied between sites. Every calculation (usable hours, alerts, plans) honours it.
- **Galileo has:** a `HorizonProfile` in `galileo/planning/sky_atlas.py` used by What's Up and Autoschedule. I did not check whether it models overhead obstructions (roofs) or provides a visual editor. *Unverified; Gap G7.*

#### Alignments

![Alignments](astrolarius/cielo_alineaciones.jpg)

- Finds the dates on which the Moon, Sun or the Milky Way core line up exactly with a chosen landmark. The user places two points on a map (where they stand, what they photograph); the app shows the best dates in the next 12 months and a preview with their focal length and sensor.
- Tells the user **where to stand**, with a Google Maps button and copyable coordinates. It uses terrain elevation and refraction.
- **Galileo:** nothing equivalent found. *Gap G9, niche but highly shareable.*

#### Eclipse 2027

![Eclipse](astrolarius/cielo_eclipse.jpg)

- A countdown for the 2 August 2027 eclipse computed for the user's site (here 95.9% partial), with contact times, maximum, and a printable "plan B" sheet.
- A spoken countdown that tells you when to remove the filter, the diamond ring, totality and when to put glasses back on. Bracketed shot series are configured per camera type (DSLR, astro camera, smart telescope, or just watching).
- A "check my clock" step compares the device clock with the server to correct for drift.
- **Galileo:** no eclipse planner. *Gap G9; event-specific and time-limited.*

### 2.4 Gear and setup

#### My gear

![My gear](astrolarius/equipo_equipo.jpg)

- Brand and model are picked from catalogues (smart telescopes, telescopes, reducers, cameras, filters), and optical figures are filled in. Items can be starred, and each rig is marked ready or not (back-focus done, cables connected).
- Which mounts each rig fits is recorded, which the planner enforces.
- Filters carry their emission-line passbands, which drive filter recommendations.
- Smart telescopes appear as complete rigs: built-in filters, no guiding, no meridian flip, and near-zenith frame loss on alt-az mounts (the score is reduced and a warning shown).
- **Galileo has:** equipment profiles with Pier and OpticalTrain (`galileo.equipment.profiles`) but no per-rig "ready" flag or mount-compatibility list was found in the planning code. *Partly covered; Gap G6.*

#### Settings

![Settings](astrolarius/ajustes.jpg)

- **"How I decide whether to set up":** the user says whether they have dew heaters (dew then warns but doesn't lower the score) and how much cloud they will risk (Demanding / Normal / Breaks are fine). These change the verdict, the plan and the evening alert.
- **Minimum hours per night** for a night to count as "shootable".
- **Nightly alert:** a push notification at a chosen time or 1–3 hours before sunset, optionally also on bad nights, with a separate storm/rain alert for the next 3 hours (at most once every 6 hours) and an overnight option for unattended rigs.
- Copiloto voice or vibrate-only; backups saved to a file; sign-in by email code.
- **Galileo:** Options > Planning exists; I did not find verdict-rule settings or a scheduled evening notification in the planning code. *Gap G1.*

### 2.5 Other functions seen in the source or changelog

| Function | Summary | Galileo |
|---|---|---|
| Filter advisor | Recommends narrowband, dual-band or broadband per target and night from the target's emission lines, Moon illumination and distance, Bortle and bright stars; warns about halos and unmodified DSLRs in narrowband | None found (G5) |
| Moon photography sheet | "Rule of 11" with phase and altitude corrections, f/8 and ISO 100 defaults, motion-blur limit (the Moon drifts about 15″/s) | None found (G9) |
| Planet planning | Planetary window = meridian ±1 h, above 40°, Sun below −6°, no poor seeing; scale checks for planetary cameras | Planets exist in `minor_bodies.py`; the window and scale rules were not found (G10) |
| Faint-dust (IFN) gating | Recommended only to veterans at Bortle ≤ 4, no Moon, ≥ 5 usable hours | None (G10) |
| Beginner limits | Magnitude and fame limits for beginners so they aren't sent to faint targets | Equivalent not found (G10) |
| Companion objects | "Also in the field" suggestions for the chosen target | Unknown |
| Light-pollution tools | Bortle by map pick, GPS, or typing it in; link to lightpollutionmap | Galileo has `darksky.py` (modelled Bortle and SQM), arguably ahead here |
| Backfocus calculator, collimation star test, virtual telescope, Learn pages | On the project website rather than in the app | Out of scope |
| Language, red mode, units | English/Spanish, imperial units, red-light mode | Not planning-specific |

## 3. What Galileo already does as well or better

| Area | Galileo | Astrolarius |
|---|---|---|
| Catalogue | Large bundled sky-atlas DB, many catalogues, search with criteria, saved targets | Curated list of popular objects (30 on the "Best tonight" list) |
| Framing | FOV/mosaic framing tool, HiPS cut-outs, live planetarium (`ui/skymap`) | FOV fit statement only |
| Observatory model | Multiple Piers per Observatory, per-Pier schedulers | Mounts and rigs, one site per plan |
| Execution | Sessions, Session Executor, Scheduler run the plan | Does not run anything |
| Advisories | Aurora (Kp), smoke/transparency, Astrospheric | Open-Meteo only |
| Dark-sky data | Modelled Bortle and zenith SQM (`darksky.py`) | User-entered Bortle |
| Persistence | Unified database, library, history | Browser local storage and optional account |

## 4. Design ideas worth borrowing (apart from features)

1. **Say what is limiting.** Every score ends in a named cause ("clouds from 10 PM", "your sky: 50 s"), never a bare number.
2. **Plain words over parameters.** The exposure advisor hides the noise percentage and offers "Balanced / Conservative".
3. **Explain rejections.** "Not tonight: X doesn't fit whole, in Framing pick an area" says what to do about it.
4. **Honest forecast range.** Nights beyond 3–4 days get "No verdict", not a guess.
5. **Rules the user can change, with a safe default.** "Out of the box, I use my own rules."
6. **Re-confirming replaces, never double-counts.** Project hours are derived by summing nights.

## 5. Galileo gaps for future core enhancement

Priority is a judgement of user value against effort, assuming Galileo's existing forecast, catalogue and scheduler pieces are reused. Everything below composes existing modules, in line with the event-bus and ports-and-adapters rules. None needs new device ports.

| ID (proposed) | Gap | Why it matters | Builds on | Priority |
|---|---|---|---|---|
| **G1** | **Night go/no-go verdict** with a 0–100 night score, a named limiter, user-tunable rules (dew heater, cloud tolerance), plus an optional **evening notification** (and storm/rain alert) at a set time or relative to sunset | The most-used Astrolarius feature; answers the first question every imager asks. Galileo already holds every input | `planning/recommend.py` (`_weather_factor`, observability), `safety.py`, `astrospheric.py`, `planning/darksky.py`, `settings.py`, notification adapters | High |
| **G2** | **Multi-night outlook strip** (7 nights, verdict per night, "no verdict" beyond forecast reliability) | Lets users choose which night to set up for | Same inputs as G1; `ui/app_window/_weather_page.py` | High |
| **G3** | **Imaging projects with hour goals**: target plus optical train, goal hours per filter/channel, season window, states (active / on hold / done), "tonight's pick" ranking | Turns a list of targets into a multi-night plan; the library and history already hold the hours done | `galileo.library`, `galileo.history`, `scheduler`, `saved_targets.py`; new migration for goals | High |
| **G4** | **Derived seeing estimate** from upper-air wind (250/500/850 hPa) as a fallback when no Astrospheric key is present, and a **15-minute rain watch** with a pack-up deadline in plans | Makes seeing and rain advice work with no account | Open-Meteo fields (the forecast client already exists); `safety.py`; Weather page | Medium |
| **G5** | **Advisors**: (a) exposure advisor (sky noise vs. read noise, with guiding, risk and rejection limits, naming the limiting factor); (b) filter advisor from target emission lines, Moon and Bortle | Removes two of the most common beginner questions. Needs camera read-noise and filter passband data | Equipment profiles, camera and filter records, `session_blocks.py` (check for existing exposure maths) | Medium |
| **G6** | **Smarter multi-rig planning**: per-mount rig compatibility, rig readiness flag, optimal chaining (dynamic programming with switch costs and a block-length rule), plain-language rejection reasons | Autoschedule is greedy; users with 2+ mounts or smart scopes would gain the most | `autoschedule.py` (`plan_autoschedule`), `equipment/profiles.py`, `observatory.py` | Medium |
| **G7** | **Horizon editor** with overhead obstructions (roofs), curve per block, "sky clear above 30°" stat and copy between sites | Balcony and urban observers are poorly served by a flat obstruction profile | `HorizonProfile` in `sky_atlas.py` (verify what it already supports) | Medium |
| **G8** | **Month calendar** colouring each night by dark Moon-free hours and best use (deep sky / narrowband / planets), with a events list (showers, oppositions, elongations) | Strategic planning beyond tonight | `planning/visibility.py` (Moon), `minor_bodies.py` | Low–Medium |
| **G9** | **Event and niche tools**: Moon/Sun/Milky Way alignment finder with a where-to-stand map, eclipse countdown, Moon exposure sheet | Distinctive, popular and shareable. Moderate effort, small audience for an imaging suite | `visibility.py`, skymap, `ui/skymap` | Low |
| **G10** | **Target-rule refinements**: planet windows and scale checks, IFN gating, beginner limits, HDR flags for high-contrast objects, "also in the field" companions | Improves ranking quality at low cost; mostly data and rules | `recommend.py` | Low |

### Suggested sequencing

1. **First release:** G1 and G2 together. They share inputs, use only existing data and need no schema change beyond settings. Reuse the settings store and the planning Options page.
2. **Second:** G3, which needs a migration and drives most of the value for returning users, then G4.
3. **Later:** G5–G7 as rules and data allow; G8–G10 opportunistically.

### Before adopting anything

- **Licence and provenance.** I found no licence for Astrolarius's code or data. Take ideas only; implement independently. The underlying methods are public: Open-Meteo (CC BY 4.0, needs attribution), Robin Glover's exposure method (2018), jet-stream-based seeing proxies, and Astronomy Engine (MIT).
- **Threshold values.** The Astrolarius numbers (15/40/70% rain bands, 3-hour minimum for a recommendation, 50% cloud hours) are the author's unreviewed defaults. Calibrate against Galileo's own safety thresholds and user feedback, and expose them as settings.
- **Open verification items.** Confirm in code before scoping: (a) whether `session_exec.py` or `session_blocks.py` already compute sub-exposure; (b) what `HorizonProfile` supports; (c) whether the Weather page already shows a multi-night strip; (d) whether Autoschedule models switch costs.
- **Docs chain.** Adopted items need a PSD note, SRS requirements with RTM rows and `TC-*` tests, an SDD §4 update, inline help and wiki entries, and a changelog entry, as the project's definition of done requires.

## 6. Method and limits

- Captured with headless Chrome through Playwright against the live demo. The capture and analysis scripts live in a scratch directory outside the repository; the 14 images in `astrolarius/` are the only artefacts kept.
- Some screens (Alignments, Copiloto, History, Learn) opened without content in the demo because they need user input or past nights; the Copiloto and Alignments descriptions come from source comments and the changelog.
- The app has a red-light night mode (and Copiloto switches to it on its own); the captures were taken in the normal theme.
- Astrolarius changes quickly. Re-check before relying on any single detail.
