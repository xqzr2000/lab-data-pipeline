# Current Handoff · lab-data-pipeline

*Updated 2026-12-25*

## Current stage

- **Public repository**, built forward toward **BC Health Authority** data, lab-informatics, and operational decision-support roles (PHSA, VCH, Fraser Health, BC Cancer / BCCDC).
- **Merged baseline on `main`:** `6f104a8` (PR #3 — `db/schema.sql` three-schema Postgres DDL + BI reporting views + lean `AGENTS.md`/`HANDOFF.md`).
- **In progress (PR #4 — `feat/v1-guidelines-qc-and-ingest`):**
  - Published Health Canada *Guidelines for Canadian Drinking Water Quality* (Dec 2025 Summary Tables, 12 verified MAC/AO/OG thresholds) in `src/labpipe/pipeline/guidelines.py`.
  - Deterministic lab QC, LOR-aware duplicate rule (`rpd_above_lor` vs. `abs_diff_near_lor`), three-valued `<LOR` compliance logic, and raw value/unit normalizer (`ug/L` → `mg/L`) in `src/labpipe/analysis/qc_rules.py`.
  - Seeded synthetic BC drinking-water + batch-QC + lab-turnaround generator in `src/labpipe/synth/generator.py`.
  - End-to-end `raw → validate → quarantine / validated → audit_log` pipeline in `src/labpipe/pipeline/ingest.py`.
  - Unit and live PostgreSQL 16 integration tests in `tests/test_qc_rules.py` and `tests/test_pipeline_e2e.py`.

## Last verified state

- `uv run ruff check src tests`: **passed (0 errors)**.
- `DATABASE_URL=postgresql://lab:lab@localhost:5432/lab uv run pytest -v` (Docker `postgres:16`): **17 passed, 0 failed** (covers exact raw-to-validated+quarantine row accounting, all 6 quarantine reason codes, both duplicate QC regimes, FIPPA small-cell suppression for `Northern` `n=3 < 5`, dilution-elevated `<LOR` inconclusive flag, standard/rush TAT stage splits, rerun bottleneck attribution, and full audit log).
- `uv run pytest -v` (offline without `DATABASE_URL`): **12 passed, 5 skipped**.
- **Unverified / not built yet:** real BC Open Government Licence (EMS/EnMoDs) CSV adapter, automated compliance & operational decision-support report generator (`src/labpipe/report/`), companion walkthrough notebook, and v2 regulated ML vs. rules comparison.

## Next single task (after PR #4 merges)

1. **v1 Step 3 (this repo):** Build `src/labpipe/report/` (auditable Markdown/HTML compliance & operational decision-support report queried directly from `reporting.*` views) + a public BC EMS/EnMoDs CSV ingest adapter (with a checked-in, license-attributed small public sample fixture) + companion walkthrough notebook.
2. **Step 0 (`russells-scout`, separate repo):** Add BC Health Authority job-description adapters (PHSA, VCH, Fraser Health) so Phase 5 measures exact local tool/skill demand.

## Open questions / blockers

- Confirm whether v1 reporting outputs should include a lightweight marimo dashboard alongside the generated Markdown/HTML report and walkthrough notebook.
