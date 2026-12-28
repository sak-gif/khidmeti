# Security & Data Protection — Khidmeti

This document maps the implementation to Mauritania law 2017-020 (personal data protection / APD) and records technical controls.

## 1) Legal / product principles

- **Data minimization**: only fields needed for marketplace operation (phone, name, city/profession/profile, request/offer/mission/payment metadata, messages, verification docs).
- **Purpose limitation**: data used for account operation, matching, mission/payment coordination, moderation, and legal/security obligations.
- **Consent**: registration requires explicit consent (`User.consent_at` timestamp recorded; consent checkbox required).
- **User rights**: privacy center (`/accounts/me/privacy/`) supports access/correction (personal info edit), portability/export (JSON download), and deletion request workflow.
- **Transparency**: public privacy policy at `/privacy/` (AR/FR) describes data, purposes, retention, rights, and contacts.

## 2) Personal data handled

| Data | Storage | Access |
|---|---|---|
| Phone, name, language, mode | `accounts_user` | owner, admins as needed |
| Consent timestamp | `accounts_user.consent_at` | owner/admin |
| Provider profile (city/profession/bio/WhatsApp/gallery) | `profiles_*` | public profile fields; owner/admin manage |
| Verification ID/diploma | `profiles/verification/` (private media) | owner provider + staff/superuser only |
| Requests/offers/missions | `requests_offers_*` | participants; limited public request listing rules |
| Direct-payment proof image + reference | `payments/proofs/` (private media) | client/provider participants + staff |
| Messages/images | `messaging_*`, `messages/images/` | conversation participants + staff |
| Moderation/deletion requests | `accounts_moderationaction`, `accounts_accountdeletionrequest` | staff/admin |

## 3) Access control

- Auth: Django session auth, custom phone user model.
- `@login_required` on sensitive views; staff dashboard guarded by `staff_required` (`is_staff`/superuser + active + not suspended).
- Object-level checks (IDOR defenses):
  - `mission_detail_view`: participant or staff only; non-participant authenticated users get 403.
  - Request detail: direct requests are not public; unauthorized users get 404.
  - Offer visibility: request owner/staff see all offers; other users see only their own offer.
  - Conversation/message image: participant or staff only.
  - Payment proof: client/provider participant or staff only.
  - Verification documents: owner provider or staff only.
  - Favorites/toggles: POST-only, authenticated, safe `next` redirect (`url_has_allowed_host_and_scheme`).
  - Dashboard dispute detail: staff only, disputed missions only.
- Suspended users are blocked by `SuspendedUserMiddleware` and `is_user_suspended()` checks; suspended/inactive providers are excluded from public search/detail.

## 4) File upload & media security

- Validation: extension allowlist + max size 5MB (`MAX_UPLOAD_BYTES`), max 5 images per request.
- Allowed raster images: jpg/jpeg/png/gif/webp. Verification docs also allow pdf/txt (kept byte-exact for legacy `.txt` IDs).
- SVG/HTML/script uploads rejected.
- Images re-encoded through Pillow (`ImageOps.exif_transpose`, resize max side, JPEG/PNG) to strip EXIF/metadata; tiny files below threshold keep original bytes.
- `media_view` serves files with resolved-path checks under `MEDIA_ROOT`; private prefixes require permission checks.
- Response headers for private files: `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`, `Content-Security-Policy: default-src 'none'; sandbox`; non-inline types served as attachment.
- Public media in DEBUG only through Django view; in production Nginx serves only safe public image types and proxies private media prefixes to Django.

## 5) Web security headers / transport

- `SecurityHeadersMiddleware` sets: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` (camera/mic/geolocation/payment disabled), `Cross-Origin-Opener-Policy: same-origin`.
- CSP: `default-src 'self'`; scripts limited to `self` + jsDelivr + per-request nonce (`CSPNonceMiddleware` adds `request.csp_nonce` and `Content-Security-Policy` header; templates use `nonce="{{ request.csp_nonce }}"`).
- Cookies: `HttpOnly` session/CSRF, `SameSite=Lax`, `Secure` when HTTPS enabled; session expires at browser close by default.
- Production guard: startup fails when `DEBUG=False` with insecure default secret.
- CSRF protection enabled (`CsrfViewMiddleware` + `{% csrf_token %}` on POST forms).

## 6) Abuse/rate limiting

- Login: per-account failed-attempt lockout (generic error messages) + per-IP throttling.
- Registration: per-IP throttling (429) to reduce spam account creation.

## 7) Backups / availability

- `manage.py backup_db` creates `pg_dump --format=custom --no-owner --no-privileges` archives, validates magic header, sets `0600` permissions, rotates old backups.
- `scripts/backup_daily.sh` uses `flock` to prevent concurrent runs.
- systemd timer/cron examples provided; backups stored under `DJANGO_BACKUP_DIR` (excluded from git).
- Restore runbook in `docs/DEPLOYMENT_GUIDE.md`.

## 8) Retention / deletion

- Account deletion request model records reason/status/admin handling.
- Completing deletion calls `delete_user_account`: anonymizes/removes personal data where business records must remain consistent; auto-closes related pending deletion requests.
- Admin action is audited through moderation/action records where applicable.

## 9) Residual risks / operational TODOs

- Real SMTP/WhatsApp/SMS delivery not configured by default; configure trusted providers before production notifications.
- Install HTTPS certificate and keep `DJANGO_SECURE_SSL=True` in production.
- Run `manage.py check --deploy` on production settings and monitor logs/backups.
- Review data-retention periods with legal counsel for APD compliance in the deployment context.
