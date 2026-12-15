# Changelog

## Unreleased — second audit: verification honesty and missing features

### Test gating
- Live network tests now require `ISG_RUN_LIVE_TESTS=1`; a stray token no longer makes the suite
  fail on DNS. Affects all four Meta live tests.

### LLM
- Real OpenAI-compatible client: configurable base URL, model, timeout, max tokens, retries on
  429/5xx with `Retry-After`, and explicit error reporting (`last_error`, `last_status`).
- `probe()` health check and `GET /api/ai/status`.
- `ask()` returns `llm_error` when it falls back to rules.
- Six tests run the client over real HTTP against a local server; a live test is opt-in.

### Jobs
- `refresh_competitors` job, daily per brand, deduplicated; manual refresh shares the same code.
- `subscription_expiry` and `order_expiry` jobs.
- `enqueue_daily_jobs` covers syncs, competitor refresh and both expiry jobs.

### Billing
- Subscriptions get `expires_at`; paid plans last 30 days.
- `expire_due`, `renewals_due`, `entitlement` (downgrade to free), `expire_orders`.
- Quotas now use the entitlement, so an expired plan loses paid limits.
- No automatic charging: renewal requires a new payment.

### Payments
- Payment status is confirmed with the provider before activation.
- Webhook replay protection through `webhook_events`.
- Admin operations page (`/admin/jobs`) with job queue and refund action.
- Refund calls the provider first and only then changes local state.
- `RAZORPAY_BASE_URL` allows a sandbox or stub server.

### Insights
- Per-post reach and impressions are fetched and stored as `API_VERIFIED` metrics.
- Content report shows reach when available and explains when Meta does not return it.

### PostgreSQL
- Fixed `RETURNING id` for tables without an `id` column (webhook events).
- Added tests: column migration preserving rows, unicode/audit round trip, concurrent job claims,
  webhook dedupe, order expiry. 12 tests pass on PostgreSQL 17.12.

### Security and end-to-end
- Brands can no longer open another brand's campaign page.
- Tests: CSRF rejection, role escalation, cross-tenant campaign and order access, AI status auth,
  and a full campaign → application → collaboration → payment flow.

### Documentation
- `FEATURE_STATUS.md` rewritten with separate Code / Mock / Stub / Sandbox / Live columns and an
  explicit list of what is not verified.

## Previous — repository audit and gap closure

### Security
- OAuth state is now bound to the authenticated owner; a state issued for another account is rejected with 403 and audited.
- Token encryption refuses to operate when no key is configured instead of silently using a development default.
- Added token expiry tracking, refresh support and revocation status.
- PostgreSQL adapter rolls back after a failed statement so one bad query cannot poison the connection.

### Meta integration
- `sync_account` stores real account ID, username and account type; adds `following` and `media_count`.
- Added pagination (up to 10 pages), retry with backoff on 429/5xx, and explicit rate-limit detection.
- Added audience demographic capture where Meta returns it.
- Sync failures and last successful sync are recorded per account.

### Jobs
- New `app/jobs.py`: persistent queue, atomic claims, retry with backoff, stale-job recovery, dedupe keys.
- Daily per-account sync scheduling on startup, plus manual sync.

### Intelligence
- New `app/insights.py`: audience report, content report, evidence-backed recommendations.
- Creator and brand agents now have separate system instructions and tool sets.
- Matching v2: eight explainable factors including budget fit and audience compatibility; labelled `rule_based_v2`.
- New `app/competitors.py`: brand-defined competitors with Business Discovery capture and snapshot history.

### Payments
- New `app/payments_gateway.py`: Razorpay orders, checkout signature verification, webhook verification, refunds.
- `subscription_orders` table; a plan activates only through `mark_paid` after server-side verification.
- Self-service plan change without payment is refused.
- `/webhooks/razorpay` endpoint with signature check.

### Database
- PostgreSQL verified against a real server (7 integration tests): FK enforcement, concurrency, atomic claims, rollback recovery.
- Added `ensure_column` migration helper for SQLite and PostgreSQL.

### Tests
- Added `tests/test_payments_jobs.py`, `tests/test_insights_competitors.py`, `tests/test_postgres.py`.
- Suite: 163 tests.
