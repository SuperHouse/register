# API Reference

The Testomatic Register provides a REST API for integrating automated test equipment, programming jigs, and other external systems.

## Base URL

```
/api/v1/
```

For example: `https://portal.superhouse.tv/api/v1/`

## Interactive documentation

An interactive API explorer (Swagger UI) is available at `/api/v1/docs` for any installation. It requires a staff login to access. Use it to browse all endpoints and try requests directly in the browser.

## Test Suite Package download

Each Design's Test Suite can be downloaded as a Test Suite Package (a ZIP archive), either from
the Design detail page's Test Suite tab or via the [Test Suites](#test-suites) API endpoints below
— see [Test Suite Package Format](test-suite-package.md) for the full schema, covering every Test
Step type and its configuration fields.

## Authentication

Most endpoints require an API key sent in a request header:

```
X-API-Key: your-api-key-here
```

API keys are associated with Organisation records. Contact your administrator to obtain a key.

Testers and reflow ovens have their own keys, made by staff on the Tester or Oven edit page. Such a
key works only on the endpoints that say so.

### IP restrictions

API requests are accepted only from:

- Localhost (`127.0.0.0/24`) — always allowed
- The subnet configured in `API_ALLOW_IPV4_SUBNET` (if set)

Requests from other IP addresses are rejected even with a valid key.

---

## Endpoints

### Designs

#### List designs

```http
GET /api/v1/designs/
```

Returns all designs accessible to the API key. Optionally filter by organisation:

```
GET /api/v1/designs/?client_pk=1
```

**Response:**
```json
[
  {
    "id": 1,
    "sku": "ABC123",
    "name": "Example Board",
    "hw_version": "1.0",
    "client": {"id": 1, "company_name": "Example Co"}
  }
]
```

---

### Test Suites

Accepts a staff key or a Tester key. A non-staff user key gets `403` from both endpoints. Both also only ever expose **finalised (`SAVED`)** Test Suite Packages — a `DRAFT` is never listed and can't be downloaded, even by a staff key, since a draft can still change mid-edit.

#### List Test Suite Packages

```http
GET /api/v1/test-suites/
X-API-Key: your-key
```

Returns every finalised (`SAVED`) Test Suite Package (one entry per saved version of a design's Test Suite — `DRAFT` versions are omitted). Optionally filter to one design:

```
GET /api/v1/test-suites/?design_id=1
```

**Response:**
```json
[
  {"id": 7, "design_id": 1, "version": 2, "status": "SAVED", "created_dt": "2026-08-01T09:15:00Z"}
]
```

`id` is the Test Suite Package's own primary key — pass it to the download endpoint below.

---

#### Download a Test Suite Package

```http
GET /api/v1/test-suites/{id}/download/
X-API-Key: your-key
```

Downloads that Test Suite Package's ZIP archive — the same file as the Design page's "Download" link. See [Test Suite Package Format](test-suite-package.md) for the archive's contents. Returns `403` if the Test Suite Package is still a `DRAFT`.

---

### Test Modules

#### List Test Modules

```http
GET /api/v1/test-modules/
X-API-Key: your-key
```

Returns every Test Module, in the same shape as "Get a Test Module" below. A tester uses this list to select the fitted Test Module.

#### Get a Test Module

```http
GET /api/v1/test-modules/{id}/
X-API-Key: your-key
```

Accepts a staff key or a Tester key. A non-staff user key gets `403`, and a key of another device type gets `401`. Returns the Test Module, its Test Module Type, and the VDD of each IOMOD position that has one set:

```json
{"id": 3, "notes": "Bench 2", "module_type": {"id": 2, "name": "AQS fixture", "version": "2",
 "iomods": [{"position": "B", "vdd": 5.0}, {"position": "F", "vdd": 3.3}],
 "iomod_types": [{"position": "B", "type": "AD5593R"}, {"position": "C", "type": "MCP23008"}]}}
```

A position that is not in `iomods` has no VDD set in Register. The tester then uses its own default (3.3V). `iomod_types` gives the type of IOMOD that each slot needs, only for the slots that have a type set: `AD5593R`, `MCP23008`, `MCP23S08` or `SERIAL_WOMBAT_8B`.

---

### Operator login

```http
POST /api/v1/auth/verify/
```

Checks an operator's Register email and password, for a device that has its own login screen. Accepts
a user's key, a Tester key or a reflow oven's key.

```json
{"email": "operator@example.com", "password": "the-operators-password"}
```

**Response:** `id`, `email`, `full_name`, `avatar_type` and `is_staff` of the operator. `401` means
that the email or password is wrong, or that the API key is not valid. `403` means that the operator is not a staff user.

### Reflow Ovens

For a reflow oven that runs OpenTorch, with the oven's own key. An oven sees only itself and the
settings for its type of oven. A staff user's key also works. Draft versions are never returned.
See [Reflow Profiles](../user-guide/reflow-profiles.md) for what the data means.

#### Get the oven

```http
GET /api/v1/reflow/oven/
```

Returns the calling oven, with the zones and limits of its type. With a staff user's key, add
`?oven_id=1`.

#### List oven settings

```http
GET /api/v1/reflow/settings/
```

Returns the latest saved version of each named set, with its target curve. With a
staff user's key, `?oven_type_id=1` gives the settings for one type of oven.

#### Get one settings version

```http
GET /api/v1/reflow/settings/{version_id}/
```

**Response:**
```json
{
  "id": 12,
  "settings_id": 3,
  "name": "Trial 1",
  "oven_type_id": 1,
  "version": 2,
  "created_dt": "2026-12-16T09:15:00Z",
  "notes": "Zone 12 up 5 °C",
  "source": "REGISTER",
  "created_by": "Jane Operator",
  "operator_email": "",
  "based_on_id": 11,
  "zone_svs": [180, 180, 175, 175, 170, 170, 170, 170, 160, 160, 255, 265],
  "belt_hz": 5.8,
  "profile": {
    "id": 2, "name": "AIM M8 SAC305", "paste": "AIM M8 no-clean", "alloy": "SAC305",
    "liquidus_c": 217, "notes": "",
    "points": [
      {"phase": "START", "time_s": 0, "temp_c": 25},
      {"phase": "HEAT", "time_s": 90, "temp_c": 150},
      {"phase": "SOAK", "time_s": 160, "temp_c": 200},
      {"phase": "SPIKE", "time_s": 225, "temp_c": 240},
      {"phase": "COOL", "time_s": 300, "temp_c": 100}
    ]
  }
}
```

- `id` names this exact version. `settings_id` names the set, and is the same for all its versions.
- `zone_svs` has one setpoint (°C) per zone, zone 1 first. 0 = zone off.
- `source` is `REGISTER` or `OVEN`: where the version was made. `based_on_id` is the version that it was made from, or `null`.
- `profile` is the paste profile with its target curve, as it is now. It has no versions.
- `points`: the target curve, always these five points in this order. Each point is the end of its `phase`. `START` is at 0 s, and times count from there. The board goes from one point to the next in a straight line.

Returns `403` for a draft, and `404` for a version of another type of oven.

#### Uploads from the oven

All uploads are safe to repeat: `201` means that the upload was stored, and `200` means that the
Register already had it. If an oven gets no answer, it sends the same upload again. A staff user's
key needs `?oven_id=1`.

`400` means that a value is wrong, and `message` names the field. `422` means that a field is missing
or has the wrong type. Nothing is stored in either case.

##### Settings saved on the oven

```http
POST /api/v1/reflow/settings/
```

```json
{
  "settings_id": 3,
  "based_on_id": 12,
  "profile_id": 2,
  "zone_svs": [180, 180, 175, 175, 170, 170, 170, 170, 160, 160, 255, 265],
  "belt_hz": 5.8,
  "notes": "Zone 12 up 5 °C",
  "operator_email": "operator@example.com"
}
```

For a new set, give `name` in place of `settings_id`. `based_on_id` is then optional.

`409` means that the Register has a newer version or a draft of the set, or that the name is in use.
Nothing is merged or overwritten. Upload the settings again as a new set with another name.

##### Sessions

```http
POST /api/v1/reflow/sessions/
```

`multipart/form-data` with two parts: `data` (JSON text) and `log_file` (the OpenTorch session log, CSV).

```json
{
  "session_uuid": "6f1c2f0e-7d0a-4c43-9b51-0d2f4f0c8a11",
  "settings_version_id": null,
  "profile_id": 2,
  "settings_snapshot": {
    "name": "M8 draft",
    "draft": true,
    "zone_svs": [180, 180, 175, 175, 170, 170, 170, 170, 160, 160, 255, 260],
    "belt_hz": 5.44,
    "revisions": [
      {"revision": 2, "at_s": 950.2, "belt_hz": 5.8,
       "zone_svs": [180, 180, 175, 175, 170, 170, 170, 170, 160, 160, 255, 265]}
    ]
  },
  "operator_email": "operator@example.com",
  "started_from": "KIOSK",
  "heat_on_dt": "2026-12-16T20:39:07+11:00",
  "ready_dt": "2026-12-16T20:46:00+11:00",
  "heat_off_dt": "2026-12-16T20:59:09+11:00",
  "end_reason": "STOPPED",
  "fault_reason": "",
  "bus_misses": 5,
  "passes": []
}
```

| Field                                   | Description                                                                            |
|-----------------------------------------|----------------------------------------------------------------------------------------|
| `session_uuid`                          | Made by the oven when the session starts                                               |
| `settings_version_id`                   | The settings version that ran, or `null` for a draft                                   |
| `profile_id`                            | The paste profile of a draft                                                           |
| `settings_snapshot`                     | What ran: the values at heat-on, and each change of a draft (`at_s` = time in the log) |
| `started_from`                          | `KIOSK`, `LAN` or `CLI`                                                                |
| `heat_on_dt`, `ready_dt`, `heat_off_dt` | With a time zone. `ready_dt` can be `null`                                             |
| `end_reason`                            | `STOPPED`, `FAULT` or `NO_UI`                                                          |
| `passes`                                | The probe passes saved so far, each as below                                           |

##### Probe passes saved later

```http
POST /api/v1/reflow/sessions/{session_uuid}/passes/
```

```json
{
  "start_s": 1200.4, "end_s": 1610.7, "revision": 2,
  "ramp_avg": 1.83, "ramp_max": 2.4, "soak_s": 84.6, "tal_s": 61.2,
  "peak_c": 243, "t40_to_peak_s": 244.5, "cool_max": null
}
```

`start_s` and `end_s` are times in the session log. A measure is `null` if the trace did not have it.

### Devices (Boards)

#### Create or update a device

```http
POST /api/v1/device/add/
Content-Type: application/json
X-API-Key: your-key
```

Creates a new board or updates an existing one (matched by `pk`).

**Request body:**
```json
{
  "pk": 12345,
  "design_pk": 1,
  "creation_dt": "2024-01-15T10:30:00Z"
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `pk` | integer | Yes | Board serial number |
| `design_pk` | integer | Yes | Design to associate with this board |
| `creation_dt` | datetime (ISO 8601) | No | Defaults to current time if omitted |

**Response codes:** `201` Created, `200` Updated, `400` Invalid request.

---

#### Get a device

```http
GET /api/v1/device/{pk}/
X-API-Key: your-key
```

Returns basic details for a board.

**Response:**
```json
{
  "design_pk": 1,
  "creation_dt": "2024-01-15T10:30:00Z"
}
```

---

#### Record a firmware programming event

```http
POST /api/v1/device/{pk}/program/
Content-Type: application/json
X-API-Key: your-key
```

```json
{"sw_version": "2.1.0"}
```

Records a `SW_VERSION` DeviceEvent against the board. Also accepts a Tester key.

---

#### Add a test record

```http
POST /api/v1/device/{pk}/add-tr/
Content-Type: application/json
X-API-Key: your-key
```

```json
{
  "result": "PASS",
  "test_dt": "2024-01-15T14:30:00Z",
  "notes": "All tests passed"
}
```

| Field | Type | Required | Description |
|---|---|---|---|
| `result` | string | Yes | One of `NEW`, `PASS`, `FAIL`, `HUH?` |
| `test_dt` | datetime | No | Defaults to current time |
| `notes` | string | No | Additional notes |

**Response:** `{"pk": 42}` — the test record primary key, used to attach images.

---

#### Upload a test image

```http
POST /api/v1/device/{testrecord_pk}/add-image/
Content-Type: multipart/form-data
X-API-Key: your-key
```

Attach a photo to a test record. Send the image as a form field named `file`.

**Response:** `{"thumbnail": "/media/test_images/12345/image.jpg"}`

---

#### Upload a device image

```http
POST /api/v1/device/{pk}/add-device-image/
Content-Type: multipart/form-data
X-API-Key: your-key
```

Attach a photo directly to a board (not tied to a test record). Send the image as a form field named `file`. An optional `notes` form field can also be included.

The API key must belong to the client associated with the board's design.

If the filename matches the pattern `{pk}-YYYY-MM-DD_H-M-S.ext`, the datetime is extracted and used as the image timestamp.

---

### Dashboard statistics

```http
GET /api/v1/dashboard-stats/
```

Returns summary counts and chart data. Accepts either API key auth or a Django session cookie (used by the dashboard's browser-based polling).

---

## Complete workflow example

```bash
BASE=https://portal.superhouse.tv/api/v1
KEY=your-api-key

# 1. Check available designs
curl -H "X-API-Key: $KEY" $BASE/designs/

# 2. Register a new board
curl -X POST -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"pk": 12345, "design_pk": 1}' $BASE/device/add/

# 3. Program with a firmware version
curl -X POST -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"sw_version": "2.1.0"}' $BASE/device/12345/program/

# 4. Record a test result
curl -X POST -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{"result": "PASS", "notes": "All tests passed"}' \
  $BASE/device/12345/add-tr/

# 5. Upload a test image (test record pk returned in step 4)
curl -X POST -H "X-API-Key: $KEY" \
  -F "file=@test_image.jpg" $BASE/device/42/add-image/
```

## Error responses

All errors return JSON with a `message` field:

```json
{"message": "Design not found"}
```

Standard HTTP status codes are used: `200` OK, `201` Created, `400` Bad Request, `401` Unauthorized, `403` Forbidden, `404` Not Found.

## Date/time format

All datetime fields use ISO 8601 with timezone:

```
2024-01-15T10:30:00Z
2024-01-15T10:30:00+10:00
```
