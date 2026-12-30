# AI Enquiry Tracker

Visitors can send an enquiry with an email address, a phone number, or both. Staff review the newest enquiries first at `/admin/`. OpenAI suggests a category and reply; nothing is sent automatically.

## Local setup

Use `.env.example` as the template for an ignored `.env.local`. Point it at a dedicated development PostgreSQL database, not `ai-enquiry-db`. Use the database and role names confirmed independently by its administrator in the verification command. The OpenAI key is optional for local testing. The external Docker network named by `NPM_NETWORK` (default `greed_net`) must already exist; on an isolated development host, create it with `docker network create greed_net` if needed.

```sh
docker compose --env-file .env.local build
docker compose --env-file .env.local run --rm api python manage.py verify_database --database-name ai-enquiry-dev --role tracker_dev
docker compose --env-file .env.local run --rm api python manage.py migrate
docker compose --env-file .env.local up -d --wait
docker compose --env-file .env.local run --rm api python manage.py createsuperuser
docker compose --env-file .env.local run --rm api python manage.py test --settings=tracker.test_settings
```

Open `http://127.0.0.1:8080/` for the public form and `http://127.0.0.1:8080/admin/` for the staff inbox. Existing reviewer accounts still work. For a new view-only reviewer, open `docker compose --env-file .env.local run --rm api python manage.py shell` and run:

```python
from getpass import getpass
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

reviewer = get_user_model().objects.create_user(input('Reviewer username: '), password=getpass(), is_staff=True)
reviewer.user_permissions.add(Permission.objects.get(content_type__app_label='inbox', codename='view_enquiry'))
```

The `createsuperuser` command above is optional for local testing. Use a view-only account for normal review. Tests use in-memory SQLite and mock OpenAI; they do not connect to the configured database.

## Production

Set `POSTGRES_DB=ai-enquiry-db`, a dedicated PostgreSQL role with schema privileges, `POSTGRES_SSLMODE=verify-full`, `DJANGO_ALLOWED_HOSTS` to the public hostname plus `127.0.0.1` for liveness, `DJANGO_CSRF_TRUSTED_ORIGINS` to the public HTTPS origin, and `DJANGO_SECURE_COOKIES=true`. Allowlist the host's database egress IP. If the provider uses a private CA, mount its PEM read-only in `api` via an additional override and set `POSTGRES_SSLROOTCERT` to the container path. Keep the Django secret and OpenAI key in the ignored runtime environment.

Choose the Compose invocation that matches the existing Nginx installation and use it for every command:

- **Nginx runs on the host:** Use `docker compose --env-file .env -f docker-compose.yaml`. Set `NPM_TRUSTED_PROXY` to the exact peer address the `web` container sees for host-Nginx requests. To identify it, request the public `/` through Nginx before setting the variable and check the client address in `logs web` (often the Docker bridge gateway). The upstream is `http://127.0.0.1:8080`.
- **Nginx runs in Docker:** Use `docker compose --env-file .env -f docker-compose.yaml -f compose.production.yaml`. Set `NPM_NETWORK` to the proxy's existing external Docker network if it differs from `greed_net`, and `NPM_TRUSTED_PROXY` to the proxy's stable IP on it. Route to `http://ai-enquiry-tracker-web:80`. The override removes the published port. This also works with Nginx Proxy Manager.

Both app containers join the external proxy network. Use a network whose peers you trust: they can reach the API directly even though port 8000 is not published. Keep the public Nginx upstream pointed at `web` to apply the edge rate limit.

For plain Nginx, add this to the public hostname's existing HTTPS server block (use the shared-network upstream instead when Nginx runs in Docker). Keep HTTP-to-HTTPS redirection at the outer Nginx. Check its configuration with `nginx -t` before reloading.

```nginx
location / {
    proxy_pass http://127.0.0.1:8080;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

The outer proxy must overwrite both forwarded headers rather than relaying client values. Build, run `run --rm api python manage.py verify_database --database-name ai-enquiry-db --role <confirmed-tracker-role>`, then migrate only if it passes and the DBA confirms grants are tracker-scoped. Start with `up -d --wait` and provision a view-only reviewer as above.

From outside the host, verify HTTPS, both contact paths, the rate limit, a real AI draft, reviewer login, and admin styling. Enable a paid key only after the edge limit passes; configure provider spending controls. Share the repository and live URLs plus a temporary reviewer login privately. Roll back by restoring previous app images; retain the additive database migration.

## Design and status

Nginx serves both React pages and proxies only `/api/` to Django/Gunicorn. The staff inbox uses Django sessions and server-side permissions; its API is read-only, and sign-in attempts are rate-limited at the proxy. The API saves the enquiry to PostgreSQL and returns a receipt without calling OpenAI. The Compose `worker` polls for pending enquiries and sends only the message to OpenAI for a draft. It retries temporary failures up to two times and recovers expired claims after a restart. If no API key is set, enquiries stay pending until the worker is configured. The inbox refreshes every five seconds while visible, and suggested replies are never sent automatically. Follow-ups: stronger spam controls and a retention policy.

Local Docker smoke checks passed with disposable PostgreSQL and no paid key; 12 backend tests passed with mocked AI. Live hosting, production database verification, and real AI smoke testing are pending. The AI-assisted implementation initially omitted the Vite client types and expected throttling one request too early; adding `vite/client` and testing the sixth immediate request fixed those checks. Implementation and local verification took roughly 13 minutes of elapsed session time; this excludes planning and deployment.
