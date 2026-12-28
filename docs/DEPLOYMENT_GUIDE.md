# Deployment Guide — Khidmeti

This guide deploys Khidmeti (Django 5.2 + PostgreSQL + Gunicorn + Nginx) on Ubuntu 24.04.

## 1) System packages

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip postgresql postgresql-contrib nginx certbot python3-certbot-nginx git
```

## 2) PostgreSQL

```bash
sudo -u postgres psql
```

```sql
CREATE USER khidmeti WITH PASSWORD 'REPLACE_WITH_STRONG_PASSWORD';
CREATE DATABASE khidmeti OWNER khidmeti;
GRANT ALL PRIVILEGES ON DATABASE khidmeti TO khidmeti;
\q
```

## 3) Application install

```bash
sudo mkdir -p /srv/khidmeti
sudo chown "$USER":"$USER" /srv/khidmeti
cd /srv/khidmeti
# copy project source here (git clone / rsync)
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` (minimum required in production):

```env
DJANGO_DEBUG=False
DJANGO_SECRET_KEY=<long-random-secret>
DJANGO_ALLOWED_HOSTS=khidmeti.example.mr
DJANGO_CSRF_TRUSTED_ORIGINS=https://khidmeti.example.mr
DJANGO_SECURE_SSL=True
DJANGO_SSL_REDIRECT=False
DJANGO_TRUST_PROXY=True
DJANGO_SESSION_EXPIRE_AT_BROWSER_CLOSE=True
POSTGRES_DB=khidmeti
POSTGRES_USER=khidmeti
POSTGRES_PASSWORD=<strong-db-password>
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
DJANGO_BACKUP_DIR=/srv/khidmeti/backups
DJANGO_BACKUP_KEEP=14
```

Notes:
- `DJANGO_SSL_REDIRECT=False` because Nginx performs the HTTP→HTTPS redirect; keep Django redirect off behind a reverse proxy to avoid loops.
- `DJANGO_TRUST_PROXY=True` only when Nginx sets `X-Forwarded-For`/`X-Forwarded-Proto` as in the example config.
- Never commit `.env`.

## 4) Migrate, static files, admin

```bash
cd /srv/khidmeti
.venv/bin/python manage.py migrate
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/python manage.py compilemessages
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py check
```

Admin login uses a Mauritanian phone number (`+222` + 8 digits), not email.

## 5) Gunicorn (systemd)

```bash
sudo useradd --system --group --home /srv/khidmeti khidmeti || true
sudo mkdir -p /srv/khidmeti/media /srv/khidmeti/backups
sudo chown -R khidmeti:www-data /srv/khidmeti
sudo chmod 750 /srv/khidmeti /srv/khidmeti/backups
sudo cp /srv/khidmeti/deploy/khidmeti.service /etc/systemd/system/khidmeti.service
sudo systemctl daemon-reload
sudo systemctl enable --now khidmeti
sudo systemctl status khidmeti
```

The unit runs Gunicorn on the Unix socket `/run/khidmeti/khidmeti.sock` (`umask 007`, user `khidmeti`, group `www-data`).

## 6) Nginx + HTTPS (Let’s Encrypt)

```bash
sudo cp /srv/khidmeti/deploy/nginx-khidmeti.conf.example /etc/nginx/sites-available/khidmeti
sudo ln -s /etc/nginx/sites-available/khidmeti /etc/nginx/sites-enabled/khidmeti
sudo nginx -t
sudo systemctl reload nginx
sudo certbot --nginx -d khidmeti.example.mr
```

The example Nginx config includes:
- HTTP→HTTPS redirect and ACME challenge.
- TLS 1.2/1.3, gzip, `client_max_body_size 6m`.
- `/static/` served directly.
- **Private media protection (critical):** `location ^~ /media/profiles/verification/`, `/media/payments/proofs/`, `/media/messages/images/` are proxied to Django so `profiles.views.media_view` enforces authentication/ownership/staff checks. Do not serve these paths as public files.
- Public `/media/` is restricted to safe image types with `X-Content-Type-Options: nosniff` and `Content-Security-Policy: default-src 'none'; sandbox`.

## 7) Daily backups (systemd timer or cron)

Manual run:

```bash
cd /srv/khidmeti
.venv/bin/python manage.py backup_db
# or
./scripts/backup_daily.sh
```

Systemd timer (recommended):

```bash
sudo cp /srv/khidmeti/deploy/khidmeti-backup.service /etc/systemd/system/
sudo cp /srv/khidmeti/deploy/khidmeti-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now khidmeti-backup.timer
systemctl list-timers --all | grep khidmeti
```

Cron alternative (do not install a user crontab blindly in shared environments):

```bash
sudo cp /srv/khidmeti/deploy/khidmeti-backup.cron.example /etc/cron.d/khidmeti-backup
```

Backup behavior:
- `pg_dump --format=custom --no-owner --no-privileges` to `backups/khidmeti_YYYYMMDD_HHMMSS.dump` (`.partial` then atomic rename).
- Password passed via `PGPASSWORD` env (never argv). File mode `0600`, backups dir `0700`.
- Validates `PGDMP` header and size; keeps last `DJANGO_BACKUP_KEEP` dumps (default 14).

Restore runbook (destructive — restores into target DB):

```bash
# 1) stop app
sudo systemctl stop khidmeti
# 2) restore (example creates a clean DB first)
sudo -u postgres dropdb --if-exists khidmeti_restore_test
sudo -u postgres createdb -O khidmeti khidmeti_restore_test
PGPASSWORD="$POSTGRES_PASSWORD" pg_restore --clean --if-exists --no-owner --no-privileges \
  -h 127.0.0.1 -U khidmeti -d khidmeti_restore_test /srv/khidmeti/backups/khidmeti_YYYYMMDD_HHMMSS.dump
# 3) point app to restored DB (or swap DB names) then start
sudo systemctl start khidmeti
```

Test restores on a non-production database first.

## 8) Firewall

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
```

PostgreSQL (`5432`) must not be exposed publicly.

## 9) Post-deploy checks

```bash
curl -i https://khidmeti.example.mr/health/
.venv/bin/python manage.py check --deploy
```

Confirm `/health/` returns `{"status":"ok"}` and security headers/CSP are present.
