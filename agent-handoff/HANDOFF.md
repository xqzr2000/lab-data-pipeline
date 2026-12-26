# Current Handoff · lab-data-pipeline

*Updated 2026-12-25*

## Current stage

- **Public repository**, pivoted forward toward **BC Health Authority** data, lab-informatics, and operational decision-support roles (PHSA, VCH, Fraser Health, BC Cancer / BCCDC).
- **Merged baseline on `main`:** `bcaf5e9` (PR #2 — `docs/health-authority-plan.md` + updated `README.md`).
- **In progress (this PR):**
  - Lean `AGENTS.md` + `agent-handoff/HANDOFF.md` setup.
  - Scope refinement agreed 2026-12-25: drop raw GC-MS chromatogram / peak-picking simulation from v1; add `raw` / `validated` / `reporting` PostgreSQL schemas, quarantine/exception queue, audit trail, and lab Turnaround Time (TAT) / SLA BI-ready SQL views.
  - First real engineering deliverable: `db/schema.sql` + PostgreSQL verification tests (`tests/test_schema.py`).

## Last verified state

- `uv run ruff check src tests`: passed (0 errors).
- `DATABASE_URL=postgresql://lab:lab@localhost:5432/lab uv run pytest -v` (against Docker `postgres:16`): **11 passed, 0 failed** (covers all three schemas `raw`/`validated`/`reporting`, non-detect `<LOR` check constraint, FIPPA small-cell suppression `n < 5`, quarantine queue backlog, lab TAT/SLA stage splits, and rerun bottleneck attribution).
- `uv run pytest` (offline, without `DATABASE_URL`): **7 passed, 4 skipped**.
- **Unverified / not built yet:** public BC EnMoDs/EMS ingestion code, synthetic QC/timestamp generator, Python validation/QC rules, and reporting notebook.

## Next single task (after this PR merges)

1. **Step 0 (`russells-scout`, separate repo):** Add BC Health Authority job-description adapters (PHSA, VCH, Fraser Health) so Phase 5 measures exact local requirements.
2. **v1 Step 2 (this repo):** Ingest a license-cleared public BC/Canadian water-quality monitoring slice (Open Government Licence – BC EMS/EnMoDs) + published Health Canada *Guidelines for Canadian Drinking Water Quality* thresholds into `raw.*`, plus a deterministic synthetic batch-QC & lab-timestamp generator (`src/labpipe/synth/`).

## Open questions / blockers

- Confirm exact BC EnMoDs / EMS open-data snapshot URL and pinned analyte subset (e.g., Arsenic, Lead, Manganese, Copper, Nitrate, Turbidity) for reproducible offline fixtures + opt-in live download.
- Confirm whether v1 reporting outputs should include a lightweight marimo dashboard alongside SQL views + Markdown/HTML summary.
