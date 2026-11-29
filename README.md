# Campus Compass

**Live Demo:** [Campus Compass](https://campus-compass-rkac.onrender.com/)

**GitHub:** [aryan23123/campus-compass](https://github.com/aryan23123/campus-compass)

Campus Compass is a Django campus directory and private timetable planner. It currently has a complete official-contact directory for LPU Phagwara and starter profiles for nine additional universities.

## Features

- Explore campus listings by campus, category, area, and search.
- Responsive Campus Compass identity with a custom compass logo, matching favicon, and accessible navigation.
- Server-rendered emergency Help page, with phone links and official sources.
- Student place suggestions and evidence reviewed by campus moderators in Django Admin.
- Private timetable screenshot extraction using Tesseract OCR, with editable review before saving.
- Personal timetables, campus-verified community agreement, disputes, and schedule history.
- Fictional local testing accounts and sample timetable screenshots.

## Technology

- Python 3.14 and Django 6.1
- SQLite for local development; PostgreSQL when `DATABASE_URL` is configured
- Pillow and pytesseract, using the Tesseract system executable
- Gunicorn and WhiteNoise in production
- Render Docker web service and Neon PostgreSQL database

## Local setup (macOS)

```sh
cd "/Users/arrw/Django/Campus Compass"
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
brew install tesseract
python manage.py migrate
python manage.py seed_campus
python manage.py runserver
```

Open <http://127.0.0.1:8000/>. Local development uses `db.sqlite3` unless `DATABASE_URL` is explicitly set. Run `python manage.py seed_demo` to create local-only demo accounts and synthetic images. **Never run that command in production.** Demo memberships cannot submit shared timetable votes. Demo passwords are intentionally not documented here.

To create a local administrator, run `python manage.py createsuperuser`, then visit `/admin/`.

## Configuration

| Variable | Required | Purpose |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Production | Secret Django signing key. Required with `DEBUG=False`; never commit it. |
| `DJANGO_DEBUG` | Production | Set to `false` on Render. Local default is `true`; Render default is `false`. |
| `DATABASE_URL` | Production | Neon's direct (non-pooled) PostgreSQL connection URL. SSL is required. |
| `DJANGO_ALLOWED_HOSTS` | Optional | Comma-separated additional allowed hosts. Render's assigned hostname is read automatically. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Optional | Comma-separated origins; Render's HTTPS origin is read automatically. |

With `DATABASE_URL` absent, Django uses local SQLite. With it present, Django configures PostgreSQL with SSL, connection health checks, and server-side cursors disabled. Use Neon's **direct, non-pooled** connection URL because migrations run as the free Render container starts. No PostgreSQL server or credentials are needed for local SQLite development.

For local PostgreSQL testing, set `DATABASE_URL` in your shell without placing the connection string in source control. Keep `.env` files private; `.gitignore` excludes them.

## Migrations, seed data, and tests

```sh
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py seed_campus
python manage.py test
```

`seed_campus` safely creates the public university, campus, categories, and official LPU contacts. Re-running it preserves existing moderator edits. Production startup runs migrations and this public-data seed; it never creates demo accounts.

Timetable screenshots are read and OCR-processed in memory, then discarded. The application stores confirmed timetable fields and an image fingerprint for duplicate warnings, not uploaded image files. No persistent media storage is required. Install Tesseract on macOS with `brew install tesseract`; the production Docker image installs Tesseract and English language data.

## Deployment architecture

```text
GitHub (main) ──auto-deploy──> Render Free Docker web service
                                      │
                                      ├── Django + Gunicorn
                                      ├── WhiteNoise static files
                                      └── Tesseract OCR
                                           │ DATABASE_URL (SSL)
                                           ▼
                                    Neon Free PostgreSQL
```

The root `render.yaml` is configured for the existing repository `aryan23123/campus-compass`, branch `main`, and a free Render web service in Singapore. The Docker image includes Tesseract, collects static assets, and runs migrations plus the idempotent public directory seed before starting Gunicorn. The `/healthz/` endpoint checks the database connection.

### Deploy through Render and Neon

1. Sign in to [Neon](https://console.neon.tech/) and create a **Free** PostgreSQL project in Singapore. The Neon Free plan is permanent and currently does not require a credit card.
2. In Neon, open **Connect**, select the project's primary branch, turn connection pooling **off**, and copy its direct PostgreSQL connection string. Keep it private.
3. Sign in to [Render](https://dashboard.render.com/), connect the GitHub account that can access this existing repository, then create a **Blueprint** from `aryan23123/campus-compass` on `main`. Review the service and choose the **Free** compute plan; do not add a paid database or disk.
4. When Render prompts for the `DATABASE_URL` value (`sync: false` in the Blueprint), paste the real direct, non-pooled connection string from Neon into the secret field. The Blueprint generates `DJANGO_SECRET_KEY` and sets `DJANGO_DEBUG=false`. No other secret or placeholder is needed.
5. Let Render build and deploy. Review the build/runtime logs and confirm its `/healthz/` check succeeds. On first startup, Django migrates the Neon database and seeds the public directory. Demo accounts are not created.
6. Render assigns the public `https://<service-name>.onrender.com` address. Verify Explore, Help, sign-in, a private timetable upload, and the health endpoint before considering deployment complete.

### Free-tier behavior and limits

This configuration does not add a paid service. Render Free web services sleep after 15 minutes without traffic, so the first request after idle may take about a minute. Their filesystem is ephemeral; this app does not rely on it for database or user-upload persistence. Neon Free currently includes 100 CU-hours and 1 GB per project with scale-to-zero. Free-tier quotas, availability, and terms can change; check the current [Render Free limitations](https://render.com/docs/free) and [Neon pricing](https://neon.com/pricing). A free deployment is suitable for a demo, not a production availability guarantee.

## Live Demo

[Open Campus Compass](https://campus-compass-rkac.onrender.com/)
