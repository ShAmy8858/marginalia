---
title: Marginalia API
sdk: docker
app_port: 7860
license: mit
short_description: Answers from the GitLab Handbook, every sentence cited.
---

# Marginalia API

The FastAPI service behind [Marginalia](https://github.com/ShAmy8858/marginalia): retrieval over the GitLab Handbook, cited answers streamed as server-sent events, PDF upload sessions that expire after an hour, and handoffs to a person.

The header above is for Hugging Face: this folder is what the Space runs, built from its `Dockerfile`. Setup, secrets and deployment are in the repository's `docs/RUNBOOK.md`; the API contract is in `docs/ARCHITECTURE.md`.

The handbook text it serves is © GitLab B.V. and contributors, under CC BY-SA 4.0.
