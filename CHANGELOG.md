# Changelog

All notable changes to this project will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Added

- **Settings → AI from photo** (admins): pick a provider (OpenAI, OpenRouter, Google Gemini, Ollama, LM Studio, or any OpenAI-compatible endpoint), and the base URL and a vision model are filled in for you. Paste a key, or none for a local model, then **Test connection**: it sends a bundled sample photo through the real detection path and shows what came back, or the provider's error with a plain-language hint. Model names are suggested from the endpoint's `/models` list. It's off until you turn it on.
- The API key is stored on the server only, **encrypted at rest** with a key derived from `SECRET_KEY`. Responses show whether a key is set and its last four characters, never the key itself, and the key is redacted from provider error messages and never logged. Leaving the field blank keeps the key, and **Remove key** deletes it. A saved key is only ever sent to the server it was entered for.

### Changed

- Settings saved in the app take precedence over `VISION_API_BASE` / `VISION_API_KEY` / `VISION_MODEL`. Those env vars still work as the starting configuration, so existing deployments keep working with no changes. An unset `VISION_MODEL` still means `auto`.
- **AI from photo is now admin-only**, because every photo is billed to the provider account the admin set up. Members no longer see the mode, and `POST /api/items/detect-photo` returns 403 for them. On Add Item it appears only when it's set up; otherwise admins see a link to the setup screen.
- When a cloud provider is used, Settings and Add Item say that photos are sent to that provider. With Ollama, LM Studio or another address on your network, they stay local and no note is shown. `/api/auth/features` gains `vision` and `vision_local`.
- Detection is more forgiving:
  - The API key is optional, for Ollama and LM Studio.
  - When a server rejects JSON mode, detection retries without it.
  - Replies with JSON wrapped in markdown fences, prose or `<think>` blocks are understood.
  - Errors on Add Item explain what went wrong. For example: "HTTP 401: … The API key was rejected."
- Photo detection no longer blocks the API server while the model is thinking.
- `docker-compose.yml` maps `host.docker.internal` to the Docker host, so the Ollama and LM Studio presets work on Linux too.

## [2.4.0] — Unreleased

Homebox-style asset details: what things are worth, what's under warranty, the paperwork that goes with them, and reminders. Release notes: [docs/release-notes/v2.4.0.md](docs/release-notes/v2.4.0.md).

### Added

- Items: optional value, warranty and identification details — price each, purchase date, where it was bought, warranty end date, insured, manufacturer, model and serial number. They live in a collapsed **More details** section, so adding an item is as quick as before. Prices use the new `CURRENCY` setting (default `USD`).
- Value totals (price × quantity) on bin pages, per room on Places, and for the whole inventory on More, plus `GET /api/stats/value`.
- Warranty badge on items ("Warranty ends in 10 days" / "Warranty expired") and `warranty_before` / `warranty_after` / `has_value` filters on `GET /api/items`.
- Retiring an item as **Sold** records the sale price and buyer.
- **Insurance list (CSV)** export with make, model, serial, price, value and location; the regular CSV export and webhook/Sheets payloads include the new fields.
- Search matches manufacturer, model, serial number, vendor and custom field values.
- AI from photo also fills in the manufacturer and model when they're visible on the item.
- Items: **Photos & documents**. Add several photos and PDFs (manual, receipt, warranty card) to an item, pick which photo is the cover, and delete with a confirmation. Existing item photos are carried over automatically. Photos are still re-encoded with location data stripped; PDFs are checked by content and always download rather than open inside the app.
- **Custom fields**: admins define extra item fields under More (text, number, date, yes/no or link), reorder, rename or archive them. They appear under More details, are searchable, and are exported to CSV and the webhook by name.
- **Reminders**: a daily email digest of overdue check-outs and warranties that end within 30 days (configurable) or just ended. Borrowers get their own overdue items; admins get everyone's. Each reminder is sent once (overdue ones again each week), at 08:00 in the instance's `TZ` by default. The same reminders go to the webhook as `reminder.checkout_overdue`, `reminder.warranty_expiring` and `reminder.warranty_expired`. Admins can change the window and time, turn reminders off, or **Send reminders now** under More; everyone can choose which reminders they get under More → You.
- Home: **Overdue** and **Warranty soon** filters; overdue check-outs are badged in lists and on the item page. `overdue` filter on `GET /api/items`.

### Fixed

- Add Item: the **Bin** label now sits above its picker like the other fields.

---

## [2.3.1] — 2026-11-26

### Changed

- UI font: Inter Variable, self-hosted (no CDN, precached for offline use), replacing the OS-default `system-ui` stack as the primary typeface so the app renders identically across devices. `system-ui` stays as the fallback.

---

## [2.3.0] — 2026-11-24

### Added

- Label printing: a new `letter-8163` preset for Avery 8163 (4 × 2 in, 10 per sheet).

### Security

- `web` (nginx) now self-signs a TLS cert at startup and serves HTTPS only, instead of plain HTTP, closing a gap where traffic between the reverse proxy and this container was unencrypted on the LAN.

---

## [2.2.3] — 2026-11-16

### Fixed

- AI-from-photo detection: a single transient upstream failure (timeout, 5xx) now retries once after a short delay instead of failing immediately — helpful with a multi-provider router where one provider being slow or down shouldn't fail the whole request.

## [2.2.2] — 2026-11-16

### Fixed

- AI-from-photo detection: a weak or confused model occasionally echoed the prompt's JSON schema back as literal field values (e.g. Name becoming "short item name"). This is now detected and treated as a failed request instead of being written into the form.

## [2.2.1] — 2026-11-16

### Changed

- `VISION_MODEL` defaults to `auto`, so a router that supports it can fail over across providers if one is down or rate-limited.

## [2.2.0] — 2026-11-16

### Added

- Add Item: a new "AI from photo" mode. Take or choose a photo and a configurable vision API fills in Name, Category, Notes and Tags for you to review before saving. "Manual entry" stays the default, unchanged.

## [2.1.0] — 2026-11-16

### Added

- Item descriptions can be generated from a photo via a vision API. Disabled unless `VISION_API_BASE`/`VISION_API_KEY` are configured.

---

## [2.0.2] — 2026-11-11

### Fixed

- Sign-in rate-limit errors (`429 Too many codes requested` / `Too many attempts`) now include how many seconds until retry, instead of a bare "try again later."

## [2.0.1] — 2026-11-04

### Fixed

- Light theme: primary cyan darkened to `#08748f` and the "Checked out" badge to `#855600`, so button text, links and badges meet WCAG AA contrast (4.5:1). Dark theme unchanged.

---

## [2.0.0] — 2026-11-04

A rewrite with a smaller scope. Release notes: [docs/release-notes/v2.0.0.md](docs/release-notes/v2.0.0.md). To move your data, see [docs/migration-from-v1.md](docs/migration-from-v1.md).

### Added

- Three-container stack: Postgres, FastAPI API (`ghcr.io/nomi25home/kapaat-api`) and React PWA served by nginx (`ghcr.io/nomi25home/kapaat-web`), both for amd64 and arm64.
- Room › zone › bin hierarchy; items can exist without a bin and be bulk-moved later.
- Retire/restore for items and bins; retiring a bin moves or unassigns its contents.
- Check-out / check-in with optional due date and note; per-item history.
- Label PDFs: 48 × 30 mm tape label (default), Brother DK 62 mm, Avery L7160 and 5160, plain A4/Letter with crop marks; skip used positions; copies.
- Installable PWA with camera QR scanning (open, batch move, batch check-in) and read-only offline mode; light and dark themes.
- Email-code sign-in, invitations, per-person API tokens; optional OIDC and passkeys.
- Signed webhook outbox with ordered retries, plus a Google Sheets Apps Script guide.
- `scripts/import_v1.py` one-time importer from a v1 SQLite database; v1 QR label URLs still resolve.
- MIT `LICENSE`.

### Security

- Session writes require a CSRF token; API tokens are per person, hashed at rest, and read-only tokens can't write.
- Login codes are hashed, expire after 10 minutes, lock after 5 wrong attempts, and are rate-limited per email and IP; responses don't reveal whether an address has an account.
- Uploaded photos are re-encoded, which strips EXIF and location data; photos require sign-in.
- nginx sends a strict Content-Security-Policy and other security headers on every response.
- Signing out clears the offline inventory cache.

### Fixed

- Logo: the shelf dividers didn't render because their gradient used bounding-box units on straight lines.

### Removed

- SQLite/SQLCipher, Litestream, the n8n workflow and sync conflicts, two-way Sheets sync, XLSX export, `SERVICE_API_KEY`, server-rendered templates.

---

## [1.3.7] — 2026-10-27

### Fixed

- Header no longer overflows horizontally on narrow (≤ 600 px) screens.

### Changed

- Multi-label print sheets have a 3 mm gap between labels.
- Default label size is 48 × 30 mm, to fit under 48 mm tape.

---

## [1.3.6] — 2026-10-27

### Changed

- CI builds images for both `v1.2.3` and `1.2.3` tag formats; README recommends the `v` prefix.

---

## [1.3.5] — 2026-10-27

### Added

- CI lint job now verifies that `pyproject.toml` version matches the `VERSION` file, preventing silent version drift.

---

## [1.3.4] — 2026-10-27

### Fixed

- `docker-compose.yml` now passes `AUTH_SECRET_KEY` and `BASE_URL` via env-var substitution so the app starts correctly without a `RuntimeError`.
- README "Building from source" `docker run` example now includes `-e AUTH_SECRET_KEY=$(openssl rand -base64 32)`.
- `pyproject.toml` version and `CHANGELOG.md` synchronized to match the v1.3.3 release.

---

## [1.3.3] — 2026-10-27

### Fixed

- `docker-compose.yml` now passes `AUTH_SECRET_KEY` and `BASE_URL` via env-var substitution so the app starts correctly out of the box.
- README "Building from source" `docker run` example now includes `-e AUTH_SECRET_KEY=$(openssl rand -base64 32)`.
- `pyproject.toml` version synchronized to `1.3.3`.

---

## [1.3.2] — 2026-10-27

### Fixed

- README quick-start generates `AUTH_SECRET_KEY` automatically and documents it as required for Docker Compose.
- Single-bin QR view now uses the server-computed `qr_url` instead of a hardcoded developer IP.
- Removed global `# ruff: noqa` from `app.py`; all Ruff findings addressed.
- CI smoke-test step added before pytest; `PHOTOS_DIR` set to `/tmp/smoke-photos` to avoid `/data` permission error on CI runners.
- Restore documentation includes concrete shell commands for both `.zip` (UI backup) and `.tar.gz` (shell backup) formats; Alpine restore example adds `apk add --no-cache unzip`.

---

## [1.3.1] — 2026-10-27

### Fixed

- All HTML routes (`/`, `/login`, `/scan/{bin_id}`, and OTP error paths) returned HTTP 500 due to a breaking API change in Starlette 1.7.0: `TemplateResponse` now requires `request` as its first positional argument rather than a key inside the context dict. Updated all 8 call sites in `app.py`. (#15)

---

## [1.3.0] — 2026-10-27

This release completes a full security audit remediation (25 findings across 4 PRs), adds horizontal QR label printing, and ships a manual release test plan.

### Security

- **CRITICAL** — Added `require_admin` to `GET /api/backup`, `GET /api/backup/download`, `GET /export/{file_type}`, and `POST /add-item`; these routes were previously unauthenticated
- **CRITICAL** — `GET /api/backup/retention` converted from a destructive unauthenticated GET (called `unlink()`) to a safe read-only listing; deletion moved to the existing `POST /api/backup/retention` (admin-only)
- **CRITICAL** — Fixed OIDC `auth_callback` missing `return` statement — successful Authentik logins were returning HTTP 200 null body instead of redirecting to the dashboard
- **HIGH** — SQLCipher import failure now raises `RuntimeError` instead of silently clearing `DB_ENCRYPTION_KEY` and continuing with unencrypted SQLite
- **HIGH** — OTP generation replaced `random.randint` with `secrets.randbelow(1_000_000)` (cryptographically secure)
- **HIGH** — OIDC rate limiter now expires attempt records after a 15-minute window; counters no longer accumulate forever
- **HIGH** — `time.sleep()` in async handlers replaced with `await asyncio.sleep()` (was blocking the event loop)
- **HIGH** — CSRF middleware blanket `/api/` exemption replaced with a precise Bearer/`X-API-Key` header check (PR #5)
- **HIGH** — n8n webhook `verify=False` removed; added `N8N_CA_BUNDLE` env var for private CA support
- **MEDIUM** — Added `require_read` to `GET /api/sync-conflicts`, `GET /api/tag-colors`, and `GET /photos/{filename}`
- **MEDIUM** — Startup now logs a WARNING when `SERVICE_API_KEY` is unset, making open-mode explicit in container logs
- **LOW** — CSV and XLSX export now prefix formula-injection characters (`=`, `+`, `-`, `@`, tab, CR) with `'` via `_sanitize_cell()`
- **LOW** — DB migration `OperationalError` handling narrowed to only swallow `"duplicate column name"`; all other errors re-raise

### Added

- `GET /bin/{bin_id}` redirect route → `GET /scan/{bin_id}` for QR deep-link backward compatibility (printed labels using `/bin/` now resolve correctly)
- `N8N_CA_BUNDLE` env var for custom CA bundles when n8n uses a private TLS certificate
- Startup WARNING log when `SERVICE_API_KEY` is unset (open-mode notice)
- `docs/release-test-plan.html` — standalone interactive manual test checklist (40 test cases, 8 areas; open in any browser, no server required)
- pytest job added to CI — runs the full test suite before the Docker build step

### Changed

- QR label print layout changed from vertical (QR top, name below) to horizontal (QR left, name right); landscape labels use full height for QR; square labels use 62% width for QR
- Default label size preset changed to `2.75" × 1.5"` (tiles 3 × 7 = 21 labels per A4 sheet)
- `.gitignore` expanded to a standard Python project ignore file (covers `.env`, `*.db`, `__pycache__/`, `.venv/`, `/data/`, etc.)
- `.env.example` `AUTH_SECRET_KEY` changed from a shipped default value to a blank field with `openssl rand -base64 32` generation instruction
- GitHub Actions pinned to Node.js 24 compatible versions (`actions/checkout@v4.2.2`, `actions/setup-python@v5.3.0`)
- README expanded with authentication docs, full env var reference, auth-annotated API table, current DB schema, and link to test plan
- Removed duplicate `docker-publish.yml` workflow; `release.yml` retained

### Fixed

- Version inconsistency between `VERSION` file and `app.py` default resolved (unified to `1.3.0`)

---

## [1.2.2] — 2026-10-23

### Fixed
- Email gate at login: `ALLOWED_EMAILS` whitelist, `BLOCKED_EMAILS` blacklist; blocklist wins if both set; all users (including admins) must pass; non-matching → 403
- Backoff algorithm on repeated auth failures from one IP: 0s → 5s → 15s → 30s → 60s capped
- Admin = Authentik group (`ADMIN_GROUP`), checked at login and on every mutating request; email gate runs first
- `sync-row` now requires `N8N_WEBHOOK_SECRET` query parameter; acts as `SERVICE_USER_SUB`; bypasses email gate
- Added deterministic update path for `/api/sync-row` (mode=update); sheet→app sync now supports modifies, not just inserts
- Conflict detection now populates `sync_conflicts` table when sheet and app disagree; `/api/sync-conflicts` banner now shows real mismatches

### Changed
- Non-admins are view-only; admins may edit. Email gate applies to everyone.
- `sync_conflicts` table is no longer dead — it is populated on actual conflicts.

### Added
- `ALLOWED_EMAILS`, `BLOCKED_EMAILS` env vars (documented in `.env.example`)
- `ADMIN_GROUP` env var (default `admins`)
- `N8N_WEBHOOK_SECRET`, `SERVICE_USER_SUB` env vars
- Backoff delay on auth failures
- `sync_conflicts` population on `/api/sync-row` conflict
- `test_non_admin_denied_on_mutating_route` test

### Security
- Authentik group membership is revocable — change membership in Authentik, next login takes effect
- All auth failures sleep before responding, denying timing side-channels
- Whitelist is active only when non-empty; empty = whitelist off
- Blacklist wins over whitelist when both are configured

---

## [1.2.1] — 2026-10-22

### Fixed
- `/api/sync-row` now honors an incoming `item_id`: if the item already exists it is skipped instead of inserting a duplicate row (`sync-row-skip-existing` audit entry).
- Dashboard banner now shows unresolved sync conflicts from `/api/sync-conflicts`, with per-conflict "Mark resolved" buttons.
- Backup retention is now enforced on every backup download, not only on manual `/api/backup/retention` trigger.
- Audit rows are no longer silently dropped: `log_audit()` commits its own row, and `bulk_tag` audit calls survive rollback.
- `PATCH /update-item/{id}` now rejects a missing or invalid `version` field (400) instead of silently succeeding — the optimistic lock is no longer vacuous.

### Added
- `audit_log` and `sync_conflicts` tables (migration v3).
- `version` column on `items` for optimistic locking (migration v2).
- Migration registry (`_migrate_v1`/`v2`/`v3`) — no raw `ALTER TABLE` outside the registry.
- `/api/backup/retention` and `/api/sync-conflicts` endpoints.

## [0.1.0] — 2025-10-20

### Added
- Multi-level location hierarchy: Zone → Room → Shelf → Bin
- Multi-select filter chips for Zone, Room, and Box
- Items table with photo thumbnails, name, category, qty, location, and tags
- Inline item editing (name, category, quantity, tags)
- Move items between bins — single item and bulk
- Bulk tag add / remove across multiple selected items
- Per-tag color coding with a swatch palette picker
- Tag filter (multi-select) in the filter bar
- Per-item and per-bin photo upload and full-screen zoom
- QR code labels per bin — print and mobile scan view
- Full-text search across name, category, box ID, and tags
- CSV and XLSX inventory export
- Google Sheets sync via optional n8n webhook (inbound + outbound)
- Edit bin metadata (zone, room, shelf, container description)
- `PATCH /update-bin` and `POST /api/move-items` API endpoints
- Environment-variable configuration (`BASE_URL`, `N8N_WEBHOOK_URL`, `DB_PATH`, `PHOTOS_DIR`, `APP_TITLE`)
- MIT License, `.env.example`, `.dockerignore`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`

[Unreleased]: https://github.com/nomi25home/kapaat/compare/v1.3.1...HEAD
[1.3.1]: https://github.com/nomi25home/kapaat/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/nomi25home/kapaat/compare/v1.2.5...v1.3.0
[1.2.2]: https://github.com/nomi25home/kapaat/compare/v1.2.1...v1.2.2
[1.2.1]: https://github.com/nomi25home/kapaat/compare/v1.2.0...v1.2.1
[0.1.0]: https://github.com/nomi25home/kapaat/releases/tag/v0.1.0
