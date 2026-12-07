# Self-hosting

Prerequisites: Docker Compose v2, a DNS hostname pointing to this machine, inbound TCP 80/443 (and optional UDP 443). No central account or email provider is needed. The head unit must be awake and online; the server cannot wake it.

```bash
cp deploy/.env.example deploy/.env
openssl rand -hex 32
# Put that random value in DICAR_SECRET_KEY; set hostname and HTTPS public URL.
docker compose -f deploy/docker-compose.yml up -d --build
docker compose -f deploy/docker-compose.yml exec api dicar-admin create-owner
```

One-shot `migrate` completes before API starts; do not run migrations independently in API workers. Caddy waits for the API readiness probe to pass before starting. Only Caddy exposes public ports. API and database use an internal network. SQLite is stored at `/data/dicar.db` on the persistent `data` volume. Caddy certificate storage is persistent. API runs as UID 10001 with a read-only root filesystem, a temporary `/tmp`, and no Linux capabilities. Public registration, password reset endpoints and invitations are disabled. Bootstrap/recovery use interactive CLI; passwords never appear in command arguments.

Health: public `/healthz` is liveness only. Inside the network, `/readyz` checks every mapped table and column with a five-second deadline; `/metrics` exposes aggregate Prometheus metrics. Both require the persistent signing secret as operator bearer, and Caddy blocks both paths. The Docker health check calls `/readyz` without putting credentials in process arguments or output. Inspect health with `docker compose -f deploy/docker-compose.yml ps`. Do not share that operator secret with clients. Scrape internally using protected Prometheus configuration. Never put bearer values on command lines retained in shell history.

## Web app

Open the configured HTTPS server origin to use the included web app. Sign in with the bootstrapped owner account, then paste or scan the pairing link displayed on the head unit. Physical approval on the head unit is still required. QR camera scanning depends on browser support; pasting the link remains available.

Use the browser's install or Add to Home Screen option for the PWA. Only public interface assets are cached offline; authenticated API responses and vehicle data are excluded. Controls remain unavailable while disconnected or when vehicle telemetry is stale. The demo uses clearly identified sample data and never sends vehicle commands. The web app uses same-origin REST polling, so it works without browser WebSocket bearer-header support.

## Local development

```bash
# Still populate a random DICAR_SECRET_KEY in deploy/.env.
docker compose -f deploy/docker-compose.yml -f deploy/compose.dev.yml up -d --build
```

API binds only `127.0.0.1:8000`, development discovery advertises `http://localhost:8000`, docs are enabled. `DICAR_DEV_PORT` overrides both the host port and advertised development origin. Production always requires HTTPS. Physical clients need a reachable HTTPS installation and a trusted CA; do not disable TLS validation. Linux/WSL development should use a Linux interpreter, not a Windows virtualenv.

For local package development, use Python 3.12+ and your IDE's configured environment, install `server/requirements.lock` then `server` editable with no dependency resolution, run `alembic upgrade head` from `server/`, and start `uvicorn dicar_server.main:create_app --factory --no-access-log`. Export the required DICAR variables first. Quality checks: `ruff check src tests`, `mypy src`, `pytest -q`, `alembic check`. requirements-dev.lock includes development checks; the runtime image uses the smaller requirements.lock.

## PostgreSQL and deployment upgrades

For PostgreSQL set a random POSTGRES_PASSWORD and change DICAR_DATABASE_URL to `postgresql+asyncpg://dicar:URL_ENCODED_PASSWORD@postgres/dicar`. Include the PostgreSQL override so migrations wait for database readiness:

```bash
docker compose -f deploy/docker-compose.yml -f deploy/compose.postgres.yml --profile postgres up -d --build
```

Keep exactly one API worker/replica with either database. Redis routing and verified public registration are intentionally rejected at startup until implemented. Login/pairing/socket rate counters are bounded process-local counters, so use an additional trusted edge limiter for large public deployments. The API ignores forwarded client IP headers by default; Caddy appears as the source for conservative network limits. Do not blindly trust Internet-supplied forwarded headers.

Use the same Compose files and `--profile postgres` for subsequent PostgreSQL operations. The health dependency follows Docker's [startup-order guidance](https://docs.docker.com/compose/how-tos/startup-order/).

Back up before every upgrade. Stop API, build the new image, run migrations once, then recreate API. Never use multiple concurrent migration jobs. Existing Compose deployments must explicitly rerun the migration service on each upgrade:

```bash
docker compose -f deploy/docker-compose.yml stop api
docker compose -f deploy/docker-compose.yml build
docker compose -f deploy/docker-compose.yml run --rm migrate
docker compose -f deploy/docker-compose.yml up -d api caddy
```

Server restart fails outstanding commands and never replays them. Car/phone reconnect with fresh capabilities and telemetry. Keep lockfiles and migration revisions under version control. API access logs are disabled; structured logs contain random request IDs/statuses and event codes only. Docker logs rotate at 10 MB with three files.

## Backups and restore

For a consistent SQLite backup, stop API and copy the database and any journal/WAL files together from the data volume using a temporary container, or use SQLite's online backup API from an operator maintenance tool. Encrypt backups and protect the signing secret separately. To restore, stop API/migrations, replace the data volume's database files from a consistent backup, restore ownership to UID 10001, run compatible migrations once, then start API. Test restore on a separate deployment. Do not copy a live SQLite main database without its WAL.

PostgreSQL: use `pg_dump -Fc` with protected credentials and encrypted storage; restore into an empty database using `pg_restore`, then migrate once. Database backups contain account PII, credential hashes, latest state and command metadata. Never commit them. Do not use `docker compose down -v`: it permanently deletes database and certificate volumes.

## Recovery, privacy and rotation

`docker compose -f deploy/docker-compose.yml exec api dicar-admin reset-password` resets a password and revokes phone sessions. Signing-secret rotation requires updating deploy/.env and restarting API; all access tokens become invalid. Database-hashed refresh credentials remain valid; revoke sessions/reset passwords too when responding to compromise. Device rotation is `POST /v1/device/rotate`; unpair immediately revokes device access and removes its snapshot. Lost device credentials require physical re-pairing.

Operators can run `dicar-admin export-owner` or `delete-owner` for data requests. Export returns identity, vehicle records and latest snapshots; command/audit metadata is operational and not currently included. Deletion permanently removes the account, sessions, vehicles, state, commands and related audit records after an interactive confirmation. Restart API after operator deletion to immediately close sockets; credentials are otherwise rechecked within 20 seconds.

Only the latest state snapshot is retained. Pairings are removed within 24 hours after expiry; commands and audit events after 30 days, with five-second cleanup cadence. Revoked device/session records remain until account deletion to preserve revocation evidence. No VIN, GPS or continuous telemetry history is accepted. Operators can see decrypted telemetry and are responsible for access controls, backups and their jurisdiction's privacy obligations. Android integration must disclose uploads and enforce local physical command safety; real-vehicle validation is outside this backend repository.

## Vehicle catalog update

The catalog update adds one migration (`3c215b0ea912`) for owner-controlled extended sharing. Run `alembic upgrade head` once before starting the upgraded API, or follow the Compose upgrade sequence above. All existing vehicles default to excluding the four restricted trip/altitude fields. Existing snapshot and temperature-command names are normalized on read; no manual JSON backfill is required. Updated clients should send the catalog names and provenance, and advertise the supported temperature step before using temperature controls. See [protocol compatibility and consent](protocol-v1.md#upgrade-compatibility).
