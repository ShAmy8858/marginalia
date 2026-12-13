# Architecture

Marginalia answers questions from a body of documents and cites every sentence in the margin. This file describes the system as built. Decisions and the alternatives rejected are in [DECISIONS.md](DECISIONS.md).

## Context

| Who or what | Talks to Marginalia how |
|---|---|
| Reader (employee, customer, evaluator) | The web app: asks questions, opens sources, uploads a PDF, asks for a person |
| Support or HR lead | The desk view (`/desk`, password protected): unanswered questions and handoffs; handoff emails |
| GitLab Handbook repository | Read once per ingest, as a tar archive of chosen sections at a pinned commit |
| Groq, Gemini | Answer generation and follow-up rewriting, server side only |
| Resend | Handoff emails |
| Upstash Redis | Shared rate-limit counters (optional; otherwise each process or function instance counts on its own) |
| GitHub Actions | CI, the evaluation run, manual re-ingest, the hourly purge call |

## Components

```mermaid
flowchart LR
  subgraph Browser
    W[Next.js reading view]
  end
  subgraph Vercel
    N[Next.js server: pages, desk proxy]
  end
  subgraph VF[Vercel Functions, Python]
    A[FastAPI]
    E[embed: fastembed bge-small, CPU]
    R[retrieve: vector + keyword + RRF]
    G[answer + guard]
    S[sessions: upload, expiry]
    H[handoff + unanswered log]
  end
  P[(Postgres + pgvector, Neon)]
  L[Groq, Gemini fallback]
  M[Resend]
  I[ingest CLI: laptop or Actions]
  W -- SSE over fetch --> A
  N -- admin token --> A
  A --> E & R & G & S & H
  R --> P
  S --> P
  H --> P
  G --> L
  H --> M
  I --> P
```

The API is one modular monolith. Each module in `api/marginalia/` owns one job:

| Module | Responsibility |
|---|---|
| `ingest/` | Handbook archive loader, Markdown cleaning, PDF text extraction, heading-aware chunking (about 400 tokens, 60 overlap) with character offsets, content hashing so unchanged chunks are not re-embedded |
| `embed/` | `Embedder` interface. `FastEmbedder` (bge-small-en-v1.5, ONNX on CPU) and `HashEmbedder` (deterministic, tests and end-to-end runs only) |
| `store/` | `Store` interface. `PostgresStore` (pgvector HNSW, `tsvector` GIN, SQLAlchemy Core) and `MemoryStore` (numpy cosine and BM25; tests, and local runs from a snapshot file) |
| `retrieve/` | Hybrid search: vector top 20 and keyword top 20 (BM25-style IDF weighting, in SQL on Postgres) merged by reciprocal rank fusion (k = 60), a confidence gate on the best cosine similarity, nearest pages for refusals |
| `llm/` | `LLMProvider` interface: Groq then Gemini through LangChain chat models, fallback when one fails before streaming, a scripted fake for tests |
| `answer/` | Prompt assembly, follow-up rewriting, the streaming sentence splitter, the ask use case that emits server-sent events |
| `guard/` | Citation parser and validator, sentence cleaning, refusal triggers, and the support locator that finds the exact words in a passage a sentence drew on |
| `handoff/` | Handoff records, email through Resend with retries, the unanswered log |
| `sessions/` | PDF upload handling, per-session scope, one-hour expiry and purge |
| `api/` | Thin FastAPI routers |
| `core/` | Settings, errors, logging, middleware, rate limits, the event loop runner |
| `serve.py` | Local entry point (`python -m marginalia.serve`): uvicorn without access logs, on a selector event loop so async psycopg works on Windows. The container runs uvicorn directly |

The web app lives in `web/` (Next.js 15, App Router). Pages are server components; the reading view, drawer, upload and handoff form are client components.

## Data model

```mermaid
erDiagram
  documents ||--o{ chunks : has
  sessions ||--o{ session_chunks : has
  questions ||--o{ handoffs : "may get"
  documents {
    uuid id PK
    text source
    text path UK "source-relative path"
    text title
    text url
    text section
    text licence
  }
  chunks {
    uuid id PK
    uuid document_id FK
    int ordinal
    text_array heading_path
    text text
    int char_start
    int char_end
    text content_hash
    vector_384 embedding
    tsvector tsv "generated"
  }
  sessions {
    uuid id PK
    text token_hash UK
    text filename
    text status "processing, ready, failed"
    int page_count
    int chunk_count
    timestamptz expires_at
  }
  session_chunks {
    uuid id PK
    uuid session_id FK
    int ordinal
    int page
    text text
    vector_384 embedding
    tsvector tsv "generated"
  }
  questions {
    uuid id PK
    text text
    text standalone
    text outcome "answered, refused"
    text reason
    float top_score
    jsonb retrieved
  }
  handoffs {
    uuid id PK
    uuid question_id FK
    text email
    text status "pending, sent, failed, not_configured"
    int attempts
    text idempotency_key UK
  }
  corpus_runs {
    uuid id PK
    text commit_sha
    text_array sections
    int documents
    int chunks
    int embedded
    int reused
  }
```

Every table also has `created_at` and `updated_at` (UTC).

Constraints and indexes:

- `chunks`: unique `(document_id, content_hash)`; HNSW index on `embedding vector_cosine_ops`; GIN index on `tsv`; index on `document_id`. `tsv` is `GENERATED ALWAYS AS (to_tsvector('english', heading text + body))`.
- `session_chunks`: index on `session_id`, `ON DELETE CASCADE` from `sessions`. No vector index: a session holds a few hundred rows and is filtered by session first, so an exact scan is faster and exact.
- `sessions`: unique `token_hash`, index on `expires_at` for the purge.
- `questions`: index on `(outcome, created_at)` for the unanswered log. Only handbook questions are logged; questions about an uploaded file are not stored.
- `handoffs`: unique `idempotency_key`; index on `(status, created_at)`.

## API contract

All routes return errors as `{"error": {"code", "message", "details", "requestId"}}`. Every route is rate-limited per client address; the counter keys hold a salted SHA-256 of the address, never the address itself.

| Route | Method | Auth | Input | Output |
|---|---|---|---|---|
| `/healthz` | GET | none | | `{"status": "ok"}`, no database call |
| `/readyz` | GET | none | | database and corpus status |
| `/v1/corpus` | GET | none | | corpus name, licence, sections, counts, commit, ingest date |
| `/v1/ask` | POST | none; session token for `scope: "upload"` | `{question, scope, history[≤3]}` | `text/event-stream`, events below |
| `/v1/passages/{id}` | GET | none for handbook passages; session token for upload passages | | passage, heading path, document, text before and after |
| `/v1/sessions` | POST | none; returns a session token | multipart `file`, PDF, ≤ 4 MB | `202 {sessionId, token, status, expiresAt}` |
| `/v1/sessions/current` | GET | session token | | status, progress, filename, pages, chunks, expiry |
| `/v1/sessions/current` | DELETE | session token | | `204`; deletes the file's rows at once |
| `/v1/handoffs` | POST | none; `Idempotency-Key` header | `{questionId, email, name?, note?, website}` (`website` is a honeypot) | `201 {id, status}` |
| `/v1/desk/unanswered` | GET | admin bearer token | `cursor`, `limit ≤ 50` | refused questions, newest first |
| `/v1/desk/handoffs` | GET | admin bearer token | `cursor`, `limit ≤ 50` | handoffs, newest first |
| `/v1/desk/client-ip` | GET | admin bearer token | | each `X-Forwarded-For` entry's position and kind (public or internal), no addresses, and the suggested `TRUSTED_PROXY_HOPS` |
| `/v1/maintenance/purge` | POST | maintenance bearer token | | expired sessions deleted, handoff emails retried, old records removed |

Session tokens travel in `Authorization: Bearer`. The API stores only their SHA-256 hash.

### `/v1/ask` events

| Event | Data | When |
|---|---|---|
| `meta` | `questionId`, `lookedFor` (the standalone question), `scope` | first |
| `note` | `n`, `passageId`, `title`, `headingPath`, `url`, `page` | the first time a passage is cited; numbered in order of first citation |
| `sentence` | `index`, `paragraph`, `text`, `citations: [{n, spans}]` | each sentence that passed the guard |
| `dropped` | `count` | sentences removed for lacking a valid citation |
| `refusal` | `reason`, `lookedFor`, `nearest[3]` | instead of an answer |
| `done` | `outcome`, `model`, `latencyMs` | last |
| `error` | `code`, `message` | a failure after the stream opened |

## Key flows

### Asking a question

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant E as Embedder
  participant D as Postgres
  participant L as Groq / Gemini
  B->>A: POST /v1/ask {question, history}
  A->>A: rate limit, daily ceiling
  opt history present
    A->>L: rewrite as a standalone question (small model)
  end
  A->>E: embed query
  par
    A->>D: vector top 20
    A->>D: keyword top 20
  end
  A->>A: reciprocal rank fusion, confidence gate
  alt best similarity below threshold
    A-->>B: refusal {lookedFor, nearest pages}
  else
    A-->>B: meta
    A->>L: stream answer over 6 numbered passages
    loop each completed sentence
      A->>A: guard: parse [n], keep only retrieved numbers, drop uncited
      A-->>B: note (first use) + sentence with highlight spans
    end
    A-->>B: dropped, done (or refusal when nothing survived)
  end
  A->>D: log the question and outcome
```

Rule 1 (every sentence cited) and rule 2 (refuse below threshold) are enforced in `guard/` and `retrieve/`, not by the prompt. The browser never receives a sentence before the guard has accepted it.

### Uploading a PDF

1. `POST /v1/sessions` streams the body with a 4 MB cap (Vercel refuses a function request body over 4.5 MB), checks the `%PDF-` signature, creates a session row (`processing`, expires in 60 minutes) and returns `202` with a token.
2. Text is extracted with `pypdf`: in a background task on a container host, and inside the upload request on Vercel, where nothing runs after the response is sent. A file with almost no extractable text is marked `failed` with the reason "no text layer" (scanned PDF). Pages past the cap are skipped and reported.
3. Chunks are embedded in a worker thread, one upload at a time, and written to `session_chunks`.
4. The browser polls `/v1/sessions/current` for honest progress (pages read, passages embedded). On Vercel the upload's response already says `ready` or `failed`.
5. Questions with `scope: "upload"` search only that session's rows.

### Expiry

Rows stop being readable at `expires_at` (every query filters on it). They are deleted by an hourly GitHub Actions call to `/v1/maintenance/purge` and, on a long-running host, by a purge when the API starts and at each known expiry while the process is up. Vercel functions have no timers, so there the hourly call does the deleting. `DELETE /v1/sessions/current` removes a file at once.

## Testing

| Layer | What runs | Where |
|---|---|---|
| API unit | pytest with `MemoryStore`, `HashEmbedder` and a scripted model: the guard (including fuzzed and fully malformed model output), the sentence splitter, retrieval and fusion, ingest and chunking, sessions and expiry, handoffs, every route | Laptop and CI |
| Store contract | The same tests against `MemoryStore` and `PostgresStore` with pgvector | CI on a pgvector service; locally when `TEST_DATABASE_URL` is set |
| Migrations | `alembic upgrade head`, `downgrade base`, `upgrade head`, then `alembic check` for drift | CI |
| Web unit | Vitest: the SSE parser, the answer reducer, word reveal, highlight segments, margin layout, Basic auth, the CSP, formatting | Laptop and CI |
| End to end | Playwright on desktop (1440 px) and a phone (Pixel 7): ask and read an answer, open a source, refuse and hand off, follow-ups, upload a PDF and delete it, the evaluation page by keyboard, the desk behind its password, and an axe scan (WCAG 2.2 AA rules) of every public page and of an answer with its source open. The API runs on a fixture handbook with the hash embedder and the extractive fake model, so no keys are needed | Laptop and CI |
| Evaluation | 50 questions against the real corpus: retrieval mode on every run, full mode with a model when keys are set | Weekly workflow, results committed to the site |

## Threat model

| Asset | Threat | Entry point | Mitigation |
|---|---|---|---|
| Free LLM quota | A visitor or bot drains it | `/v1/ask` | Per-address limits per minute and per day, a global daily ceiling with a polite message, question length cap, output token cap |
| Answer integrity | Prompt injection in handbook text or an uploaded PDF tells the model to answer from elsewhere or emit links | Passages in the prompt | Passages are fenced as quoted data; the guard drops any sentence without a citation to a retrieved passage; output is rendered as text, never HTML; the model has no tools |
| Uploaded files | Another visitor reads them | `/v1/passages/{id}`, `/v1/ask` | Session rows readable only with the session's bearer token (hash compared); ids are random UUIDs; expiry filter on every query |
| Server CPU and memory | Oversized or malicious PDF | `/v1/sessions` | 4 MB streamed cap, signature check, page and chunk caps, one embedding job at a time, encrypted PDFs refused, parse in a worker thread with a time limit |
| Handoff email | Spam relay or abuse | `/v1/handoffs` | Only to the configured owner address; honeypot field; per-IP limit; idempotency key; question text comes from the stored record, not the request |
| Visitor personal data | Emails and questions leak or linger | Database, logs | Logs carry no question text or email; desk routes need the admin token; questions and handoffs deleted after 90 days; uploads after one hour |
| Desk view | Unauthorised access | `/desk`, `/v1/desk/*` | Basic auth on the page (Next.js middleware), bearer admin token on the API with constant-time comparison; token never sent to the browser |
| Maintenance endpoint | Triggered by anyone | `/v1/maintenance/purge` | Separate bearer token, idempotent |
| Secrets | Leak through repo or bundle | Repo, client bundle | Only `NEXT_PUBLIC_*` reach the browser; CI checks the bundle for server variable names; gitleaks in CI |
| Browser | XSS, clickjacking | Answer text, passage text, PDF text | React text rendering only, no `dangerouslySetInnerHTML`; CSP with nonces; `frame-ancestors 'none'` |

## Free-tier limits that shape the design

| Limit | Effect | What happens when hit |
|---|---|---|
| Vercel Functions stop when idle | A cold start installs dependencies from Vercel's cache and downloads the embedding model to `/tmp` | The page says the server is starting and counts the seconds; the first screen does not depend on the API |
| Vercel Functions refuse request bodies over 4.5 MB | The PRD's 10 MB upload cannot reach the API | Uploads are capped at 4 MB, checked in the browser before sending and again by the API |
| Without Upstash, counters live in each function instance | Rate limits and the daily model cap are counted per instance | The free model tiers' own daily quotas are the hard ceiling, and they cost nothing when spent |
| Embedding on a shared CPU | A large PDF takes a while | Page cap and passage cap per upload; the reader is told what was skipped |
| Neon free storage | Corpus must stay well under the cap | A pinned subset of the handbook (People, Company, Security, Finance); 384-dimension vectors |
| Neon scales to zero | The purge must not keep compute awake | The in-process purge is scheduled at known expiry times, not polled |
| Groq and Gemini free tiers | Rate limits and daily quotas | Fallback from Groq to Gemini; a clear message when both are spent |
| Resend free tier | Mails only the verified owner address without a domain | Handoffs go to the owner; status `not_configured` when no key is set, and the desk still lists them |
| GitHub Actions cron | Runs late under load | The expiry filter, not the cron, is what makes a file unreadable after one hour |

## Risks

- **Small embedding model misses paraphrases.** Hybrid retrieval covers exact terms; the published eval keeps the hit rate honest.
- **The confidence threshold is calibrated on 50 questions.** It can refuse answerable questions phrased far from the handbook's wording. The eval page shows the score distribution and where the threshold sits.
- **Handbook content changes.** Ingests are pinned to a commit; re-ingest is a manual workflow, and eval expectations are checked against the same commit.
- **Free model tiers may log prompts.** The upload screen warns against confidential documents.
