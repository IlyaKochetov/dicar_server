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

## Apache alongside an existing website

Use a dedicated hostname, such as `dicar.your-domain.tld`, pointing to the same
server as your existing site. DiCar requires its own origin; hosting under a
subdirectory such as `/dicar` is not supported. These instructions assume
Debian/Ubuntu with Apache running on the Docker host and an existing trusted TLS
certificate for the DiCar hostname. Keep your existing site's virtual hosts enabled.
fa
The supplied [Apache virtual host](../deploy/apache-dicar.conf) requires Apache
2.4.47+ for [HTTP and WebSocket proxying](https://httpd.apache.org/docs/2.4/mod/mod_proxy.html#protoupgrade).
The [Compose override](../deploy/compose.apache.yml) publishes only
`127.0.0.1:8000` and puts Caddy behind an inactive profile, leaving public ports
80/443 to Apache. It preserves production settings, migrations and health checks.
Do not combine it with `compose.dev.yml` or enable the `caddy` profile.

For current development, the Apache override bind-mounts `server/src` read-only
and sets `PYTHONPATH=/app/src`. UI edits appear on browser refresh without an image
rebuild; restart `api` for Python changes. It also mounts `deploy/sw-live.js` to
disable offline shell caching and remove old DiCar shell caches. After first
applying the override, refresh once to activate this worker, then refresh again
to load current UI assets. This temporary setup requires the checkout to remain
on the Docker host. Dependencies and schema changes still use the image rebuild
and migration procedure below.

Apply the mounts to an existing container:

```bash
docker compose -f deploy/docker-compose.yml -f deploy/compose.apache.yml up -d --force-recreate --wait api
```

Prepare `deploy/.env` as above, with `DICAR_PUBLIC_URL=https://dicar.your-domain.tld`
and a random signing secret. Start the production backend:

```bash
docker compose -f deploy/docker-compose.yml -f deploy/compose.apache.yml up -d --build --wait api
docker compose -f deploy/docker-compose.yml -f deploy/compose.apache.yml exec api dicar-admin create-owner
curl --fail http://127.0.0.1:8000/healthz
```

If migrating an existing Caddy installation, stop its container first with
`docker compose -f deploy/docker-compose.yml stop caddy` to release public ports.
For PostgreSQL, also include `-f deploy/compose.postgres.yml --profile postgres`
in each Compose command. Continue using the Apache override for subsequent
operations; when following the upgrade sequence below, start `api` only in the
last command, rather than `api caddy`.

If the hostname has no certificate yet, first install the
[HTTP-only bootstrap virtual host](../deploy/apache-bootstrap.conf). Install
Certbot through your distribution's package manager if it is not already available.
Ensure the hostname's DNS records resolve to this server and public TCP port 80
is reachable. Replace the hostname in these commands:

```bash
sudo install -d -m 0755 /var/www/letsencrypt/.well-known/acme-challenge
sudo install -m 0644 deploy/apache-bootstrap.conf /etc/apache2/sites-available/dicar.conf
sudoedit /etc/apache2/sites-available/dicar.conf
sudo a2ensite dicar.conf
sudo apache2ctl configtest && sudo systemctl reload apache2
sudo certbot certonly --webroot -w /var/www/letsencrypt -d dicar.your-domain.tld
```

If the HTTPS virtual host is already enabled and fails because its certificate is
missing, replace that same site's configuration with the bootstrap template first;
do not leave the broken HTTPS configuration enabled under a second filename.
The bootstrap serves certificate challenges only; it does not expose the app.
After issuance, use `sudo certbot certificates` to confirm the certificate paths.

Install the HTTPS virtual host, then edit its hostname, certificate paths and, if port
8000 is occupied, the upstream port in both proxy directives and the host port
in `compose.apache.yml` (keep the container port at 8000):

```bash
sudo install -m 0644 deploy/apache-dicar.conf /etc/apache2/sites-available/dicar.conf
sudoedit /etc/apache2/sites-available/dicar.conf
sudo a2enmod ssl headers proxy proxy_http
sudo a2ensite dicar.conf
sudo apache2ctl configtest
# Reload only after configtest reports Syntax OK.
sudo systemctl reload apache2
curl --fail https://dicar.your-domain.tld/healthz
```

Obtain the certificate before enabling the HTTPS virtual host, and ensure renewal
reloads Apache. The template keeps HTTP certificate challenges available for
[Certbot webroot renewal](https://eff-certbot.readthedocs.io/en/stable/using.html#webroot).
If using Certbot, enable its scheduled renewal and install a deploy hook:

```bash
sudo install -d -m 0755 /etc/letsencrypt/renewal-hooks/deploy
printf '%s\n' '#!/bin/sh' 'systemctl reload apache2' | sudo tee /etc/letsencrypt/renewal-hooks/deploy/reload-apache.sh > /dev/null
sudo chmod 0755 /etc/letsencrypt/renewal-hooks/deploy/reload-apache.sh
sudo certbot renew --dry-run
```

The HTTPS template uses Let's Encrypt certificate paths. Apache
must already listen on ports 80/443. On other distributions, adapt the installation
paths, log directory, module enablement and service name.

Apache redirects HTTP to HTTPS, limits HTTP bodies to 32 KiB and denies public
access to readiness, metrics and API documentation with HTTP 403. The dedicated
access log omits URLs and headers to avoid recording pairing links or credentials.
The backend continues to ignore forwarded client IPs, so Apache is the source for
the existing network rate limits. Check the existing site's hostname and DiCar's
web app after reloading.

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

Only the latest state snapshot is retained, including any independently opted-in GPS position and hardware info. Pairings are removed within 24 hours after expiry; commands and audit events after 30 days, with five-second cleanup cadence. Revoked device/session records remain until account deletion to preserve revocation evidence. VIN is excluded. Operators can see decrypted telemetry and are responsible for access controls, backups and their jurisdiction's privacy obligations. Android integration must disclose uploads and enforce local physical command safety; real-vehicle validation is outside this backend repository.

## Vehicle catalog update

The catalog update adds one migration (`3c215b0ea912`) for owner-controlled extended sharing. Run `alembic upgrade head` once before starting the upgraded API, or follow the Compose upgrade sequence above. All existing vehicles default to excluding the four restricted trip/altitude fields. Existing snapshot and temperature-command names are normalized on read; no manual JSON backfill is required. Updated clients should send the catalog names and provenance, and advertise the supported temperature step before using temperature controls. See [protocol compatibility and consent](protocol-v1.md#upgrade-compatibility).
