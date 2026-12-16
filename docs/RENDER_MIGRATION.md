# Render migration preparation

This runbook prepares the current `main` source for a Render service. It does
not create a Render service, deploy, change DNS, or change Railway. Importing
`render.yaml` into Render can start a deployment, so review this configuration
before connecting the repository.

The preparation was based on `main` at
`be0e5a19fbc9d92295b84546091e29a9d4537`. The service tracks `main`, so verify
that commit is still the branch head before the first deployment; later
commits to `main` are intended to auto-deploy after the service is approved.

## Render service configuration

`render.yaml` defines a Python web service on `main`, Python 3.12.3, a single
instance, and a persistent disk mounted at `/data`. The disk is set to the
minimum 1 GB starting size; check the Railway volume usage and increase this
before provisioning if the backup will not fit. The `starter` plan is required
for a persistent disk and is billable.

- Build: `pip install -r requirements.txt`
- Start: `python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"`
- Health check: `/api/health`
- Persistent data: `DATA_DIR=/data`
- Deployment trigger: commits to `main`

Render supplies `PORT`. `BASE_URL` is intentionally not set in the blueprint:
copy the current production value for staging, and change it to
`https://mworigin.com` only as part of an approved domain cutover. Do not add
credentials to this file; `sync: false` keeps each value out of Git and requires
secure entry when the Blueprint is first applied.

## Environment inventory

Copy the current values securely from Railway; do not infer them from
`.env.example`, replace them with defaults, or paste secrets into GitHub,
issues, build logs, or this runbook. Leave optional provider values empty when
they are empty in Railway.

| Variables | Purpose |
| --- | --- |
| `PROVIDER` | Provider selection: `auto`, `dual`, `unified_login`, `instagram_login`, `graph`, or `third_party` |
| `IG_UNIFIED_APP_ID`, `IG_UNIFIED_APP_SECRET`, `IG_UNIFIED_CONFIG_ID`, `IG_UNIFIED_ACCESS_TOKEN`, `IG_UNIFIED_REDIRECT_URI`, `IG_UNIFIED_API_BASE`, `IG_UNIFIED_VERSION` | Unified Login / Business Integration |
| `IG_LOGIN_APP_ID`, `IG_LOGIN_APP_SECRET`, `IG_LOGIN_ACCESS_TOKEN`, `IG_LOGIN_REDIRECT_URI`, `IG_LOGIN_API_BASE`, `IG_LOGIN_AUTH_BASE`, `IG_LOGIN_VERSION` | Instagram Login |
| `IG_ACCESS_TOKEN`, `IG_BUSINESS_ACCOUNT_ID`, `IG_API_VERSION`, `IG_GRAPH_BASE` | Business Discovery |
| `META_APP_ID`, `META_APP_SECRET`, `META_GRAPH_VERSION` | Meta token exchange configuration |
| `THIRD_PARTY_API_URL`, `THIRD_PARTY_API_KEY`, `THIRD_PARTY_NAME_SEARCH` | Optional licensed provider |
| `OAUTH_SETUP_KEY` | Protects OAuth setup routes |
| `BASE_URL` | Canonical/OG/JSON-LD URLs and default OAuth redirect base |
| `CACHE_TTL_PROFILE`, `RATE_LIMIT_PER_MINUTE`, `REQUEST_TIMEOUT` | Cache, per-IP rate limit, and upstream timeout |
| `CONTACT_EMAIL` | Public contact address |
| `DATA_DIR` | Must be `/data` on Render |
| `PYTHON_VERSION` | Set by the blueprint to Python `3.12.3` |
| `PORT` | Supplied by Render; do not copy a Railway value |

After the final domain is approved, update the relevant Meta app redirect
allowlists and the corresponding `IG_UNIFIED_REDIRECT_URI` and/or
`IG_LOGIN_REDIRECT_URI`. Do not change those values before coordinating the
callback URLs with Meta.

AdSense is not an environment variable: the shared
`app/templates/base.html` head already contains the production script. Keep
that template unchanged and verify the script is emitted exactly once.

## SQLite data protection and migration

The application creates these files below `DATA_DIR`:

- `cache.db` — profile cache; rebuildable, but include it in the snapshot.
- `lookups.db` — lookup audit history.
- `instagram_login.db` — Instagram Login token and account connection.
- `unified_login.db` — Unified Login token and account connection.

The stores use SQLite WAL mode. Never copy only a live `.db` file while its
`-wal` sidecar may contain committed data. For a consistent snapshot, use
Python's SQLite online backup API against each source database and write each
backup to a new, empty directory outside `/data`. Verify every backup with
`PRAGMA integrity_check`; do not query or print token values. Keep both token
database files mode `0600`.

Run this only in a Railway service shell after access and destination paths
have been reviewed. It reads `/data` and writes new copies under `/tmp`; it
fails rather than reusing an existing snapshot directory.

```python
import os
import sqlite3
from pathlib import Path

os.umask(0o077)
source_root = Path(os.environ.get("DATA_DIR", "/data"))
backup_root = Path("/tmp/instastorygo-snapshot-unique")
backup_root.mkdir(mode=0o700, parents=True, exist_ok=False)
databases = (
    "cache.db",
    "lookups.db",
    "instagram_login.db",
    "unified_login.db",
)
token_databases = {"instagram_login.db", "unified_login.db"}

for name in databases:
    source_path = source_root / name
    backup_path = backup_root / name
    if not source_path.is_file():
        raise FileNotFoundError(source_path)
    source = sqlite3.connect(source_path.as_uri() + "?mode=ro", uri=True)
    backup = sqlite3.connect(backup_path)
    try:
        source.backup(backup)
        result = backup.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"{name}: integrity check failed")
    finally:
        backup.close()
        source.close()
    if name in token_databases:
        backup_path.chmod(0o600)
```

After review, package only that new directory with a restrictive umask, record
and verify its SHA-256 checksum, and transfer it through an approved private,
encrypted channel. Do not print database contents, publish the archive, or
commit it. Restore the copied files only to the new Render disk at `/data`;
never point Render at Railway storage or write a backup back onto Railway.
Retain the original Railway volume unchanged as the rollback copy.

```sh
umask 077
tar -C /tmp -czf /tmp/instastorygo-snapshot-unique.tgz instastorygo-snapshot-unique
sha256sum /tmp/instastorygo-snapshot-unique.tgz
```

Before provisioning the Render disk, compare the snapshot size with the
configured disk size. After restore, check SQLite integrity and file
permissions without exposing tokens. Render's disk is local to that service
and is not shared with Railway. Keep Render at one instance: SQLite/WAL,
rate-limit state, and other process-local state are not suitable for horizontal
scaling. If both platforms continue to accept writes, their databases will
diverge; designate one write-active platform per hostname or plan a separate
shared-database migration before allowing dual writes.

## GitHub deployment and cutover gates

The Blueprint targets `main` and enables deploy-on-commit once a Render service
is created. This repository does not contain Render credentials or an existing
Render service configuration. Connect the repository in Render, select
`main`, review the prompted environment variables, disk size, and paid plan,
and only then apply the Blueprint. Do not merge this preparation branch to
`main` until the configuration review is complete; Railway currently deploys
from `main`.

For `mworigin.com`, Render's apex record is:

| Type | Host | Value |
| --- | --- | --- |
| A | `@` | `216.24.57.1` |

If `www.mworigin.com` is also wanted, add a CNAME for `www` to the exact
`*.onrender.com` hostname shown for the created Render service. Render may
also show a domain-verification TXT record; use the value from that service's
dashboard. Those service-specific values cannot be prepared until the Render
service exists. Do not change DNS, remove existing records, or alter Railway
until explicitly approved; preserve mail-related MX/TXT records.

## Validation checklist before any cutover

- [ ] Render `/api/health` returns HTTP 200 and reports the expected provider state.
- [ ] `/` and `/en/`, `/es/`, `/de/`, `/fr/`, `/it/` render successfully.
- [ ] A lookup succeeds for a public/assigned account supported by the configured provider.
- [ ] Stories and Highlights are checked only where the active provider exposes them.
- [ ] Unified Login setup, callback, connected-account lookup, and disconnect work.
- [ ] Instagram/Meta OAuth callbacks use the exact registered redirect URI.
- [ ] The shared AdSense script appears exactly once in each page head.
- [ ] Canonical, `og:url`, JSON-LD URLs, and all language alternates use the reviewed staging host; after approved cutover, expect `https://mworigin.com`.
- [ ] `cache.db`, `lookups.db`, `instagram_login.db`, and `unified_login.db` pass integrity checks after restore.
- [ ] A restart preserves the restored database files and the connected-account state without displaying token contents.
- [ ] Railway remains unchanged and available as the rollback service.
