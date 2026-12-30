# AI Enquiry Tracker

A public enquiry form and a private staff inbox. Visitors provide a name, a message, and an email address or phone number. Staff see enquiries newest first, with an AI-suggested intent and reply. No replies are sent automatically.

## Run Locally

Requires Docker Compose and a dedicated PostgreSQL development database. Create an ignored `.env.local` from `.env.example` and set the database credentials and Django secret. Set `OPENAI_API_KEY` to enable drafts; otherwise enquiries stay pending. The default Docker network is `greed_net`; create it with `docker network create greed_net` if it does not already exist.

```sh
docker compose --env-file .env.local build
docker compose --env-file .env.local run --rm --no-deps api python manage.py migrate
docker compose --env-file .env.local up -d --wait
docker compose --env-file .env.local exec api python manage.py createsuperuser
docker compose --env-file .env.local run --rm --no-deps api python manage.py test --settings=tracker.test_settings
```

Open [the enquiry form](http://127.0.0.1:8080/) or [the staff inbox](http://127.0.0.1:8080/admin/). The superuser is for local testing. For reviewers, use an active staff account with only `inbox.view_enquiry` permission and share its temporary credentials privately.

## Architecture and Trade-offs

- Nginx serves React/TypeScript and proxies `/api/` to Django. Django validates submissions and protects the read-only inbox API with sessions and server-side permissions.
- PostgreSQL stores contacts, messages, timestamps, AI status, intent, and drafts in `Enquiry`. `AICallLog` records each new OpenAI attempt, including model, timing, usage, and input/output text. The logs are not exposed through the API.
- Django returns a receipt after committing the enquiry. A separate worker polls PostgreSQL, sends only the message to OpenAI, and retries temporary failures up to twice. Using PostgreSQL as the queue avoids a separate broker, at the cost of polling latency. Provider failure never removes the enquiry.
- With more time: add worker monitoring, stronger spam controls, and a retention policy for enquiries and AI logs.

## Verification and Submission

18 backend tests passed with in-memory SQLite and mocked OpenAI. Local checks also covered PostgreSQL persistence, a live GPT-6 Luna test draft, and rejection of anonymous inbox requests.

**AI tooling correction:** The initial AI-assisted code omitted `vite/client` types and expected the enquiry rate limit to trigger one request too early. Adding the Vite types and checking the sixth immediate request fixed those checks.

**Deployment:** A public HTTPS URL and reviewer login have not been verified. For deployment, use a TLS-enabled PostgreSQL endpoint (`POSTGRES_SSLMODE=verify-full`), set Django's public host and trusted HTTPS origin, enable secure cookies, and apply migrations before starting the updated worker. Point the HTTPS proxy at `web`, not `api`, to preserve rate limiting. Use `compose.production.yaml` with the base Compose file when the reverse proxy runs on the shared Docker network.

**Time spent:** Total time was not recorded in the repository. Add the actual estimate before submission.
