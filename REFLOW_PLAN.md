# Reflow Plan

**Status: all 5 steps done (2026-12-17): register#168, the models, register#169, the staff pages, register#170, the oven key and settings sync (read), register#171, the uploads, and register#172, the session pages. Next: the oven side (OpenTorch Phase 4). Issues register#168 to register#172.** The models, API and pages Register needs so that
a reflow oven running OpenTorch can work as a satellite device of Register, in the same way as a
Testomatic tester. The oven side is planned in the OpenTorch project
(`~/Dropbox/SuperHouse/Projects/OPENTORCH/replacement-plan.md`, sections "Register integration",
"Tuning on the oven" and "Oven states"). Decisions below are Jon's, 2026-12-16, unless a different
date is given.

## Question

OpenTorch replaces the vendor software of a Torch R350 reflow oven with a Raspberry Pi running a
supervisor (`opentorchd`) and a Django UI (`opentorch-ui`). The UI is to work like
`testomatic-ui`: operators log in with their Register credentials, reflow profiles are set up in
Register and synced to the oven, and session logs are uploaded to Register for reporting. What does
Register need for this?

## Response

### What the oven needs from Register

1. **Operator login:** the existing `POST auth/verify/`, called with the oven's own key.
2. **Profiles to run:** a reflow profile has two parts.
   - The **paste profile**: the target board temperature curve,
     from the solder paste datasheet. It is the same for every oven.
   - The **oven settings**: the zone setpoints (SVs) and belt speed that make one model of oven
     produce that curve. They are found by probe passes and do not carry over to another oven
     model. One paste profile can have several named sets for the same oven model (for example
     "Trial 1" and "Trial 2"), so a known-good set stays available while another is tuned.
3. **Settings saved on the oven:** tuning happens at the oven (edit SVs, run, probe, repeat), so
   the oven saves new settings versions and uploads them. Register gives the version numbers.
4. **Session upload:** each session's data and its CSV log, and the probe passes the operator saved.

### What exists in Register that this follows

- **`TestSuite` versioning** (`testing` app): one row per version, `version` + `status`
  (`DRAFT`/`SAVED`), at most one draft per parent (the highest version), "save" marks the draft
  `SAVED` in place, "discard" deletes it. The API never lists or returns a `DRAFT`.
- **`TestModuleType` / `TestModule`**: an abstract type and its physical instances.
- **`Tester` keys**: `Tester.api_key` / `regenerate_api_key()`, accepted only on endpoints that
  opt in through `api/auth.py`'s `AuthByUserOrTesterApiKey`. Requests made with such a key are
  not scoped to an organisation.
- **`auth/verify`** accepts staff operators only. Only staff use the oven, so this is correct.
- **No session upload exists yet.** testomatic-ui#6 stores test runs only on the device so far. The
  session upload here is the first, and testomatic-ui can follow the same pattern (see "Session upload").

### Decisions (2026-12-16)

| # | Decision                                                                                                                                                                            |
|---|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| 1 | ~~Version the paste profile as well as the oven settings.~~ Only oven settings have versions (changed 2026-12-17, see below).                                                       |
| 2 | Two models for ovens: `OvenType` (the model of oven, with its zone layout) and `Oven` (one physical oven).                                                                          |
| 3 | The oven uses its own API key (`Oven.api_key`), not a staff user's key. Each session is recorded as from that oven, and the key can be revoked without touching a person's account. |
| 4 | Only the probe passes the operator saves are uploaded as `ProbePass` rows. The full trace is in the session's CSV either way.                                                       |
| 5 | A new staff-only Django app, `reflow`.                                                                                                                                              |

### Models (`reflow` app)

All pages and API endpoints are staff-only, like the `testing` app.

#### `OvenType`

A model of oven, like `TestModuleType`.

| Field                        | Type                        | Notes                                                                                                                                                           |
|------------------------------|-----------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------|
| `name`                       | `CharField`                 | "Torch R350"                                                                                                                                                    |
| `zone_count`                 | `PositiveSmallIntegerField` | 12                                                                                                                                                              |
| `zone_layout`                | `JSONField`                 | One entry per zone: `zone`, `label` ("T1", "B5", "Conv."), `row` (`top`/`bottom`), `column`, `span`. Register uses it to draw the SV grid in the oven's layout. |
| `sv_max`                     | `PositiveSmallIntegerField` | 280 (°C). Every SV must be at or below it.                                                                                                                      |
| `belt_hz_min`, `belt_hz_max` | `DecimalField`              | Allowed belt speed range for settings.                                                                                                                          |
| `notes`                      | `TextField`, blank          |                                                                                                                                                                 |

R350 layout (entry → exit): top T1–T4 = Z1, Z3, Z5, Z7, then Z9 (convection, spans the last
three bottom columns); bottom B1–B7 = Z2, Z4, Z6, Z8, Z10, Z11, Z12.

#### `Oven`

One physical oven, like `Tester`. IDs are the auto PK, shown as `#<pk>`.

| Field       | Type                       | Notes                                                            |
|-------------|----------------------------|------------------------------------------------------------------|
| `name`      | `CharField`                |                                                                  |
| `oven_type` | FK → `OvenType`, `PROTECT` | `related_name='ovens'`                                           |
| `notes`     | `TextField`, blank         |                                                                  |
| `api_key`   | `CharField`, unique        | Set only by `regenerate_api_key()`, same as `Tester` and `User`. |

#### `ReflowProfile`

A solder paste with its target curve. It has no versions.

| Field                                   | Type                             | Notes                                                                 |
|-----------------------------------------|----------------------------------|-----------------------------------------------------------------------|
| `name`                                  | `CharField`, unique              | "AIM M8 SAC305"                                                       |
| `paste`                                 | `CharField`                      | "AIM M8 no-clean"                                                     |
| `alloy`                                 | `CharField`                      | "SAC305"                                                              |
| `liquidus_c`                            | `PositiveSmallIntegerField`      | 217                                                                   |
| `heat_c`, `soak_c`, `spike_c`, `cool_c` | `PositiveSmallIntegerField` (°C) | Temperature at the end of the phase; the spike is the highest         |
| `heat_s`, `soak_s`, `spike_s`, `cool_s` | `PositiveSmallIntegerField` (s)  | When the board reaches it, from the start of the curve (25 °C at 0 s) |
| `notes`                                 | `TextField`, blank               | Datasheet reference                                                   |

#### `OvenSettings`

A named set of oven settings for one paste profile and one oven type.
`UniqueConstraint(['profile', 'oven_type', 'name'])`.

| Field       | Type                            | Notes     |
|-------------|---------------------------------|-----------|
| `profile`   | FK → `ReflowProfile`, `PROTECT` |           |
| `oven_type` | FK → `OvenType`, `PROTECT`      |           |
| `name`      | `CharField`                     | "Trial 1" |

#### `OvenSettingsVersion`

One version of the SVs and belt speed. Same versioning as `TestSuite`.

| Field                                      | Type                           | Notes                                                                                        |
|--------------------------------------------|--------------------------------|----------------------------------------------------------------------------------------------|
| `settings`                                 | FK → `OvenSettings`, `CASCADE` | `related_name='versions'`                                                                    |
| `version`, `status`, `created_dt`, `notes` |                                | As `TestSuite`                                                                               |
| `zone_svs`                                 | `JSONField`                    | List of `zone_count` integers, zone 1 first, each 0 (zone off) to `sv_max`                   |
| `belt_hz`                                  | `DecimalField`                 | Within the type's belt range                                                                 |
| `source`                                   | `CharField`: `REGISTER`/`OVEN` | Where the version was made                                                                   |
| `based_on`                                 | FK → self, `SET_NULL`, null    | The version a version from the oven started from; null for a draft imported from a TOML file |
| `created_by_user`                          | FK → `User`, `SET_NULL`, null  | Same rule as `CreatedByMixin`: at most one creator is set                                    |
| `created_by_oven`                          | FK → `Oven`, `SET_NULL`, null  |                                                                                              |
| `operator_email`                           | `EmailField`, blank            | Who saved it, for a version made on an oven (added in register#171)                          |

#### `ReflowSession`

One session uploaded from an oven.

| Field                                   | Type                                        | Notes                                                                                                            |
|-----------------------------------------|---------------------------------------------|------------------------------------------------------------------------------------------------------------------|
| `oven`                                  | FK → `Oven`, `PROTECT`                      | `related_name='sessions'`                                                                                        |
| `session_uuid`                          | `UUIDField`                                 | Made by the oven. `UniqueConstraint(['oven', 'session_uuid'])`                                                   |
| `settings_version`                      | FK → `OvenSettingsVersion`, `PROTECT`, null | Null for a session of a draft that was never saved                                                               |
| `profile`                               | FK → `ReflowProfile`, `PROTECT`, null       | Its curve is the target of the probe passes; also set for a draft session                                        |
| `settings_snapshot`                     | `JSONField`                                 | What actually ran: SVs, belt speed, and for a draft its name and each revision with its time                     |
| `operator`                              | FK → `User`, `SET_NULL`, null               |                                                                                                                  |
| `operator_email`                        | `EmailField`                                | Kept if the user is later deleted                                                                                |
| `started_from`                          | `CharField`: `KIOSK`/`LAN`/`CLI`            |                                                                                                                  |
| `heat_on_dt`, `ready_dt`, `heat_off_dt` | `DateTimeField` (`ready_dt` null)           | `ready_dt`: first time the oven reached READY                                                                    |
| `end_reason`                            | `CharField`: `STOPPED`/`FAULT`/`NO_UI`      | `NO_UI`: stopped by the 5-minute no-UI rule                                                                      |
| `fault_reason`                          | `CharField`, blank                          |                                                                                                                  |
| `bus_misses`                            | `PositiveIntegerField`                      |                                                                                                                  |
| `log_file`                              | `FileField`                                 | The session CSV, at `reflow_sessions/{oven_id}/{session_uuid}.csv`. Staff only, by `serve_media`'s default rule. |
| `uploaded_dt`                           | `DateTimeField`, auto                       |                                                                                                                  |

#### `ProbePass`

A probe pass the operator saved.

| Field                                                                            | Type                              | Notes                                |
|----------------------------------------------------------------------------------|-----------------------------------|--------------------------------------|
| `session`                                                                        | FK → `ReflowSession`, `CASCADE`   | `related_name='passes'`              |
| `order`                                                                          | `PositiveSmallIntegerField`       |                                      |
| `start_s`, `end_s`                                                               | `PositiveIntegerField`            | Position in the session log          |
| `revision`                                                                       | `PositiveSmallIntegerField`, null | Draft revision, for a tuning session |
| `ramp_avg`, `ramp_max`, `soak_s`, `tal_s`, `peak_c`, `t40_to_peak_s`, `cool_max` | Decimal / integer, null           | The `profile_report.py` measures     |

### Versioning rules

- **Drafts in Register** work exactly as `TestSuite` drafts: edit in place, "Save new version"
  marks it `SAVED`, "Discard draft" deletes it. A `SAVED` version never changes.
- **A settings version from the oven** is created directly as `SAVED`, with the next version
  number. Register refuses it (`409`) if its `based_on` is not the latest `SAVED` version of that
  set, or if the set has a draft in Register. The oven then saves it as a new named set (for
  example "Trial 1 (oven, 14 Dec)"). Nothing is merged or overwritten.

### API (Django Ninja, `reflow/api.py` on the shared router)

New auth class in `api/auth.py`: **`AuthByUserOrOvenApiKey`** (a `User` key first, then an `Oven`
key), applied per route, as `AuthByUserOrTesterApiKey` is. An oven-key request is limited to
that oven's own data: its type's settings, its own sessions. A staff user key can call the same
endpoints, for testing.

| Method | URL                                      | Purpose                                                                                                                                                                                                                             |
|--------|------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| POST   | `auth/verify/`                           | Existing endpoint. **Change:** also accept an `Oven` key. User keys work as now, so testomatic-ui is not affected.                                                                                                                  |
| GET    | `reflow/oven/`                           | The calling oven: id, name, type, zone layout, SV and belt limits                                                                                                                                                                   |
| GET    | `reflow/settings/`                       | For the calling oven's type: the latest `SAVED` version of each named set, each with its paste profile and points. `DRAFT`s are never returned.                                                                                     |
| GET    | `reflow/settings/{version_id}/`          | One settings version in full (JSON). `403` for a `DRAFT`, as for Test Suites.                                                                                                                                                       |
| POST   | `reflow/settings/`                       | A settings version saved on the oven: set id or new set name, `based_on`, the profile of a new set, SVs, belt, notes, creator email. `201` with the new version; `409` on a conflict (see above); `400` if a value is out of range. |
| POST   | `reflow/sessions/`                       | Session upload (multipart: JSON fields + `log_file`). See below.                                                                                                                                                                    |
| POST   | `reflow/sessions/{session_uuid}/passes/` | A probe pass saved after its session was uploaded                                                                                                                                                                                   |

### Session upload

- The oven makes `session_uuid` when the session starts, and uploads the session when it has ended (COOLING
  or IDLE). Passes saved before the upload are sent with it; later ones go to the passes endpoint.
- **A repeated upload is safe:** if `(oven, session_uuid)` exists, Register returns `200` with the
  existing session and changes nothing. The oven can retry until it gets an answer.
- **Order:** the oven uploads settings versions before the sessions that used them, so it can send
  `settings_version` by its Register id. A session of a draft that was never saved sends only the
  snapshot.
- The oven never deletes its own copy after an upload.
- testomatic-ui#6 can use the same pattern for `TestRun` uploads: a device-made UUID, one multipart
  request with the file, `200` for a repeat.

### Pages (staff only)

- **Ovens** (a tab of the one **Reflow** sidebar item since 2026-12-18, with Profiles and Log): list, add, edit, regenerate key, and each oven's sessions.
  Oven types under the Settings hub, as Test Module Types are.
- **Reflow profiles**: list; one form for the paste and its target curve; detail with the curve
  (Chart.js and table) and the named oven-settings sets, with draft editing as for Test Suites, each with its SVs drawn in the oven type's layout and its version list (with source and
  creator).
- **Sessions** (the **Log** tab): list (filter by oven, profile, end reason); detail with the zone and probe chart from
  the CSV, the facts, and the probe passes against the target curve.

### Other work

- Add the `reflow` models to `export_data`/`import_data` and to `_flush_app_data()`, in an order
  that respects the `PROTECT` FKs.
- Tests, as for the `testing` app.
- `API.md` and `docs/api/`: the new endpoints, and the `auth/verify` change.

### Order of work

1. register#168: models, admin, migrations; an `OvenType` row for the R350 with its layout.
2. register#169: staff pages for ovens, oven types, profiles (versions, curve) and settings (SV grid).
3. register#170: `AuthByUserOrOvenApiKey`; `auth/verify` change; `reflow/oven/`, `reflow/settings/` (GET).
   This is enough for the oven to log in and sync profiles.
4. register#171: settings upload, session upload, passes upload.
5. register#172: session pages.

### The paste profile is simpler (2026-12-17, after step 5)

The plan had a process window (14 limits from the paste datasheet) beside a target curve of any
number of points. Jon found it too complex: what we want is target temperatures at target times.

- **The target curve is four phases**, Heat, Soak, Spike and Cool, each with a temperature and the
  time when the board reaches it, from a start at 25 °C. They are fields of `ReflowProfile`.
- **A paste profile has no versions.** It is one form, with the paste and its curve. The curve comes
  from a datasheet and almost never changes, so drafts and versions were only extra steps. The cost:
  after an edit, old probe passes are compared with the new curve. `ReflowProfileVersion` and
  `ReflowProfilePoint` are gone, and a session points to the `profile`.
- **There is no window.** `targets()` works out from the curve what a probe pass should measure, and
  the session page shows the difference. There are no Low/High marks, and `in_window` and `checks` are
  gone from `ProbePass` and the API. The datasheet limits can go in the profile's notes.
- **The session page draws each pass over the curve**, lined up at 40 °C, because the probe waits on the
  belt for an unknown time before it enters the oven.
- **Migrations `0004` and `0005`** convert old curves (the last point of each phase, then the current
  version) and cannot be reversed. A profile without a curve gets the one for AIM M8 SAC305.
- **If the marks are missed:** add optional limits for the peak and the time above liquidus only.

### A run is a session, and the tabs (2026-12-18)

- **One "Reflow" item in the sidebar**, with the tabs Profiles, Ovens and Log. Three sidebar items
  were too many for a feature that is mostly set-up and is seldom opened.
- **"Run" is now "session"**, in the models, the API, the pages and OpenTorch. A batch oven runs a
  cycle for each load of boards, but a conveyor oven heats up, holds its settings for the day and
  stops. The part that repeats is the board that goes through, which is a probe pass. A session goes
  from heat-on to the stop: the end of the day, a fault, or a stop to change the settings.
- **What changed:** `ReflowRun` is `ReflowSession` (migration `0006`, names only), `run_uuid` is
  `session_uuid`, `ProbePass.run` is `ProbePass.session`, and the upload is `POST reflow/sessions/`.
  No oven had used the API yet. Log files uploaded before the change keep their path under
  `reflow_runs/`; new ones go to `reflow_sessions/`. `import_data` converts the runs in an older
  export.

### Decided while building step 5 (register#172, 2026-12-17)

- **Session chart:** the zones are thin grey lines and the probe is blue, because 12 colours can't be told
  apart. One zone can be highlighted. Times are minutes from heat-on.
- **Chart data comes from the CSV each time the page opens** (`reflow/sessionlog.py`). Nothing from it is
  stored in the database. A zone line has at most 600 points; the probe line has all of them, so a
  peak is never lost. If the log can't be read, the rest of the page still works.

### Decided while building step 4 (register#171, 2026-12-16)

- **The settings upload is repeat-safe too.** Without this, a lost answer would make the retry a
  `409`, and the oven would then save a second copy as a new set. A version of the same set from the
  same oven, with the same `based_on` and the same values, is a repeat and gets `200`.
- **`ReflowSession.profile_version` (new field, now `profile`):** a session of an unsaved draft has no settings version, so
  without it nothing says which curve its probe passes belong to, or which profile it ran.
- **`OvenSettingsVersion.operator_email` (new field):** the creator of an uploaded version is the
  oven (a version has only one creator), and this is the person.
- **`settings_snapshot` has a fixed form** (`SnapshotSchema`): name, draft, SVs and belt at heat-on,
  and the revisions with their time in the log. register#172 can rely on it.
- **A session is not refused because its settings or profile was deleted in Register.** It is
  stored without the link. A version that exists but is a draft or for another type is `400`.
- **Passes:** the same start and end is the same pass. `order` is by time for the passes sent with a
  session, then in order of arrival.
- **Session logs** must start with OpenTorch's CSV header, and be at most 50 MB (a 33-minute session is
  0.5 MB). Repeats and failed uploads leave no files behind.
- **A staff user's key** needs `?oven_id=` for uploads, as for `reflow/oven/`.

### Decided while building step 3 (register#170, 2026-12-16)

- **A staff user's key is not an oven's**, so `reflow/oven/` needs `?oven_id=` with one (`400`
  without). `reflow/settings/` gives it every type, or one with `?oven_type_id=`. An oven key
  always gets its own oven and type, whatever the query says.
- **Another type's settings version is `404` to an oven**, also if it is a draft, so that the oven
  does not learn that it exists. A draft of its own type is `403`.
- **Rates and belt speed are JSON numbers**, not the strings that Ninja makes of a `Decimal`.

### Decided while building step 1 (register#168, 2026-12-16)

- **Lowest belt speed:** 1 Hz for the R350. The plan gave no value, and OpenTorch's supervisor has
  only an upper limit (15 Hz). It is a sanity check, and can be changed in the admin.
- **A settings version must use a version of its own paste profile.** The plan did not say so.
- **The database allows one draft per parent** (a partial unique constraint). `TestSuite` leaves
  this to its views.
- **`based_on` may be a version of another set,** because a conflicting upload becomes a new set.
  A draft made in Register also records what it was forked from.
- **The validation is in `clean()`, and Django does not run that on `save()`.** Forms run it. The
  API (register#171) must call `full_clean()` or `save_version()` itself.

### Open items

- Whether a session should link to a Register `Batch` (later; the plan in OpenTorch mentions it).
- Reports across sessions (for example time to READY per profile, probe results over time).
