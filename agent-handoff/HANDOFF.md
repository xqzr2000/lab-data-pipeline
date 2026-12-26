# Current Handoff · lab-data-pipeline

*Updated 2026-12-26*

## Current stage

- **Public repository** for public-health lab data engineering, QC and decision support. Private planning notes are in `jack-knows-it-all/plans/lab-data-pipeline/` (private repo).
- **Built:** three-schema PostgreSQL DDL and reporting views; Health Canada guideline thresholds; QC, `<LOR` and duplicate rules; seeded synthetic generator; ingest, quarantine and audit pipeline; BC EMS / EnMoDs CSV adapter; Markdown decision-support report and CLI; architecture and decision docs; executed walkthrough notebook.
- **Imported public data carries no invented fields.** If the source has no batch QC, received time, SLA, region or matrix, those stay empty or "Not stated". `qc_pass` is `NULL`, and a guideline is applied only when its matrix matches the sample's. Real EMS / EnMoDs exports therefore load without a guideline comparison until source-water guidelines are added.
- **Batch QC is calculated, not supplied.** `analysis/batch_qc.py` decides `released`, `released_with_flag` or `held` per result from the batch's checks and run order; `qc_status` and `qc_pass` are derived. Rules are in `docs/decisions.md` (decision 8). Held results stay `pending`: the reviewer step isn't built.
- `db/schema.sql` changed after PR #4 without a migration: recreate older local databases with `--reset-schema`.

## Last verified state

- `uv run ruff check .` (same as CI, notebooks included): **passed (0 errors)**.
- `DATABASE_URL=postgresql://lab:lab@localhost:5432/lab uv run pytest -v` (PostgreSQL 16): **50 passed, 0 failed**.
- `uv run pytest -v` (offline without `DATABASE_URL`): **38 passed, 12 skipped**.
- `DATABASE_URL=postgresql://lab:lab@localhost:5432/lab uv run python -m labpipe.report.cli --reset-schema --seed 20261225 --n-samples 36`: **passed** (rendered all 7 sections, verified FIPPA `n < 5` small-cell suppression, quarantine backlog, standard/rush TAT stage splits, and 0% first-pass vs. 100% rerun SLA breach attribution).
- `notebooks/01_v1_walkthrough.ipynb`: executed cleanly end-to-end against live PostgreSQL 16 via `nbconvert`.
- **Not built/verified yet:**
  - Live download/ingest run against a real BC Data Catalogue EnMoDs/EMS export (v1 tested on a synthetic BC-EMS-schema CSV fixture).
  - v2 regulated ML vs. deterministic QC rules comparison (`src/labpipe/ml/`).
  - v3 audited SQL agent bridge (`Russells_BaseAgent` / Jack).

## Next single task

Reviewer actions on held results: order a rerun, or release with a flag and a written reason. Keep who, when, why and the original hold; never erase the hold.

Then harden ingest, with a failing test first for each: quarantine a `<` value that disagrees with its LOR field; quarantine `NaN` and `Infinity` instead of aborting the load; make reloading the same file safe.

Then: load a real BC Data Catalogue export with matching source-water guidelines, and review the turbidity threshold (the published limits depend on filtration type).

## Open questions / blockers

- Which BC source-water guidelines to load for surface water and groundwater.
