# Changelog

All notable changes to Marginalia. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [0.2.0] - 2026-12-13

Deployed: the site at https://marginalia-one-omega.vercel.app, the API on Vercel Functions, the corpus on Neon.

### Changed

- The API runs on Vercel Functions instead of a Hugging Face Space, which now needs a paid plan for Docker (decision 20). On Vercel it processes an upload inside its own request, keeps no timers, and caches the embedding model in `/tmp`.
- Uploads are capped at 4 MB instead of 10 MB, because Vercel refuses larger request bodies. The browser and the API both say so, and the API builds its message from the setting.
- The evaluation page shows the full run with Groq's gpt-oss-120b: citation support, correct refusals and false refusals, not only retrieval.
- The privacy page names the hosts actually in use, and the server notice no longer promises a wait of up to a minute.

### Added

- `GET /v1/desk/client-ip`, for the owner: which `X-Forwarded-For` hop count picks the visitor, without showing any address.
- A read-only database role for the weekly evaluation.
- Dependabot ignore rules for `mmh3` 5.3 and later (decision 18) and for new majors of TypeScript and `@types/node`.

### Fixed

- The evaluation run retries a busy model instead of scoring the question, and uses one model for the whole run. If the model is still busy after every retry, the run stops and writes nothing rather than counting a refusal the model never made.

## [0.1.0] - 2026-12-13

First complete build of the PRD. Not deployed yet.

### Added

- Reading view: a question, then an answer set as body text in a 66-character column, each sentence ending in its citation numbers, with notes in a wide right margin level with the sentences they support. Hovering a sentence draws a leader line to its note.
- Source drawer (a bottom sheet on phones): the cited passage inside its page, the exact words the sentence rests on marked with a highlighter stroke, the heading path, and a link to the original handbook page.
- Hybrid retrieval: pgvector cosine search and a rarity-weighted keyword search, 20 results each, merged by reciprocal rank fusion. A confidence gate refuses questions whose best passage scores under 0.64, without calling the model.
- Citation guard in code: every streamed sentence is parsed, citations to passages that were not retrieved are removed, and a sentence left with none is dropped before it reaches the browser. Fully malformed output becomes a refusal.
- Refusals that name what was looked for, list the three nearest pages and offer a handoff form, which emails the stored question to the owner through Resend.
- Follow-up questions: the last three turns are sent with the question and a small model rewrites it as a standalone question before retrieval.
- PDF upload up to 10 MB, read and indexed in the background with honest progress, searchable only with the tab's session token, unreadable after one hour and deleted by three triggers. Readers can delete their file at once.
- Unanswered-question log and handoffs on a password-protected desk.
- A 50-question evaluation with a runner (retrieval and full modes), a threshold sweep, and a public page with a score strip and every question's result.
- Ingest CLI for the GitLab Handbook at a pinned commit, with heading-aware chunking, character offsets for the drawer and re-use of unchanged embeddings. The default corpus is nine sections, 840 pages and 8,860 passages.
- Models: Groq `openai/gpt-oss-120b` for answers and `openai/gpt-oss-20b` for rewrites, Gemini as the fallback, and an extractive fake for running without keys.
- Privacy page, error and 404 pages, robots, sitemap, web manifest, icons and an Open Graph image.
- Dockerfile for the Hugging Face Space; CI (lint, types, unit tests, store tests on pgvector, migration round trip, build, end to end on desktop and phone with axe, audits, secret scan); weekly evaluation, hourly purge and manual ingest workflows; Dependabot.
- Docs: architecture, design, decisions, runbook and security.
