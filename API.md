# API Documentation

## Overview

This API provides endpoints for managing devices, designs, clients, test records, and test images. The API uses API key authentication and IP-based access control for security.

## Base URL

All API endpoints are prefixed with:
```
/api/v1/
```

For example, if your server is running at `https://example.com`, the full URL would be:
```
https://example.com/api/v1/
```

## Authentication

The API uses API key authentication via HTTP headers. Most endpoints require authentication, with the exception of the test endpoint.

### Authentication Method

Include your API key in the request header:
```
X-API-Key: your-api-key-here
```

### IP Restrictions

For security, API requests are only accepted from:
- Localhost network: `127.0.0.0/24` (for local development)
- Configured subnet: As specified in `API_ALLOW_IPV4_SUBNET` setting (if configured)

Requests from other IP addresses will be rejected, even with a valid API key.

### Device Keys

A `Tester` and an `Oven` have their own API keys, made by staff on the Tester or Oven edit page. A device key works only on the endpoints that say so. All other endpoints reject it (`401`).

### Getting an API Key

API keys are associated with individual user accounts, not `Client`/organisation objects. A key authenticates as that user and is scoped to whichever organisation(s) they belong to (or all organisations, if they're a staff user). You can generate or regenerate your own key from your account settings page, or ask a staff member to do it for you from the Users management page. Contact your administrator if you don't have access to either.

## Interactive API Documentation

An interactive API explorer is available at:
```
http://localhost:8000/api/v1/docs
```

Note: The documentation interface requires staff login, but does not require an API key to view.

## Endpoints

### Test Endpoints

#### Test Endpoint (No Authentication)
```http
GET /api/v1/test-endpoint-noauth/
```

**Description:** Simple test endpoint that doesn't require authentication.

**Response:**
```json
{
  "message": "Success."
}
```

#### Test Endpoint (With Authentication)
```http
GET /api/v1/test-endpoint/
```

**Description:** Simple test endpoint that requires authentication. Use this to verify your API key is working correctly.

**Headers:**
- `X-API-Key`: Your API key (required)

**Response:**
```json
{
  "message": "Success."
}
```

### Auth Endpoints

#### Verify Operator Credentials
```http
POST /api/v1/auth/verify/
```

**Description:** Checks an email/password pair against Register's own user accounts, for a client (e.g. a Testomatic device) that wants to let someone log in with their Register credentials without implementing a browser-based login flow itself. Refuses (`403`) a valid email/password pair belonging to a non-staff user — this endpoint is for verifying an operator, not a general-purpose login check. Does not distinguish an unknown email from a wrong password in its response, to avoid confirming which email addresses have accounts.

**Headers:**
- `X-API-Key`: Your API key (required) — this is the calling device's own key, not the operator's. It does not need to belong to a staff user itself. A `Tester` key and an `Oven` key are also accepted.

**Body:**
```json
{
  "email": "operator@example.com",
  "password": "the-operators-password"
}
```

**Response:**
```json
{
  "id": 42,
  "email": "operator@example.com",
  "full_name": "Jane Operator",
  "avatar_type": "gravatar",
  "is_staff": true
}
```

**Response Codes:**
- `200`: Success
- `401`: Invalid email or password, or the `X-API-Key` is not valid
- `403`: Credentials are valid, but the user is not staff

**Example:**
```bash
curl -X POST -H "X-API-Key: your-key" -H "Content-Type: application/json" \
  -d '{"email": "operator@example.com", "password": "the-operators-password"}' \
  https://example.com/api/v1/auth/verify/
```

### Client Endpoints

#### List Clients
```http
GET /api/v1/clients/
```

**Description:** Retrieve a list of clients. Staff API keys see every client; non-staff keys only see the client(s) the authenticated user belongs to.

**Headers:**
- `X-API-Key`: Your API key (required)

**Response:**
```json
[
  {
    "id": 1,
    "company_name": "Example Company"
  },
  {
    "id": 2,
    "company_name": "Another Company"
  }
]
```

### Design Endpoints

#### List Designs
```http
GET /api/v1/designs/?client_pk={client_id}
```

**Description:** Retrieve a list of designs. Staff API keys see designs for every client; non-staff keys only see designs belonging to the client(s) the authenticated user belongs to. A `Tester` key sees designs for every client. Optionally filter further by client ID — passing a `client_pk` your key doesn't have access to returns an empty list rather than an error.

**Headers:**
- `X-API-Key`: Your API key, or a `Tester` key (required)

**Query Parameters:**
- `client_pk` (optional): Filter designs by client primary key

**Response:**
```json
[
  {
    "id": 1,
    "sku": "ABC123",
    "client": {
      "id": 1,
      "company_name": "Example Company"
    },
    "name": "Product Name",
    "hw_version": "1.0",
    "description": "Product description"
  }
]
```

**Example:**
```bash
# Get all designs
curl -H "X-API-Key: your-key" https://example.com/api/v1/designs/

# Get designs for a specific client
curl -H "X-API-Key: your-key" https://example.com/api/v1/designs/?client_pk=1
```

### Design Asset Endpoints

Design Asset endpoints (issue #117) expose files attached to a Design — e.g. the `PCB_TOP`/`PCB_BOTTOM` renders shown as a thumbnail elsewhere in this app — so a Testomatic device can fetch and display them to operators. Access follows the same org-scoping as the Design list endpoint above (a staff key sees every asset; a non-staff key only sees assets on designs belonging to its own org(s)), plus assets marked `internal` ("do not show this asset to clients") are hidden from non-staff keys entirely, on both endpoints. A `Tester` key sees the assets of every client, except those marked `internal`.

#### List Design Assets
```http
GET /api/v1/design-assets/?design_id={design_id}&asset_type={asset_type}
```

**Description:** Retrieve a list of Design Assets, optionally filtered to one design and/or one asset type. Each entry's `id` is the asset's own primary key, usable with the download endpoint below.

**Headers:**
- `X-API-Key`: Your API key, or a `Tester` key (required)

**Query Parameters:**
- `design_id` (optional): Only return assets belonging to this design
- `asset_type` (optional): Only return assets of this type, e.g. `PCB_TOP`. One of `CAD_PROJECT` (the CAD tool's own project file, e.g. a Fusion `.f3z`; called `FUSION` before 2026-10-14), `PCB_DESIGN`, `SCHEMATIC`, `BOM`, `PCB_TOP`, `PCB_BOTTOM`, `PCB_3D`, `FIRMWARE`, `ATTACHMENT`.

**Response:**
```json
[
  {
    "id": 42,
    "design_id": 1,
    "asset_type": "PCB_TOP",
    "name": "PCB Top View",
    "uploaded_dt": "2026-08-01T09:15:00Z"
  }
]
```

**Response Codes:**
- `200`: Success

**Example:**
```bash
# Get every asset for a design
curl -H "X-API-Key: your-key" https://example.com/api/v1/design-assets/?design_id=1

# Get just the PCB top-view thumbnail for a design
curl -H "X-API-Key: your-key" https://example.com/api/v1/design-assets/?design_id=1&asset_type=PCB_TOP
```

#### Download Design Asset
```http
GET /api/v1/design-assets/{asset_id}/download/
```

**Description:** Download one specific Design Asset's file. `asset_id` is the asset's own primary key, as returned by the list endpoint above.

**Headers:**
- `X-API-Key`: Your API key, or a `Tester` key (required)

**Path Parameters:**
- `asset_id`: Design Asset primary key

**Response:** The file's raw bytes, with `Content-Type` guessed from the filename (e.g. `image/png` for a PCB render) and `Content-Disposition: inline`.

**Response Codes:**
- `200`: Success — file body
- `403`: API key does not have access to this design's org, or the asset is internal and the key isn't staff
- `404`: Design Asset not found

**Example:**
```bash
curl -H "X-API-Key: your-key" -o pcb-top.png https://example.com/api/v1/design-assets/42/download/
```

### Test Suite Endpoints

Test Suite Package endpoints accept a staff API key or a `Tester` key (issue #116, register#175) — a non-staff user key gets a `403` from both. Both endpoints also only ever expose **finalised (`SAVED`)** Test Suite Packages — a Testomatic tester must never see or fetch one that's still a `DRAFT`, since a draft can still change mid-edit. A draft is invisible to the list endpoint and its `suite_id` returns `403` from the download endpoint even for a staff key, until it's finalised.

#### List Test Suite Packages
```http
GET /api/v1/test-suites/?design_id={design_id}
```

**Description:** Retrieve a list of Test Suite Packages — every finalised (`SAVED`) version of every design's Test Suite, or just those for one design when `design_id` is given. `DRAFT` versions are never included. Each entry's `id` is the Test Suite Package's own primary key, usable with the download endpoint below.

**Headers:**
- `X-API-Key`: A staff API key or a `Tester` key (required)

**Query Parameters:**
- `design_id` (optional): Only return Test Suite Packages belonging to this design

**Response:**
```json
[
  {
    "id": 7,
    "design_id": 1,
    "version": 2,
    "status": "SAVED",
    "created_dt": "2026-08-01T09:15:00Z"
  }
]
```

**Response Codes:**
- `200`: Success
- `403`: API key does not have staff access

**Example:**
```bash
# Get every Test Suite Package
curl -H "X-API-Key: your-key" https://example.com/api/v1/test-suites/

# Get Test Suite Packages for one design
curl -H "X-API-Key: your-key" https://example.com/api/v1/test-suites/?design_id=1
```

#### Download Test Suite Package
```http
GET /api/v1/test-suites/{suite_id}/download/
```

**Description:** Download one specific Test Suite Package as a ZIP archive — the same file produced by the "Download" link on the Design detail page's Test Suite tab. `suite_id` is the Test Suite Package's own primary key, as returned by the list endpoint above. Refuses (`403`) a Test Suite Package that's still a `DRAFT`, regardless of staff status — only a finalised (`SAVED`) version can be downloaded through this endpoint.

**Headers:**
- `X-API-Key`: A staff API key or a `Tester` key (required)

**Path Parameters:**
- `suite_id`: Test Suite Package primary key

**Response:** The ZIP archive (`application/zip`), containing `test-suite-definition.json`.

**Response Codes:**
- `200`: Success — ZIP archive body
- `403`: API key does not have staff access, or the Test Suite Package is still a `DRAFT`
- `404`: Test Suite Package not found

**Example:**
```bash
curl -H "X-API-Key: your-key" -o test-suite.zip https://example.com/api/v1/test-suites/7/download/
```

### Test Module Endpoints

Both endpoints accept a staff API key or a `Tester` key. A non-staff user key gets `403`, and a key of another device type gets `401`.

#### List Test Modules
```http
GET /api/v1/test-modules/
```

**Description:** Get every physical Test Module, in `id` order, each in the same shape as "Get Test Module" below (testomatic-ui#22). A tester shows this list so that the operator can select the fitted Test Module.

**Headers:**
- `X-API-Key`: A staff API key or a `Tester` key (required)

**Response Codes:**
- `200`: Success, a list of Test Modules
- `401`: Unknown key, or a key of another device type
- `403`: User API key does not have staff access

**Example:**
```bash
curl -H "X-API-Key: your-key" https://example.com/api/v1/test-modules/
```

#### Get Test Module
```http
GET /api/v1/test-modules/{module_id}/
```

**Description:** Get one physical Test Module and its Test Module Type, with the VDD of each IOMOD position (register#174). A tester reads this before a run. The wiring on the Test Module's Test Pin Carrier Board sets each IOMOD's VDD to 3.3V or 5V, and the tester cannot read it from the hardware. At the 2x ADC range, VDD limits the voltage that the IOMOD can measure.

**Headers:**
- `X-API-Key`: A staff API key or a `Tester` key (required)

**Path Parameters:**
- `module_id`: Test Module primary key

**Response:**
```json
{
  "id": 3,
  "notes": "Bench 2",
  "module_type": {
    "id": 2,
    "name": "AQS fixture",
    "version": "2",
    "iomods": [
      {"position": "B", "vdd": 5.0},
      {"position": "F", "vdd": 3.3}
    ],
    "iomod_types": [
      {"position": "B", "type": "AD5593R"},
      {"position": "C", "type": "MCP23008"}
    ]
  }
}
```

`notes` is the Test Module's notes from Register (an empty string if there are none). `iomods` lists only the positions that have a VDD set, in position order. A position that is not in the list has no value in Register. The tester then uses its own default (3.3V in testomatic-io). `vdd` is a number in volts: `3.3` or `5.0`.

`iomod_types` lists the type of IOMOD that each slot needs, only for the slots that have a type set, in position order. `type` is `AD5593R`, `MCP23008`, `MCP23S08` or `SERIAL_WOMBAT_8B`. It is a separate list because a slot can have a type and no VDD, or a VDD and no type.

**Response Codes:**
- `200`: Success
- `401`: Unknown key, or a key of another device type (for example an `Oven` key)
- `403`: User API key does not have staff access
- `404`: Test Module not found

**Example:**
```bash
curl -H "X-API-Key: your-key" https://example.com/api/v1/test-modules/3/
```

### Reflow Oven Endpoints

For a reflow oven that runs OpenTorch. An oven calls them with its own `Oven` key and gets only its own data: itself, and the settings for its type of oven. A staff user's key can also call them. A non-staff user's key gets `403`.

A `DRAFT` is never returned, because it can still change.

All uploads are safe to repeat. If an oven gets no answer, it sends the same upload again.

With a staff user's key, add `?oven_id=` to an upload. Without it, the answer is `400`.

#### Get Oven
```http
GET /api/v1/reflow/oven/
```

**Description:** The calling oven, with the zones and limits of its type.

**Headers:**
- `X-API-Key`: The oven's API key, or a staff user's key (required)

**Query Parameters:**
- `oven_id` (required for a staff user's key, ignored for an oven's key): The oven to return

**Response** (`zone_layout` has one entry per zone; shortened here):
```json
{
  "id": 1,
  "name": "Reflow 1",
  "oven_type": {
    "id": 1,
    "name": "Torch R350",
    "zone_count": 12,
    "zone_layout": [
      {"zone": 1, "label": "T1", "row": "top", "column": 1, "span": 1}
    ],
    "sv_max": 280,
    "belt_hz_min": 1.0,
    "belt_hz_max": 15.0
  }
}
```

**Response Codes:**
- `200`: Success
- `400`: A user's key without `oven_id`
- `401`: API key is missing or not valid
- `403`: API key does not have access
- `404`: Oven not found

#### List Oven Settings
```http
GET /api/v1/reflow/settings/
```

**Description:** The latest `SAVED` version of each named set of oven settings, each with its full target curve. An oven gets the sets for its own type. If a set is deleted in the Register, it is no longer in the list.

**Headers:**
- `X-API-Key`: The oven's API key, or a staff user's key (required)

**Query Parameters:**
- `oven_type_id` (optional, for a staff user's key): Only return settings for this type of oven

**Response:** A list of settings versions. Each one is as in "Get Oven Settings" below.

**Response Codes:**
- `200`: Success
- `401`: API key is missing or not valid
- `403`: API key does not have access

**Example:**
```bash
curl -H "X-API-Key: your-oven-key" https://example.com/api/v1/reflow/settings/
```

#### Get Oven Settings
```http
GET /api/v1/reflow/settings/{version_id}/
```

**Description:** One `SAVED` settings version. It does not have to be the latest.

**Headers:**
- `X-API-Key`: The oven's API key, or a staff user's key (required)

**Path Parameters:**
- `version_id`: The `id` of the settings version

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

**Response Codes:**
- `200`: Success
- `401`: API key is missing or not valid
- `403`: API key does not have access, or the version is still a `DRAFT`
- `404`: Not found, or for another type of oven

#### Upload Oven Settings
```http
POST /api/v1/reflow/settings/
```

**Description:** A settings version that was saved on the oven. It becomes a `SAVED` version at once, with the next version number and `source` `OVEN`.

**Body (JSON):**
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

- For the next version of a set, give `settings_id`, and `based_on_id` = the version that the oven started from.
- For a new set, give `name` in place of `settings_id`. `based_on_id` is then optional, and can be a version of another set.
- `profile_id` is needed only for a new set. `notes` and `operator_email` are optional.

**Response:** The new version, as in "Get Oven Settings".

**Response Codes:**
- `201`: Created
- `200`: This upload was already received. The response is the version that it made
- `400`: A value is out of range or does not fit. `message` names the field
- `404`: No such set for this type of oven. It can have been deleted: upload a new set without `based_on_id`
- `409`: `based_on_id` is not the latest saved version, the set has a draft in the Register, or the name is in use. Nothing is changed. Upload the settings as a new set with another name
- `401`, `403`, `422`: As for "Upload Session"

#### Upload Session
```http
POST /api/v1/reflow/sessions/
```

**Description:** A session that has ended, with its log. The session always belongs to the calling oven.

**Body (`multipart/form-data`):**
- `data`: JSON text, see below
- `log_file`: The OpenTorch session log (CSV, at most 50 MB)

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

- `session_uuid`: Made by the oven when the session starts.
- `settings_version_id`: The version that ran, or `null` for a draft. Upload new settings before the sessions that used them. If the version was deleted in the Register, the session is stored without it.
- `profile_id`: The paste profile of a draft. Not used if there is a `settings_version_id`.
- `settings_snapshot`: What ran. `zone_svs` and `belt_hz` are the values at heat-on. `revisions` has one entry per change of a draft during the session, with `at_s` = `elapsed_s` in the log.
- `started_from`: `KIOSK`, `LAN` or `CLI`. `end_reason`: `STOPPED`, `FAULT` or `NO_UI`.
- Times must have a time zone. `heat_off_dt` can't be before `heat_on_dt`, and `ready_dt` (or `null`) must be between them.
- `fault_reason` is cut to 255 characters.
- `passes`: The probe passes saved so far, each as in "Upload Probe Pass".

**Response:**
```json
{
  "id": 31,
  "session_uuid": "6f1c2f0e-7d0a-4c43-9b51-0d2f4f0c8a11",
  "settings_version_id": null,
  "profile_id": 2,
  "uploaded_dt": "2026-12-16T10:15:00Z",
  "passes": []
}
```

**Response Codes:**
- `201`: Created
- `200`: The Register already has this `session_uuid` from this oven. Nothing is changed, and the response is the existing session
- `400`: A value is wrong, or `log_file` is not a session log. Nothing is stored
- `401`: API key is missing or not valid
- `403`: API key does not have access
- `422`: A field is missing or has the wrong type

**Example:**
```bash
curl -H "X-API-Key: your-oven-key" -F "data=<session.json" -F "log_file=@session.csv" \
  https://example.com/api/v1/reflow/sessions/
```

#### Upload Probe Pass
```http
POST /api/v1/reflow/sessions/{session_uuid}/passes/
```

**Description:** A probe pass that the operator saved after the session was uploaded.

**Body (JSON):**
```json
{
  "start_s": 1200.4, "end_s": 1610.7, "revision": 2,
  "ramp_avg": 1.83, "ramp_max": 2.4, "soak_s": 84.6, "tal_s": 61.2,
  "peak_c": 243, "t40_to_peak_s": 244.5, "cool_max": null
}
```

- `start_s` and `end_s`: `elapsed_s` in the session log.
- A measure is `null` if the trace did not have it. The Register rounds rates to 2 decimals, and all other values to whole numbers.

**Response:** `id`, `order`, `start_s`, `end_s` and `revision` of the pass.

**Response Codes:**
- `201`: Created
- `200`: The session already has a pass with this start and end. Nothing is changed
- `400`: A value is wrong
- `404`: This oven has not uploaded this session
- `401`, `403`, `422`: As for "Upload Session"

### Device Endpoints

#### Add or Update Device
```http
POST /api/v1/device/add/
```

**Description:** Create a new device or update an existing device. If a device with the given primary key already exists, it will be updated; otherwise, a new device will be created. The design (and, when updating, the existing device) must belong to a client your API key has access to.

**Headers:**
- `X-API-Key`: Your API key (required)
- `Content-Type`: `application/json`

**Request Body:**
```json
{
  "pk": 12345,
  "design_pk": 1,
  "creation_dt": "2024-01-15T10:30:00Z"
}
```

**Fields:**
- `pk` (integer, required): Device serial number/primary key
- `design_pk` (integer, required): Primary key of the design to associate with this device
- `creation_dt` (datetime, optional): Creation date/time in ISO 8601 format. If not provided, current timestamp is used.

**Response Codes:**
- `200`: Device was updated successfully
- `201`: Device was created successfully
- `400`: Invalid request (e.g., design not found)
- `403`: API key does not have access to the design or (when updating) the existing device

**Response (200/201):**
```json
{
  "message": "Ok"
}
```

**Response (400):**
```json
{
  "message": "Design not found"
}
```

**Response (403):**
```json
{
  "message": "API key does not have access to this design"
}
```

**Example:**
```bash
curl -X POST \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{"pk": 12345, "design_pk": 1, "creation_dt": "2024-01-15T10:30:00Z"}' \
  https://example.com/api/v1/device/add/
```

#### Get Device
```http
GET /api/v1/device/{device_pk}/
```

**Description:** Retrieve information about an existing device. The device must belong to a client your API key has access to.

**Headers:**
- `X-API-Key`: Your API key (required)

**Path Parameters:**
- `device_pk`: Device primary key (serial number)

**Response:**
```json
{
  "design_pk": 1,
  "creation_dt": "2024-01-15T10:30:00Z"
}
```

**Response Codes:**
- `200`: Success
- `403`: API key does not have access to this device
- `404`: Device not found

**Example:**
```bash
curl -H "X-API-Key: your-key" https://example.com/api/v1/device/12345/
```

#### Program Device
```http
POST /api/v1/device/{device_pk}/program/
```

**Description:** Record a software version programming event for a device. The device must belong to a client your API key has access to. A `Tester` key can program any device.

**Headers:**
- `X-API-Key`: Your API key, or a `Tester` key (required)
- `Content-Type`: `application/json`

**Path Parameters:**
- `device_pk`: Device primary key (serial number)

**Request Body:**
```json
{
  "sw_version": "2.1.0"
}
```

**Fields:**
- `sw_version` (string, required): Software version string

**Response:**
```json
{
  "message": "Ok"
}
```

**Response Codes:**
- `200`: Success
- `403`: API key does not have access to this device
- `404`: Device not found

**Example:**
```bash
curl -X POST \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{"sw_version": "2.1.0"}' \
  https://example.com/api/v1/device/12345/program/
```

#### Add Test Record
```http
POST /api/v1/device/{device_pk}/add-tr/
```

**Description:** Add a test record for a device. The device must belong to a client your API key has access to.

**Headers:**
- `X-API-Key`: Your API key (required)
- `Content-Type`: `application/json`

**Path Parameters:**
- `device_pk`: Device primary key (serial number)

**Request Body:**
```json
{
  "result": "PASS",
  "test_dt": "2024-01-15T14:30:00Z",
  "notes": "All tests passed successfully"
}
```

**Fields:**
- `result` (string, required): Test result. Must be one of: `"NEW"`, `"PASS"`, `"FAIL"`, `"HUH?"`
- `test_dt` (datetime, optional): Test date/time in ISO 8601 format. If not provided, current timestamp is used.
- `notes` (string, optional): Additional notes about the test

**Response (200):**
```json
{
  "pk": 42
}
```

**Response (400):**
```json
{
  "message": "Invalid value for result"
}
```

**Response Codes:**
- `200`: Test record created successfully
- `400`: Invalid request (e.g., invalid result value)
- `403`: API key does not have access to this device
- `404`: Device not found

**Example:**
```bash
curl -X POST \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{"result": "PASS", "notes": "All tests passed"}' \
  https://example.com/api/v1/device/12345/add-tr/
```

### Test Image Endpoints

#### Add Test Image
```http
POST /api/v1/device/{testrecord_pk}/add-image/
```

**Description:** Upload an image associated with a test record. The test record's device must belong to a client your API key has access to.

**Headers:**
- `X-API-Key`: Your API key (required)
- `Content-Type`: `multipart/form-data`

**Path Parameters:**
- `testrecord_pk`: Test record primary key

**Request Body:**
- Form data with a file field containing the image

**Response:**
```json
{
  "thumbnail": "/media/test_images/12345/image.jpg"
}
```

**Response Codes:**
- `200`: Image uploaded successfully
- `403`: API key does not have access to this device
- `404`: Test record not found

**Example:**
```bash
curl -X POST \
  -H "X-API-Key: your-key" \
  -F "file=@/path/to/image.jpg" \
  https://example.com/api/v1/device/42/add-image/
```

**Note:** This endpoint uses `multipart/form-data` content type, not `application/json`. The file must be sent as form data.

### Device Image Endpoints

#### Add Device Image
```http
POST /api/v1/device/{device_pk}/add-device-image/
```

**Description:** Upload an image directly associated with a device. This endpoint requires that the API key belongs to the client associated with the device's design (staff keys can access any device). The image datetime can be automatically extracted from the filename if it matches the pattern `id-YYYY-MM-DD_h-m-s` (e.g., `123-2024-01-15_14-30-45`).

**Headers:**
- `X-API-Key`: Your API key (required)
- `Content-Type`: `multipart/form-data`

**Path Parameters:**
- `device_pk`: Device primary key (serial number)

**Request Body:**
- Form data with:
  - `file` (required): Image file to upload
  - `notes` (optional): Additional notes about the image

**Response (200):**
```json
{
  "image_url": "/media/device_images/12345/image.jpg",
  "pk": 42
}
```

**Response Codes:**
- `200`: Image uploaded successfully
- `403`: API key does not have access to this device, or invalid API key
- `404`: Device not found

**Example:**
```bash
# Upload image with notes
curl -X POST \
  -H "X-API-Key: your-key" \
  -F "file=@/path/to/image.jpg" \
  -F "notes=Device inspection photo" \
  https://example.com/api/v1/device/12345/add-device-image/

# Upload image without notes
curl -X POST \
  -H "X-API-Key: your-key" \
  -F "file=@/path/to/image.jpg" \
  https://example.com/api/v1/device/12345/add-device-image/

# Upload image with datetime in filename (e.g., "12345-2024-01-15_14-30-45.jpg")
curl -X POST \
  -H "X-API-Key: your-key" \
  -F "file=@12345-2024-01-15_14-30-45.jpg" \
  https://example.com/api/v1/device/12345/add-device-image/
```

**Note:** 
- This endpoint uses `multipart/form-data` content type, not `application/json`. The file must be sent as form data.
- The API key must belong to the client associated with the device's design, unless it's a staff key. If a non-staff API key belongs to a different client, the request will be rejected with a 403 error.
- If the filename matches the pattern `id-YYYY-MM-DD_h-m-s`, the datetime will be extracted and used as the image timestamp. Otherwise, the current timestamp will be used.

## Error Handling

The API uses standard HTTP status codes:

- `200 OK`: Request successful
- `201 Created`: Resource created successfully
- `400 Bad Request`: Invalid request data
- `401 Unauthorized`: Missing or invalid API key, or request not from an allowed IP address
- `403 Forbidden`: Your API key doesn't have access to the requested client/design/device
- `404 Not Found`: Resource not found
- `500 Internal Server Error`: Server error

Error responses typically include a message:
```json
{
  "message": "Error description"
}
```

## Date/Time Format

All datetime fields should be provided in ISO 8601 format with timezone information:
```
2024-01-15T10:30:00Z
2024-01-15T10:30:00+10:00
```

## Test Result Values

When creating test records, the `result` field must be one of these exact values:
- `"NEW"` - Test started
- `"PASS"` - Test passed
- `"FAIL"` - Test failed
- `"HUH?"` - Test inconclusive

## Examples

### Complete Workflow Example

Here's an example of a complete workflow to add a device, program it, and record test results:

```bash
# 1. Get available designs
curl -H "X-API-Key: your-key" https://example.com/api/v1/designs/

# 2. Create a new device
curl -X POST \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{"pk": 12345, "design_pk": 1}' \
  https://example.com/api/v1/device/add/

# 3. Program the device with software version
curl -X POST \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{"sw_version": "2.1.0"}' \
  https://example.com/api/v1/device/12345/program/

# 4. Record a test result
curl -X POST \
  -H "X-API-Key: your-key" \
  -H "Content-Type: application/json" \
  -d '{"result": "PASS", "notes": "All tests passed"}' \
  https://example.com/api/v1/device/12345/add-tr/

# 5. Upload a test image (assuming test record ID is 42)
curl -X POST \
  -H "X-API-Key: your-key" \
  -F "file=@test_image.jpg" \
  https://example.com/api/v1/device/42/add-image/

# 6. Upload a device image
curl -X POST \
  -H "X-API-Key: your-key" \
  -F "file=@device_image.jpg" \
  -F "notes=Device inspection" \
  https://example.com/api/v1/device/12345/add-device-image/
```

## Python Example

```python
import requests

API_BASE = "https://example.com/api/v1"
API_KEY = "your-api-key-here"

headers = {
    "X-API-Key": API_KEY,
    "Content-Type": "application/json"
}

# Get designs
response = requests.get(f"{API_BASE}/designs/", headers=headers)
designs = response.json()

# Create a device
device_data = {
    "pk": 12345,
    "design_pk": 1,
    "creation_dt": "2024-01-15T10:30:00Z"
}
response = requests.post(f"{API_BASE}/device/add/", headers=headers, json=device_data)
print(response.json())

# Program device
program_data = {"sw_version": "2.1.0"}
response = requests.post(
    f"{API_BASE}/device/12345/program/",
    headers=headers,
    json=program_data
)
print(response.json())

# Add test record
test_data = {
    "result": "PASS",
    "notes": "All tests passed"
}
response = requests.post(
    f"{API_BASE}/device/12345/add-tr/",
    headers=headers,
    json=test_data
)
test_record = response.json()
test_record_pk = test_record["pk"]

# Upload test image
with open("test_image.jpg", "rb") as f:
    files = {"file": f}
    response = requests.post(
        f"{API_BASE}/device/{test_record_pk}/add-image/",
        headers={"X-API-Key": API_KEY},
        files=files
    )
    print(response.json())

# Upload device image
with open("device_image.jpg", "rb") as f:
    files = {"file": f}
    data = {"notes": "Device inspection photo"}
    response = requests.post(
        f"{API_BASE}/device/12345/add-device-image/",
        headers={"X-API-Key": API_KEY},
        files=files,
        data=data
    )
    print(response.json())
```

## Support

For API support or to obtain an API key, please contact your system administrator.

