# Decisions

Each entry: the context, what was decided, the alternative rejected and why. Newest last.

## 1. Hybrid retrieval instead of vectors alone

**Context.** Handbook questions name policies, tools and acronyms ("PTO", "Workday", "SOC 2"). Small embedding models blur exact terms.
**Decision.** Vector search (pgvector, cosine) and Postgres full-text search run side by side, 20 results each, merged with reciprocal rank fusion (k = 60).
**Rejected.** Vector search alone: small embedding models blur exact names and acronyms, and many of the eval questions turn on one (Navan, FMLA, Modern Health). A learned reranker: no CPU budget for it on the free Space (listed as later in the PRD).

## 2. Citation validation in code instead of a prompt instruction

**Context.** The PRD's first rule is that no sentence appears without a citation.
**Decision.** The prompt asks for `[n]` markers, and `guard/` enforces them: each completed sentence is parsed, citations to passages that were not retrieved are removed, and a sentence left with none is dropped before it reaches the browser. If nothing survives, the answer becomes a refusal.
**Rejected.** Trusting the prompt: a prompt asks, a parser guarantees. Post-hoc filtering in the browser: the browser would already have received the uncited text.

## 3. Refuse below a score threshold instead of always answering

**Context.** A wrong answer about leave policy costs more than "I could not find that".
**Decision.** The confidence gate is the best cosine similarity among the vector results. Below the threshold the model is not called at all; the reader sees what was searched, the three nearest pages and a handoff form. The threshold is calibrated on the evaluation set, and the eval page plots it.
**Rejected.** Thresholding the fused RRF score: rank fusion scores depend only on ranks, so they say nothing about how close the best passage is. Letting the model decide alone: it answers from general knowledge when it should not.

## 4. GitLab Handbook as the corpus, as a pinned subset

**Context.** The PRD names the GitLab Handbook and asks for its licence to be confirmed before ingesting.
**Decision.** The handbook repository (`gitlab-com/content-sites/handbook`) carries an MIT licence file, and the published handbook site states its content is under Creative Commons Attribution-ShareAlike 4.0. Marginalia attributes it under CC BY-SA 4.0 on every page and in the source drawer. The ingest is pinned to commit `b14f73c4` (2026-12-12) so the eval runs against fixed text. The default subset is the People, Company, Security and Finance sections.
**Rejected.** The whole handbook: Engineering alone is 14.7 MB of Markdown and roughly doubles the ingest time on a laptop CPU (about 8 to 10 passages a second measured) without improving the policy demo. The CLI accepts `--sections` to ingest more.

## 5. The PRD's model is retired: gpt-oss on Groq instead of Llama 3.x 70B

**Context.** The PRD names Groq with a Llama 3.x 70B class model. Groq's deprecation page shows `llama-3.3-70b-versatile` and `llama-3.1-8b-instant` were deprecated in June 2026 and shut down in August 2026. The sibling project Parley moved to `openai/gpt-oss-120b` for the same reason.
**Decision.** Answers use `openai/gpt-oss-120b` with low reasoning effort; follow-up rewriting uses `openai/gpt-oss-20b`; Gemini `gemini-3.5-flash-lite` is the fallback. All three are settings, not code.
**Rejected.** Keeping a Llama default: it would fail on every call.

## 6. Own heading-aware chunker instead of LangChain's splitters

**Context.** The PRD lists LangChain for loaders and splitters. The source drawer must show a passage inside its page, which needs each chunk's character offsets in the cleaned document and its heading path.
**Decision.** A small chunker in `ingest/chunker.py` splits Markdown by headings, then packs sentences into windows of about 400 tokens with 60 tokens of overlap, recording offsets and the heading path. It is unit-tested. LangChain is still used for the chat models (Groq and Gemini).
**Rejected.** `MarkdownHeaderTextSplitter` plus `RecursiveCharacterTextSplitter`: the header splitter strips headings and neither reports reliable offsets into the original text, so the drawer could not place the passage in its page.

## 7. pypdf only, not pdfplumber as well

**Context.** The PRD lists both for PDF parsing.
**Decision.** `pypdf` extracts the text layer page by page. A file whose pages yield almost no text is reported as scanned.
**Rejected.** Adding `pdfplumber`: it brings `pdfminer.six`, Pillow and pypdfium2 for layout analysis Marginalia does not use, on a server where memory is the constraint.

## 8. A memory store beside Postgres

**Context.** Tests need a fake for the database (the skill's rule for every external system), and the laptop has no Docker or Postgres.
**Decision.** `MemoryStore` implements the same `Store` interface with numpy cosine search and BM25. Tests use it; the API uses it when `DATABASE_URL` is unset, loading a snapshot file the ingest CLI writes. Production refuses to start without `DATABASE_URL`. CI runs the store tests against real Postgres with pgvector, and the published eval runs on Postgres.
**Rejected.** Requiring Postgres for every local run: it adds an account or Docker to "run it locally in five commands". SQLite with a vector extension: a third backend to keep in step.

## 9. Session tokens in a header instead of cookies

**Context.** The web app and the API are separate Vercel projects on different `vercel.app` subdomains, which browsers treat as different sites (`vercel.app` is a public suffix); browsers increasingly block third-party cookies.
**Decision.** Uploading a PDF returns a random token. The browser keeps it in `sessionStorage` for the tab and sends it as `Authorization: Bearer`. The API stores only its SHA-256 hash.
**Rejected.** A cross-site cookie: blocked by default in several browsers, and it would need CSRF protection.

## 10. Questions about uploaded files are not logged

**Context.** The unanswered log is for the handbook's owners. An evaluator's PDF is theirs.
**Decision.** Only handbook questions are stored. Questions asked of an uploaded file are answered and forgotten.
**Rejected.** Logging everything: it would keep text from private documents beyond the one-hour promise.

## 11. The desk view is password protected

**Context.** The unanswered log and handoffs contain what anonymous visitors typed, including email addresses.
**Decision.** `/desk` sits behind HTTP basic auth in the Next.js middleware, and the API's desk routes need an admin token that only the Next.js server holds. The README shows a screenshot.
**Rejected.** A public unanswered log: visitors' questions can contain personal data or abuse, and there is no moderation.

## 12. Upload expiry enforced by a filter, deletion by three triggers

**Context.** "An uploaded file is gone from the database one hour later." GitHub's cron can run late, and Neon bills compute for every wake.
**Decision.** Every query on session data filters `expires_at > now()`, so a file is unreadable at 60 minutes exactly. Rows are deleted at the next purge: on API start, at each expiry time the process knows about, and from the hourly Actions call. Readers can also delete their file at once.
**Rejected.** A purge loop every minute: it would keep Neon's compute awake around the clock.

## 13. Keyword scores weighted by word rarity instead of `ts_rank`

**Context.** Postgres's `ts_rank` counts matching words but gives every word the same weight. For a question like "how many parking spaces does a team member get", passages full of the common words "team" and "member" outrank the one about parking, and the keyword half of hybrid search stops adding what the vectors miss.
**Decision.** Each question word a passage contains adds BM25's inverse document frequency, `ln(1 + (N - n + 0.5) / (n + 0.5))`, computed in SQL over the passages being searched (the corpus, or one upload). Cover density (`ts_rank_cd`) only breaks ties. The question goes through `to_tsvector` and `quote_literal`, never raw `tsquery` syntax, so operators typed into a question are just words. The memory store uses full Okapi BM25, and the same contract tests run against both.
**Rejected.** `ts_rank` as is, for the reason above.

## 14. The 0.64 gate was chosen on the questions it is scored on

**Context.** The gate needs a number, and the only labelled questions are the fifty in the eval.
**Decision.** The eval runner sweeps thresholds from 0.40 to 0.80. On the handbook subset every answerable question's best similarity is at least 0.665; at 0.64 all 38 pass and 8 of the 12 that should be refused are stopped before any model call. 0.64 rather than 0.66 leaves a margin under the lowest answerable score, because new questions will be phrased in ways these fifty are not. The questions the gate lets through are left to the model and the guard. The eval page says the threshold was tuned in-sample, so its refusal number is optimistic.
**Rejected.** A held-out split: with 12 refusal questions, splitting them leaves too few to tune or to test. A higher gate (0.70) that stops more off-topic questions: it refuses two answerable ones.

## 15. Superscript numbers on desktop as well as on phones

**Context.** The PRD puts superscripts on phones, where the margin collapses, and margin notes with leader lines on desktop.
**Decision.** Every accepted sentence ends with its citation numbers at every width. On desktop the number is the button that opens the source, and the margin note opens it too. Hovering either draws the leader line.
**Rejected.** Margin notes alone on desktop: a reader using the keyboard would reach the sources only after the whole answer, in the margin's order, not beside the sentence they are reading. A sentence with two citations would also have no way to say which note goes with which claim.

## 16. A plain SVG chart instead of ECharts

**Context.** The PRD names ECharts for charts. The site has one chart: fifty dots on two rows with a threshold line.
**Decision.** The strip is about 300 lines of React drawing SVG, with nearest-dot hover, keyboard navigation and a live readout. ECharts was removed from the dependencies.
**Rejected.** ECharts: a large client bundle and a canvas renderer for one strip, plus a second accessibility layer to build around it.

## 17. Rate-limit keys hold a hash of the address

**Context.** Rate limits need a per-client key, and with Upstash those keys live with a third party for up to a day. The privacy page promises no IP addresses are kept.
**Decision.** Keys are `bucket:` plus the first 32 hex characters of `sha256("marginalia:" + address)`. A test checks that no key contains the address.
**Rejected.** Raw addresses as keys: they would sit in Redis for a day. A secret salt: the hash is there to keep addresses out of storage, not to resist a guessing attack on the small IPv4 space, and a secret would need rotating.

## 18. `mmh3` pinned below 5.3

**Context.** fastembed imports `mmh3` when it loads. On the development laptop, Windows Smart App Control blocks the unsigned 5.3.2 wheel, so the API would not start.
**Decision.** A uv constraint, `mmh3<5.3`, with a comment saying why. Linux, where Vercel and CI run, is unaffected either way. Dependabot ignores `mmh3` 5.3 and later, so it does not undo the pin.
**Rejected.** Turning Smart App Control off: it is a machine-wide protection, and a project should not need it lowered.

## 19. A small entry point to run the API locally

**Context.** Async psycopg cannot use Windows' default proactor event loop, so `uvicorn marginalia.asgi:app` fails against Postgres on Windows. Uvicorn's access log also writes client addresses.
**Decision.** `python -m marginalia.serve` runs uvicorn on a selector event loop with the access log off. The container runs uvicorn directly, with the same settings on its command line.
**Rejected.** Asking Windows users to start uvicorn with extra flags: the loop has to be chosen before uvicorn creates it, and one command that works on every system is simpler to document.

## 20. The API on Vercel Functions instead of a Hugging Face Space

**Context.** The plan put the API in a free Docker Space on Hugging Face. When it came to deploying (13 December 2026), creating a Docker Space on CPU basic returned "402 Payment Required": Docker and Gradio Spaces now need a PRO plan, and only static Spaces are free. The project is limited to free tiers. The API is plain FastAPI, and its Linux install is about 320 MB, under the 500 MB limit for a Python function on Vercel.
**Decision.** The API is a second Vercel project with `api/` as its root, run as a Python function in `iad1`, next to Neon's `us-east-1`. On Vercel the API switches to serverless mode (`VERCEL=1`): an upload is read and embedded inside its own request, because nothing runs after a function responds; no in-process timers, so the hourly workflow does the purging; and the model and Hugging Face caches go to `/tmp`, the only writable folder. Migrations run in the build step of production deployments. Vercel refuses request bodies over 4.5 MB, so uploads are capped at 4 MB instead of the PRD's 10 MB, checked in the browser and again in the API. `api/Dockerfile` stays, and CI still builds and smoke-tests it, so the API can move to any container host.
**Rejected.** Paying for Hugging Face PRO: outside the free-tier rule. Another container host: the free ones generally need a card on file or sleep with cold starts of up to a minute, and Vercel already hosts the web app, so the API needed no new account. Keeping 10 MB by uploading straight to blob storage: a second upload path, a storage account and a cleanup job for files that are meant to live one hour.
