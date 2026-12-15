# Repository notes

Instagram profile lookup built with FastAPI, Jinja templates and vanilla JS.
There is no demo provider and no sample data: every profile comes from a real
source or the request fails with a specific error.

## Commands

- Run: `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`
- Tests: `python -m unittest discover -s tests -v`
- Lint: `python -m ruff check app tests`
- Live check (Facebook Login): `IG_ACCESS_TOKEN=... IG_BUSINESS_ACCOUNT_ID=... python -m unittest tests.test_live_graph -v`
- Live check (Instagram Login): `IG_LOGIN_ACCESS_TOKEN=... python -m unittest tests.test_live_login -v`
- Live check (Unified Login): `IG_UNIFIED_ACCESS_TOKEN=... python -m unittest tests.test_live_unified -v`

Console scripts are not on PATH here; always use `python -m`.

## Data path

- `app/providers/unified_login.py` implements Unified Login (Facebook Login for
  Business): `/auth/start` builds the `config_id` dialog URL, `/auth/callback`
  exchanges the code at `graph.facebook.com/<v>/oauth/access_token`, and lookups
  are limited to `/me/assigned_instagram_accounts`. Other usernames raise
  `AccountNotAssigned` (403). Tokens are Business Integration System User tokens.
- `app/providers/dual.py` composes Unified Login and Business Discovery: assigned
  accounts use Unified Login, unassigned usernames fall back to Business
  Discovery when its credentials exist, otherwise the Unified error propagates.
  It never falls back on auth, rate-limit or upstream errors.
- `app/providers/instagram_login.py` implements Business Login for Instagram
  (`instagram_business_basic`, `api.instagram.com/oauth/authorize`,
  `graph.instagram.com/me`). It can only read the authorising account; any
  other username raises `LoginScopeLimited`. Meta exposes Business Discovery
  for Facebook Login only, so do not try to emulate it here.
- `app/providers/graph.py` calls the Graph API Business Discovery endpoint.
  The querying account must be Business/Creator; targets must be public
  Business/Creator accounts. Stories and highlights are not exposed.
- `app/providers/thirdparty.py` is an opt-in adapter for a licensed vendor. It
  activates only when THIRD_PARTY_API_URL and THIRD_PARTY_API_KEY are set.
- `app/providers/errors.py` maps upstream failures to distinct user messages
  (not found, unavailable, unsupported, auth, rate limit, upstream,
  not configured). Keep those strings exact.
- `app/providers/registry.py` selects the provider. `PROVIDER` can force
  `dual`, `unified_login`, `instagram_login`, `graph` or `third_party`; `auto`
  builds Dual when Unified Login and Graph are both configured, then prefers
  Unified Login, Instagram Login, third-party, Graph. `/api/health` exposes a
  `providers` map when the active provider reports per-source status.
- `app/tokens.py` stores the single Instagram Login token in
  `data/instagram_login.db` with 0600 permissions. Never render or log it.
- `/auth/start`, `/auth/callback` and `/auth/disconnect` are the canonical OAuth
  routes and dispatch to whichever OAuth provider is active. `/oauth/instagram/*`
  remains as an Instagram Login alias.
- OAuth routes live in `app/main.py`: `/oauth/instagram/start`,
  `/oauth/instagram/callback`, `/oauth/instagram/disconnect`. `OAUTH_SETUP_KEY`
  gates starting or replacing a connection; with no key, connecting is only
  allowed while no token is stored.
- The token is sent only in the `Authorization` header; never add it back to
  the query string, and keep httpx/httpcore logging at WARNING.
- `app/main.py` caches successful payloads and writes every attempt to the
  `lookups` table in `data/lookups.db` (source, retrieved_at,
  verification_status, profile_url, status).
- `verification_status` is `verified` only when the username returned by the
  source matches the requested username; `mismatch` when it differs;
  `unverified` for name-search results that were never tied to a username.

## Gotchas

- Never add a fallback that invents profile fields. Missing values stay `None`
  and the templates hide them.
- Profile-name search is not supported by Business Discovery. Input with spaces
  returns `name_search_unsupported` instead of being treated as a username.
- Only `http(s)` URLs from the source are kept for website, avatar and media.
- The download proxy only allows `https` on `.cdninstagram.com` / `.fbcdn.net`.
- A dict key named `items` shadows Jinja attribute lookup: use
  `highlight['items']`.

## AI, notifications and billing mandates

- `app/conversations.py` stores threads in `conversations` plus
  `conversation_messages`; every lookup is scoped by `(owner_type, owner_id,
  agent)`. `LLM.complete(system, question, evidence, history=...)` appends prior
  turns, and `app/webapp.py:ai_page` falls back to the rules engine when the
  provider fails or no key is set.
- `app/notifications.py` deduplicates on `(owner_type, owner_id, dedupe_key)`.
  Renewal reminders use the plan expiry timestamp as the key, so a renewed plan
  can produce a new reminder.
- `app/billing.py` keeps `mandates` for Razorpay subscriptions. A plan is
  activated only from a signed `subscription.activated` or
  `subscription.charged` webhook, and `activate_until` uses the provider's
  `current_end`. Cancellation calls the provider first and changes local state
  only when the provider accepts.
- `RAZORPAY_PLAN_IDS` maps plan names to Razorpay plan ids. Without a mapping
  the route refuses to create a mandate; never hardcode plan ids.
- Meta auth errors (401/403 or codes 102/190/463/467) revoke the social account;
  429 is surfaced as an error, not silently skipped.

## UI and marketplace guardrails

- `app/static/js/app-ui.js` adds `data-label` to every `.data-table` cell and
  marks the table/wrapper `is-stacked`. At `max-width:820px` those tables render
  as cards; keep the `<thead>` labels meaningful because they become the card
  field labels.
- `MarketStore.add_payment` rejects non-positive amounts and any confirmed
  payment that would push `paid - refunded` above `agreed_cents`. Keep refunds
  outside that cap so a refund can still be recorded.
