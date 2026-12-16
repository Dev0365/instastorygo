# Deploy on Railway

The repo is ready for Railway:

- `Dockerfile` binds to `$PORT` (Railway injects it) and defaults to 8000.
- `railway.json` sets the Dockerfile builder, `/api/health` healthcheck and a
  single replica with restart-on-failure.
- `DATA_DIR=/data` is baked into the image, so mount a volume at `/data`.

## 1. Put the code on GitHub

This repository currently has no remote. Create an empty GitHub repo, then:

```bash
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin master
```

## 2. Create the service

GitHub path: Railway → New Project → Deploy from GitHub repo → select the repo.
Railway reads `railway.json` and builds the Dockerfile.

CLI path:

```bash
npm i -g @railway/cli
railway login
railway init
railway up
```

## 3. Add a volume (required)

Service → **Volumes** → New Volume → mount path **`/data`**.

Without it, SQLite files are written inside the container and disappear on the
next deploy, taking the stored OAuth token with them.

## 4. Variables

| Variable | Value |
| --- | --- |
| `PROVIDER` | `dual` (or `unified_login`) |
| `IG_UNIFIED_APP_ID` | Meta app id |
| `IG_UNIFIED_APP_SECRET` | Meta app secret |
| `IG_UNIFIED_CONFIG_ID` | Unified Login configuration id |
| `IG_UNIFIED_ACCESS_TOKEN` | current system user token, or leave empty and use OAuth |
| `IG_UNIFIED_REDIRECT_URI` | `https://<railway-domain>/auth/callback` |
| `BASE_URL` | `https://instastorygo.com` |
| `OAUTH_SETUP_KEY` | random string, 32+ characters |
| `DATA_DIR` | `/data` (already in the image) |
| `IG_ACCESS_TOKEN` | optional, Business Discovery |
| `IG_BUSINESS_ACCOUNT_ID` | optional, Business Discovery |

Never commit `.env`; `.dockerignore` excludes it. Set secrets in Railway's
Variables tab, which encrypts them at rest.

## 5. Domain

Settings → Networking → **Generate Domain** if a Railway domain is needed. The
public site uses `https://instastorygo.com`; set `BASE_URL` to that value and
set `IG_UNIFIED_REDIRECT_URI` to the chosen public domain's `/auth/callback`,
then redeploy so canonical URLs, sitemap and OAuth redirects match.

## 6. Meta configuration (your action)

In Meta App Dashboard → the Unified Login configuration → Redirect URLs, add
exactly:

```
https://<railway-domain>/auth/callback
```

Meta requires an exact match, including scheme and trailing path. This changes
production credentials, so it stays with you.

## 7. Verify

```bash
curl https://<railway-domain>/api/health
# {"ok":true,"provider":"dual","configured":true,"connected":true,...}

curl -I https://<railway-domain>/en/          # 200, gzip
curl https://<railway-domain>/sitemap.xml     # absolute Railway URLs
```

Then open `https://<railway-domain>/krishnaram69rk/`. To re-authorise, use
`/auth/start?key=<OAUTH_SETUP_KEY>`.

## 8. Operations

- **One replica only.** SQLite and the rate limiter are process-local. Set
  `numReplicas` to 1, which `railway.json` already does.
- **Backups.** Copy `/data/*.db` periodically, for example with
  `railway run tar czf backup.tgz -C /data .` from a shell, or Railway's volume
  backup feature.
- **Logs.** Everything goes to stdout. Tokens are never logged.
- **Healthcheck.** `/api/health` returns 200 whenever the process is up.

## 9. Cost estimate

| Item | Estimate |
| --- | --- |
| Hobby plan | $5/month, includes usage credit |
| Small service (1 vCPU burst, ~512 MB) | typically within the credit |
| Volume | ~$0.25/GB-month |
| Egress | small at this traffic level |
| **Typical total** | **$5–10/month** |

Estimates, not a quote. Nothing has been purchased.

## Troubleshooting

| Symptom | Cause |
| --- | --- |
| 502 from Railway edge | container not listening on `$PORT`; rebuild from this Dockerfile |
| `unable to open database file` | volume missing or not mounted at `/data` |
| `redirect_uri` mismatch on login | `IG_UNIFIED_REDIRECT_URI` differs from the Meta configuration |
| Data resets after deploy | no volume mounted |
| Sitemap has localhost URLs | Production `BASE_URL` is set to a local address |
