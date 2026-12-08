# DiCar mobile web client

The FastAPI server serves DiCar at `/`. `/?demo=1` opens a clearly labeled,
interactive preview; demo controls modify sample data in memory and send no
vehicle commands. No separate frontend build or hosting service is required.
Assets ship inside the Python package and the existing Docker image.

## Connect your phone

1. Open your server's HTTPS origin in a current mobile browser.
2. Sign in with an owner account created using `dicar-admin create-owner`.
3. Choose **Pair a head unit**, then open pairing on the head unit.
4. Scan its QR code with the camera, upload a QR screenshot, paste a QR image,
   or paste its complete `dicar://pair?...` link. The server origin must match this web app.
5. Physically confirm pairing in the car. The vehicle appears automatically.

Pairing links expire after two minutes. Camera frames and uploaded/pasted images
use the locally bundled [jsQR 1.4.0 decoder](https://github.com/cozmo/jsQR), without
requiring the browser’s native `BarcodeDetector`. QR images are decoded locally
and are not uploaded or cached. Images up to 12 MB are accepted; use PNG, JPEG,
or WebP when the browser cannot open another format. The Paste image button uses
the Clipboard API; direct image paste and file upload remain available when
clipboard permission is denied or that API is unavailable. Camera access requires
HTTPS (or localhost), a camera, and permission. Camera access stops after a code
is read, on Stop camera, when the pairing dialog closes, or when the page is hidden. The web
client never receives the car's device credential or confirms pairing remotely.
A compatible head-unit client is required; this repository does not implement the
Android integration or vehicle-local safety checks.

## Dashboard and climate

- **Overview** shows battery level, electric range, charging and vehicle status.
  Trends use up to 60 distinct observations from the
  current browser session for the selected vehicle.
- **Vehicle location** on Overview opens the map when it has a GPS fix or a saved
  hot spot. Enable **Share GPS position** and grant Android location permission on
  the head unit. Coordinates, accuracy, and fix time appear beneath the map. Use
  **Copy** to copy coordinates. Older or offline fixes are labeled **Last known
  position**. The browser requests map tiles for the viewed area and draws
  precise markers locally. [OpenStreetMap tile policy](https://operations.osmfoundation.org/policies/tiles/)
- **Hot spots** uses the GPS archive to show the places with the most estimated
  stopped time during the selected period. The list sits beside the map on wide
  screens and below it on smaller screens. Select a result to center the map on
  its orange marker. Gaps in GPS reporting can undercount stops when the head
  unit sleeps.
- Under **Vehicle location → GPS history**, enable recording after the head unit
  starts sharing GPS. Choose **Start date** and **End date**, then select **Replay
  history**. Both dates are included. Use **Play** or the position slider to
  follow the saved track. The trace is drawn in the
  browser. **Open point in OpenStreetMap** sends only the selected point when
  clicked. History is kept until the archive is cleared. **Disable and delete
  history** stops recording and clears the archive.
- **Telemetry** groups driving and powertrain, battery and charging, climate, body and
  safety, and other vehicle data. Rows show field quality where it is reported.
  Optional rows appear when the head unit reports them. The current Android
  connector omits speed, gear, and body readings from its remote snapshots.
- **Manage** shows the vehicle profile, server and pairing, and lets the owner manage
  extended sharing or revoke the paired vehicle. Rotating device credentials and
  approving pairing remain head-unit actions.

Select a car, then use **Manage → Vehicle profile → Edit profile** to rename it
or set its color, make and model, and model year. The BYD picker lists Chinese
names and international aliases. Leave an optional field blank to clear it.

**Telemetry → Display** defaults to **Automatic**. Vehicles assigned a
battery-electric-only model use **EV view**, which prioritizes battery level,
range, charging, and drive power and hides RPM and fuel readings. Choose
**EV view** or **Full telemetry** to override it for that vehicle in this browser.

**Appearance** is available in Settings and on the sign-in screen. It follows
the system by default. Choose Light or Dark to save an override in this browser.

Authenticated REST polling runs every five seconds by default after each completed
refresh while the page is visible. Settings can change the interval. Returning to
the page refreshes immediately. Browser
WebSockets cannot supply this API's required Authorization handshake header, so the
web client preserves the existing protocol and uses REST. Freshness is checked
locally every second, including both observation and receipt timestamps.

Climate power, auto mode, and driver target temperature appear only as available
when advertised by the head unit. Controls require an online car, telemetry no
older than 30 seconds, measured speed and Park readings from BYD Auto or Di+, and
remote climate enabled. The server and head unit retain their own safety checks.
Temperature adjustment uses the advertised range and step. Telemetry displays the
passenger target alongside the driver target. A head unit advertising read-only
sharing shows the climate readings and access status without remote controls.

The UI never updates live climate readings optimistically. Each submission has a
UUID idempotency key and polls the command result. Confirmed, unconfirmed,
rejected, failed, and expired outcomes have distinct messages. Network failures
do not automatically retry commands, and no commands are queued offline.

## Install and offline behavior

Use **Settings → Install DiCar**, or your browser's installation menu. On iPhone or
iPad, open in Safari and select **Share → Add to Home Screen**. Availability depends
on browser/platform support. Installability requires HTTPS, or localhost for
local development. A manifest, 192/512 PNG maskable icons, Apple touch icon,
root-scoped service worker, and safe-area-aware layout are included.

The service worker caches only a fixed list of public application files. The shell
can reopen offline after one successful online load. Authentication responses,
vehicle telemetry, and command requests never enter Cache Storage. A lost
connection disables live controls; any in-memory readings are explicitly stale.
Reloading offline does not restore vehicle telemetry.

Tokens are kept in `sessionStorage` for the current browsing context, with an
in-memory fallback when storage is disabled. Access-token expiry triggers a single
shared refresh request and rotates the refresh token. Closing the browsing context
may require signing in again. Sign-out revokes the server session before clearing
local credentials; if the server is unreachable, the UI asks you to reconnect and
complete sign-out. Credentials never enter URLs or the offline cache. Static assets
and the shell use a restrictive content security policy and no external scripts,
fonts, or analytics.

The service worker does not force a running page to reload during a command. After
an update, close open DiCar windows and reopen the app to activate the new shell.
When releasing a new shell, update the versioned static mount in `web.py`, the
asset references in `web/index.html`, and the cache name and paths in `web/sw.js`.

## Run and verify

Use the existing [local development](self-hosting.md#local-development) setup, then
open `http://localhost:8000/` (or its configured port). For a real phone, use the
reachable HTTPS deployment. Rebuild the API image and run `alembic upgrade head`
once before starting the new API. For Compose, follow the
[upgrade sequence](self-hosting.md#postgresql-and-deployment-upgrades).

From `server/`, with the project virtual environment active:

```bash
PYTHONPATH=src pytest -q tests/contract/test_web.py
node --test tests/web/*.test.mjs
ruff check src tests
mypy src
```

Node 24 runs client tests using its built-in test runner; no npm dependencies are
needed. Tests exercise control eligibility, freshness boundaries, supported
temperature grids, pairing-origin validation, incomplete observations, session
restoration and rotation, and the absence of automatic command retries.

Browser validation was executed in installed Chromium 148 against a disposable
FastAPI server and simulated head unit, at 320, 360, 390, 768, and 1440 pixels.
It covered demo navigation, real login and pairing, live command dispatch,
confirmed and unconfirmed results, offline controls, offline reload, API cache
exclusion, sign-out, and JavaScript/CSP errors. Physical-device installation,
Safari, camera permissions, and actual vehicle execution were not tested.

The photo and QR correction was verified in Chromium at 390/1440 pixels using
a real QR fixture: file upload, direct image paste, the Clipboard API paste button,
a simulated camera feed with native `BarcodeDetector` absent, camera teardown,
and physical-confirmation pairing all passed. Physical phone cameras and Safari
remain untested. The bundled jsQR source is unchanged, with its Apache-2.0 license
and verified npm package integrity recorded under `web/vendor/`.
