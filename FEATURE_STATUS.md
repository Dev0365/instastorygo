# Feature status

Audited against the source and the test run in this repository on 2026-12-08.
No Meta, Razorpay or production endpoint has been called successfully from this environment.
Anything described as live-verified elsewhere should be treated as unproven.

## Verification levels

| Level | Meaning |
|---|---|
| **Code** | The feature exists and is reachable from a route or job. |
| **Mock-tested** | Unit or route tests replace the external HTTP client with a fake object. |
| **Stub-tested** | The real client code runs over real HTTP against a local server that imitates the provider's API shape. This proves our request/response handling, not the provider's behaviour. |
| **Sandbox** | Exercised against the provider's own sandbox or test keys. **Not done.** |
| **Live-verified** | Exercised against the production provider API with real credentials and a successful recorded result. **Not done.** |

A feature can be Code + Mock-tested + Stub-tested and still be unproven in production.

## 1. Meta / Instagram

| Feature | Code | Mock | Stub | Sandbox | Live | Blocked by |
|---|---|---|---|---|---|---|
| OAuth connect (creator, brand) | Yes | Yes | No | No | **No** | Meta App Review, `META_APP_ID`/`SECRET` |
| OAuth state bound to session | Yes | Yes | n/a | n/a | n/a | — |
| Token encryption, expiry, refresh | Yes | Yes | No | No | **No** | Meta credentials |
| Profile + media sync | Yes | Yes | No | No | **No** | Meta credentials |
| Insights sync (reach, impressions, profile views) | Yes | Yes | No | No | **No** | Meta credentials |
| Per-post reach / impressions | Yes | Yes | No | No | **No** | Meta credentials; Meta omits unsupported metrics |
| Audience demographics | Yes | Yes | No | No | **No** | Meta credentials; Meta omits under threshold |
| Pagination, retry, rate-limit handling | Yes | Yes | No | No | **No** | — |
| Competitor Business Discovery | Yes | Yes | No | No | **No** | Authorised brand token |
| Live test suite | Yes | n/a | n/a | n/a | **No** | `ISG_RUN_LIVE_TESTS=1` + credentials |

## 2. Agents

| Feature | Code | Mock | Stub | Sandbox | Live | Notes |
|---|---|---|---|---|---|---|
| Rules engine answers | Yes | Yes | n/a | n/a | n/a | Deterministic, evidence-bound |
| Creator vs brand instructions | Yes | Yes | n/a | n/a | n/a | Separate system prompts |
| LLM client (OpenAI-compatible) | Yes | Yes | **Yes** (local HTTP server) | No | **No** | Retries, timeouts, error reporting |
| LLM answer mode | Yes | No | No | No | **No** | Needs `LLM_API_KEY`; `tests/test_live_llm.py` is opt-in |
| Fallback to rules on provider failure | Yes | Yes | Yes | n/a | n/a | Response carries `llm_error` |
| Conversation history | No | — | — | — | — | Not implemented |

The agents are **rules-first**. Calling them "AI agents" is only accurate when an LLM key is
configured and `mode` is `llm` in the response.

## 3. Matching

| Feature | Code | Mock | Stub | Sandbox | Live |
|---|---|---|---|---|---|
| Weighted scoring | Yes | Yes | n/a | n/a | n/a |
| Eight explainable factors | Yes | Yes | n/a | n/a | n/a |
| Trained model / embeddings | **No** | — | — | — | — |

This is fixed-weight rule-based scoring, labelled `rule_based_v2` in the response. It is not AI
matching and the UI must not claim otherwise.

## 4. Competitor intelligence

| Feature | Code | Mock | Stub | Sandbox | Live |
|---|---|---|---|---|---|
| Brand-defined competitor list | Yes | Yes | n/a | n/a | n/a |
| Manual refresh | Yes | Yes | No | No | **No** |
| Scheduled refresh job (daily) | **Yes** | Yes | No | No | **No** |
| Snapshot history and deltas | Yes | Yes | n/a | n/a | n/a |

The daily job is implemented (`refresh_competitors` kind, dedupe per brand per day) and tested for
enqueue, dedupe and failure reporting. It has never fetched live competitor data.

## 5. Payments

| Feature | Code | Mock | Stub | Sandbox | Live |
|---|---|---|---|---|---|
| Order creation | Yes | Yes | **Yes** | No | **No** |
| Checkout signature check | Yes | Yes | Yes | No | **No** |
| Provider status check before activation | Yes | Yes | Yes | No | **No** |
| Webhook signature + replay protection | Yes | Yes | Yes | No | **No** |
| Refund (admin, provider-first) | Yes | Yes | Yes | No | **No** |
| Payment failure handling | Yes | Yes | Yes | No | **No** |

The stub server is a local imitation of Razorpay's API. Passing those tests proves our code
handles that API shape; it does not prove Razorpay compatibility or that money moves.

## 6. Billing

| Feature | Code | Mock | Stub | Sandbox | Live |
|---|---|---|---|---|---|
| Plans and quotas | Yes | Yes | n/a | n/a | n/a |
| Activation only after verified payment | Yes | Yes | Yes | No | **No** |
| Cancellation | Yes | Yes | n/a | n/a | n/a |
| Expiry enforcement job | **Yes** | Yes | n/a | n/a | n/a |
| Entitlement downgrade after expiry | **Yes** | Yes | n/a | n/a | n/a |
| Renewal charging (auto-debit) | **No** | — | — | — | — |
| Renewal reminder notification | No | — | — | — | — |

Expiry is enforced: a paid plan past `expires_at` becomes `EXPIRED`, and quotas fall back to the
free tier. There is **no automatic renewal charge**; renewal requires a new payment because no
mandate is stored. Calling this "renewal automation" would be false.

## 7. PostgreSQL

| Feature | Code | Mock | Stub | Sandbox | Live |
|---|---|---|---|---|---|
| Adapter for every store | Yes | n/a | n/a | **Yes (local PG 17.12)** | No |
| FK enforcement, rollback recovery | Yes | n/a | n/a | Yes | No |
| Concurrent writes and atomic job claims | Yes | n/a | n/a | Yes | No |
| Column migration preserving rows | Yes | n/a | n/a | Yes | No |
| Webhook dedupe on PG | Yes | n/a | n/a | Yes | No |
| Production database | — | — | — | — | **No** |

12 integration tests pass against a locally installed PostgreSQL 17.12. That is stronger than a
mock and weaker than production: no managed database, failover, backup or restore has been tested.

## 8. Security

| Feature | Code | Mock | Stub | Sandbox | Live |
|---|---|---|---|---|---|
| OAuth state bound to owner | Yes | Yes | n/a | n/a | n/a |
| CSRF on state-changing routes | Yes | Yes | n/a | n/a | n/a |
| Tenant isolation (campaigns, orders, competitors) | Yes | Yes | n/a | n/a | n/a |
| Token encryption, fail-closed key policy | Yes | Yes | n/a | n/a | n/a |
| Webhook HMAC + replay protection | Yes | Yes | Yes | No | **No** |
| Rate limiting | Yes | Yes | n/a | n/a | n/a |
| Security headers / cookie flags | Yes | Yes | n/a | n/a | n/a |

## 9. Test suite

| Command | Result |
|---|---|
| `python -m unittest discover -s tests` | 195 tests, OK (18 skipped: 12 PostgreSQL, 6 live) |
| `TEST_DATABASE_URL=... python -m unittest tests.test_postgres` | 12 tests, OK on PostgreSQL 17.12 |
| `ISG_RUN_LIVE_TESTS=1 LLM_API_KEY=... python -m unittest tests.test_live_llm` | not run: no key |
| `ISG_RUN_LIVE_TESTS=1 IG_*` live Meta tests | not run: no credentials |

Live tests are opt-in. A token in the environment no longer triggers network calls, which is what
caused the earlier Unified Login failure on a machine without DNS access.

## 10. Not implemented

- Automatic renewal charging (needs a payment mandate).
- Renewal reminders by email.
- Email verification and password reset.
- Conversation history for the agents.
- Structured request logging and metrics.
- Backup and restore automation.
- Annual billing.

## 11. Blocked by external approval

1. **Meta App Review** and app credentials: OAuth, insights, audience, per-post metrics and
   competitor discovery cannot be verified without them.
2. **Razorpay KYC** and live keys plus a registered webhook endpoint.
3. **Production database and deployment**: a managed PostgreSQL instance and a Render deploy.

## 12. Runbook to turn "No" into "Yes"

```bash
# Meta
export META_APP_ID=... META_APP_SECRET=... TOKEN_ENCRYPTION_KEY=...
export ISG_RUN_LIVE_TESTS=1 IG_UNIFIED_ACCESS_TOKEN=...
python -m unittest tests.test_live_unified tests.test_live_dual -v

# LLM
export LLM_API_KEY=... LLM_MODEL=gpt-4o-mini
python -m unittest tests.test_live_llm -v

# Razorpay sandbox
export RAZORPAY_KEY_ID=rzp_test_... RAZORPAY_KEY_SECRET=... RAZORPAY_WEBHOOK_SECRET=...
export RAZORPAY_BASE_URL=https://api.razorpay.com/v1
# create a test order, pay with a test card, confirm the webhook arrives

# PostgreSQL
export TEST_DATABASE_URL=postgresql://... 
python -m unittest tests.test_postgres -v
```

Only after those commands succeed should any row in this file move to Live-verified.
