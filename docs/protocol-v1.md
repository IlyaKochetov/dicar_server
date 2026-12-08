# Protocol v1

All authentication uses `Authorization: Bearer ...` headers. Never put credentials in URLs or logs. Production requires HTTPS/WSS. Vehicle and owner credentials are separate. State fields follow the [updated vehicle catalog](remote-vehicle-catalog.md); this document defines the concrete transport and capability messages.

For the car-side implementation flow, credential storage, pairing examples,
authorization boundaries and recovery behavior, see the
[head-unit integration guide](head-unit-integration.md).

## Charging status (primary flow)

A paired car opens `/v1/ws/car` with its device credential, then sends this message approximately every 10 seconds and on significant changes:

```json
{
  "version": 1,
  "type": "vehicle.state",
  "message_id": "d834b9f7-cba5-4b69-a526-e652619c5f15",
  "timestamp": "2026-11-19T12:00:00Z",
  "payload": {
    "observed_at": "2026-11-19T12:00:00Z",
    "source": "byd_auto",
    "quality": {"soc_percent": "measured", "battery_power_kw": "derived"},
    "soc_percent": 68.0,
    "electric_range_km": 290.0,
    "battery_current_a": -12.0,
    "battery_power_kw": -4.8,
    "charging_status": "charging",
    "charge_connector_connected": true
  }
}
```

These values are illustrative. Generate a new UUID and current timezone-aware UTC timestamp for every message. Timestamps must be nondecreasing and within 60 seconds of server time; observations may be older but then are marked stale. Future observations beyond five seconds are rejected. Unknown fields, including VIN and serial numbers, are rejected. Omitted ordinary measurements become `null`. Send a full replacement snapshot with each update.

`charging_status`: `not_charging`, `charging`, `complete`, or `null`. `charge_connector_connected` is a nullable boolean. Battery percentage is 0–100. Connector presence alone does not imply charging. `battery_current_a` and `battery_power_kw` are positive for discharge and negative for charging. Values remain as reported; the server does not fabricate power or completion estimates. `quality` preserves whether power was measured or derived by the app.

`source` is `byd_auto`, `di_plus`, or `mock`. `quality` maps catalog observation names to `measured`, `derived`, or `unknown`; it is not a snapshot-wide flag. Do not send localized enums or raw source errors. Mark mock data explicitly. The car must track speed and gear freshness separately, sending unavailable or stale safety readings as null; a recent snapshot timestamp does not refresh every field.

Owners poll `GET /v1/vehicles/{vehicle_id}/state`:

```json
{
  "vehicle_id": "a2a94d90-06fa-43c3-acaa-30b17a317162",
  "online": true,
  "stale": false,
  "connection": "online_with_fresh_state",
  "observed_at": "2026-11-19T12:00:00Z",
  "received_at": "2026-11-19T12:00:01Z",
  "state": {
    "observed_at": "2026-11-19T12:00:00Z",
    "source": "byd_auto",
    "quality": {"soc_percent": "measured", "battery_power_kw": "derived"},
    "soc_percent": 68.0,
    "electric_range_km": 290.0,
    "battery_current_a": -12.0,
    "battery_power_kw": -4.8,
    "charging_status": "charging",
    "charge_connector_connected": true,
    "speed_kmh": null,
    "gear": null,
    "inside_temp_c": null,
    "outside_temp_c": null,
    "climate_on": null,
    "driver_target_c": null
  }
}
```

The state is `null` before the first upload. `stale` is true after 30 seconds from either observation or receive time, or until a fresh reading arrives on a replacement car connection. `connection` distinguishes `offline`, `online_with_stale_state`, `online_with_fresh_state`. Offline snapshots remain cached; show their timestamps, never a live charging indicator. Clients must also advance freshness locally while idle: an event does not stay fresh forever.

For streaming, open `/v1/ws/mobile` with an owner access token and send:

```json
{
  "version": 1,
  "type": "vehicle.subscribe",
  "message_id": "da455dd8-b7a7-4ab7-9072-4f7bc2996650",
  "timestamp": "2026-11-19T12:00:00Z",
  "payload": {"vehicle_id": "a2a94d90-06fa-43c3-acaa-30b17a317162"}
}
```

The server sends an initial `vehicle.state` envelope with the REST snapshot as payload, then updates and `vehicle.connection` events. Subscribe separately for each vehicle. Unauthorized subscriptions close the socket. Reconnect with jittered backoff (1–60 seconds), reauthenticate and resubscribe. Send `heartbeat` with an empty payload at least every 20 seconds. Server also sends idle heartbeat messages; silence for 60 seconds closes the connection. Owner authorization is checked at every message and at most every 20 seconds while idle. Maximum four phone sockets per owner, 100 subscriptions/socket, 32 KiB messages, nesting depth eight, 300 messages/minute/socket. Results and sends have a five-second timeout; slow connections close rather than silently losing results.

## Account and pairing

Bootstrap accounts using `dicar-admin create-owner`. Login: `POST /v1/auth/login` with `{"email":"owner@example.org","password":"your-long-password"}` returns `access_token`, `refresh_token`, `token_type`, `expires_in`. Access expires in 900 seconds; refresh expires after 30 days. `POST /v1/auth/refresh` takes `{"refresh_token":"..."}` and rotates that credential atomically. `POST /v1/auth/logout` revokes the bearer access token's session.

1. Car `POST /v1/pairings` (no body) receives `pairing_id`, `qr_secret`, `car_secret`, `expires_at`, `qr_uri`.
2. QR is `dicar://pair?server=...&pairing_id=...&qr_secret=...`. Only this one-time QR secret belongs in the QR.
3. Phone `POST /v1/pairings/{id}/claim` with owner bearer and `{"qr_secret":"..."}`.
4. Car `GET /v1/pairings/{id}` with **car secret bearer** gets `state`, `claiming_identity` (masked), `expires_at`.
5. After a physical tap, car `POST /v1/pairings/{id}/confirm` with car secret bearer and `{"display_name":"My BYD"}` receives `vehicle_id`, `device_credential` exactly once.
6. `POST /v1/pairings/{id}/cancel` uses car secret bearer. Consumed/cancelled/expired sessions cannot be reused.

Owners discover vehicles through `GET /v1/vehicles`, revoke using `DELETE /v1/vehicles/{id}` (also purges snapshot). Car `POST /v1/device/rotate` with its current credential returns `device_credential`, revokes the old one and disconnects the socket. Store the replacement securely before reconnecting. This v1 does not support lost-response recovery for credential issuance; physically re-pair if issuance is lost.

## Optional climate relay

Read-only charging telemetry needs no climate capabilities and does not require park/speed data. Before commands, car sends `vehicle.capabilities` payload:

```json
{"actions":["climate.power","climate.auto","climate.temperature"],"temperature_min_c":16.0,"temperature_max_c":30.0,"temperature_step_c":0.5,"remote_enabled":true}
```

Owners `POST /v1/vehicles/{id}/commands` with UUID `Idempotency-Key` header and either `{"action":"climate.power","parameters":{"enabled":true}}`, `climate.auto` with the same parameter, or `{"action":"climate.temperature","parameters":{"zone":"driver","celsius":22.0}}` (also `passenger`). Returns 202 with `command_id`, action, parameters, status and timestamps.

Requires active car, fresh telemetry, known `P` gear, speed below 1 km/h, enabled remote controls and reported capability, range and step. Safety readings must have measured provenance from `byd_auto` or `di_plus`; mock, derived and unknown safety observations cannot authorize controls. The temperature grid is anchored at `temperature_min_c`; for a 16–30 °C range with 0.5 °C step, 22.5 is accepted and 22.25 is rejected. One pending command per vehicle, maximum six/minute. Identical idempotency keys return the original command; changed payload returns 409. No offline queue or reconnect replay.

Server sends `command.execute` with command ID, action, parameters, expires_at (10-second TTL). **Car must independently check fresh local park/speed and remote-enabled state immediately before execution and deduplicate command IDs.** Return `command.result` with command_id, status and optional detail_code. Final statuses: `confirmed`, `sent_unconfirmed`, `rejected`, `unsupported`, `failed`, `expired`. Never report confirmed solely on successful dispatch or a matching optimistic repository update. Allowed detail codes: `moving`, `stale`, `disabled`, `unsupported`, `readback_timeout`, `execution_error`. Phone results are forbidden. Results after expiry become expired. Owner polling: `GET /v1/vehicles/{id}/commands/{command_id}`.

Errors use `{"error":{"code":"machine_code"}}`. Validation errors omit submitted values. Unknown/foreign vehicle IDs return 404. Development exposes generated `/openapi.json` and `/docs`; production disables both.

## Vehicle profiles

`GET /v1/vehicle-models` returns the BYD model catalog, including Chinese names and
international aliases. Each entry has a stable model ID. Catalog values describe
the model, and the owner sets the year of their individual vehicle separately.
Each model's `paints` array lists factory paint IDs, names, approximate hex
swatches, and same-origin image paths where available.

```http
PATCH /v1/vehicles/{vehicle_id}
Authorization: Bearer <owner access token>
Content-Type: application/json

{"display_name":"Road trip car","model_id":"byd_atto_3_evo","model_year":2026,"paint_id":"iris_blue"}
```

The update returns the saved profile and its resolved catalog entry in `model`.
Vehicle list and detail responses also include these fields. The server derives
`color` from `paint_id` for the selected model. A custom `color` uses six-digit
hex RGB and clears `paint_id` when sent on its own. Changing the model clears
the previous paint ID unless the request supplies a paint for the new model.
Send `null` to clear the color, paint ID, model, or year. The name is trimmed
and required when supplied (1–80 characters). Years are integers from 1900 to
2100. Profiles require owner credentials and can be edited while the head unit
is offline.

## Full state catalog and privacy

The REST response example above shows selected state fields for readability. Actual responses include all ordinary catalog observations, with nullable nested `doors`, `windows_percent`, `tire_pressure_kpa`, `tire_temp_c`, and `radar` objects. See the complete, machine-validated [state envelope example](examples/vehicle-state-v1.json), also usable as an Android contract fixture. Update its timestamps and UUID when sending it.

Wheel/window members are `fl`, `fr`, `rl`, `rr`; door members also include `hood` and `trunk` (true means open). Window positions are 0–100 percent. Radar exposes raw obstacle levels 0–6 and 14 (clear), not distances; `reverse_switch_on` is boolean. Gear is `P`, `R`, `N`, `D`, `S`, or null. Work modes: `ev`, `hev`, `forced_ev`; drive modes: `eco`, `normal`, `sport`. Wind modes: `face`, `face_feet`, `feet`, `feet_defrost`, `defrost`; cycle modes: `inner`, `outer`. Fan level is 0–7; seat levels are 0–3 (0 off). These read-only observations do not enable additional remote actions. `climate.fan`, `climate.wind`, `climate.cycle`, seats, glass and Quick remain rejected.

Vehicle telemetry uses a latest snapshot, with a separate opt-in archive for GPS. Ordinary remote sharing requires explicit informed opt-in in the car app. Four fields require a separate informed opt-in: `altitude_m`, `trip_distance_km`, `trip_electric_kwh_per_100km`, `trip_fuel_l_per_100km`. The car must omit them until opted in. The server also defaults to excluding them and their quality entries from storage, REST and phone events, even if a client submits them.

After the owner separately consents, their authenticated phone calls:

```http
PUT /v1/vehicles/{vehicle_id}/sharing
Authorization: Bearer <owner access token>
Content-Type: application/json

{"extended_sharing_enabled": true}
```

Response has the same shape. `GET /v1/vehicles/{vehicle_id}` reports the setting. Other owners receive 404; a car credential cannot change it. Setting false immediately purges these fields and their quality entries from the latest snapshot and sends an updated snapshot to subscribed phones. Enabling the setting does not restore previously discarded readings; a new upload is required. Consent updates and uploads are serialized per vehicle. This setting is an additional server guard; the head unit must still obtain its own local sharing consent.

## Optional GPS and hardware sharing

Check `GET /.well-known/dicar` for `gps_position` and `hardware_info` in `capabilities`. Each capability allows the corresponding member in `vehicle.state.payload`. The head unit must default the two local settings to off and obtain consent separately for each. GPS also requires Android location permission. The owner API for extended sharing has no effect on these two categories.

A state payload with both categories enabled can include:

```json
{
  "observed_at": "2026-12-07T12:00:00Z",
  "gps_position": {
    "observed_at": "2026-12-07T11:59:58Z",
    "latitude_deg": 0.0,
    "longitude_deg": 25.0,
    "accuracy_m": 8.0
  },
  "hardware_info": {
    "observed_at": "2026-12-07T11:59:59Z",
    "device_model": "Example head unit",
    "cpu_usage_percent": 20.0,
    "ram_total_bytes": 4294967296,
    "uptime_s": 3600
  }
}
```

Each object has its own UTC RFC 3339 `observed_at` and uses the [server specification's field allowlist](server-specification.md#optional-gps-position-and-hardware-info). Omit a category when its setting is off or its server capability is absent. Omit GPS when location permission is missing. While a category is enabled, use `null` when the entire observation is unavailable. Omission clears the stored object on the next accepted snapshot. Send this replacement promptly or on reconnect after an offline opt-out.

Authorized owners receive both objects from `GET /v1/vehicles/{vehicle_id}/state` and subscribed `vehicle.state` events. Replace the previous state on each complete update. Check each observation's own age against the 30-second default freshness threshold and use the connection state to distinguish live data from the cached latest snapshot. Unpairing deletes the snapshot and any GPS archive.

## GPS history

Servers with the `gps_history` discovery capability support an owner-only archive. Vehicle details expose `gps_history_enabled`, which defaults to false. With GPS sharing enabled on the head unit, the owner can start recording with `PUT /v1/vehicles/{vehicle_id}/gps-history` and `{"enabled":true}`. The server returns the setting or `409 gps_sharing_required` until it receives a snapshot containing `gps_position`. Recording starts with subsequent fixes observed at or after enablement. The server stores fixes at least ten seconds apart and keeps them until the archive is cleared.

`GET /v1/vehicles/{vehicle_id}/gps-history` returns `{"enabled":true,"points":[...]}` with the same position objects as `gps_position`, ordered by fix time. The default query covers the past 24 hours. Send both `start` and `end` as RFC 3339 times with offsets to query a half-open interval of up to 26 hours. A disabled archive returns an empty `points` array.

Setting `enabled` to false or unpairing deletes the archive. The next accepted snapshot that omits `gps_position` also stops recording and deletes the archive. A snapshot with `"gps_position":null` keeps the archive available while the head unit is waiting for a fix.

`GET /v1/vehicles/{vehicle_id}/gps-hotspots?days=7` returns up to five places ranked by estimated stopped time, with `latitude_deg`, `longitude_deg`, and `seconds`. The owner can request a lookback of 1–30 days. The calculation uses archived fixes with adequate accuracy, counts only consecutive nearby observations at very low speed, and excludes gaps longer than two minutes. Places need at least two minutes of observed stopped time to appear. A disabled archive returns an empty list.

## Upgrade compatibility

Run `alembic upgrade head` before starting the upgraded API. Existing vehicles
keep their names and start with color, model, and year unset. The earlier sharing
migration defaults `extended_sharing_enabled` to false. Existing snapshots are
normalized on read and replaced by the next upload.

The GPS history migration adds an empty archive. Existing vehicles have recording disabled after upgrade.

Legacy input names `range_km`, `cabin_temp_c`, `climate_target_c`, and `connector_status` are accepted and converted to `electric_range_km`, `inside_temp_c`, `driver_target_c`, and `charge_connector_connected`. Do not send both forms together. Responses and relayed state use the updated catalog names. Old `paused`, `fault`, `unknown` charging values and unknown gear become null; new clients must normalize unsupported source values to null before upload.

Legacy `vehicle_repository` source becomes null because its physical source was not recorded; snapshot-wide quality flags become an empty quality map. This preserves cached data without inventing provenance. Such data cannot authorize commands. New clients must include an explicit catalog source and per-field quality. `temperature_c` remains accepted as an input alias for `celsius`; responses and new command relays use `celsius`, including reads of old command records. Temperature capability advertisements must now include the supported positive `temperature_step_c`; no step is inferred from the model name or Android defaults.
