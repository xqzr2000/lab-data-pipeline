# Current Handoff · lab-data-pipeline

*Updated 2026-12-25*

## Current stage

- **Public repository**, built forward toward **BC Health Authority** data, lab-informatics, and operational decision-support roles (PHSA, VCH, Fraser Health, BC Cancer / BCCDC).
- **Merged baseline on `main`:** `ae37f80` (PR #4 — Health Canada GCDWQ 2025 guidelines, deterministic QC/LOR rules, synthetic generator, and end-to-end PostgreSQL ingest/quarantine/audit pipeline).
- **In progress (PR #5 — `feat/v1-reporting-bc-adapter-and-docs` · completes v1):**
  - BC EMS / EnMoDs CSV ingest adapter (`src/labpipe/pipeline/bc_ems.py`) + synthetic BC-EMS-schema test fixture (`tests/fixtures/bc_ems_sample.csv`).
  - Auditable Markdown Decision-Support & Compliance report generator (`src/labpipe/report/decision_support.py`) and CLI (`src/labpipe/report/cli.py`) reading directly from `raw.ingest_batches` and `reporting.*` views.
  - Completed `docs/architecture.md`, `docs/decisions.md` (six experience-backed lab engineering decisions), `notebooks/README.md`, and executed `notebooks/01_v1_walkthrough.ipynb` (including the RPD-vs-LOR plot and live PostgreSQL report output).
  - Updated `README.md` to reflect working v1 + CLI quick start.

## Last verified state

- `uv run ruff check src tests`: **passed (0 errors)**.
- `DATABASE_URL=postgresql://lab:lab@localhost:5432/lab uv run pytest -v` (Docker `postgres:16`): **21 passed, 0 failed**.
- `uv run pytest -v` (offline without `DATABASE_URL`): **13 passed, 8 skipped**.
- `DATABASE_URL=postgresql://lab:lab@localhost:5432/lab uv run python -m labpipe.report.cli --reset-schema --seed 20261225 --n-samples 36`: **passed** (rendered all 6 sections, verified FIPPA `n < 5` small-cell suppression, quarantine backlog, standard/rush TAT stage splits, and 0% first-pass vs. 100% rerun SLA breach attribution).
- `notebooks/01_v1_walkthrough.ipynb`: executed cleanly end-to-end against live PostgreSQL 16 via `nbclient`.
- **Not built/verified yet:**
  - Live download/ingest run against a real BC Data Catalogue EnMoDs/EMS export (v1 tested on a synthetic BC-EMS-schema CSV fixture).
  - Step 0 BC Health Authority job-description adapters in `russells-scout`.
  - v2 regulated ML vs. deterministic QC rules comparison (`src/labpipe/ml/`).
  - v3 audited SQL agent bridge (`Russells_BaseAgent` / Jack).

## Next single task (after PR #5 merges)

1. **Step 0 (`russells-scout`, separate repo):** Add BC Health Authority job-description adapters (PHSA, VCH, Fraser Health) and run Phase 5 requirements analysis so v2/v3 prioritize the exact skills local postings ask for.
2. **v2 (`lab-data-pipeline`):** Build the regulated ML vs. deterministic QC rules comparison in `src/labpipe/ml/` with explicit false-negative cost analysis and a full disagreement table—or validate the BC EMS adapter on a pinned public Open Government Licence – BC extract.

## Open questions / blockers

- Decide whether to run Step 0 in `russells-scout` first (recommended before v2) or validate `bc_ems.py` against a live BC Data Catalogue open-data extract next.
