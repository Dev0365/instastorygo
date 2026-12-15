# InstaStoryGo architecture

Mirror → Advice → Market. Every stored number carries a source label; nothing is estimated silently.

## Modules

| Module | Responsibility |
|---|---|
| `app/db.py` | Connection factory (SQLite or Postgres via `DATABASE_URL`) and migrations |
| `app/accounts.py` | Users, password hashing, sessions |
| `app/market.py` | Profiles, campaigns, applications, collaborations, deliverables, payments, audit |
| `app/evidence.py` | `metric_snapshots` and `media_items`, all labelled |
| `app/instagram.py` | OAuth URLs, code exchange, long-lived tokens, profile/media/insights, sync |
| `app/social.py` | Encrypted token storage, OAuth state, connect and disconnect |
| `app/ai.py` | Tenant-bound read tools, rules engine, optional LLM |
| `app/matching.py` | Explainable creator-brand scoring |
| `app/billing.py` | Plans, entitlements, daily usage counters |
| `app/webapp.py` | All `/app/*` routes |

## Source labels

`API_VERIFIED`, `RESEARCHER_VERIFIED`, `CREATOR_REPORTED`, `BRAND_REPORTED`, `ESTIMATED`, `UNKNOWN`.
`EvidenceStore.record` rejects any other value, so an unlabelled metric cannot enter the database.

## AI safety

- Tools are constructed with `(owner_type, owner_id)`; there is no query path that accepts a caller-supplied tenant.
- The model receives an `EVIDENCE` block and may not call the database.
- Without an LLM key, a deterministic rules engine answers from the same evidence and says so.
- The assistant is instructed to state when data is insufficient and never to promise growth.

## Data flow

```
Meta OAuth → encrypted token → sync → metric_snapshots/media_items (API_VERIFIED)
                                          ↓
                                    evidence tools
                                          ↓
                          AI agent / growth graph / matching
```

## Deployment variables

`META_APP_ID`, `META_APP_SECRET`, `TOKEN_ENCRYPTION_KEY` (required for Instagram),
`DATABASE_URL` (recommended; SQLite in `/tmp` is wiped on restart),
`LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` (optional).

## Known limits

- Postgres path is implemented but has not run against a live server.
- Meta App Review is required before any account outside the app's testers can connect.
- No payment gateway: plan changes record entitlements only.
