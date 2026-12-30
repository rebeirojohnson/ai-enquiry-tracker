# AI Enquiry Tracker

Visitors can send an enquiry with an email address, a phone number, or both. Staff review the newest enquiries first at `/admin/`. OpenAI suggests a category and reply; nothing is sent automatically.

## Local setup

Use `.env.example` as the template for an ignored `.env.local`. Point it at a dedicated development PostgreSQL database, not `ai-enquiry-db`. Use the database and role names confirmed independently by its administrator in the verification command. The OpenAI key is optional for local testing.

```sh
docker compose --env-file .env.local build
docker compose --env-file .env.local run --rm api python manage.py verify_database --database-name ai-enquiry-dev --role tracker_dev
docker compose --env-file .env.local run --rm api python manage.py migrate
docker compose --env-file .env.local up -d --wait
docker compose --env-file .env.local run --rm api python manage.py createsuperuser
docker compose --env-file .env.local run --rm api python manage.py test --settings=tracker.test_settings
```

Open `http://127.0.0.1:8080/`. In Django Admin, create a separate active staff reviewer with only `inbox | enquiry | Can view enquiry`; leave superuser status off and assign no groups or other permissions. Tests use in-memory SQLite and mock OpenAI; they do not connect to the configured database.

## Production

Use `docker compose --env-file .env -f docker-compose.yaml -f compose.production.yaml` for **every** command on the host. Set `POSTGRES_DB=ai-enquiry-db`, a dedicated PostgreSQL role with schema privileges, `sslmode=verify-full`, and the actual public hostname (plus `127.0.0.1` for liveness) and HTTPS origin. Allowlist the host's database egress IP. If the provider uses a private CA, mount its PEM read-only in `api` via an additional override and set `POSTGRES_SSLROOTCERT` to the container path. Keep the Django secret and OpenAI key in the ignored runtime environment.

Verify the existing Nginx Proxy Manager network name and set `NPM_TRUSTED_PROXY` to NPM's stable IP on that network. Point a TLS-enabled Proxy Host at `http://ai-enquiry-tracker-web:80`, force HTTPS, and ensure NPM overwrites `X-Real-IP` and `X-Forwarded-Proto`. Do not attach `api` to the proxy network. Build, run `run --rm api python manage.py verify_database --database-name ai-enquiry-db --role <confirmed-tracker-role>`, then migrate only if it passes and the DBA confirms grants are tracker-scoped. Start with `up -d --wait` and provision a view-only reviewer as above.

From outside the host, verify HTTPS, both contact paths, the rate limit, a real AI draft, reviewer login, and admin styling. Enable a paid key only after the edge limit passes; configure provider spending controls. Share the repository and live URLs plus a temporary reviewer login privately. Roll back by restoring previous app images; retain the additive database migration.

## Design and status

Nginx serves React/Vite and proxies same-origin requests to Django/Gunicorn. WhiteNoise serves admin assets. PostgreSQL stores the contact, message, timestamp, AI status, intent and draft. The API commits before sending only the message to OpenAI. A short synchronous AI call avoids a queue but adds receipt latency. AI failure leaves the saved row `failed`; an interrupted process or failed AI update can leave it `pending`. There is no recovery worker. Follow-ups: durable retries, stronger spam controls, and a retention policy.

Local Docker smoke checks passed with disposable PostgreSQL and no paid key; 12 backend tests passed with mocked AI. Live hosting, production database verification, and real AI smoke testing are pending. The AI-assisted implementation initially omitted the Vite client types and expected throttling one request too early; adding `vite/client` and testing the sixth immediate request fixed those checks. Implementation and local verification took roughly 13 minutes of elapsed session time; this excludes planning and deployment.
