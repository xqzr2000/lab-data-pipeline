# Working in lab-data-pipeline

Start by reading [`agent-handoff/HANDOFF.md`](agent-handoff/HANDOFF.md) and [`docs/roadmap.md`](docs/roadmap.md). Private planning notes are in `jack-knows-it-all/plans/` (private repo); read them for direction, and keep anything that isn't technical there. If you can't open that repo, `HANDOFF.md` has enough to build from: ask Russell about direction instead of guessing. Check live `main` and open PRs before relying on any recorded SHA.

## Who we are

We are Russell working with a team of agents. **Claude and Antigravity do the current work**; Codex and others have helped or may join. Russell owns the direction, privacy boundaries, domain decisions, and every PR review and merge; agents help plan, implement, test, and verify. Russell's GitHub homepage says that agents write most of the code, and the README links to it. That is enough: don't track who did what in commits, PRs or docs.

The README is for anyone who works with lab data. Keep it neutral and about the project, and name no organization as its audience; Russell's background is on his GitHub homepage. Say "I" for his decisions, and claim only what works today. Plans go in `docs/roadmap.md`.

## Handing over between Claude and Antigravity

The two share no chat memory. If it isn't in this repo, the other one doesn't know it.

**Before starting**

1. Run `git fetch`, then look at open PRs and remote branches. An open draft PR means that task is taken.
2. If someone else's open work touches the same files, stop and tell Russell.
3. Read `HANDOFF.md`, and check it against the code. If they disagree, trust the code and fix the file.
4. Take **one** task. Name the branch after the task, push it and open a draft PR straight away. That claims the task.

**Before stopping, finished or not**

1. Push everything. Unfinished work goes in the draft PR with a line on what is broken.
2. Rewrite `HANDOFF.md` in the same PR: what was checked and on which commit, the next task, and anything Russell must decide.

**Checking each other:** for code or schema changes, the agent that didn't write them runs the tests and reviews the PR before Russell merges.

## Hard rules

1. **Privacy & open data only.** Never add proprietary or confidential data, schemas, code, client/product/instrument names, or private clinical data—even anonymized. Keep any reference to organizations generic. Use only license-cleared public Canadian/BC open datasets and synthetic QC/operational layers.
2. **PRs only.** Never push directly to `main` or merge without Russell's review. Preserve uncommitted work.
3. **Verify before claiming done.** Run `uv run pytest` (with live PostgreSQL via `DATABASE_URL` whenever SQL or schema changes) and `uv run ruff check .` (the same as CI, notebooks included). Report exact commands, pass/fail counts, and anything left unverified.
4. **Keep it lean and inspectable.** One small milestone per PR. Label clearly what is public open data, what is synthetic, and what is still planned.
5. **Update handoff in place.** When a milestone changes project status, update [`agent-handoff/HANDOFF.md`](agent-handoff/HANDOFF.md) in the same PR.
6. **No em-dashes in writing.** Never use em-dashes (`—`) in docs, READMEs, PRs, commits, or handoffs. Use colons (`:`), periods, or commas instead.
