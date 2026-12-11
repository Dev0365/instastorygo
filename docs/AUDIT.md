# Project audit — 2026-12-08

Environment: `https://work-1-uuntbctbrgtzxlip.prod-runtime.all-hands.dev/`
Stack: FastAPI, Jinja2, SQLite, httpx. Tests: 98 passing, 3 skipped (live credential tests).

## Working features (verified)

- Username lookup at `/{username}/` and `/api/profile/{username}`.
- Landing pages in English, Spanish, German, French, Italian with translated copy.
- Unified Login OAuth (`/auth/start`, `/auth/callback`, `/auth/disconnect`) with state cookie.
- Dual provider: assigned accounts via Unified Login, other public professional accounts via Business Discovery when Graph credentials exist.
- Safe media download proxy restricted to Instagram CDN hosts.
- SQLite token store, file mode 0600; tokens never rendered or logged.
- TTL cache, per-client rate limiting, lookup audit table.
- Canonical URLs, robots.txt, XML sitemap, JSON-LD (WebSite, Organization, ProfilePage/Person), Open Graph and Twitter meta.
- Gzip compression, static asset caching, basic security headers.

## Hard API limitations

| Capability | Reality |
| --- | --- |
| Any Instagram account | Not possible. Unified Login only covers accounts shared with the app (one today). |
| Business Discovery | Public Business/Creator accounts only, and only with a Facebook Login token carrying `instagram_basic` + `instagram_manage_insights` (+ `pages_read_engagement`). |
| Personal accounts | No official API path. Not attempted. |
| Private accounts | Not accessible, by design. |
| Stories | Not exposed for other accounts by any official API. |
| Highlights | Not exposed for other accounts. |
| Insights | Requires `instagram_manage_insights`; current token lacks it. |

Consequence: "universal search" is only universal for public professional accounts once Graph credentials are configured. Until then, only `@krishnaram69rk` resolves.

## Bugs found and fixed in this pass

1. `tests/test_app.py` booted the app with production stores and the live provider. Tests wrote synthetic rows into `data/lookups.db` and called Meta at startup. Fixed with a temporary directory and injected stores/provider; suite runtime dropped from ~8s to ~3s and the row count stays at 183.
2. Profile pages emitted `hreflang` alternates pointing at unrelated language landing pages. Now profile pages emit canonical + JSON-LD only.
3. No `og:site_name`, `og:locale`, `og:type=profile`, Twitter card, or JSON-LD. Added.
4. No compression or static cache headers. Added gzip (>=500 bytes) and `Cache-Control: public, max-age=86400` for `/static/`.
5. Sitemap had no `lastmod` and no hreflang alternates. Added.

## Security posture

- Tokens: server-side SQLite 0600 or environment variable; never in templates, JSON or logs (verified by grep and by scanning `server.log`).
- `.env` is gitignored and mode 600.
- API errors return fixed messages, not raw Meta payloads.
- No CSP header yet. Inline JSON-LD blocks make a strict policy a separate task.
- `data/lookups.db` still contains ~183 rows, many synthetic from the old test leak. Cleaning is a production data change and needs approval.
- No secrets are committed. Git history has no `.env`.

## Performance snapshot

- Static assets: 60 KB total (CSS 21 KB, JS 10 KB, SVG icons <1 KB).
- Templates: 36 KB.
- Landing HTML is gzipped; fonts are preconnected and `display=swap`.
- No image-heavy pages; profile avatars come from Instagram CDN with `referrerpolicy="no-referrer"`.

## Estimated infrastructure costs (monthly, USD)

| Item | Estimate | Notes |
| --- | --- | --- |
| Container / small VM | 5–20 | Current runtime; 1 vCPU / 1 GB is enough at this size |
| Domain | ~1 | 10–15 per year |
| TLS | 0 | Runtime or Let's Encrypt |
| Meta APIs | 0 | No per-call charge |
| Analytics | 0–9 | Self-hosted Umami/Plausible, or hosted starter |
| CDN | 0 | Free tier sufficient |
| Email / uptime monitor | 0–5 | Free tiers available |
| **Total** | **~6–35** | Estimates, nothing purchased |

## Roadmap

1. Reliability and SEO foundation — done in this pass.
2. Graph Business Discovery credentials — needs Meta permission approval and a Facebook Login token; unlocks lookups for public professional accounts.
3. Insights endpoint behind `IG_INSIGHTS_ENABLED` — designed, not approved.
4. Privacy-conscious analytics and Search Console verification — needs approval (DNS/file token).
5. Use-case landing pages with original content, no doorway pages.
6. Monetization research; ads require approval.
7. Uptime and API-failure monitoring.

## Open questions

- Brand: code says InstaStoryGo, mission says MinuteWay. Rename or alias?
- Approve cleanup of synthetic rows in `data/lookups.db`?
- Approve Graph credentials once Meta grants the scopes?
