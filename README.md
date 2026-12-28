# خدمتي — Khidmeti

Local Mauritanian platform connecting clients with service providers. Built with Django, PostgreSQL, Bootstrap 5 (RTL), and pytest.

## Setup

1. Create and activate a Python virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Copy `.env.example` to `.env` and set real values (especially `POSTGRES_PASSWORD`, and in production `DJANGO_SECRET_KEY` / `DJANGO_DEBUG=False` / hosts / SSL). `.env` is git-ignored.

3. Apply migrations and start the server:

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver
```

4. Create an administrator:

```bash
.venv/bin/python manage.py createsuperuser
```

Administrators log in with a Mauritanian phone number (`+222` + 8 digits), not an e-mail address.

## Key URLs

- `/` home, `/search/` provider search, `/style-guide/`
- `/requests/` requests, `/messages/` messaging, `/dashboard/` staff moderation
- `/privacy/` privacy policy (AR/FR), `/accounts/me/privacy/` privacy center (export/delete request)
- `/health/` health check

## Tests

```bash
.venv/bin/pytest -q
```

## Security / operations

- Security headers + CSP nonce middleware, CSRF-protected forms, login/register throttling.
- Private media (verification docs, payment proofs, message images) served only through permission-checked Django views.
- Daily PostgreSQL backup command: `.venv/bin/python manage.py backup_db` (also `scripts/backup_daily.sh`, systemd/cron examples in `deploy/`).
- Production templates: `deploy/khidmeti.service`, `deploy/nginx-khidmeti.conf.example`, `deploy/khidmeti-backup.timer`.

## Documentation

- [Deployment guide](docs/DEPLOYMENT_GUIDE.md)
- [User guide (AR/FR)](docs/USER_GUIDE.md)
- [Security & data protection](docs/SECURITY_AND_DATA_PROTECTION.md)
- [Test report](docs/TEST_REPORT.md)

## Structure

- `accounts` — custom phone-based `User` model (`AUTH_USER_MODEL`), privacy/deletion
- `profiles` — providers, gallery, verification, protected media
- `catalog` — categories, professions, cities, moughataas, neighborhoods
- `requests_offers` — requests, offers, missions, direct payments/disputes
- `messaging` — conversations and messages
- `reviews` — ratings and reports
- `notifications` — on-site notifications
- `dashboard` — administration and statistics

Arabic is the default language (RTL); French is the second language (LTR).