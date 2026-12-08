# Head-unit integration (protocol v1)

This guide describes the implemented server contract for the DiCar head-unit app.
Start with read-only telemetry, then add optional climate execution after local
safety and readback are implemented. The server relays messages; the head unit
remains responsible for interacting with the vehicle and confirming physical
results.

Related references:

- [Protocol v1](protocol-v1.md) for the shared phone/car wire contract.
- [Vehicle catalog](remote-vehicle-catalog.md) for field names, units, enums and
  mappings to the upstream Android model.
- [Complete state fixture](examples/vehicle-state-v1.json) for serialization tests.
- [Self-hosting](self-hosting.md) for server deployment and owner provisioning.

The Android project is outside this repository. SDK levels, networking libraries
and actual vehicle support must be checked in that project before choosing APIs.
The examples below are HTTP/JSON contracts, not an Android SDK implementation.
All example timestamps, UUIDs and measurements are illustrative; replace them
with current values when sending messages. Angle-bracket values are placeholders.

## Server selection and transport

Store an absolute server origin, for example `https://dicar.example.org`, without
a path, query, user information or fragment. Derive REST and WebSocket URLs from
that same origin:

| Purpose | URL |
| --- | --- |
| Discovery | `https://dicar.example.org/.well-known/dicar` |
| Begin pairing | `https://dicar.example.org/v1/pairings` |
| Authenticated car socket | `wss://dicar.example.org/v1/ws/car` |

Discovery is unauthenticated:

```http
GET /.well-known/dicar HTTP/1.1
Host: dicar.example.org
```

```json
{
  "display_name": "dicar.example.org",
  "public_url": "https://dicar.example.org",
  "api_versions": ["v1"],
  "capabilities": ["charging_status", "state", "climate", "pairing", "mobile_ws", "gps_position", "hardware_info", "gps_history"],
  "registration_mode": "disabled"
}
```

Require `v1` support. A server declaring `climate` means it understands the
protocol; it does not establish that this vehicle supports climate commands.
Show the selected hostname and require user confirmation before changing servers.
Do not silently switch to a different `public_url` returned by discovery or follow
cross-origin redirects carrying credentials. Correct a misconfigured origin
before pairing.

Use HTTPS/WSS with certificate and hostname verification. A private CA must be
explicitly trusted; do not install a permissive trust manager. Plain HTTP is only
supported by the server's development mode for loopback origins. On a head unit,
`localhost` refers to the head unit itself, not the machine running the server.
Only outbound connections are needed; do not expose ADB or an inbound vehicle API.

## Authorization and credentials

Every authenticated request uses this header, including the WebSocket upgrade:

```http
Authorization: Bearer <credential-for-this-operation>
```

Use the literal `Bearer ` prefix. Never put authorization credentials in URL
parameters, WebSocket subprotocols, telemetry or logs. `/v1/ws/car` rejects all
query parameters, even when a valid header is supplied.

| Credential | Obtained by | Used for | Lifetime and storage |
| --- | --- | --- | --- |
| `qr_secret` | Head unit, from pairing creation | Phone's pairing claim body | One-time pairing material; display only in the pairing QR/link |
| `car_secret` | Head unit, from pairing creation | Pairing status, confirmation and cancellation bearer header | Until pairing expires or is consumed/cancelled; keep private on the head unit |
| `device_credential` | Head unit, from successful physical confirmation | Car WebSocket upgrade and device rotation bearer header | Opaque long-lived credential; no scheduled expiry in current v1, valid until revoked/rotated |
| Owner access token | Phone/web client, from owner login | Claiming, vehicle reads, commands, sharing settings and unpairing | 900 seconds; not a car credential |
| Owner refresh token | Phone/web client, from owner login/refresh | `/v1/auth/refresh` request body | 30 days from session creation; rotates on use; not a car credential |

The head unit does not need the owner's email/password or the server signing
secret. It must not call owner login/refresh to obtain vehicle access. The device
credential is not a JWT and cannot be refreshed with `/v1/auth/refresh`.

Device authorization is scoped to the vehicle assigned at pairing. State and
results are attributed to that authenticated vehicle; do not include a separate
`vehicle_id` in their payloads. An owner token cannot authenticate as a car, and a
car credential cannot list vehicles, read owner REST snapshots, submit owner
commands, change sharing policy or delete a pairing through the owner API.

Persist the server origin, returned `vehicle_id` and device credential as one
association. Keep the credential in app-private encrypted storage, with the
encryption key protected by the [Android Keystore system](https://developer.android.com/privacy-and-security/keystore)
where supported. Keystore protects cryptographic keys; do not assume an arbitrary
bearer string is itself a Keystore key. Exclude credentials from backups, exports,
crash reports and HTTP/WebSocket logging. Do not copy them between installations
or reuse them for another server.

## Pairing with physical confirmation

The operator creates the owner account using `dicar-admin create-owner` as
documented in self-hosting. The owner signs into the phone/web client. Public
registration is disabled in this implementation.

```mermaid
sequenceDiagram
    participant Car as Head unit
    participant Server
    participant Phone as Owner phone/web app
    Car->>Server: POST /v1/pairings (no authentication)
    Server-->>Car: pairing_id, qr_secret, car_secret, expires_at, qr_uri
    Car-->>Phone: Display qr_uri as QR/link
    Phone->>Server: Claim with owner bearer and qr_secret
    Car->>Server: Poll status with car_secret bearer
    Server-->>Car: claimed and masked owner identity
    Note over Car: User physically approves on head unit
    Car->>Server: Confirm with car_secret bearer
    Server-->>Car: vehicle_id and device_credential (once)
    Car->>Server: WSS /v1/ws/car with device_credential bearer
```

### 1. Create a pairing session

```http
POST /v1/pairings HTTP/1.1
Host: dicar.example.org
Content-Length: 0
```

Expect `201 Created`:

```json
{
  "pairing_id": "d834b9f7-cba5-4b69-a526-e652619c5f15",
  "qr_secret": "<one-time-qr-secret>",
  "car_secret": "<private-car-pairing-secret>",
  "expires_at": "2026-12-07T12:02:00Z",
  "qr_uri": "dicar://pair?server=https%3A%2F%2Fdicar.example.org&pairing_id=d834b9f7-cba5-4b69-a526-e652619c5f15&qr_secret=<one-time-qr-secret>"
}
```

Display the returned `qr_uri` rather than reconstructing it. Only the server
origin, pairing ID and QR secret belong in that link. Never display `car_secret`
or a permanent device credential. The lifetime defaults to 120 seconds and can
be shortened by the operator; use the returned `expires_at` for the countdown.

### 2. Wait for a phone claim

The authenticated phone submits:

```http
POST /v1/pairings/d834b9f7-cba5-4b69-a526-e652619c5f15/claim HTTP/1.1
Host: dicar.example.org
Authorization: Bearer <owner-access-token>
Content-Type: application/json

{"qr_secret":"<one-time-qr-secret>"}
```

The head unit polls approximately every two seconds, stopping at expiry:

```http
GET /v1/pairings/d834b9f7-cba5-4b69-a526-e652619c5f15 HTTP/1.1
Host: dicar.example.org
Authorization: Bearer <private-car-pairing-secret>
```

An unclaimed session returns `200 OK`, `state: "pending"` and
`claiming_identity: null`. After a successful claim it returns:

```json
{
  "state": "claimed",
  "claiming_identity": "o***@example.org",
  "expires_at": "2026-12-07T12:02:00Z"
}
```

Show the masked identity and server hostname on the head unit. Require an actual
local Approve action; a phone claim alone must never trigger confirmation. The
server cannot verify that a physical tap happened, so enforcing that step is the
head-unit app's responsibility.

### 3. Approve or cancel

After the physical approval:

```http
POST /v1/pairings/d834b9f7-cba5-4b69-a526-e652619c5f15/confirm HTTP/1.1
Host: dicar.example.org
Authorization: Bearer <private-car-pairing-secret>
Content-Type: application/json

{"display_name":"My BYD"}
```

`display_name` is 1–80 characters; sending `{}` uses `My vehicle`. Expect
`201 Created`:

```json
{
  "vehicle_id": "a2a94d90-06fa-43c3-acaa-30b17a317162",
  "device_credential": "<new-device-credential>"
}
```

Securely persist the association before opening the car socket. Discard both
pairing secrets and hide the QR after success. The phone discovers the vehicle
through its owner-authenticated `GET /v1/vehicles` polling.

If the user rejects the claim or exits pairing, call
`POST /v1/pairings/{pairing_id}/cancel` with the `car_secret` bearer and no body.
Success is `200 OK` with `{"state":"cancelled"}`. Stop polling and remove the
QR. If the network is unavailable, stop locally and let the session expire.

A session can be claimed and confirmed only once. Expired, cancelled or consumed
sessions return `409` (`pairing_unavailable`), rather than a reusable status.
Start a fresh session only after user action.

**Lost confirmation response:** confirmation is not an idempotent credential
retrieval operation. If the server consumed the session but the credential was
lost in transit or could not be saved, it cannot be fetched again. Start a new
physical pairing; the owner should remove any orphan vehicle record from the
earlier confirmation. Do not automatically retry confirmation expecting the same
credential.

## Car WebSocket session

Open exactly one connection, supplying the device credential in the upgrade
request's `Authorization` header. Use a native WebSocket client capable of setting
that header. The server identifies the vehicle from the credential; no vehicle
ID, additional login message or URL token is required.

The first successful car connection is ready to receive JSON immediately. There
is no welcome message, application-level authentication acknowledgment, state
acknowledgment or result acknowledgment to wait for. A newer connection for the
same vehicle replaces the older connection and closes it with code `4001`.
Maintain one connector instance so two reconnect loops cannot evict each other.

On each connection, send current capabilities and a newly observed state snapshot.
Capabilities are connection-local and reset to no actions/remote controls disabled
on reconnect. Cached server state from the previous connection cannot authorize
commands until a new snapshot arrives. Read-only telemetry works without climate
capabilities.

### Message envelope and timing

Client-to-server text frames have these top-level fields:

```json
{
  "version": 1,
  "type": "heartbeat",
  "message_id": "2c464e1e-5cda-4a91-8c5e-418ef658b55d",
  "timestamp": "2026-12-07T12:00:00Z",
  "payload": {}
}
```

Use a new UUID for each new message and timezone-aware UTC RFC 3339 timestamps.
Across all messages on one connection, timestamps must be nondecreasing and
within 60 seconds of the server clock. Stamp messages in the serialized send
path so concurrent telemetry, heartbeat and result writers cannot reorder their
timestamps. Correct an inaccurate device clock rather than fabricating fresh
observations.

| Limit or cadence | Current v1 behavior |
| --- | --- |
| Application heartbeat | Send `heartbeat` with an empty object at least every 20 seconds |
| Telemetry | Approximately every 10 seconds, plus throttled significant changes |
| Offline threshold | Server considers the car offline after 60 seconds without received messages |
| Snapshot freshness | At most 30 seconds; operator may shorten it |
| Text message size | At most 32,768 UTF-8 bytes |
| JSON nesting | At most eight levels from the top-level value |
| Incoming rate | At most 300 messages/minute/socket, including heartbeats |
| Server outbound send deadline | Five seconds, including waiting for another send |

JSON heartbeats are distinct from WebSocket protocol ping/pong frames. Protocol
ping/pong alone does not update the server's application-level last-seen time.
The server may send a JSON heartbeat after about 20 seconds without an incoming
message. It does not send periodic JSON acknowledgments while telemetry keeps
arriving, so inbound JSON silence alone is not evidence that the socket died.
Keep the application heartbeat schedule and use the networking library's
transport liveness handling. Never treat a server heartbeat as a command.

The allowed car-to-server message types are `heartbeat`, `vehicle.capabilities`,
`vehicle.state` and `command.result`. Sending `vehicle.subscribe` from a car is
forbidden. The server-to-car types are `heartbeat` and `command.execute`, with
the same envelope fields.

## Telemetry and sharing

Serialize an allowlisted snapshot from the existing vehicle repository. Send a
complete replacement snapshot, not a patch: omitted ordinary measurements become
`null` on the server. Do not buffer historical uploads while offline; publish the
current snapshot after reconnection.

```json
{
  "version": 1,
  "type": "vehicle.state",
  "message_id": "da455dd8-b7a7-4ab7-9072-4f7bc2996650",
  "timestamp": "2026-12-07T12:00:00Z",
  "payload": {
    "observed_at": "2026-12-07T11:59:59Z",
    "source": "byd_auto",
    "quality": {
      "soc_percent": "measured",
      "battery_power_kw": "derived",
      "speed_kmh": "measured",
      "gear": "measured"
    },
    "soc_percent": 68.0,
    "electric_range_km": 290.0,
    "charging_status": "charging",
    "charge_connector_connected": true,
    "battery_current_a": -12.0,
    "battery_power_kw": -4.8,
    "speed_kmh": 0.0,
    "gear": "P",
    "inside_temp_c": 21.5,
    "climate_on": false,
    "driver_target_c": 22.0
  }
}
```

Use the catalog's canonical names and enums. Battery current and battery power
are negative for charging and positive for discharge. Connector presence does
not itself establish charging. Unavailable readings are `null`; do not substitute
zero, `false` or a cached value represented as newly measured. Numeric fields
must be JSON numbers, booleans must be booleans, and measurements must be finite.

`source` is `byd_auto`, `di_plus` or `mock`; `quality` is a map of allowlisted
observation names to `measured`, `derived` or `unknown`. A quality map does not
contain per-field timestamps. Track each observation's age locally, especially
gear and speed, and send those readings as `null` when freshness is unknown or
lost. The recent snapshot timestamp must not make old safety readings look fresh.

`observed_at` must not move backward relative to the stored snapshot and must not
be more than five seconds ahead of server time. Old observations may be accepted
but are stale. A complete snapshot is the latest set of available observations,
not evidence that every included value was measured at the same instant.

Obtain explicit consent before enabling remote sharing. Disclose that the
selected server operator can see decrypted telemetry and retains the latest
snapshot. Keep VIN, unique hardware identifiers and raw source exception text
out of the payload.
Unknown JSON fields are rejected, rather than silently discarded.

Add two separate defaults-off settings for
[GPS and hardware sharing](protocol-v1.md#optional-gps-and-hardware-sharing).
Include each object only with local consent and its advertised server capability.
GPS additionally requires Android location permission. Keep the actual fix or
sample time when a later snapshot repeats an observation. When consent or
permission is withdrawn, discard queued observations for the affected category
and send a replacement without it promptly or when the connection resumes.
For servers advertising `gps_history`, disclose the owner's option to record a
GPS archive. Omission disables and clears that archive. Use `null` to indicate
that sharing is enabled and no fix is available.

Omit `altitude_m`, `trip_distance_km`, `trip_electric_kwh_per_100km` and
`trip_fuel_l_per_100km`, including their quality entries, unless separately opted
in on the head unit. The owner must also enable the server's
`extended_sharing_enabled` setting through an owner client; the server defaults
to stripping these fields. There is no device-authenticated endpoint to read or
change that owner setting. Local consent and server consent are independent.

## Optional climate commands

Send a capability declaration on every connection and whenever supported actions
or the local remote-control setting changes:

```json
{
  "version": 1,
  "type": "vehicle.capabilities",
  "message_id": "e2ba80c5-ec9b-4505-bc42-e039e7b9ba25",
  "timestamp": "2026-12-07T12:00:00Z",
  "payload": {
    "actions": ["climate.power", "climate.auto", "climate.temperature"],
    "temperature_min_c": 16.0,
    "temperature_max_c": 30.0,
    "temperature_step_c": 0.5,
    "remote_enabled": true
  }
}
```

These temperature limits are examples, not defaults for a BYD model. Advertise
only source/firmware functionality the app can actually execute. For temperature,
the minimum and maximum must be in 0–50 °C, the maximum must not be below the
minimum, and the step must be positive. Accept only the grid anchored at the
minimum: with the example above, 22.5 °C is valid and 22.25 °C is not.

For read-only operation, use `{"actions":[],"remote_enabled":false}` as the
capability payload. Changing `remote_enabled` to false must also immediately
disable local execution; do not wait for the server to process the declaration.

| Action | Exact parameters | Upstream command described by the catalog |
| --- | --- | --- |
| `climate.power` | `{"enabled":true}` or `{"enabled":false}` | `AcPower` |
| `climate.auto` | `{"enabled":true}` or `{"enabled":false}` | `AcAuto` |
| `climate.temperature` | `{"zone":"driver","celsius":22.5}`; zone may also be `passenger` | `AcTemperature` |

The current capability schema has one temperature range/step and no per-zone
support flag. The local adapter must reject a zone it cannot operate. Fan, wind,
cycle, seats, windows, sunroof, defrost, locks, ignition, Quick actions and arbitrary
SDK/shell calls are outside the v1 remote allowlist.

The server sends a command after an authorized owner request:

```json
{
  "version": 1,
  "type": "command.execute",
  "message_id": "6b880802-7663-43be-9141-886b07322d19",
  "timestamp": "2026-12-07T12:00:02Z",
  "payload": {
    "command_id": "6616cf2d-b748-44f3-b3c1-bc612147fe8d",
    "action": "climate.temperature",
    "parameters": {"zone":"driver","celsius":22.5},
    "expires_at": "2026-12-07T12:00:12Z"
  }
}
```

The default command TTL is ten seconds and can be shortened by the operator.
Check the supplied `expires_at`, not an assumed ten seconds from receipt. The
server allows one pending command per vehicle and at most six new commands per
minute, configurable downward. It does not queue commands for an offline car or
replay them on reconnect.

### Local execution and results

Before each dispatch, on the serialized vehicle-command path:

1. Validate the server envelope, exact action and parameter types, and expiry.
2. Deduplicate using `(server origin, vehicle_id, command_id)`. Persist enough
   execution state before dispatch to avoid repeating an uncertain operation
   after a connector crash. A duplicate message ID is not a substitute for this.
3. Check current local consent, action/zone support, temperature bounds and step.
4. Require fresh local measured gear `P` and speed below 1 km/h. Unknown, stale,
   derived or mock safety readings cannot authorize physical controls. The
   protocol does not specify a local per-field age limit; define and validate a
   conservative bound in the adapter. The server's 30-second snapshot limit does
   not establish safe local reading freshness.
5. Recheck safety and expiry immediately before invoking the vehicle repository.
   Do not execute cached commands after disconnect/reconnect.
6. Correlate actual dispatch and physical source readback with `command_id`, then
   send a final result promptly while the command is still live.

The server checks ownership, capabilities and its cached telemetry, but those
checks do not replace the local checks. A successful socket write, repository
method call or optimistic UI/repository state update is not physical readback.
If the integration cannot correlate independent readback, return
`sent_unconfirmed`, never `confirmed`.

```json
{
  "version": 1,
  "type": "command.result",
  "message_id": "f3fa4700-1f93-4db4-b4b2-bd0546191a3e",
  "timestamp": "2026-12-07T12:00:05Z",
  "payload": {
    "command_id": "6616cf2d-b748-44f3-b3c1-bc612147fe8d",
    "status": "sent_unconfirmed",
    "detail_code": "readback_timeout"
  }
}
```

| Final status | Head-unit meaning |
| --- | --- |
| `confirmed` | Actual source readback confirmed the requested action |
| `sent_unconfirmed` | Dispatched, but physical execution could not be confirmed |
| `rejected` | Local policy or safety prevented dispatch |
| `unsupported` | The action, zone or operation is not supported locally |
| `failed` | Execution failed; do not automatically actuate again |
| `expired` | Deadline passed before execution |

`detail_code` is `null` or one of `moving`, `stale`, `disabled`, `unsupported`,
`readback_timeout`, `execution_error`. Do not send free-form errors or stack
traces. `accepted` and `delivered` are server-side intermediate states; they are
not accepted as car result statuses. Use a new envelope `message_id` and echo the
original `command_id` in a result.

Only results for commands assigned to this authenticated vehicle are accepted.
A result received after expiry becomes `expired` on the server even if the car
reports `confirmed`. Already-final records are not overwritten. If the connection
is lost after dispatch, do not repeat physical execution to repair an unknown
outcome; preserve the deduplication record and let the owner see the server's
result or expiry. Server restart fails outstanding commands and does not replay
them.

## Rotation, revocation and disabling access

Device credentials do not expire on the owner's 15-minute access-token schedule.
To rotate a valid credential, stop new local command dispatch, suspend the
reconnect loop and issue this request once with the current device credential:

```http
POST /v1/device/rotate HTTP/1.1
Host: dicar.example.org
Authorization: Bearer <current-device-credential>
Content-Length: 0
```

Success is `200 OK`:

```json
{"device_credential":"<replacement-device-credential>"}
```

The server revokes the old credential immediately and disconnects the car socket.
Atomically replace the locally stored credential, then reconnect and send new
capabilities and telemetry. There is no overlap/grace period or lost-response
recovery endpoint. If the replacement response or local save is lost, the old
credential may already be invalid; require physical re-pairing rather than
automatically retrying rotation. A `401` on rotation means that credential cannot
be used for the operation.

The owner revokes the vehicle using `DELETE /v1/vehicles/{vehicle_id}` with their
owner bearer. Success is `204 No Content`: device credentials are revoked, the
active socket is disconnected and the cached snapshot is deleted. There is no
device-authenticated unpair endpoint in current v1. Deleting the local credential
alone does not revoke a copied credential on the server. Phone logout alone does
not unpair the car either.

Locally disabling all remote access must stop telemetry, command execution,
heartbeats and reconnect jobs, and close the socket. Disabling only remote
climate may leave explicitly consented read-only telemetry running while
advertising `remote_enabled:false`. Require an explicit server/credential change
flow when the vehicle changes owners or servers; do not carry the old credential
into a new pairing or server association. New pairing does not automatically
revoke an earlier vehicle record or credential; the previous owner must revoke
the old association separately.

## Failures and reconnect policy

REST errors use a machine-readable envelope:

```json
{"error":{"code":"invalid_pairing_secret"}}
```

| Response | Meaning and head-unit action |
| --- | --- |
| `401 invalid_pairing_secret` | Wrong or unknown pairing ID/car secret; stop that polling session |
| `401 invalid_credentials` / `credential_revoked` on device rotation | Device credential is unusable; do not substitute owner tokens |
| `409 pairing_unavailable` | Session expired, consumed, cancelled or in the wrong state; require a new pairing flow |
| `422 invalid_request` | Invalid request shape/value; fix serialization rather than retrying unchanged data |
| `429 rate_limited` | Back off; honor `Retry-After` when supplied |
| `429 too_many_active_pairings` / `rate_limit_capacity` | Server capacity/abuse limit; back off and show an actionable error |
| `503 service_unavailable` | Temporary server failure; retry safe operations with backoff |

Do not blindly retry credential-issuing confirmation or rotation after a timeout
or server error: the transaction may already have committed. For discovery and
pairing status polling, a bounded retry does not issue another credential.

Current per-source REST limits are five pairing creations/minute, 120 combined
pairing status/confirm/cancel operations/minute, and ten device rotations/minute.
WebSocket handshake attempts are limited to 30/minute per source; separate global
limits also apply. Reverse proxies may make multiple cars share one source
address, so these are ceilings rather than guaranteed per-device allowances.

After a WebSocket upgrade, code `4001` can mean connection replacement, rotation
or unpairing; it does not uniquely identify revocation. Code `1008` is a generic
application failure and can include invalid authentication, schema, timestamps,
rate limits or database errors. A rejection before upgrade may surface as an HTTP
handshake failure instead of a WebSocket close frame. Do not expect a JSON error
body over a closed socket or erase credentials solely because of one close code.

Use bounded exponential reconnect backoff with jitter, starting around one second
and capping around 60 seconds. Stop competing connector instances before
reconnecting. Persistent handshake rejection or `1008` requires checking the
credential, clock and serializer; show a stable error instead of reconnecting in
a tight loop. Never automatically pair or approve a new account during recovery.

After normal network loss or server restart, retain the valid association and
send fresh capabilities and telemetry on reconnect. Keep local vehicle controls
working while the server is unreachable. The server cannot wake a suspended or
powered-down head unit.

## Android implementation boundaries and verification

Implement the connector alongside the existing vehicle repository/monitoring
lifecycle. Network work and readback waits must not block the UI thread. Use one
serialized outbound writer, coalesce replaceable telemetry, and retain command
results rather than dropping them behind a telemetry backlog. Cancel callbacks,
timers and reconnect work when their owning lifecycle stops.

Reuse the app's established Android execution model. Foreground-service behavior
depends on the app's target SDK and OS version; inspect both before implementing
startup/background behavior. Follow Android's [foreground-service start restrictions](https://developer.android.com/develop/background-work/services/fgs/restrictions-bg-start)
rather than assuming a permanent background socket is always allowed.

Before enabling remote controls on a real vehicle, verify these cases with the
server and a simulated vehicle adapter:

- Pairing cannot complete without a local approval; wrong secrets, second claims,
  repeated confirmations and expired sessions are rejected.
- The saved device credential reconnects after app/server restart; owner tokens
  cannot connect as a car and car credentials cannot use owner-only routes.
- Missing readings stay null; old gear/speed never inherit snapshot freshness.
- Reconnect sends new capabilities/state and does not execute old commands.
- Moving, non-P, unknown or stale local safety readings reject every command,
  including when the server's cached state looked safe.
- Duplicate `command_id` values, including after a connector restart, do not
  actuate twice. Expired commands are never dispatched.
- A dispatch without independent readback produces `sent_unconfirmed`; actual
  readback may produce `confirmed`; a late result becomes expired on the server.
- Disabled controls reject commands locally before the next capability upload.
- Rotation invalidates the old credential, unpairing rejects subsequent access,
  and lost credential-issuance responses require explicit recovery.
- Sharing opt-outs remove restricted fields and their quality entries before
  serialization; credentials and pairing material never enter logs.

Relevant existing server tests are in
[`tests/security/test_security.py`](../server/tests/security/test_security.py),
[`tests/integration/test_commands.py`](../server/tests/integration/test_commands.py),
[`tests/integration/test_operations.py`](../server/tests/integration/test_operations.py),
and [`tests/contract/test_catalog.py`](../server/tests/contract/test_catalog.py).
They validate server behavior; they do not prove Android lifecycle behavior,
vehicle compatibility or physical execution. Validate those separately on the
target head unit while safely parked.
