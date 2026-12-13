# Marginalia

Marginalia answers questions about the GitLab Handbook and cites every sentence in the margin, the way notes sit beside the text in a printed book. When the handbook does not answer a question, it says so, lists the nearest pages and offers to pass the question to a person.

![An answer to "What is the first thing an onboarding buddy should do?": each sentence ends in a citation number, and a thin line joins the hovered sentence to its note in the margin](docs/media/answer.png)

The screenshots come from a local run with the keyless quoting model, which answers by copying sentences from the passages it is given. With a Groq key, the model writes the sentences and the same checks apply.

## Live demo

**[marginalia-one-omega.vercel.app](https://marginalia-one-omega.vercel.app)**. Answers come from Groq's gpt-oss-120b. After a quiet spell the first request starts the server, and the page counts the seconds while it does.

## Features

- **Every sentence cited.** Answers stream in with numbered notes in a right-hand margin, each level with the sentence it supports. A sentence the model writes without a valid citation is dropped in code before it reaches the page, and the page says how many were dropped.
- **The source, highlighted.** Opening a note shows the passage with the exact words the sentence rests on marked with a highlighter stroke, its heading path, and a link to the original page. Hovering a sentence draws a thin line to its note.
- **Hybrid retrieval.** pgvector similarity and Postgres full-text search, merged with reciprocal rank fusion. Keyword scores weight rare words above common ones.
- **Refusals with a reason.** Below a calibrated similarity the model is never asked. Either way, a refusal names what was searched, lists the three nearest pages, and offers a form that emails the question and what was found to a person.
- **Your own PDF.** Upload a PDF of up to 4 MB and ask about it with the same reader. It belongs to the browser tab that uploaded it and is deleted an hour later, or at once on request. Questions about it are not stored.
- **Follow-up questions.** The last three turns are sent along, and a small model rewrites the follow-up into a standalone question before retrieval.
- **Unanswered-question log.** Handbook questions that got no answer, with the nearest pages and score, appear on a password-protected desk with the handoff requests.
- **Public evaluation.** [/evaluation](web/src/app/evaluation/page.tsx) shows 50 fixed questions: retrieval hits, the confidence gate, and, when run with a model, citation support and correct refusals. A scheduled workflow reruns it and opens a pull request with the new numbers.
- **Comfortable on a phone.** Below 1024 px the margin folds into superscript numbers that open the source in a bottom sheet.

<img src="docs/media/phone-source.png" alt="On a phone, a citation opens the passage in a bottom sheet with the supporting words highlighted" width="300">

![The evaluation page: headline numbers, then each question as a dot by the similarity of its closest passage, with the gate at 0.64](docs/media/evaluation.png)

## Architecture and stack

```mermaid
flowchart LR
  R[Reader] -->|pages| W[Next.js on Vercel]
  R -->|POST /v1/ask, streamed| A[FastAPI on Vercel Functions]
  W -->|desk, admin token| A
  A --> P[(Postgres + pgvector on Neon)]
  A -->|answer, rewrite| L[Groq, then Gemini]
  A -->|handoff email| M[Resend]
  A -.->|rate limits| U[Upstash Redis]
  G[GitHub Actions] -->|hourly purge| A
  G -->|weekly eval, manual ingest| P
```

| Layer | Choice |
|---|---|
| Web | Next.js 15 (App Router), React 19, TypeScript (strict), Tailwind CSS 4, Radix Dialog, Lucide icons |
| API | Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2 (async, psycopg 3), Alembic, LangChain behind Marginalia's own `LLMProvider` |
| Retrieval | fastembed with BAAI/bge-small-en-v1.5 on the CPU (384 dimensions), pgvector HNSW, Postgres full-text search, RRF |
| Models | Groq (gpt-oss-120b answers, gpt-oss-20b rewrites follow-ups), Gemini 3.5 Flash-Lite as the fallback |
| Data | Postgres with pgvector on Neon; an in-memory store with a snapshot file for local runs and tests |
| Tests | pytest, Vitest, Playwright with axe |

More in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (components, data model, API, flows, threat model) and [docs/DESIGN.md](docs/DESIGN.md) (the design direction and tokens).

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Node.js 22 or newer and pnpm 10 (`corepack enable`). No database and no keys are needed: the API keeps the corpus in memory, and `LLM_PROVIDER=fake` writes answers by quoting the retrieved passages.

```bash
cd api && uv sync
uv run python -m marginalia.ingest --sections total-rewards,people-policies   # about 2 minutes on a laptop CPU
LLM_PROVIDER=fake uv run python -m marginalia.serve                            # http://localhost:8000
# in a second terminal, from the repository root:
cd web && pnpm install && pnpm dev                                             # http://localhost:3000
```

The ingest downloads two handbook sections at the pinned commit and the embedding model (about 130 MB, once). Ingest more sections with `--sections`, or all nine defaults by leaving it out (about 25 minutes). For real answers, put a free Groq key in `api/.env` as `GROQ_API_KEY` and drop `LLM_PROVIDER=fake`. To use Postgres instead of the memory store, set `DATABASE_URL` and run `uv run python -m alembic upgrade head` before ingesting.

**On Windows**, a few things differ:

- Start the API with `python -m marginalia.serve`, not `uvicorn` directly: async psycopg needs a selector event loop, which that entry point sets.
- With Smart App Control on, newly released native wheels can be blocked ("An Application Control policy has blocked this file"). `mmh3` is held below 5.3 for that reason. If SQLAlchemy's compiled modules are blocked, delete the `.pyd` file the error names under `api/.venv/Lib/site-packages/sqlalchemy/`; SQLAlchemy falls back to its pure-Python code.
- Against a local Postgres without a system libpq, set `PSYCOPG_IMPL=python` and put a libpq on `PATH`.
- Run `pnpm test` from PowerShell or cmd. From Git Bash, the lower-case drive letter in `/d/...` paths makes Vitest load itself twice and every suite fails with "Cannot read properties of undefined (reading 'config')".
- `PW_CHANNEL=chrome pnpm test:e2e` runs the browser tests in an installed Chrome instead of Playwright's own build.

## Environment variables

[api/.env.example](api/.env.example) and [web/.env.example](web/.env.example) list every setting with a comment. Copy them to `api/.env` and `web/.env.local`. In production the API refuses to start without a Postgres URL, its two tokens and a non-local web origin, and it refuses the fake model and the test embedder.

## Tests

```bash
cd api && uv run python -m pytest -q          # 196 tests; set TEST_DATABASE_URL to also run the store tests on Postgres
cd web && pnpm check                          # lint, types, unit tests
cd web && pnpm test:e2e                       # Playwright, desktop and phone, with axe
cd api && uv run python -m evals.run          # the 50-question eval; full mode needs DATABASE_URL and GROQ_API_KEY
```

The guard tests feed the citation checker malformed model output (missing and invented passage numbers, unterminated markers, look-alikes such as ranges, footnotes, full-width brackets and markdown links, and 5,000 random mutations) and check that nothing uncited reaches the reader. The end-to-end run starts the real API on the fixture pages with a hash embedder and the quoting model, so it needs no network and no keys.

## Deployment

The web app and the API are two Vercel projects from this repository (`web/` and `api/`), and the database is on Neon. Pushing to `main` deploys both. [docs/RUNBOOK.md](docs/RUNBOOK.md) has every step, the secrets each service needs, the smoke test and the rollback. `api/Dockerfile` runs the same API on any container host.

## Three decisions

1. **The citation check is code, not a prompt.** The model is asked to cite, and then each streamed sentence is parsed and checked against the passages it was given; a sentence with no valid citation is dropped. A prompt-only rule was rejected because models drift from it, and an uncited sentence beside cited ones reads as sourced.
2. **Hybrid retrieval instead of vectors alone.** Handbook questions name tools and acronyms (Navan, FMLA, PTO) that a small embedding model blurs. Vector search alone was rejected because those exact names are what many questions turn on; a reranker was rejected because the free host has no CPU to spare.
3. **Refuse below a threshold instead of always answering.** A question whose closest passage scores under 0.64 is refused without calling the model. Always answering was rejected: with weak passages the model guesses fluently, which is the failure this product exists to prevent.

All twenty, with context, are in [docs/DECISIONS.md](docs/DECISIONS.md).

## Known limits

- The 0.64 gate was chosen on the same 50 questions the evaluation page reports, so the gate numbers are in-sample. Four of the twelve questions the handbook does not answer score above it and rely on the model to decline.
- The support score is mechanical (shared content words), so a faithful paraphrase can count as unsupported.
- English only. PDFs need a text layer; scanned pages are refused, and at most 300 pages or 400 passages are read.
- The API stops after a quiet spell, and the next request waits while it starts. Uploads are capped at 4 MB, not the 10 MB first planned, because Vercel refuses larger request bodies ([decision 20](docs/DECISIONS.md#20-the-api-on-vercel-functions-instead-of-a-hugging-face-space)).
- The free tiers bound use: 8 questions a minute and 80 a day per visitor, and a daily cap on model calls. Without Upstash these are counted per server instance, so they are approximate.
- The corpus is nine sections of the handbook (840 pages) at one commit, not the whole handbook, and not kept in sync.
- The social preview image shows an answer written by the quoting model, since no model key was available when it was taken.

## Licence and credits

Code: MIT, see [LICENSE](LICENSE).

- Corpus: the [GitLab Handbook](https://handbook.gitlab.com/handbook/), © GitLab B.V. and contributors, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Marginalia is not affiliated with GitLab.
- Embeddings: [BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) (MIT), run with [fastembed](https://github.com/qdrant/fastembed) (Apache 2.0).
- Fonts: [Newsreader](https://github.com/productiontype/Newsreader) by Production Type and [IBM Plex Sans and Mono](https://github.com/IBM/plex), all under the SIL Open Font License 1.1, served by `next/font`.
- Icons: [Lucide](https://lucide.dev) (ISC). Dialogs: [Radix UI](https://www.radix-ui.com) (MIT).
