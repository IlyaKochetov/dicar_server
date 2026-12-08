# DiCar Server Specification (v1)

## 1. Scope

The DiCar app on the BYD head unit pairs over HTTPS, connects over WSS, and publishes vehicle state. It executes supported climate commands when remote control is enabled. The mobile app pairs vehicles, reads state, and requests commands over HTTPS. It can subscribe to updates over WSS. The server authenticates clients, enforces ownership, and relays state and commands. The backend runs on Python 3.12+.

- **Hosted.** One deployment serves multiple owners and isolates their data.
- **Self-hosted.** The owner runs a Docker Compose stack at their own HTTPS origin. Both apps support a configurable server URL. Pairing and login use the selected server without a central DiCar account.

Vehicle SDK and CAN access stay on the head unit. TLS protects transport. The selected server processes decrypted telemetry.

## 2. Head-unit integration

The head-unit app maintains one outbound WSS connection per paired vehicle. It reads `VehicleRepository.state`, serializes allowlisted `VehicleState` fields, and maps the actions in §10 to `VehicleCommand`. `SettingsStore` stores remote access settings. Local controls operate independently of the connection.

Correlate repository dispatch and independent vehicle readback with the server command ID. `VehicleRepository.send()` dispatches asynchronously and returns `Unit`. Report `confirmed` only after independent readback or a completion event confirms the result. Report `sent_unconfirmed` when dispatch succeeds without confirmation. See the [head-unit integration guide](head-unit-integration.md) for wire examples.

## 3. Topology

```text
DiCar Mobile (Android)
    | HTTPS REST + optional WSS
    v
Caddy (public TLS :443)
    |
    v
FastAPI (Python)
    |-- Auth + access control
    |-- One-time QR pairing
    |-- WebSocket session registry
    |-- State snapshot cache
    |-- Command relay + audit
    |
    +-- SQLite or PostgreSQL
    ^
    | outbound WSS only
DiCar on BYD head unit
    |-- VehicleRepository.state
    +-- VehicleRepository / allowed VehicleCommand
```

The head unit is reachable while its authenticated WebSocket is active. The head unit exposes no public listeners, including ADB on port 5555 and DiPlus on port 8988.

## 4. Technology and packaging

| Layer | Requirement |
|---|---|
| HTTP/WebSocket | FastAPI, Starlette, Uvicorn, asyncio |
| Schemas | Pydantic v2 with strict request and response validation |
| DB | SQLAlchemy 2.x async and Alembic |
| Small installation | SQLite with aiosqlite |
| Public hosting | PostgreSQL with asyncpg |
| Credentials | Argon2id for passwords. Random 256-bit device and refresh credentials stored as hashes |
| Client authentication | Short-lived access tokens and rotating refresh tokens |
| HTTPS/proxy | Caddy, reverse proxy to internal Uvicorn |
| Tests/quality | pytest, pytest-asyncio, HTTPX, Ruff, mypy/pyright |
| Container | Slim Python image, non-root user, pinned dependencies and reproducible lockfile |
| Health/metrics | `/healthz`, `/readyz` and internal Prometheus `/metrics` |

Run one API process in v1. Store SQLite data and backups on persistent volumes. Run Alembic once per deployment before starting the API. Both database backends expose the same REST and WebSocket contracts. The server has no mandatory SaaS dependencies.

## 5. Identity and permissions

### Roles

- **Owner:** authenticated phone account authorized to view and command owned vehicles.
- **Vehicle:** independently authenticated head-unit device, scoped to exactly one vehicle.
- **Server admin** operates one server instance. Vehicle actions require a device credential.

Use `dicar-admin create-owner` to provision accounts and `dicar-admin reset-password` to recover access. Public registration is disabled in v1. The server requires no email service.

### Credential rules

- Owners log in with email and password. Store only Argon2id password hashes.
- Owner access tokens expire after 15 minutes. Rotate the refresh token on every refresh and revoke the session on logout.
- The car receives a distinct random, long-lived **device credential only after completed physical pairing**. Store it in Android encrypted storage/Keystore, and store only its hash on the server.
- Access tokens, refresh tokens and device credentials must never appear in URLs, QR codes, logs or analytics.
- Support per-vehicle revocation, remote disconnect, session revocation and device credential rotation.
- Check ownership on every vehicle request and event subscription.
- Public installations require TLS certificate validation. A private CA must be explicitly trusted by the client.

## 6. QR-based pairing state machine

1. The head unit calls the rate-limited public `POST /v1/pairings`. The server returns a random `pairing_id`, a one-time `qr_secret`, and a separate `car_secret`. The session expires after 120 seconds.
2. The head unit displays a `dicar://pair` QR that contains only the server HTTPS URL, pairing ID, and QR secret.
3. The authenticated owner submits the QR secret to `POST /v1/pairings/{id}/claim`. The server claims the session atomically for that owner.
4. The head unit polls `GET /v1/pairings/{id}` with `car_secret`, displays the masked account identity, and waits for a physical tap.
5. After approval, the head unit calls `POST /v1/pairings/{id}/confirm` with `car_secret`. In one transaction the server binds the vehicle to the owner, consumes the pairing, and issues its device credential.
6. The head unit stores the credential, discards the pairing secrets, and opens `WSS /v1/ws/car`. The mobile app lists the vehicle via `GET /v1/vehicles`.

### Safety and abuse constraints

- Accept one claim and one confirmation per session. Enforce state transitions with database constraints and transactions.
- Cryptographically strong random secrets (at least 128-bit QR secret, 256-bit car secret and device credential).
- Cap active unpaired sessions. Rate-limit pairing attempts, claims, and failed secrets per network source and globally.
- No second owner claim of an already paired vehicle without verified car-side unpair/re-pair authorization.
- Require `car_secret` to read pairing status or submit head-unit approval.
- Display a human-readable server identity (hostname) in both apps and require an explicit confirmation when changing servers.
- Cancelled/expired pairing cannot be reused.

## 7. Public REST API

All endpoints are prefixed `/v1` except health, metrics and discovery. Generate machine-readable OpenAPI from the FastAPI models and include documented JSON examples.

| Method | Route | Authentication | Function |
|---|---|---|---|
| GET | `/.well-known/dicar` | Public | Server display name, API versions, capabilities, and registration mode |
| POST | `/v1/auth/register` | Public, rate-limited | Returns `403 registration_disabled` in v1 |
| POST | `/v1/auth/login` | Public, rate-limited | Return access and rotating refresh tokens |
| POST | `/v1/auth/refresh` | Refresh credential | Rotate and return tokens |
| POST | `/v1/auth/logout` | User session | Revoke current refresh session |
| GET | `/v1/me` | User | Account and server policy summary |
| POST | `/v1/pairings` | Public, rate-limited | Begin one-time pairing |
| GET | `/v1/pairings/{id}` | Car pairing secret | Read claim/pairing state |
| POST | `/v1/pairings/{id}/claim` | User + QR secret | Claim pairing |
| POST | `/v1/pairings/{id}/confirm` | Car pairing secret | Physical confirmation, issue car credential |
| POST | `/v1/pairings/{id}/cancel` | Car pairing secret | Cancel pairing |
| GET | `/v1/vehicles` | User | Owner's paired vehicles |
| GET | `/v1/vehicles/{id}` | Owner | Connection and capabilities summary |
| GET | `/v1/vehicles/{id}/state` | Owner | Last allowlisted state, timestamps and freshness |
| GET | `/v1/vehicles/{id}/gps-history` | Owner | Read archived GPS fixes in a time range |
| PUT | `/v1/vehicles/{id}/gps-history` | Owner | Enable GPS recording or disable and delete its archive |
| GET | `/v1/vehicles/{id}/gps-hotspots` | Owner | Rank places by estimated stopped time from the GPS archive |
| POST | `/v1/vehicles/{id}/commands` | Owner | Send approved command to **online** car |
| GET | `/v1/vehicles/{id}/commands/{command_id}` | Owner | Check delivery and result |
| DELETE | `/v1/vehicles/{id}` | Owner | Unpair the vehicle, revoke device access, and purge the snapshot and GPS archive |
| POST | `/v1/device/rotate` | Device credential | Issue a replacement credential, revoke the old one, and disconnect the socket |
| GET | `/healthz` | Public | Liveness only |
| GET | `/readyz` | Operator/network restricted | DB and service readiness |

Routes accept only catalog actions. Use one machine-readable error envelope with `401` for missing or invalid authentication, `403` for denied operations, `404` for missing or inaccessible vehicles, `409` for offline vehicles or conflicts, `422` for invalid requests, `429` for rate limits, and `503` for unavailable services.

## 8. WebSocket transport protocol

### Sessions

- The head unit authenticates to `/v1/ws/car` with its device credential. A new authenticated connection replaces the previous connection for that vehicle.
- The mobile app authenticates to `/v1/ws/mobile` with an owner access token. REST polling also works.
- Send credentials only in the `Authorization: Bearer` handshake header.
- Send heartbeats every 20 seconds. Close the connection after 60 seconds of silence.
- Limit inbound messages to 32 KiB. Validate schema, sequence, and authorization on each message. Reject unknown protocol versions.
- Each JSON envelope includes `version`, `type`, `message_id`, and a UTC RFC 3339 `timestamp`.

### Messages

| Direction | Message | Payload |
|---|---|---|
| Head unit → server | `vehicle.state` | Full allowlisted snapshot with observation time, source, and quality |
| Server → head unit | `command.execute` | `command_id`, `action`, `parameters`, `expires_at` |
| Head unit → server | `command.result` | `command_id`, `status`, optional `detail_code` |
| Server → owner | `vehicle.state`, `vehicle.connection` | State or connection update with freshness metadata |

The head unit publishes a snapshot every 10 seconds by default while connected and sends rate-limited updates on significant changes. Use protocol enum values and send `null` for unavailable measurements.

Final command statuses are `confirmed`, `sent_unconfirmed`, `rejected`, `unsupported`, `failed`, and `expired`. `accepted` and `delivered` are intermediate statuses. Accept results only from the authenticated vehicle that received the command.

Send owner events only to authorized subscriptions. State updates include `observed_at`, `received_at`, `online`, and `stale`. Connection events update `online` and `stale`. Owner clients display cached state with its freshness and connection status. See [Protocol v1](protocol-v1.md) for wire examples.

### Optional GPS position and hardware info

The v1 protocol supports two optional objects in the `vehicle.state` payload. Servers that accept them advertise `gps_position` and `hardware_info` independently in `/.well-known/dicar` → `capabilities`. The head unit sends each object only when the server advertises its capability and the user enables that category locally. See the [v1 protocol example](protocol-v1.md#optional-gps-and-hardware-sharing).

| Payload member | Allowlisted fields |
|---|---|
| `gps_position` | Required `observed_at` (UTC RFC 3339 fix time), `latitude_deg` and `longitude_deg` (finite WGS 84 decimal degrees within −90 to 90 and −180 to 180, inclusive). Optional `accuracy_m` (finite, nonnegative horizontal accuracy in meters). |
| `hardware_info` | Required `observed_at` (UTC RFC 3339 sample time). Optional `device_model` and `cpu_model` (non-unique model names, up to 128 characters each), `cpu_usage_percent` (0–100), `ram_total_bytes`, `ram_available_bytes`, `max_temperature_c` (finite degrees Celsius) and `uptime_s`. Byte counts and uptime are nonnegative integers. |

The server validates each object with a strict schema, rejects unknown members and rejects observation times more than five seconds ahead of server time. These objects carry their own timestamps and are outside the vehicle `source` and `quality` fields. With sharing enabled, send `null` for an unavailable object, such as when GPS has no fix. Use the actual observation time, including when a later snapshot repeats the same observation. Clients must use that time and the connection state to determine freshness, using the same 30-second default threshold.

Snapshots replace the prior state. The head unit omits an entire object when its opt-in is off, and omits `gps_position` if Android location permission is missing or revoked. When sharing stops, discard queued data for that category and send a replacement snapshot promptly, or on first reconnect if offline. The server removes the omitted object from the stored snapshot and from the next owner REST and WebSocket state updates. Owner clients replace their cached state on each complete update.

## 9. Vehicle state model and retention

Validate each field in the [vehicle data and command catalog](remote-vehicle-catalog.md) with Pydantic schemas and contract tests. Include online status, last-seen time, freshness, protocol version, and capabilities. Omit `altitude_m`, `trip_distance_km`, `trip_electric_kwh_per_100km`, and `trip_fuel_l_per_100km` unless the owner opts in separately.

Include `source` (`byd_auto`, `di_plus`, or `mock`) and `quality` (`measured`, `derived`, or `unknown` per field). Preserve provenance for derived readings and exclude raw source errors. Track speed and gear freshness independently of snapshot freshness.

**Default privacy:** GPS and hardware sharing are independently off by default. Both require informed opt-in on the head unit, in addition to ordinary remote sharing. GPS also requires Android location permission. Pairing, remote climate, extended telemetry, and changes made from owner clients cannot enable either category. VIN, Android ID, SIM details, hardware serial numbers, MAC addresses, arbitrary system properties and per-second raw telemetry uploads are excluded.

Store the latest allowlisted snapshot per vehicle, including any opted-in GPS position and hardware info. The server exposes that snapshot's GPS and hardware objects only to authorized owners via `GET /v1/vehicles/{id}/state` and `vehicle.state` WebSocket events. Mark a snapshot stale after **30 seconds**, even if the user remains online. Purge both objects when unpairing. An opt-out made offline takes effect on the server when the head unit sends its replacement snapshot.

The owner may separately enable a GPS archive per vehicle for replay. Archive recording starts disabled, requires the head unit to share GPS, and stores valid fixes at least ten seconds apart after enablement. Fixes are kept until the archive is cleared. Owner endpoints read the archive by fix-time interval and stop recording with deletion. A snapshot that omits GPS also stops recording and clears history. Hardware remains latest-only. See [GPS history in Protocol v1](protocol-v1.md#gps-history).

Default retention is at most 24 hours for pairing records and 30 days for command and audit metadata. The operator configures retention and documents the policy for revocation and security records.

## 10. Commands and safety

### v1 allowlist

| Action | Server validation | Existing car-side command |
|---|---|---|
| `climate.power` | Boolean `enabled` | `VehicleCommand.AcPower` |
| `climate.temperature` | `zone=driver/passenger`, numeric `celsius` in the car-reported supported range and step | `VehicleCommand.AcTemperature` |
| `climate.auto` | Boolean `enabled` | `VehicleCommand.AcAuto` |

Use capabilities reported by the connected head unit. Deny unsupported actions or return `unsupported`.

Reject all actions outside the allowlist, including `climate.fan`, `climate.wind`, `climate.cycle`, seat heating and ventilation, glass/windows, sunroof, sunshade, defrost, remote lock/unlock, and `Quick` commands. New actions require a documented safety review and explicit opt-in.

### Mandatory command lifecycle

1. Owner sends `POST /v1/vehicles/{id}/commands` with action, typed parameters and a unique `Idempotency-Key` header (UUID).
2. Server validates the owner, capabilities, rate limits, currently connected car, latest telemetry freshness and action allowlist.
3. Server rejects if the car is offline, its state is stale or movement safety cannot be established. **No offline command queue.**
4. The server creates a command record with a **10-second TTL**, forwards once to the active car connection and responds `202` with command ID.
5. Immediately before execution, the head unit checks that remote access is enabled, the action is supported, gear and speed readings are fresh, gear is `P`, and speed is below 1 km/h. Reject unknown speed or gear.
6. The head unit deduplicates command IDs across reconnects, calls the repository, and reports the result using the confirmation rule in §2.
7. Server records the result and notifies subscribed phone clients. Expired commands are never replayed on reconnect.

Serialize commands per vehicle. The default limit is six requests per minute per vehicle and operators can lower it. Return the original result for the same idempotency key and payload. Reject reuse of a key with a different payload. Execute each command ID at most once.

## 11. Persistence model

Manage the schema with Alembic.

| Table | Important fields |
|---|---|
| `users` | UUID, normalized unique email, Argon2id password hash, status, created_at |
| `user_sessions` | UUID, user_id, refresh-token hash, expiry, revocation |
| `vehicles` | UUID, owner_id, display_name, created_at, last_seen_at, pairing status |
| `vehicle_credentials` | UUID, vehicle_id, credential hash, created_at, last_used_at, revoked_at |
| `pairings` | UUID, QR-secret hash, car-secret hash, claimed user, expiry, state, consumed_at |
| `vehicle_state` | vehicle_id (unique), JSON allowlist snapshot, observed_at, received_at |
| `commands` | UUID, vehicle_id, requesting user, action, params, idempotency key, status, timestamps, expiry |
| `audit_events` | UUID, actor type/id, vehicle_id, event type, timestamp, redacted metadata |

Provide indexes for owner vehicle lists, active credential lookup, pairing expiry, command vehicle/idempotency and audit time. Use transactions for pairing claims, ownership, credential issuance and idempotency races.

Hash passwords with Argon2id and random bearer credentials with a keyed hash or SHA-256. Keep credential hashes server-side.

## 12. Server configuration and deployment

The backend is in `server/`. Compose and proxy configuration are in `deploy/`.

### Configuration keys

| Environment variable | Default / behavior |
|---|---|
| `DICAR_PUBLIC_URL` | Absolute HTTPS origin used in discovery and pairing QR codes |
| `DICAR_DATABASE_URL` | SQLite for small installations, PostgreSQL for public hosting |
| `DICAR_REGISTRATION_MODE` | `disabled` is the only supported value |
| `DICAR_SECRET_KEY` | Generated, persistent high-entropy secret for signing/protecting sessions |
| `DICAR_LOG_LEVEL` | `INFO` |
| `DICAR_STATUS_TTL_SECONDS` | 30 |
| `DICAR_COMMAND_TTL_SECONDS` | 10 |
| `DICAR_PAIRING_TTL_SECONDS` | 120 |
| `DICAR_COMMANDS_PER_MINUTE` | 6 |
| `DICAR_REDIS_URL` | Reserved for shared routing across API processes |

Validate configuration at startup. Public deployments require an HTTPS origin and a persistent, high-entropy signing key.

Run Caddy and the API with Docker Compose. Use `deploy/compose.postgres.yml` and the `postgres` profile for a bundled PostgreSQL database. Publish only Caddy's ports 80 and 443. Keep the API and database on the private network. Caddy issues and renews certificates for public DNS names. Use `deploy/compose.dev.yml` for local testing.

Follow the [self-hosting guide](self-hosting.md) for deployment, first-owner setup, migrations, backup and restore, and operator procedures. Keep deployment keys and certificates outside the repository.

## 13. Security and privacy requirements

- Check ownership at subscription, command creation, and result delivery. Fail closed on database or auth errors.
- Rate-limit login, registration attempts, pairing, command submission, and WebSocket connection attempts.
- Authenticate every WebSocket handshake. Close sessions promptly on revocation, unpairing, or expired authorization.
- Explicitly bound message size, JSON nesting, number of connections per account/vehicle, concurrent pending commands and idle time.
- Use structured logs with request ID and non-sensitive event codes. Exclude passwords, tokens, QR secrets, GPS positions, hardware info and whole telemetry payloads from logs. Keep GPS and hardware data out of audit records and metrics.
- Collect only account data required to operate the service. Support data export and deletion. Document operator responsibilities and telemetry visibility.
- Apply the server and head-unit safety checks in §10 before executing a remote command.
- Do not expose `/docs`, `/redoc`, `/metrics`, admin operations or debug endpoints publicly by default in production.
- Provide CI checks for dependency advisories, static analysis, tests and migration consistency.
- Keep device-to-server encrypted transport independent of Android/Google Play Services.

## 14. Reliability and operational behavior

- Mark the head unit offline on disconnect or after 60 seconds of silence. Reject new commands as soon as the server detects the disconnect.
- On reconnect, the head unit publishes fresh capabilities and state. Use exponential backoff with jitter from 1 to 60 seconds.
- After restart, load persisted user and pairing records. Clients establish new socket sessions. Mark pending commands `expired` if their deadline passed and `failed` otherwise.
- Bound outgoing queues. Replace superseded state updates and close slow connections if command results cannot be delivered.
- Report `offline`, `online_with_stale_state`, or `online_with_fresh_state`.
- Export socket counts, state update age, and command, authentication, and pairing outcomes through Prometheus. Exclude VIN, email, and other high-cardinality identifiers from metric labels.
- Set explicit HTTP, database, WebSocket, and proxy timeouts. Use UTC timestamps.

## 15. Client-facing requirements (integration contract)

### Head-unit Android app

- The Remote Access screen configures the server URL, pairs and unpairs, and displays connection state and errors. Remote access starts disabled.
- Provide separate **Share GPS position** and **Share head-unit hardware info** toggles. Before enabling either, disclose what is sent, that the selected backend operator can see it, and how the latest snapshot is retained and cleared.
- The app uploads only allowlisted fields and identifies the selected server as the telemetry recipient.
- Store credentials in Android Keystore-backed storage. Support revocation after loss of local credentials or transfer of the device.

### Mobile Android app

- Offer `Default DiCar server` and `Custom server URL`.
- Support login, QR scan, clear server hostname confirmation, list of vehicles, stale/offline indicators, read-only state, optional climate controls and session revocation.
- Verify TLS for user-supplied servers. Do not use WebView or browser-only auth as a required dependency on a BYD head unit.
- Never promise command success before the car sends a definitive result.

## 16. Build and verification

GitHub Actions runs lint, static analysis, and tests, builds the server image, and verifies migrations and container startup. Protocol and security tests use simulated head-unit and owner clients.

## 17. Acceptance tests

- Fresh self-hosted deployment can be provisioned without Firebase, Google account, or central DiCar registration.
- The BYD head unit pairs, connects to the server, and publishes state that the owner can read. Supported climate commands complete while parked.
- Owner A cannot list, subscribe, control or infer the existence of owner B's vehicle.
- An unpaired car cannot submit state or execute owner commands.
- A QR pairing request expires after 120 seconds, cannot be claimed twice and requires a physical car confirmation.
- Refresh token rotation and device credential revocation prevent reuse after logout/unpair.
- Car offline: command request fails immediately, is **never queued for later execution**.
- A command older than TTL is rejected at both server and car.
- Duplicate idempotency key does not actuate climate twice.
- Unknown gear/speed or non-P gear: car refuses command regardless of server's cached status.
- Server crash/restart and intermittent connectivity do not trigger stale command replay.
- A successful send without readback is reported `sent_unconfirmed`, never `confirmed`.
- Missing telemetry values remain `null` and state is stale after 30 seconds.
- With both toggles off, GPS and hardware objects are absent from uploads, storage and owner responses. Enabling one toggle shares only its own category. The head unit omits each object on servers that lack the corresponding capability.
- Turning off either toggle or revoking Android location permission clears the affected object on the next accepted snapshot. An older GPS or hardware observation stays stale when ordinary vehicle readings refresh.
- GPS and hardware objects with unknown fields, invalid timestamps or out-of-range values are rejected. Only the paired vehicle can submit them and only authorized owners can retrieve them.
- Self-hosted private domains work with a trusted TLS certificate and without Google Play Services.
- Reuse of remote credential from another server/vehicle is rejected.
- Protocol contract tests cover the exact v1 JSON schema and are reusable by Android clients.

## 18. Boundaries of v1

- **Head-unit availability.** The server marks the head unit offline when its connection is lost. Remote wake-up, Android sleep bypasses, T-Box or modem firmware changes, and BYD region bypasses are outside v1.
- **Vehicle control.** The allowlist in §10 defines remote control. Lock/unlock, ignition, movement, firmware flashing, arbitrary BYDAuto calls, remote shell, and ADB are outside v1.
- **Data and integrations.** v1 stores the latest snapshot per vehicle and supports GPS replay with explicit consent. Trip detection, Home Assistant/MQTT integration, and native push notifications are outside v1.
- **Hosting.** Self-hosted deployments operate independently of any managed DiCar service. Public signup, invitations, email password recovery, and multi-worker routing are outside v1. Managed service availability, billing, and operator policies are outside the protocol.
