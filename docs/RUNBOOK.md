# Runbook

How to deploy Marginalia, check it, roll it back and keep it running. Everything here fits the free tiers named in [ARCHITECTURE.md](ARCHITECTURE.md).

## Accounts and what each one is for

| Service | Used for | Free tier notes |
|---|---|---|
| Neon | Postgres with pgvector | One project; compute sleeps when idle and wakes on the first query |
| Hugging Face | The API, as a Docker Space | CPU basic; sleeps after a quiet spell; build logs and runtime logs in the Space |
| Vercel | The web app | Hobby plan; preview deployments for pull requests |
| Groq | Answers and follow-up rewrites | Rate limited per minute and per day; the API caps its own calls with `LLM_DAILY_CALL_LIMIT` |
| Google AI Studio | Gemini, the fallback model | Optional |
| Resend | Handoff emails | Optional; the test sender `onboarding@resend.dev` only delivers to the account's own address |
| Upstash | Shared rate-limit counters | Optional; without it each API process counts on its own |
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

## 2. API (Hugging Face Space)

1. Create a Space: SDK **Docker**, hardware **CPU basic**, visibility public. The Space's own repository must contain the contents of `api/` at its root; `api/README.md` carries the header Hugging Face reads (`sdk: docker`, `app_port: 7860`).
2. Push `api/` to the Space, from the repository root:

   ```bash
   git remote add space https://huggingface.co/spaces/<user>/marginalia-api
   git subtree push --prefix api space main
   ```

   Hugging Face asks for a write token as the password. The image builds on the Space (about 5 minutes), downloads the embedding model at build time, and on start runs `alembic upgrade head` before serving.
3. In the Space settings, add **secrets**: `DATABASE_URL`, `ADMIN_TOKEN`, `MAINTENANCE_TOKEN`, `GROQ_API_KEY`, and optionally `GEMINI_API_KEY`, `RESEND_API_KEY`, `HANDOFF_TO`, `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`. Add **variables**: `WEB_ORIGINS` and `PUBLIC_WEB_URL` (both the Vercel URL, no trailing slash) and `TRUSTED_PROXY_HOPS`.
4. `TRUSTED_PROXY_HOPS` decides which `X-Forwarded-For` entry is the visitor's address for rate limits: the API counts that many entries from the right and ignores anything a client wrote to the left. At `0` the header is ignored and every visitor shares the proxy's address. That cannot be spoofed, but the per-visitor limits then apply to everyone together. To find the right value, call `GET /v1/desk/client-ip` with the admin token once the Space is up. It lists the `X-Forwarded-For` entries by position from the right and kind (public or internal), never the addresses, and suggests the hop count that picks the first public entry: the visitor as Hugging Face's edge saw them. Set that, restart the Space, and call it again to see `trustedProxyHops` match.
5. The production settings refuse to start without `DATABASE_URL`, both tokens and a non-local `WEB_ORIGINS`. The Space's logs say which one is missing.

Check it:

```bash
curl -fsS https://<user>-marginalia-api.hf.space/readyz     # "status":"ok", the store, document and passage counts, the model
```

## 3. Web (Vercel)

1. Import the GitHub repository. Root directory: `web`. Framework: Next.js. Install command: `pnpm install --frozen-lockfile`.
2. Environment variables for Production (and Preview, pointing at the same API or a second Space):
   - `NEXT_PUBLIC_API_URL`: the Space URL
   - `NEXT_PUBLIC_SITE_URL`: the Vercel production URL
   - `NEXT_PUBLIC_REPO_URL`: the GitHub repository URL
   - `ADMIN_TOKEN`: the same value as the API's
   - `DESK_USER`, `DESK_PASSWORD` (12 characters or more; otherwise the desk stays closed)
3. Deploy. Only the production deployment is indexed by search engines; previews send `noindex` and a `Disallow: /` robots file.
4. Put the Vercel URL into the Space's `WEB_ORIGINS` and `PUBLIC_WEB_URL` and restart the Space.

## 4. GitHub Actions secrets

| Secret | Workflow | Value |
|---|---|---|
| `MARGINALIA_API_URL` | Purge expired uploads (hourly) | The Space URL |
| `MAINTENANCE_TOKEN` | Purge expired uploads | The API's `MAINTENANCE_TOKEN` |
| `EVAL_DATABASE_URL` | Eval (weekly, Monday 06:00 UTC) | The Neon URL; a read-only role is enough |
| `GROQ_API_KEY`, `GEMINI_API_KEY` | Eval | Without `GROQ_API_KEY` the eval runs in retrieval mode |
| `DATABASE_URL` | Ingest the handbook (manual) | The Neon URL with write access |

Workflows without their secrets skip and say so in the run summary. Pull requests opened by these workflows use the default `GITHUB_TOKEN`, so CI does not start on them by itself: close and reopen the pull request, or push an empty commit to it, to run CI before merging.

## 5. Smoke test after every deploy

1. `GET /readyz` on the API returns `"status": "ok"` with the expected passage count.
2. The home page loads; ask "How many weeks of paid parental leave does GitLab provide?". The answer cites the Leave Types page, and opening the note shows the passage with "16 weeks" highlighted.
3. Ask "Can I bring my dog to work on Fridays?". It is refused with three nearest pages. Send it to a person with your own address; the email arrives, or the desk shows it as "Email not set up".
4. On `/file`, upload a short PDF, ask about it, then press "Delete my file now".
5. `/desk` asks for the password and lists the dog question.
6. `/evaluation` shows the current results.
7. Response headers on the site include the CSP with a nonce, `X-Frame-Options: DENY` and HSTS.

## 6. Rollback

- **Web.** In Vercel, promote the previous production deployment. One step, immediate.
- **API.** Revert the last commit in the Space repository (`git push space <previous-sha>:main --force` from a clone of the Space, or "Revert" in the Space's file history). The Space rebuilds the previous image.
- **Database.** The schema has one migration. Future migrations must be additive so the previous API version keeps working after a rollback; then the migration can stay in place. Neon's restore from history (a short window on the free plan) is the last resort for data.

## 7. Routine operations

- **Uploads expire** inside the API at their expiry time, on every start, and from the hourly workflow. If the workflow fails, GitHub emails the repository owner; uploads still become unreadable at 60 minutes because every query filters on `expires_at`.
- **Retention.** Questions and handoffs older than `RETENTION_DAYS` (90) are deleted by the same purge.
- **Handoff emails** that fail are retried by the purge with backoff, up to `HANDOFF_MAX_ATTEMPTS`; the desk shows each one's status.
- **Model quota.** When Groq refuses, the API falls back to Gemini. When both are unavailable, questions are refused with "The answering model is unavailable right now" and nothing is invented. `LLM_DAILY_CALL_LIMIT` stops the demo spending past the free tier.
- **Rotating a token.** Set the new value on both sides (Space secret and Vercel or GitHub secret), restart the Space, redeploy the web app.
- **A new handbook commit.** Run the ingest workflow with the new `ref`, merge its pull request, then run the eval workflow and merge its pull request so the evaluation page matches the corpus.
- **Logs.** The Space's runtime logs are JSON lines with a request id; the same id is in the `X-Request-Id` response header. Questions and addresses are not logged.
