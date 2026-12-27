# خدمتي — Khidmeti

Local Mauritanian platform connecting clients with service providers. Built with Django, PostgreSQL, Bootstrap 5 (RTL), and pytest.

## Setup

1. Create and activate a Python virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Type your PostgreSQL password in `.env` on the line `POSTGRES_PASSWORD=...` (the file is excluded from Git; `.env.example` is the tracked template). The database and user are both named `khidmeti`.

3. Apply migrations and start the server:

```bash
python manage.py migrate
python manage.py runserver
```

4. Create an administrator:

```bash
python manage.py createsuperuser
```

Administrators log in with a Mauritanian phone number (`+222` + 8 digits), not an e-mail address.

## Tests

```bash
pytest
```

## Structure

- `accounts` — custom phone-based `User` model (`AUTH_USER_MODEL`)
- `profiles` — providers, gallery, verification
- `catalog` — categories, professions, cities, moughataas, neighborhoods
- `requests_offers` — requests, offers, missions, payments
- `messaging` — conversations and messages
- `reviews` — ratings and reports
- `notifications` — on-site notifications
- `dashboard` — administration and statistics

Arabic is the default language (RTL); French is the second language (LTR). The design system style guide is available at `/style-guide/`.
