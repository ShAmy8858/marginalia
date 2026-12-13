# Marginalia API

The FastAPI service behind [Marginalia](https://github.com/ShAmy8858/marginalia): retrieval over the GitLab Handbook, cited answers streamed as server-sent events, PDF upload sessions that expire after an hour, and handoffs to a person.

In production this folder is a Vercel project: `[tool.vercel]` in `pyproject.toml` names the ASGI app and the build script, and `vercel.json` sets the region. The `Dockerfile` runs the same API on any container host. Setup, secrets and deployment are in the repository's `docs/RUNBOOK.md`; the API contract is in `docs/ARCHITECTURE.md`.

The handbook text it serves is © GitLab B.V. and contributors, under CC BY-SA 4.0.
