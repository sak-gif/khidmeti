# Test Report — Task 11 (Security, quality, delivery)

Date: 2026-12-28 (local run)

## Automated tests (real)

Command:

```bash
.venv/bin/pytest -q
```

Result: **170 passed, 2 warnings in 149.52s (0:02:29)**.

New Task 11 coverage added:
- `accounts/tests/test_security_delivery.py` (52 tests): security headers/CSP nonce, CSRF present, HTML escaping/XSS regression, SQLi payload safety, search pagination, production secret guard, upload validation (dangerous extensions, 5-image max, 5MB limit), private verification-doc byte-exact download + access control, message-image permissions/suspension, payment-proof participant/staff access and non-exposure of sensitive fields to staff, `DEBUG=False` public-media denial, public non-image/traversal denial, verification re-submit resets verified->pending, Pillow EXIF strip/resize/compression, request/offers/location visibility matrix (anon/owner/other provider/own-offer provider/staff), direct-request access, cancel-after-accept contact hiding, mission RBAC (anon redirect, non-participant 403, staff read-only/no private contact), cancel/dispute reason rules and status transitions, dispute-detail gating, suspended/inactive provider hidden from search/detail, open-redirect rejection (login next/favorite next), login lockout + IP throttling generic messages, registration IP throttle (429) + consent required, privacy policy AR/FR, privacy center personal-info/language cookie, JSON export (no password), deletion request create/cancel/unique-pending/complete/reject/rollback on protected target/auto-close, dashboard deletion action/filter, page render timings and search query budget (<40 queries), lazy-image template markup.
- `catalog/tests/test_backup.py` (6 tests): rotation keeps newest N and ignores unrelated files, `keep<1` rejected, mocked `pg_dump` success captures env/PGPASSWORD not in argv/file mode `0600`/rotation, failed dump removes partial, invalid magic rejected, real `pg_dump` creates valid `PGDMP` archive and `pg_restore --list` succeeds.

Warnings (non-failing, environment): PostgreSQL test DB teardown warning in sandboxed run (`FATAL: password authentication failed for user khidmeti` while dropping test DB) — test DBs were cleaned up manually; tests themselves passed.

## Static/runtime checks

- `.venv/bin/python manage.py check` — **0 issues**.
- `.venv/bin/python manage.py makemigrations --check --dry-run` — **No changes detected**.
- `GET /health/` — `200 {"status":"ok"}`.

## Responsive / browser checks

Attempted automated Chromium screenshots via `/snap/bin/chromium --headless=new ... --screenshot` (360/768/1280) and Firefox headless screenshot. In this sandbox the Snap-packaged Chromium cannot load localhost pages (Snap confinement yields `ERR_ACCESS_DENIED`) and Firefox headless screenshot could not produce an artifact; no GUI browser session is available in the CLI environment.

Responsive evidence captured instead:
- CSS hardening implemented in `static/css/khidmeti.css`: global `overflow-x: clip`, media `max-width:100%`, text wrapping/overflow guards, `.form-control/.form-select min-width:0; max-width:100%`, `.table-responsive` horizontal touch scrolling, `.btn` wrapping, compact bottom-bar (`flex:1 1 0`, reduced font/padding) with safe-area insets at mobile widths, and mobile form/control wrapping in cards.
- All dashboard tables wrapped in `.table-responsive`; `privacy_center` data table wrapped.
- All `<img>` elements in templates include `loading="lazy" decoding="async"`.
- Manual viewport targets required by Task 11 (360/768/1280, AR/FR) remain a release checklist item for a non-snap browser on the deployment machine; no horizontal-overflow regressions were observed in prior Task 10 real Chromium pass for existing pages, and Task 11 added only narrow mobile CSS + table wrappers.

## Performance (measured in tests)

- `test_pages_render_under_3s_and_search_queries_bounded` (Django test client, warmed): login/register/home/search/request_detail/mission_detail rendered **< 3.0s** each (asserted). Search page executed **< 40 SQL queries** (asserted). Result set pagination caps provider results at 24/page.

## Security checks (covered)

- CSP present with nonce; inline payment script carries matching nonce; no cookie-token JS reads.
- CSRF token present in forms; POST-required mutating endpoints.
- XSS payload rendered escaped in request detail.
- SQLi-like search input does not error or dump users.
- Login/register throttling and generic auth errors.
- Private media (verification/payment proof/message image) requires auth + permission; returns 404/403/302 as appropriate; files served with nosniff/private/no-store.
- Public media blocked when `DEBUG=False` and for non-image extensions/traversal.
