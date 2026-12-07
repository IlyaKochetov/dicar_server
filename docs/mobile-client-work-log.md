# Mobile client work log (2026-12-07)

## Implementation actions and reasons

1. Read UB Mode and the Sites local-development guidance. Inspected the repository,
   Python dependencies, API models/routes, WebSocket authentication, deployment,
   tests, and working-tree status before changing code. Preserved existing
   uncommitted files and deployment work.
2. Chose buildless HTML/CSS/JavaScript served by FastAPI to keep the client on the
   existing authenticated origin without adding a frontend framework, runtime
   service, external fonts, CDN, or npm dependencies. Verified browser WebSocket
   constructor and PWA installation/cache behavior against MDN documentation.
3. Added `server/tests/contract/test_web.py` before the web integration. The initial
   sandboxed pytest run stalled in the existing aiosqlite fixture; running outside
   that sandbox reached the expected missing-asset failure. Added the application
   shell, manifest, icons, and JavaScript to make those route checks pass.
4. Added `server/src/dicar_server/web.py`, mounted it in `main.create_app`, applied
   static security headers, and declared the web files as Python package data in
   `server/pyproject.toml`. Existing API paths/authentication remain intact.
5. Built `server/src/dicar_server/web/index.html`, `app.css`, `car.svg`, `icons.svg`,
   and PNG app icons. Implemented phone navigation, desktop sidebar, dashboard,
   charging, climate, vehicle readings, account settings, pairing and install
   dialogs, keyboard access, reduced motion, and safe-area spacing.
6. Added `model.js` with tested freshness/control eligibility, temperature grids,
   pairing-origin validation, and closure aggregation. Missing observations remain
   unavailable. Split complex functions after the complexity scan.
7. Added `api.js` with bearer requests, session-scoped storage, validated restored
   credentials, one shared rotating refresh, request deadlines, and no retry on
   network failures. Added tests for simultaneous refresh, invalid refresh,
   session clearing during refresh, malformed storage, and API error handling.
8. Added `app.js` for real login, vehicle selection/polling, pairing claims and
   physical confirmation discovery, progressive native QR scanning, temperature
   controls, command result polling, install prompts, offline controls, and demo
   interaction. Live state is not updated optimistically. Camera streams stop
   when hidden/closed, including pending camera permission requests.
9. Added `manifest.webmanifest` and `sw.js`. Cached only an explicit public shell
   allowlist; excluded API responses, credentials and vehicle data. Left service
   worker activation at the normal lifecycle to avoid interrupting commands.
10. Added client tests to `.github/workflows/server.yml` using Node 24. Added the
    README entry and `docs/mobile-client.md` with deployment, pairing, privacy,
    installation, supported controls, and browser limitations.
11. Ran Chromium against a disposable server, owner account, database, and
    simulated head unit; inspected phone/desktop screenshots. Kept Chromium's
    sandbox enabled. Test servers and browser processes were stopped afterward.
12. Ran lint/type checks and focused backend regressions. The first lint attempt
    could not write an existing cache; `--no-cache` passed. The first mypy command
    ran from the repository root without the server's configuration; rerunning
    from `server/` with its Pydantic plugin passed.
13. Ran crapper, dryer and mutator. Added boundary tests from meaningful mutation
    survivors and removed unnecessary optional access inside a guarded parsing
    boundary. Kept an equivalent temperature-direction mutant documented rather
    than adding a test for a direction the UI never sends.
14. Investigated two intermittent simulated head-unit disconnects using browser
    status diagnostics and disposable-server instrumentation. The UI reported
    expired results and disabled controls correctly. Subsequent full browser runs
    and 12 direct immediate-acknowledgement checks passed; no cause was confirmed
    and no speculative change to the existing relay was made.

## Executed validation

From `server/` with the project environment:

```bash
PYTHONPATH=src ../.venv-linux/bin/pytest -q -p no:cacheprovider \
  tests/contract tests/integration/test_commands.py \
  tests/integration/test_charging.py tests/security/test_security.py
../.venv-linux/bin/ruff check --no-cache src tests
../.venv-linux/bin/mypy --cache-dir /tmp/dicar-ui-mypy src
node tests/web/model.test.mjs
node tests/web/api.test.mjs
```

Results: **41 Python tests and 15 client tests passed; Ruff and mypy passed**.
The Python suite emits the existing Starlette/httpx deprecation warning.

Chromium 148 checks covered 320/360/390/768/1440 layouts with no horizontal
page overflow, demo tabs and controls, real login and physical-confirmation
pairing, command dispatch, unconfirmed/confirmed results, offline control
blocking, offline shell reload, absence of API entries in Cache Storage,
sign-out, and JavaScript/CSP errors. The last full run passed. Two earlier runs
expired/disconnected as described above; intermittent relay/simulator behavior
is unresolved, not a confirmed application fix.

Screenshots from the final run are at `/tmp/dicar-ui-320.png`,
`/tmp/dicar-ui-360.png`, `/tmp/dicar-ui-390.png`, `/tmp/dicar-ui-768.png`, and
`/tmp/dicar-ui-1440.png`. The disposable browser harness is
`/tmp/dicar-browser-check.py`; it is environment-specific and is not a new project
runtime dependency.

Quality tool results:

- crapper: maximum cyclomatic complexity **9** across the new web integration and
  client functions. Used `--no-coverage`; coverage-backed CRAP scores were not
  available and are not claimed to pass.
- dryer: no duplicate candidates at threshold **0.8** in the new web integration
  and client source.
- mutator (API): **26/26 selected mutations killed**.
- mutator (model logic): **77/78 selected mutations killed**. The remaining
  `direction > 0` → `direction >= 0` mutant is equivalent for the valid internal
  directions `-1` and `+1`. The 20 sample-fixture mutations were not selected.
  Browser event/DOM code was browser-tested, not mutation-tested.

Physical head-unit execution, Safari, native camera permissions/QR detection on
physical phones, and OS-level PWA installation were not tested. No wheel or Docker
image was built: the active project environment lacks setuptools/build/wheel,
and the system setuptools 68.1.2 is below the project's configured minimum 75.
No database migration, commit, push, deployment, or worktree removal was performed.

## Photo, branding, and QR correction (2026-12-07)

- Re-read UB Mode and inspected the active implementation and working tree.
  Preserved unrelated Apache/deployment and self-hosting edits.
- Copied the supplied blue-car PNG byte-for-byte to `web/car.png`, replaced both
  illustration references, and removed the old SVG. Used the original white
  backdrop with a responsive layout; checked screenshots to correct photo/text
  overlap and a missing space in the mobile sign-in heading.
- Removed the invented mark from all DiCar labels and the SVG sprite. Replaced
  installation monograms with the existing generic car glyph.
- Confirmed the pairing defect: the old camera button depended on native
  `BarcodeDetector`, and the textarea only accepted text. Added `web/qr.js` and
  bundled unchanged jsQR 1.4.0 with Apache license and verified SHA-512 package
  integrity. The browser decoder is self-hosted, with no runtime CDN request.
- Added explicit camera, file upload, and clipboard image controls, plus direct
  image paste. Reused the same decoder for all inputs and retained exact-server
  validation and physical confirmation. Added camera stop/error feedback and
  cleanup. QR images remain on the device.
- Added a genuine encoded QR fixture and decoder/file validation regression tests.
  Added package-data coverage for the vendor directory and bumped the public PWA
  cache to v2, including the decoder and replacement photo.
- Validation: 3 focused web contract tests and 3 QR tests passed; the changed test
  file passed Ruff and the client passed JavaScript syntax checking. Chromium
  verified 390/1440 layouts, original-photo display, plain branding, actual file
  upload, direct image paste, the Clipboard API button, no-QR feedback, simulated
  camera decoding without BarcodeDetector, camera cleanup, and physical pairing.
  There were no JavaScript/CSP errors. Physical cameras and Safari were not tested.
- UB checks: crapper ran without coverage-backed CRAP scoring. The installed dryer
  reported “No source files to analyze” for these JavaScript files, so no duplicate
  scan pass is claimed. Focused mutation testing killed 5/6 selected QR mutations;
  the remaining `??` to `||` change is equivalent for nonempty pairing payloads
  and no-code results. DOM/image operations were verified in Chromium.
- Updated `docs/mobile-client.md`. Screenshot previews are
  `/tmp/dicar-intro-updated-390.png` and `/tmp/dicar-intro-updated-1440.png`.
  No commit, push, deployment, backend relay change, or broad test suite was run.
  Rebuild/recreate the API and close/reopen all DiCar tabs to activate the updated
  service worker assets.

## Temporary bind-mounted Apache setup (2026-12-07)

- Read UB Mode and inspected the Dockerfile, base/Apache/development Compose
  files, source imports, and PWA worker before editing.
- Added a read-only `server/src:/app/src` mount and `PYTHONPATH=/app/src` to the
  Apache API override so the running application imports checkout source.
  Preserved the persistent data mount, loopback port, and container security.
- Added `deploy/sw-live.js` as a read-only replacement for this setup's worker.
  It immediately activates, deletes only `dicar-shell-*` caches, claims pages,
  and has no fetch handler. The normal packaged offline worker is unchanged.
- Documented applying the override, refreshing after the worker update, Python
  restarts, and rebuild/migration requirements for dependency/schema changes.
- Verified the merged configuration with Docker Compose 5.5.1 and asserted mount
  paths, read-only flags, persistent data, loopback binding, source imports, and
  existing security settings. A Node VM lifecycle check confirmed immediate
  activation, scoped cache cleanup, and absence of fetch interception; JavaScript
  syntax passed. No broad application tests or container recreation were run.
- UB tools: crapper found no named functions to score; the installed dryer does
  not analyze this JavaScript file; mutator found zero mutation sites. No quality
  pass beyond the executed configuration and lifecycle checks is claimed.

## Manual refresh feedback (2026-12-07)

- Reproduced the reported no-op appearance in Chrome: the Refresh button sent
  both vehicle GET requests successfully (200), but gave no completion feedback
  when the server returned the same observation.
- Added manual-only progress, an accessible busy state and rotating icon, plus
  completion messages distinguishing new and unchanged snapshots. Request errors
  now also appear in the manual refresh notification. Background polling stays silent.
- Incremented the packaged shell cache to v3 for the changed JavaScript and CSS.
- A focused Node VM check executed the refresh handler and request flow for new
  and unchanged snapshots, failures, and automatic polling; all passed. It fails
  against the previous source because busy feedback is absent. Syntax and diff
  checks passed. The temporary check is /tmp/dicar-refresh-check.cjs.
- Crapper ran complexity-only (no coverage-backed CRAP score). Installed dryer and
  mutator do not analyze these JavaScript files; no duplication or mutation pass
  is claimed. No broad suite was run.
- Chrome confirmed the live server still serves the previous JavaScript. Changes
  are local and require deployment; no commit, push or live deployment was done.
