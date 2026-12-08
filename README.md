# DiCar server

Python 3.12+ FastAPI backend for independently hosted DiCar clients. Charging telemetry is the primary read-only flow: battery percentage, estimated range, charging and connector status, with explicit freshness and connection metadata.

The companion Android app for BYD DiLink head units is [DiCar (`dicar2`)](https://github.com/IlyaKochetov/dicar2).

See [self-hosting](docs/self-hosting.md), [head-unit integration and authorization](docs/head-unit-integration.md), [protocol v1](docs/protocol-v1.md), and the [source specification](docs/server-specification.md).

The same container serves the mobile-friendly web app at `/`: owner sign-in, pairing, vehicle and charging status, guarded climate controls, and a clearly marked demo. The installable PWA caches only its public interface for offline use; live data and controls require a connection. No separate frontend build or hosting service is needed.

Implemented: owner bootstrap/login, rotating refresh tokens, physical-confirmation pairing, scoped car credentials, credential rotation/unpair, charging/state REST and WSS relay, guarded climate commands, audit retention, migrations, operator metrics, Docker/Caddy and CI. Authentication and pairing responses have typed OpenAPI contracts; development enables the interactive API documentation.

Deploy with `deploy/docker-compose.yml` after configuring `deploy/.env` from the supplied example. The migration job runs before API startup, the container readiness probe checks the mapped database schema, and Caddy waits for a healthy API. PostgreSQL deployments also use `deploy/compose.postgres.yml` and the `postgres` profile. The API image runs as a non-root user; Compose restricts filesystem writes to persistent data and temporary files.

Validation includes Python contract, integration, security and operator CLI tests, plus JavaScript session and vehicle-model tests. CI builds the image, checks packaged PWA assets and exercises actual HTTP/WebSocket pairing, telemetry, commands and credential revocation on disposable SQLite and PostgreSQL stacks. `server/tests/container_smoke.py` is only for disposable test databases: it creates a test owner.

Constraints: exactly one API process; public registration/invitations are disabled. The head-unit app must implement and validate vehicle integration, local physical safety checks and the independent [GPS and hardware sharing opt-ins](docs/protocol-v1.md#optional-gps-and-hardware-sharing). The server retains the latest snapshot and offers a separate [opt-in GPS archive](docs/protocol-v1.md#gps-history).

## Mobile web app

Open `/` on your DiCar server for the responsive web client, or `/?demo=1` for an
interactive preview with sample data. The interface includes charging and range,
vehicle observations, driver climate controls, account sign-in, and pairing with
physical confirmation on the head unit. It is served by FastAPI with no frontend
build step, CDN, or additional runtime dependency.

Install from Settings or your browser's **Add to Home Screen / Install app** menu.
See [mobile client details](docs/mobile-client.md) for pairing, browser support,
offline behavior, and development checks.

### Screenshots

The web app in demo mode with sample vehicle data.

![DiCar overview showing battery level, electric range, charging status, and trends](docs/screenshots/overview.webp)

![DiCar telemetry showing charging details, powertrain, climate controls, and tire readings](docs/screenshots/telemetry.webp)
