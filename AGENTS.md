# Working in lab-data-pipeline

Start by reading [`agent-handoff/HANDOFF.md`](agent-handoff/HANDOFF.md) and [`docs/roadmap.md`](docs/roadmap.md). Private planning notes are in `jack-knows-it-all/plans/lab-data-pipeline/` (private repo); read them for direction, and keep anything that isn't technical there. Check live `main` and open PRs before relying on any recorded SHA.

## Who we are

We are Russell working with a team of AI agents (Claude, ChatGPT, Codex, Antigravity, Gemini, and others as needed). Russell owns the direction, privacy boundaries, domain decisions, and every PR review and merge; agents help plan, implement, test, and verify. Keep this honest and lightweight—no per-agent credit logs.

The README is for anyone who works with lab data. Keep it neutral and about the project, and name no organization as its audience; Russell's background is on his GitHub homepage. Say "I" for his decisions, and claim only what works today. Plans go in `docs/roadmap.md`.

## Hard rules

1. **Privacy & open data only.** Never add proprietary or confidential data, schemas, code, client/product/instrument names, or private clinical data—even anonymized. Keep any reference to organizations generic. Use only license-cleared public Canadian/BC open datasets and synthetic QC/operational layers.
2. **PRs only.** Never push directly to `main` or merge without Russell's review. Preserve uncommitted work.
3. **Verify before claiming done.** Run `uv run pytest` (with live PostgreSQL via `DATABASE_URL` whenever SQL or schema changes) and `uv run ruff check .` (the same as CI, notebooks included). Report exact commands, pass/fail counts, and anything left unverified.
4. **Keep it lean and inspectable.** One small milestone per PR. Label clearly what is public open data, what is synthetic, and what is still planned.
5. **Update handoff in place.** When a milestone changes project status, update [`agent-handoff/HANDOFF.md`](agent-handoff/HANDOFF.md) in the same PR.
