# Changelog

## 2026-12-08 — Viewer polish

### Added
- Recent lookups on the homepage: the last eight viewed profiles, stored only in
  the visitor's browser, with a clear button.
- Story-style gradient ring around profile avatars.

## 2026-12-08 — Trust Centre, FAQ pages and lavender identity

### Added
- Trust Centre at `/trust/` covering data collection, request handling, storage,
  cookies, retention, third parties, restrictions, availability and security.
- Localised FAQ pages at `/{lang}/faq/` with FAQPage structured data, plus a
  `/faq/` redirect to English.
- Footer links for Trust Centre and the FAQ page.

### Changed
- Palette moved to lavender `#F6DDF8`, sunset orange `#F26B38`, coral `#E94B83`,
  charcoal `#28202D`, light grey `#F4F3F6` and soft orange `#FFE5D8`.

## 2026-12-08 — InstaStoryGo rebrand

### Added
- About, Contact, Privacy Policy and Terms pages at `/about/`, `/contact/`,
  `/privacy/` and `/terms/`, with canonical URLs, page-level JSON-LD and sitemap
  entries.
- `CONTACT_EMAIL` setting; when unset, the contact page says so instead of
  showing a fake address.
- Homepage privacy section and an honest note on what "anonymous" means.

### Changed
- Brand renamed to InstaStoryGo with the orange/coral/navy palette; CSS tokens
  and favicon updated.
- Hero copy: "Curiosity starts here." / "Stories. Anytime. Anonymously." and the
  primary button now reads "Search Stories", translated across all five locales.
- Gradient buttons and step badges use navy text for readable contrast on the
  lighter palette.

### Fixed
- Footer links to About, Contact, Privacy and Terms no longer 404; they were
  previously missing routes that the username router would have swallowed.

## 2026-12-08

### Added
- Railway deployment: `$PORT`-aware Dockerfile, `railway.json` healthcheck and
  single-replica policy, `/data` volume convention, and `docs/DEPLOY_RAILWAY.md`.

### Fixed
- App tests no longer use production stores or the live provider; they run in a
  temporary directory and stay offline. `data/lookups.db` is no longer written by tests.
- Profile pages no longer emit hreflang links to unrelated landing pages.

### Added
- JSON-LD: WebSite and Organization sitewide, ProfilePage/Person on profiles.
- Open Graph `site_name`, `locale`, `profile` type; Twitter card metadata.
- Sitemap `lastmod`, priorities and hreflang alternates with `x-default`.
- Gzip compression for responses over 500 bytes.
- One-day cache for `/static/` assets and basic security headers
  (`X-Content-Type-Options`, `Referrer-Policy`, `X-Frame-Options`).
- `docs/AUDIT.md` with capabilities, limitations, costs and roadmap.

### Earlier
- Dual Unified Login + Business Discovery provider with strict fallback.
- Unified Login OAuth and Instagram Login OAuth.
- Token store, TTL cache, rate limiting, download proxy, five languages.
