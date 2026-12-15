# Deploying on Render (free plan)

The image in this repository runs unchanged on Render's free Docker web
service. `render.yaml` describes the service, so the blueprint route needs no
manual settings beyond secrets.

## What the free plan gives you

- One Docker web service, 512 MB RAM, 0.1 CPU
- Sleeps after 15 minutes without traffic; the first request afterwards takes
  roughly 50 seconds
- **No persistent disk.** `/tmp` survives only for the life of the instance, so
  the audit table, cache and any OAuth tokens stored on disk are lost on every
  deploy, restart or wake-from-sleep
- 750 instance hours per month, enough for a single always-warm service

Because the disk is ephemeral, keep the Instagram connection in an environment
variable (`IG_UNIFIED_ACCESS_TOKEN`) rather than relying on the token store.

## Blueprint deploy

1. Push this branch to GitHub.
2. Render dashboard → **New +** → **Blueprint** → select the repository.
3. Render reads `render.yaml`, creates the service, and asks for the values
   marked `sync: false`.
4. After the first deploy, copy the service URL into `BASE_URL` and redeploy.
5. Add the Meta redirect URI: `https://<service>.onrender.com/oauth/instagram/callback`
   (and `/auth/callback` if you use the legacy flow).

## Manual Docker deploy

- New → Web Service → Docker, repository root as context, no build command
- Health check path: `/api/health`
- Environment variables below

## Environment variables

| Variable | Required | Notes |
| --- | --- | --- |
| `BASE_URL` | yes | Public origin, no trailing slash. Used for canonical links and OAuth redirects. |
| `DATA_DIR` | yes | `/tmp/data` on Render. Any writable path works. |
| `OAUTH_SETUP_KEY` | recommended | Protects the credential setup endpoints. |
| `PROVIDER` | no | `auto` (default), `dual`, `unified_login`, `graph`, `thirdparty`. |
| `IG_UNIFIED_ACCESS_TOKEN` | one provider | Unified Login token, survives restarts. |
| `IG_UNIFIED_APP_ID`, `IG_UNIFIED_APP_SECRET` | for OAuth | Enables the connect flow. |
| `IG_UNIFIED_CONFIG_ID`, `IG_UNIFIED_REDIRECT_URI` | for OAuth | Business Login configuration. |
| `IG_ACCESS_TOKEN`, `IG_BUSINESS_ACCOUNT_ID` | alternative | Business Discovery pair. |
| `IG_API_VERSION` | no | Defaults to `v21.0`. |
| `CONTACT_EMAIL` | no | Shown on the contact page. |
| `RATE_LIMIT_PER_MINUTE` | no | Defaults to 30. |
| `CACHE_TTL_PROFILE` | no | Seconds, defaults to 900. |

Never put secrets in the repository or in `render.yaml`; use the dashboard or
the blueprint's prompt.

## Verify after deploy

```bash
curl -s https://<service>.onrender.com/api/health
curl -s -o /dev/null -w '%{http_code}\n' https://<service>.onrender.com/en/
```

`/api/health` should report `"ok": true` and the provider state. A `502` from
Render usually means the container is still booting after sleep; retry once.

## Known limits on this plan

- Cold starts after idle periods
- State resets on restart, by design of the ephemeral disk
- One instance only; the rate limiter and cache are per process
- Media downloads are proxied through the instance and count against its
  bandwidth
