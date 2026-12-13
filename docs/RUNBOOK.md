# Runbook

How to deploy Marginalia, check it, roll it back and keep it running. Everything here fits the free tiers named in [ARCHITECTURE.md](ARCHITECTURE.md).

## Accounts and what each one is for

| Service | Used for | Free tier notes |
|---|---|---|
| Neon | Postgres with pgvector | One project; compute sleeps when idle and wakes on the first query |
| Vercel | The web app and the API, as two projects | Hobby plan; the API is a Python function that stops when idle; request bodies are capped at 4.5 MB; preview deployments for pull requests |
| Groq | Answers and follow-up rewrites | Rate limited per minute and per day; the API caps its own calls with `LLM_DAILY_CALL_LIMIT` |
| Google AI Studio | Gemini, the fallback model | Optional |
| Resend | Handoff emails | Optional; the test sender `onboarding@resend.dev` only delivers to the account's own address |
| Upstash | Shared rate-limit counters | Optional; without it each function instance counts on its own |
| GitHub | Code, CI, the hourly purge, the weekly eval, manual ingest | Scheduled workflows pause after 60 days without repository activity |

Generate the two API tokens once and keep them in a password manager:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"   # ADMIN_TOKEN
python -c "import secrets; print(secrets.token_urlsafe(32))"   # MAINTENANCE_TOKEN
```

## 1. Database (Neon)

1. Create a project. Copy the connection string (`postgresql://...?sslmode=require`).
2. Apply the schema from a laptop. The migration creates the `vector` extension:

   ```bash
   cd api
   DATABASE_URL="<neon url>" uv run python -m alembic upgrade head
   ```

3. Load the corpus, either from a laptop (about 25 minutes on a CPU, then the `corpus.json` change is yours to commit):

   ```bash
   DATABASE_URL="<neon url>" uv run python -m marginalia.ingest --manifest ../web/src/content/corpus.json
   ```

   or from GitHub: set the `DATABASE_URL` repository secret and run the **Ingest the handbook** workflow. It opens a pull request with the new `corpus.json`.

Re-running the ingest at the same commit reuses every embedding and changes nothing. At a new commit it embeds only changed passages and removes pages that are gone.

## 2. API (Vercel Functions)

The API runs as a Python function in its own Vercel project. `api/pyproject.toml` tells Vercel what to run (`[tool.vercel]`: the ASGI app `marginalia.asgi:app`, and a build script), and `api/vercel.json` pins the function to `iad1`, next to the Neon database in `us-east-1`.

1. In Vercel, import the GitHub repository a second time. Root directory: `api`. Vercel detects the FastAPI preset from `pyproject.toml`.
2. Add environment variables for **Production**: `DATABASE_URL`, `ADMIN_TOKEN`, `MAINTENANCE_TOKEN`, `GROQ_API_KEY`, `ENVIRONMENT=production`, `WEB_ORIGINS` and `PUBLIC_WEB_URL` (both the web app's production URL, no trailing slash), `TRUSTED_PROXY_HOPS=1`, and optionally `GEMINI_API_KEY`, `RESEND_API_KEY`, `HANDOFF_TO`, `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`. If you add Upstash or Resend, name them again on the privacy page, which lists who handles visitors' data.
3. Deploy. The build script (`python -m marginalia.vercel_build`) runs `alembic upgrade head` on production deployments only, so a migration never runs from a preview. Preview deployments of the API get no variables, start without the database, and sit behind Vercel's login.
4. Vercel sets `VERCEL=1`, which puts the API in serverless mode: an upload is read and embedded inside its own request instead of in the background, there are no in-process expiry timers (the hourly workflow and the expiry filter do that job), and the embedding model and Hugging Face's cache go to `/tmp`, the only writable folder. A cold start installs the dependencies from Vercel's cache and downloads the model before the first answer; the page shows a counter while it waits.
5. `TRUSTED_PROXY_HOPS` decides which `X-Forwarded-For` entry is the visitor's address for rate limits: the API counts that many entries from the right and ignores anything a client wrote to the left. At `0` the header is ignored and every visitor shares the proxy's address. That cannot be spoofed, but the per-visitor limits then apply to everyone together. To check the value, call `GET /v1/desk/client-ip` with the admin token. It lists the `X-Forwarded-For` entries by position from the right and kind (public or internal), never the addresses, and suggests the hop count that picks the first public entry. On Vercel it is `1`: Vercel's edge replaces the header with the visitor's address, so a forged one never arrives (checked on 13 December 2026 by sending one).
6. The production settings refuse to start without `DATABASE_URL`, both tokens and a non-local `WEB_ORIGINS`. The function's runtime logs say which one is missing.

Check it:

```bash
curl -fsS https://marginalia-api-two.vercel.app/readyz     # "status":"ok", the store, document and passage counts, the model
```

`api/Dockerfile` still builds a container that runs the same API on any container host, with uploads processed in the background and timers for expiry. CI builds it and smoke-tests it on every push.

## 3. Web (Vercel)

1. Import the GitHub repository. Root directory: `web`. Framework: Next.js. Install command: `pnpm install --frozen-lockfile`.
2. Environment variables for Production (and Preview, pointing at the same API):
   - `NEXT_PUBLIC_API_URL`: the API project's production URL
   - `NEXT_PUBLIC_SITE_URL`: the Vercel production URL
   - `NEXT_PUBLIC_REPO_URL`: the GitHub repository URL
   - `ADMIN_TOKEN`: the same value as the API's
   - `DESK_USER`, `DESK_PASSWORD` (12 characters or more; otherwise the desk stays closed)
3. Deploy. Only the production deployment is indexed by search engines; previews send `noindex` and a `Disallow: /` robots file.
4. Put the web app's URL into the API project's `WEB_ORIGINS` and `PUBLIC_WEB_URL` and redeploy the API.

## 4. GitHub Actions secrets

| Secret | Workflow | Value |
|---|---|---|
| `MARGINALIA_API_URL` | Purge expired uploads (hourly) | The API project's production URL |
| `MAINTENANCE_TOKEN` | Purge expired uploads | The API's `MAINTENANCE_TOKEN` |
| `EVAL_DATABASE_URL` | Eval (weekly, Monday 06:00 UTC) | The Neon URL of a read-only role (see below) |
| `GROQ_API_KEY`, `GEMINI_API_KEY` | Eval | Without `GROQ_API_KEY` the eval runs in retrieval mode |
| `DATABASE_URL` | Ingest the handbook (manual) | The Neon URL with write access |

The eval only reads, so it gets a role that cannot write. Create it once as the database owner:

```sql
CREATE ROLE marginalia_eval WITH LOGIN PASSWORD '<a long random password>';
GRANT CONNECT ON DATABASE neondb TO marginalia_eval;
GRANT USAGE ON SCHEMA public TO marginalia_eval;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO marginalia_eval;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO marginalia_eval;
```

The last line covers tables that later migrations add. Workflows without their secrets skip and say so in the run summary. Pull requests opened by these workflows use the default `GITHUB_TOKEN`, so CI does not start on them by itself: close and reopen the pull request, or push an empty commit to it, to run CI before merging.

## 5. Smoke test after every deploy

1. `GET /readyz` on the API returns `"status": "ok"` with the expected passage count.
2. The home page loads; ask "How many weeks of paid parental leave does GitLab provide?". The answer cites the Leave Types page, and opening the note shows the passage with "16 weeks" highlighted.
3. Ask "Can I bring my dog to work on Fridays?". It is refused with three nearest pages. Send it to a person with your own address; the email arrives, or the desk shows it as "Email not set up".
4. On `/file`, upload a short PDF (under 4 MB), ask about it, then press "Delete my file now".
5. `/desk` asks for the password and lists the dog question.
6. `/evaluation` shows the current results.
7. Response headers on the site include the CSP with a nonce, `X-Frame-Options: DENY` and HSTS.

## 6. Rollback

- **Web.** In Vercel, promote the previous production deployment. One step, immediate.
- **API.** The same: in the API project, promote the previous production deployment. A rollback does not undo a migration, which is why migrations must be additive (next point).
- **Database.** The schema has one migration. Future migrations must be additive so the previous API version keeps working after a rollback; then the migration can stay in place. Neon's restore from history (a short window on the free plan) is the last resort for data.

## 7. Routine operations

- **Uploads expire** from the hourly workflow and, on a container host, inside the API at their expiry time and on every start. If the workflow fails, GitHub emails the repository owner; uploads still become unreadable at 60 minutes because every query filters on `expires_at`.
- **Retention.** Questions and handoffs older than `RETENTION_DAYS` (90) are deleted by the same purge.
- **Handoff emails** that fail are retried by the purge with backoff, up to `HANDOFF_MAX_ATTEMPTS`; the desk shows each one's status.
- **Model quota.** When Groq refuses, the API falls back to Gemini. When both are unavailable, questions are refused with "The answering model is unavailable right now" and nothing is invented. `LLM_DAILY_CALL_LIMIT` stops the demo spending past the free tier; without Upstash each function instance counts it on its own, and the free tiers' own daily quotas are the hard ceiling. Neither key has a card behind it, so a spent quota costs nothing.
- **Rotating a token.** Set the new value everywhere it is used (the API project, the web project or GitHub's secrets), then redeploy both projects.
- **The weekly eval and Groq's quota.** A full run asks Groq about forty questions and uses a large share of the free tier's daily token allowance, so run it at most once a day. It measures Groq alone (no Gemini fallback), waits and retries when Groq is busy, and if Groq still refuses after three retries it stops with exit code 3 and writes nothing, so no pull request with spoiled numbers is opened. Run it again by hand once the quota resets. The live site is unaffected: it falls back to Gemini.
- **A new handbook commit.** Run the ingest workflow with the new `ref`, merge its pull request, then run the eval workflow and merge its pull request so the evaluation page matches the corpus.
- **Logs.** The API project's runtime logs in Vercel (or `vercel logs <deployment url>`) are JSON lines with a request id; the same id is in the `X-Request-Id` response header. Questions and addresses are not logged.
