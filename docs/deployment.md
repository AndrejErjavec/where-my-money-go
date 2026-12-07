# Docker deployment and production data migration

## Deployment model

Run one FastAPI container, one Uvicorn worker, and one SQLite database on persistent local disk on one host. FastAPI serves the compiled React frontend. This preserves [ADR 002](architecture.md#adr-002--sqlite-is-the-permanent-ledger-and-tag-store); it does not introduce another database engine or change matching, retention, or ownership rules. Do not scale replicas or put the live SQLite file on NFS/shared network storage.

The Dockerfile has separate Node.js 24 frontend and Python 3.14 dependency stages. The runtime contains the production virtual environment, application/migration source and compiled frontend; Node, npm, uv, development tools and local data are excluded. Dependency installs use the committed locks. Base image version tags receive patch updates; record the built image ID/digest for each release, rather than rebuilding a past release for rollback. This follows the [Docker multi-stage build](https://docs.docker.com/build/building/multi-stage/) and [uv container](https://docs.astral.sh/uv/guides/integration/docker/) guidance.

The container runs as UID/GID `10001:10001`. Compose makes its root filesystem read-only, supplies a temporary `/tmp`, drops capabilities, and mounts a named volume at `/app/data`. Mount the **directory**, not just the database file: SQLite also needs its WAL/SHM files, and legacy review initialization can create a pre-review backup beside the database. A host bind mount is also possible, but its directory/files must be writable by UID/GID 10001. The volume is durable user data; never use `docker compose down --volumes` for a normal restart or release.

## Build and run

Use Docker Engine with BuildKit and Docker Compose v2 or newer. From the repository root:

```bash
docker compose build --pull
docker compose up -d --no-build
curl --fail http://127.0.0.1:8000/health
```

Open <http://127.0.0.1:8000>. With no API key, use cache-only imports (disable AI). For AI, supply `OPENAI_API_KEY` through the host environment or a restricted local `.env` used by Compose; it is never copied into the image. Optional `OPENAI_MODEL` and the four pricing variables have their existing meanings. Omit optional pricing variables entirely unless configuring all four with numeric values. The database location is fixed by Compose to `/app/data/category_cache.sqlite3`, independently of a local development `CACHE_DB_PATH`. `APP_PORT` changes the localhost host port; `APP_IMAGE` selects a prebuilt image. Environment variables are visible to Docker administrators; restrict host and Docker access. Avoid printing resolved Compose configuration containing secrets.

Compose binds only `127.0.0.1`. The app currently has no authentication and uses the local owner scope. Before remote access, put it behind a host HTTPS reverse proxy with authenticated single-user access, or a private VPN/SSH tunnel. Protect all routes, including the legacy APIs, uploads and documentation. Never expose port 8000 directly to the internet. Identity/owner isolation for multiple independent users is a separate application change, not provided by a proxy. HTTPS also enables the PWA on remote devices.

Terminate TLS at that proxy; forward requests to localhost:8000, allow the supported 10 MB multipart uploads (with overhead), and set a bounded timeout suitable for explicit classification batches. Proxy configuration depends on the selected host/domain and is not installed here. Uvicorn ignores forwarded headers by default in this image; if needed, override its command with proxy headers enabled and an explicit trusted proxy IP list. Do not trust forwarded headers from arbitrary clients.

`/health` reports process liveness only; it does not initialize or validate the database. First ledger/legacy requests can execute pending component migrations. Do not point a new release at existing production data before the migration approval/rehearsal below. Docker marks failed health checks unhealthy; Compose's restart policy restarts exited processes, not merely unhealthy ones. Configure host monitoring separately.

## Container CI and verification

[container.yml](../.github/workflows/container.yml) builds on every push, pull request and manual dispatch, alongside the existing application CI. It validates Compose and smoke-tests a disposable volume with no outbound container network. The test verifies non-root execution, compiled HTML/assets/PWA resources, a cache-only synthetic ledger import, exact decimal amount preservation, and persistence/idempotency after container recreation. It removes only its own temporary containers/volume. Run it locally after building:

```bash
python3 deploy/container_smoke.py transaction-categorizer:local
```

After the smoke test passes, pushes to `main` and `v*` tags publish a multi-architecture (`linux/amd64`, `linux/arm64`) image to GitHub Container Registry as `ghcr.io/<owner>/<repo>` (owner/repo lowercased) with tags `sha-<full commit SHA>`, `latest` (default branch) and the semantic version for `vX.Y.Z` tags. Pull requests and other branches build and test only; they never receive registry credentials. The smoke test runs on the runner's `amd64` image only; the `arm64` image is built under QEMU and is not smoke-tested in CI. Publishing uses the workflow's `GITHUB_TOKEN` with `packages: write`; the package is private by default. Grant the server access (a read-only token with `read:packages` used with `docker login ghcr.io`) or change package visibility in GitHub settings deliberately. Deploy by immutable SHA tag, not `latest`:

```bash
docker login ghcr.io
APP_IMAGE=ghcr.io/OWNER/REPO:sha-COMMIT_SHA docker compose pull
APP_IMAGE=ghcr.io/OWNER/REPO:sha-COMMIT_SHA docker compose up -d --no-build
```

Use the actual lowercase owner/repo and full commit SHA, and persist `APP_IMAGE` in the host deployment environment. Registry retention, access controls and package visibility remain deployment decisions; CI performs no remote rollout or live database operation. `ci.yml` runs only backend checks; run `make check-frontend` and `make check-browser` locally before a release. A published image alone is not evidence that those checks passed. Require both workflows to succeed before release.

## Production database migration plan (not executed)

The recommendation is to transfer the **whole SQLite database** to the new host. It includes ledger records, import provenance, legacy mappings, taxonomies, AI provenance, confirmed rules, revisions and Undo history. Moving only transaction/category rows would lose relationships and history. Existing incomplete review metadata must not be converted into invented ledger transactions. No schema files or migration strategy change is needed for this host migration.

### 1. Decide the target and recovery requirements

Before execution, record the server OS/architecture, local disk and capacity, domain/private-access method, release image identifier, source database path (from runtime configuration), destination volume, maintenance window, acceptable downtime/data loss and rollback owner. Provision Docker/Compose, disk monitoring, TLS/private access and restricted backup storage. Define backup encryption, access and expiry/deletion handling explicitly before introducing scheduled rotation; this plan does not add a retention policy. Keep backups outside source control, CI artifacts and application images.

Obtain separate approval to read/back up the identified real database and to execute migration against the identified destination. Rehearsal with a real-data copy also requires approval; use synthetic data until then. The development database remains untouched by this implementation.

### 2. Rehearse backup and restoration

Use SQLite's [online backup API](https://www.sqlite.org/backup.html) (Python `sqlite3.Connection.backup`) or SQLite CLI `.backup` to produce a consistent standalone snapshot. Do not copy a live `.sqlite3` file alone: committed content may be in its WAL. Secure the snapshot and calculate a SHA-256 checksum for transfer verification. Never copy credentials or raw CSVs as part of the database migration.

Restore the snapshot to a disposable, isolated writable directory/volume. Check `PRAGMA integrity_check` returns `ok` and `PRAGMA foreign_key_check` returns no rows. Capture a private baseline of tables/counts, per-account/currency integer-minor-unit totals, migration history/checksums and decision/history revision counts. Do not include financial records or descriptions in logs or task reports. Compare restored values with the source snapshot; checksum equality verifies transport, not semantic migration correctness.

Against **the disposable restore only**, run the approved release's existing initializers to exercise every component, with provider networking disabled:

```python
from app.cache import CategoryCache
from app.review import ReviewStore
from app.tag_store import TagStore

path = "/app/data/category_cache.sqlite3"  # disposable restore volume only
ReviewStore(CategoryCache(path))
TagStore(path)
```

Use the built image with `--network none` and `--entrypoint python -` to run this through stdin; mount only the disposable restore at `/app/data`. Cache/review and ledger/tags have independent histories and initialize on demand; `/health` alone does not cover them. Each component migration is atomic, but the complete four-component sequence is not one global transaction. If it fails, preserve diagnostic metadata and discard/recreate the disposable restore; never edit an applied SQL file or clear decisions to bypass errors.

Re-run integrity/foreign-key checks and compare the baseline. Account for documented additive migrations; verify preserved original descriptions, amounts, import links, human decisions, provenance, revisions, Undo history, transfer markers and custom names where present. Exercise read/review flows without AI; if testing writes/Undo, do it on another disposable copy. Verify the backup can restore the pre-upgrade version. Record rehearsal results, expected migration versions and timings before scheduling cutover.

### 3. Cut over during a write freeze

1. Put the source into maintenance mode; stop the app and any other writers. Keep it stopped throughout cutover so two hosts cannot accept divergent edits. Confirm the final backup is taken after the last write.
2. Take a fresh consistent backup and verify it as above. Preserve the original source and pre-upgrade image. Transfer over SSH/SFTP to restricted staging on the production host, verify its SHA-256 checksum, and keep an independent recovery copy.
3. Create a new empty destination volume on local disk. With the production app stopped, restore the snapshot as `category_cache.sqlite3`; set the destination directory/file ownership to `10001:10001` and restrictive permissions (directory `0700`, database `0600`). Do not overlay a database on an existing volume containing unrelated WAL/SHM files. Do not mount the source database into a test container.
4. After execution approval, run the rehearsed initializers once on the destination with the approved image and outbound networking disabled. Validate integrity, foreign keys, migration history, counts, financial totals and preserved decision/history metadata against the rehearsal expectations. Retain the untouched pre-upgrade snapshot.
5. Start the same approved image against that volume behind the protected proxy. Check `/health`, `/`, static/PWA assets and authorized ledger context/history/dashboard/review reads. A liveness success is insufficient. Keep AI disabled during acceptance; there should be no paid calls. Verify access is denied without proxy authentication/private network access.
6. Switch traffic/access to the new host, end maintenance and keep only the new instance writable. Confirm a controlled user-approved edit survives container recreation. Take an approved post-cutover backup and verify a restore before considering the migration complete.

### 4. Roll back without overwriting newer decisions

If validation fails **before writes resume**, stop the destination and restore service on the unchanged source/pre-upgrade image. Preserve the failed destination for restricted investigation; restore a backup into a fresh volume before retrying. Do not run an older image against a database already upgraded by a newer image; schema downgrades are not implemented.

If production has accepted writes, stop both sides and take a consistent backup of the new production database first. Restoring the old snapshot would lose those writes and Undo history. Obtain a recovery decision: repair forward or reconcile the new changes under an approved data-recovery procedure before switching back. Do not merge SQLite files, replay uploads blindly, or overwrite newer decisions. Document the resulting data-loss window explicitly.
