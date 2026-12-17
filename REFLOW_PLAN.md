# Reflow Plan

**Status: steps 1 to 4 of 5 done (2026-12-16): register#168, the models, register#169, the staff pages, register#170, the oven key and settings sync (read), and register#171, the uploads. Next: register#172. Issues register#168 to register#172.** The models, API and pages Register needs so that
a reflow oven running OpenTorch can work as a satellite device of Register, in the same way as a
Testomatic tester. The oven side is planned in the OpenTorch project
(`~/Dropbox/SuperHouse/Projects/OPENTORCH/replacement-plan.md`, sections "Register integration",
"Tuning on the oven" and "Oven states"). Decisions below are Jon's, 2026-12-16, unless a different
date is given.

## Question

OpenTorch replaces the vendor software of a Torch R350 reflow oven with a Raspberry Pi running a
supervisor (`opentorchd`) and a Django UI (`opentorch-ui`). The UI is to work like
`testomatic-ui`: operators log in with their Register credentials, reflow profiles are set up in
Register and synced to the oven, and run logs are uploaded to Register for reporting. What does
Register need for this?

## Response

### What the oven needs from Register

1. **Operator login:** the existing `POST auth/verify/`, called with the oven's own key.
2. **Profiles to run:** a reflow profile has two parts.
   - The **paste profile**: the target board temperature curve and the paste's process window,
     from the solder paste datasheet. It is the same for every oven.
   - The **oven settings**: the zone setpoints (SVs) and belt speed that make one model of oven
     produce that curve. They are found by probe passes and do not carry over to another oven
     model. One paste profile can have several named sets for the same oven model (for example
     "Trial 1" and "Trial 2"), so a known-good set stays available while another is tuned.
3. **Settings saved on the oven:** tuning happens at the oven (edit SVs, run, probe, repeat), so
   the oven saves new settings versions and uploads them. Register gives the version numbers.
4. **Run upload:** each run's data and its CSV log, and the probe passes the operator saved.

### What exists in Register that this follows

- **`TestSuite` versioning** (`testing` app): one row per version, `version` + `status`
  (`DRAFT`/`SAVED`), at most one draft per parent (the highest version), "save" marks the draft
  `SAVED` in place, "discard" deletes it. The API never lists or returns a `DRAFT`.
- **`TestModuleType` / `TestModule`**: an abstract type and its physical instances.
- **`Tester` keys**: `Tester.api_key` / `regenerate_api_key()`, accepted only on endpoints that
  opt in through `api/auth.py`'s `AuthByUserOrTesterApiKey`. Requests made with such a key are
  not scoped to an organisation.
- **`auth/verify`** accepts staff operators only. Only staff use the oven, so this is correct.
- **No run upload exists yet.** testomatic-ui#6 stores test runs only on the device so far. The
  run upload here is the first, and testomatic-ui can follow the same pattern (see "Run upload").

### Decisions (2026-12-16)

| #  | Decision                                                                                                   |
|----|------------------------------------------------------------------------------------------------------------|
| 1  | Version the paste profile as well as the oven settings. A settings version and a run record exactly which target they were checked against, and a later change to a paste window does not change old results. |
| 2  | Two models for ovens: `OvenType` (the model of oven, with its zone layout) and `Oven` (one physical oven).  |
| 3  | The oven uses its own API key (`Oven.api_key`), not a staff user's key. Each run is recorded as from that oven, and the key can be revoked without touching a person's account. |
| 4  | Only the probe passes the operator saves are uploaded as `ProbePass` rows. The full trace is in the run's CSV either way. |
| 5  | A new staff-only Django app, `reflow`.                                                                     |

### Models (`reflow` app)

All pages and API endpoints are staff-only, like the `testing` app.

#### `OvenType`

A model of oven, like `TestModuleType`.

| Field          | Type                       | Notes                                                                                     |
|----------------|----------------------------|-------------------------------------------------------------------------------------------|
| `name`         | `CharField`                | "Torch R350"                                                                              |
| `zone_count`   | `PositiveSmallIntegerField`| 12                                                                                        |
| `zone_layout`  | `JSONField`                | One entry per zone: `zone`, `label` ("T1", "B5", "Conv."), `row` (`top`/`bottom`), `column`, `span`. Register uses it to draw the SV grid in the oven's layout. |
| `sv_max`       | `PositiveSmallIntegerField`| 280 (°C). Every SV must be at or below it.                                                |
| `belt_hz_min`, `belt_hz_max` | `DecimalField` | Allowed belt speed range for settings.                                                  |
| `notes`        | `TextField`, blank         |                                                                                           |

R350 layout (entry → exit): top T1–T4 = Z1, Z3, Z5, Z7, then Z9 (convection, spans the last
three bottom columns); bottom B1–B7 = Z2, Z4, Z6, Z8, Z10, Z11, Z12.

#### `Oven`

One physical oven, like `Tester`. IDs are the auto PK, shown as `#<pk>`.

| Field       | Type                         | Notes                                                         |
|-------------|------------------------------|---------------------------------------------------------------|
| `name`      | `CharField`                  |                                                               |
| `oven_type` | FK → `OvenType`, `PROTECT`   | `related_name='ovens'`                                        |
| `notes`     | `TextField`, blank           |                                                               |
| `api_key`   | `CharField`, unique          | Set only by `regenerate_api_key()`, same as `Tester` and `User`. |

#### `ReflowProfile`

The identity of a paste profile. Its content is versioned in `ReflowProfileVersion`.

| Field        | Type                         | Notes                                              |
|--------------|------------------------------|----------------------------------------------------|
| `name`       | `CharField`, unique          | "AIM M8 SAC305"                                    |
| `paste`      | `CharField`                  | "AIM M8 no-clean"                                  |
| `alloy`      | `CharField`                  | "SAC305"                                           |
| `liquidus_c` | `PositiveSmallIntegerField`  | 217                                                |
| `notes`      | `TextField`, blank           | Datasheet reference                                |

#### `ReflowProfileVersion`

One version of the target curve and window. Same versioning as `TestSuite`: `version` auto-managed,
`status` `DRAFT`/`SAVED`, at most one draft per profile, `UniqueConstraint(['profile', 'version'])`,
`Meta.ordering = ['profile', '-version']`.

| Field                                   | Type                      | Notes                                                              |
|-----------------------------------------|---------------------------|--------------------------------------------------------------------|
| `profile`                               | FK → `ReflowProfile`, `CASCADE` | `related_name='versions'`                                    |
| `version`, `status`, `created_dt`, `notes` |                        | As `TestSuite`                                                     |
| `ramp_avg_min`, `ramp_avg_max`          | `DecimalField` (°C/s)     | Average from 40 °C to the soak start                               |
| `ramp_max`                              | `DecimalField` (°C/s)     | Steepest rise over 10 s before the peak                            |
| `soak_min_c`, `soak_max_c`              | `PositiveSmallIntegerField`, null | Blank = no soak (ramp-to-spike profile)                    |
| `soak_min_s`, `soak_max_s`              | `PositiveSmallIntegerField`, null |                                                            |
| `tal_min_s`, `tal_max_s`                | `PositiveSmallIntegerField` | Time above liquidus                                              |
| `peak_min_c`, `peak_max_c`              | `PositiveSmallIntegerField` |                                                                  |
| `t40_to_peak_min_s`, `t40_to_peak_max_s`| `PositiveSmallIntegerField` |                                                                  |
| `cool_max`                              | `DecimalField` (°C/s)     | Steepest fall over 10 s after the peak                             |

These are the fields of `Target` in OpenTorch's `controller/profile_report.py`, so the oven can
build its `Target` directly from the API data. Example (AIM M8 SAC305, no-clean): ramp 1–3 °C/s,
ramp max 3, soak 150–200 °C for 30–90 s, TAL 30–90 s, peak 230–250 °C, 40 °C to peak 180–270 s,
cooling max 4 °C/s.

#### `ReflowProfilePoint`

One point of the target curve. A version is copied with its points, as `_fork_draft()` copies
steps.

| Field     | Type                                   | Notes                                             |
|-----------|----------------------------------------|---------------------------------------------------|
| `version` | FK → `ReflowProfileVersion`, `CASCADE` | `related_name='points'`                           |
| `order`   | `PositiveSmallIntegerField`            |                                                   |
| `phase`   | `CharField`: `HEAT`/`SOAK`/`SPIKE`/`COOL` | The phase the point ends                       |
| `time_s`  | `PositiveIntegerField`                 | Increases with `order`; the first point is 0 s    |
| `temp_c`  | `PositiveSmallIntegerField`            |                                                   |

#### `OvenSettings`

A named set of oven settings for one paste profile and one oven type.
`UniqueConstraint(['profile', 'oven_type', 'name'])`.

| Field       | Type                              | Notes          |
|-------------|-----------------------------------|----------------|
| `profile`   | FK → `ReflowProfile`, `PROTECT`   |                |
| `oven_type` | FK → `OvenType`, `PROTECT`        |                |
| `name`      | `CharField`                       | "Trial 1"      |

#### `OvenSettingsVersion`

One version of the SVs and belt speed. Same versioning as `TestSuite`.

| Field             | Type                                         | Notes                                                                                 |
|-------------------|----------------------------------------------|---------------------------------------------------------------------------------------|
| `settings`        | FK → `OvenSettings`, `CASCADE`               | `related_name='versions'`                                                             |
| `version`, `status`, `created_dt`, `notes` |                     | As `TestSuite`                                                                        |
| `profile_version` | FK → `ReflowProfileVersion`, `PROTECT`       | The target these settings were tuned against. Must be `SAVED`.                        |
| `zone_svs`        | `JSONField`                                  | List of `zone_count` integers, zone 1 first, each 0 (zone off) to `sv_max`            |
| `belt_hz`         | `DecimalField`                               | Within the type's belt range                                                          |
| `source`          | `CharField`: `REGISTER`/`OVEN`               | Where the version was made                                                            |
| `based_on`        | FK → self, `SET_NULL`, null                  | The version a version from the oven started from; null for a draft imported from a TOML file |
| `created_by_user` | FK → `User`, `SET_NULL`, null                | Same rule as `CreatedByMixin`: at most one creator is set                             |
| `created_by_oven` | FK → `Oven`, `SET_NULL`, null                |                                                                                       |
| `operator_email`  | `EmailField`, blank                          | Who saved it, for a version made on an oven (added in register#171)                   |

#### `ReflowRun`

One run uploaded from an oven.

| Field               | Type                                         | Notes                                                                       |
|---------------------|----------------------------------------------|-----------------------------------------------------------------------------|
| `oven`              | FK → `Oven`, `PROTECT`                       | `related_name='runs'`                                                       |
| `run_uuid`          | `UUIDField`                                  | Made by the oven. `UniqueConstraint(['oven', 'run_uuid'])`                  |
| `settings_version`  | FK → `OvenSettingsVersion`, `PROTECT`, null  | Null for a run of a draft that was never saved                              |
| `profile_version`   | FK → `ReflowProfileVersion`, `PROTECT`, null | The target of the probe passes; also set for a draft run (added in register#171) |
| `settings_snapshot` | `JSONField`                                  | What actually ran: SVs, belt speed, and for a draft its name and each revision with its time |
| `operator`          | FK → `User`, `SET_NULL`, null                |                                                                             |
| `operator_email`    | `EmailField`                                 | Kept if the user is later deleted                                           |
| `started_from`      | `CharField`: `KIOSK`/`LAN`/`CLI`             |                                                                             |
| `heat_on_dt`, `ready_dt`, `heat_off_dt` | `DateTimeField` (`ready_dt` null) | `ready_dt`: first time the oven reached READY                         |
| `end_reason`        | `CharField`: `STOPPED`/`FAULT`/`NO_UI`       | `NO_UI`: stopped by the 5-minute no-UI rule                                 |
| `fault_reason`      | `CharField`, blank                           |                                                                             |
| `bus_misses`        | `PositiveIntegerField`                       |                                                                             |
| `log_file`          | `FileField`                                  | The run CSV, at `reflow_runs/{oven_id}/{run_uuid}.csv`. Staff only, by `serve_media`'s default rule. |
| `uploaded_dt`       | `DateTimeField`, auto                        |                                                                             |

#### `ProbePass`

A probe pass the operator saved.

| Field          | Type                             | Notes                                            |
|----------------|----------------------------------|--------------------------------------------------|
| `run`          | FK → `ReflowRun`, `CASCADE`      | `related_name='passes'`                          |
| `order`        | `PositiveSmallIntegerField`      |                                                  |
| `start_s`, `end_s` | `PositiveIntegerField`       | Position in the run log                          |
| `revision`     | `PositiveSmallIntegerField`, null| Draft revision, for a tuning run                 |
| `ramp_avg`, `ramp_max`, `soak_s`, `tal_s`, `peak_c`, `t40_to_peak_s`, `cool_max` | Decimal / integer, null | The `profile_report.py` measures |
| `in_window`    | `PositiveSmallIntegerField`      | How many measures are inside the window ("5 of 6") |
| `checks`       | `PositiveSmallIntegerField`      | How many measures were checked                   |

### Versioning rules

- **Drafts in Register** work exactly as `TestSuite` drafts: edit in place, "Save new version"
  marks it `SAVED`, "Discard draft" deletes it. A `SAVED` version never changes.
- **A settings version from the oven** is created directly as `SAVED`, with the next version
  number. Register refuses it (`409`) if its `based_on` is not the latest `SAVED` version of that
  set, or if the set has a draft in Register. The oven then saves it as a new named set (for
  example "Trial 1 (oven, 14 Dec)"). Nothing is merged or overwritten.
- **A settings version keeps its `profile_version`.** When a paste profile gets a new version, old
  settings versions still point to the old target. A new settings version can be made against the
  new target.

### API (Django Ninja, `reflow/api.py` on the shared router)

New auth class in `api/auth.py`: **`AuthByUserOrOvenApiKey`** (a `User` key first, then an `Oven`
key), applied per route, as `AuthByUserOrTesterApiKey` is. An oven-key request is limited to
that oven's own data: its type's settings, its own runs. A staff user key can call the same
endpoints, for testing.

| Method | URL                                   | Purpose                                                                                                   |
|--------|---------------------------------------|-----------------------------------------------------------------------------------------------------------|
| POST   | `auth/verify/`                        | Existing endpoint. **Change:** also accept an `Oven` key. User keys work as now, so testomatic-ui is not affected. |
| GET    | `reflow/oven/`                        | The calling oven: id, name, type, zone layout, SV and belt limits                                          |
| GET    | `reflow/settings/`                    | For the calling oven's type: the latest `SAVED` version of each named set, each with its profile version, points and window. `DRAFT`s are never returned. |
| GET    | `reflow/settings/{version_id}/`       | One settings version in full (JSON). `403` for a `DRAFT`, as for Test Suites.                              |
| POST   | `reflow/settings/`                    | A settings version saved on the oven: set id or new set name, `based_on`, `profile_version`, SVs, belt, notes, creator email. `201` with the new version; `409` on a conflict (see above); `400` if a value is out of range. |
| POST   | `reflow/runs/`                        | Run upload (multipart: JSON fields + `log_file`). See below.                                               |
| POST   | `reflow/runs/{run_uuid}/passes/`      | A probe pass saved after its run was uploaded                                                              |

### Run upload

- The oven makes `run_uuid` when the run starts, and uploads the run when it has ended (COOLING
  or IDLE). Passes saved before the upload are sent with it; later ones go to the passes endpoint.
- **A repeated upload is safe:** if `(oven, run_uuid)` exists, Register returns `200` with the
  existing run and changes nothing. The oven can retry until it gets an answer.
- **Order:** the oven uploads settings versions before the runs that used them, so it can send
  `settings_version` by its Register id. A run of a draft that was never saved sends only the
  snapshot.
- The oven never deletes its own copy after an upload.
- testomatic-ui#6 can use the same pattern for `TestRun` uploads: a device-made UUID, one multipart
  request with the file, `200` for a repeat.

### Pages (staff only)

- **Ovens** (sidebar, near Testers): list, add, edit, regenerate key, and each oven's runs.
  Oven types under the Settings hub, as Test Module Types are.
- **Reflow profiles**: list; detail with the current version's target curve (Chart.js), points
  table and window; version list; draft editing as for Test Suites; and the named oven-settings
  sets, each with its SVs drawn in the oven type's layout and its version list (with source and
  creator).
- **Runs**: list (filter by oven, profile, end reason); detail with the zone and probe chart from
  the CSV, the facts, and the probe passes against the window.

### Other work

- Add the `reflow` models to `export_data`/`import_data` and to `_flush_app_data()`, in an order
  that respects the `PROTECT` FKs.
- Tests, as for the `testing` app.
- `API.md` and `docs/api/`: the new endpoints, and the `auth/verify` change.

### Order of work

1. register#168: models, admin, migrations; an `OvenType` row for the R350 with its layout.
2. register#169: staff pages for ovens, oven types, profiles (versions, points, window) and settings (SV grid).
3. register#170: `AuthByUserOrOvenApiKey`; `auth/verify` change; `reflow/oven/`, `reflow/settings/` (GET).
   This is enough for the oven to log in and sync profiles.
4. register#171: settings upload, run upload, passes upload.
5. register#172: run pages.

### Decided while building step 4 (register#171, 2026-12-16)

- **The settings upload is repeat-safe too.** Without this, a lost answer would make the retry a
  `409`, and the oven would then save a second copy as a new set. A version of the same set from the
  same oven, with the same `based_on` and the same values, is a repeat and gets `200`.
- **`ReflowRun.profile_version` (new field):** a run of an unsaved draft has no settings version, so
  without it nothing says which window its probe passes belong to, or which profile it ran.
- **`OvenSettingsVersion.operator_email` (new field):** the creator of an uploaded version is the
  oven (a version has only one creator), and this is the person.
- **`settings_snapshot` has a fixed form** (`SnapshotSchema`): name, draft, SVs and belt at heat-on,
  and the revisions with their time in the log. register#172 can rely on it.
- **A run is not refused because its settings or profile version was deleted in Register.** It is
  stored without the link. A version that exists but is a draft or for another type is `400`.
- **Passes:** the same start and end is the same pass. `order` is by time for the passes sent with a
  run, then in order of arrival.
- **Run logs** must start with OpenTorch's CSV header, and be at most 50 MB (a 33-minute run is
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
- **The target curve is checked as a whole when a draft is saved** (`save_version()`), not point by
  point, because an edit of several points passes through states that are wrong one by one. A curve
  needs at least two points.
- **A settings version must use a version of its own paste profile.** The plan did not say so.
- **The database allows one draft per parent** (a partial unique constraint). `TestSuite` leaves
  this to its views.
- **`based_on` may be a version of another set,** because a conflicting upload becomes a new set.
  A draft made in Register also records what it was forked from.
- **The validation is in `clean()`, and Django does not run that on `save()`.** Forms run it. The
  API (register#171) must call `full_clean()` or `save_version()` itself.

### Open items

- Whether a run should link to a Register `Batch` (later; the plan in OpenTorch mentions it).
- Reports across runs (for example time to READY per profile, probe results over time).
