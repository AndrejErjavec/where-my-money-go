# Runbook: copy the local database to the development server

Short operator procedure for a one-time transfer of the whole SQLite database from this machine to a server running the published image with `compose.yaml`. It applies the plan in [deployment.md](deployment.md#production-database-migration-plan-not-executed); read that for rationale and rollback. Do not move partial tables: mappings, revisions and Undo history live in the same file.

**Approval gates (AGENTS.md):** backing up the real database, rehearsing with a real-data copy, and applying migrations to it each need explicit owner approval. Agents must not run these steps against `data/`. Use backups outside the repository; never commit them or the `.env`.

Placeholders: `SERVER` (SSH host), `DEST=/srv/ledger` (a directory on the server, outside any repository), `SHA` (full commit SHA of the release), `OWNER/REPO` (lowercase GHCR path).

## 1. Prepare the server

```sh
ssh SERVER
mkdir -p /srv/ledger && cd /srv/ledger
# compose.yaml from the same commit as the image, and a .env containing OPENAI_API_KEY only if AI is wanted
docker login ghcr.io                      # read:packages token, unless the package is public
export APP_IMAGE=ghcr.io/OWNER/REPO:sha-SHA
docker compose pull
docker compose create                     # creates the empty named volume without starting the app
docker volume ls | grep ledger-data       # note the exact name, e.g. ledger_ledger-data -> VOL
```

The image must be `amd64` or `arm64` matching the server; the published image provides both. Keep the app stopped until step 5.

## 2. Snapshot locally (app stopped)

Stop the local backend first so nothing writes during the copy. Do not copy the live `.sqlite3` file: committed data may still be in its `-wal` file.

```sh
mkdir -p ~/ledger-backups && chmod 700 ~/ledger-backups
sqlite3 data/category_cache.sqlite3 ".backup '$HOME/ledger-backups/snapshot.sqlite3'"
sqlite3 ~/ledger-backups/snapshot.sqlite3 "PRAGMA integrity_check; PRAGMA foreign_key_check;"   # expect: ok, then nothing
shasum -a 256 ~/ledger-backups/snapshot.sqlite3 | tee ~/ledger-backups/snapshot.sha256
```

Keep this snapshot untouched as your recovery copy.

## 3. Transfer and verify

```sh
scp ~/ledger-backups/snapshot.sqlite3 SERVER:/srv/ledger/snapshot.sqlite3
ssh SERVER 'sha256sum /srv/ledger/snapshot.sqlite3'    # must equal the local hash
```

## 4. Restore into the empty volume

On the server. Check the volume is empty first; stale `-wal`/`-shm` files from another database corrupt a restore.

```sh
VOL=ledger_ledger-data      # from step 1
docker run --rm -v $VOL:/data alpine ls -la /data      # expect empty
docker run --rm -v $VOL:/data -v /srv/ledger:/src:ro alpine sh -c '
  cp /src/snapshot.sqlite3 /data/category_cache.sqlite3 &&
  chown 10001:10001 /data /data/category_cache.sqlite3 &&
  chmod 700 /data && chmod 600 /data/category_cache.sqlite3 &&
  sha256sum /data/category_cache.sqlite3'              # must equal the local hash
```

## 5. Run migrations once, offline

The new release may carry migrations the local database has not seen. Run the initializers with no network and no ports, using the image's own code:

```sh
docker run --rm --network none -v $VOL:/app/data -i --entrypoint python "$APP_IMAGE" - <<'PY'
from app.cache import CategoryCache
from app.review import ReviewStore
from app.tag_store import TagStore

path = "/app/data/category_cache.sqlite3"
ReviewStore(CategoryCache(path))
TagStore(path)
print("initialized")
PY
```

If this fails, do not edit migration files or delete decisions. Remove the volume contents, restore the snapshot again (step 4) and investigate. Never run an older image against a database a newer image has upgraded.

## 6. Start and verify

```sh
docker compose up -d --no-build
curl -fsS http://127.0.0.1:8000/health          # {"status":"ok"} proves liveness only
```

Then open the app (the port is bound to localhost; use an SSH tunnel `ssh -L 8000:127.0.0.1:8000 SERVER` or your proxy) and check that ledger history, the dashboard and review decisions look as they do locally. Keep AI disabled during acceptance (no `OPENAI_API_KEY`, or cache-only imports). Optionally compare row counts and per-account totals with the local snapshot, without logging descriptions or amounts.

## 7. Finish

- Keep only the server instance writable from now on; edits made locally after the snapshot are not on the server, and the two databases cannot be merged.
- Delete `/srv/ledger/snapshot.sqlite3` from the server once you are satisfied; keep the local snapshot as long as you want a recovery point.
- Take a backup of the server database and verify that it restores (`docker compose stop`, then `.backup` via a one-off container, as in step 2).
- Roll back before writes resume by stopping the server and resuming locally. After the server has accepted writes, take a fresh backup of it before deciding anything; see the rollback section of [deployment.md](deployment.md).
