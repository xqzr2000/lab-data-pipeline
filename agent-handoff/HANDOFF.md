# Current Handoff · lab-data-pipeline

**Updated:** 2026-12-26. Code checked at commit `c3f11c6` (only docs changed since).
**Coding stays on hold** (Russell, 2026-12-26). The first scope round is settled, and Russell wants to continue discussing and refining this project thoroughly across sessions before lifting the hold. Don't start a build task until he lifts the hold.

How we hand over is in [`AGENTS.md`](../AGENTS.md#handing-over-between-claude-and-antigravity). Replace this file in place; don't add a log to it.

## Current status: scope settled, design discussion ongoing

All numbered scope questions (S1–S11) are settled in `jack-knows-it-all/plans/lab-data-pipeline/project-scope.md` (Draft 6), and [`docs/roadmap.md`](../docs/roadmap.md) is aligned with them:

- **One repo, PostgreSQL database:** stay on PostgreSQL (do not rewrite to MS SQL Server); build the BI dashboard in **Power BI Desktop (Windows 11)** directly on the `reporting` views.
- **What is shown in detail vs. outlined:** metals and nitrate in drinking water in detail; organics outlined. Step 1 Parts 1–3 (inquiry, bottle order, sampling) are outlined; schema/code detail starts at Receiving (Part 4) with a minimal `test_request` contract.
- **Batch QC split (S4):** Step 2 runs automated batch checks and holds results (instrument analyst); Step 3 handles human review, two-person release, and reporting (reviewer).
- **Indexed racks, no barcode dependency (S6):** physical tubes carry batch ID, rack index (`1..N`), and printed serial dilution steps; the database holds full metadata keyed by `(batch_id, rack_position)` and maps it to instrument tables (`rack_position` separate from `run_position`).
- **Hold times (S9):** table-driven (`validated.hold_time_rules`) with BC rules primary and US EPA 48h supported alongside.
- **Screening in v1 (S3):** universal pre-run LOR check (`method_lor × dilution <= required_lor`) plus conductivity screen (USGS `< 2,500 µS/cm`), over-range dilute & rerun (EPA 200.8/200.7), and optional known-site history; OES-first and 500× unknown-matrix screens stay outlined.
- **Private vs. public boundary (S11):** keep non-technical planning notes in `jack-knows-it-all/plans/lab-data-pipeline/`. Public docs stay neutral and use only published sources.

## Build order when coding resumes (Tier 1 first, then Tier 2)

### Tier 1 — Governance, real public data, and BI (build first)

#### First build sequence: reviewer actions on held results (one PR each)

A reviewer can order a rerun, or release a held result with a flag and a written reason. Keep who, when, why and the original hold. Never erase the hold.

**What the code does today**

- `pipeline/ingest.py` sets `review_status` to `pending` for a held result and `accepted` for the rest. Nothing changes it afterwards.
- `db/schema.sql` refuses `accepted` on a result whose `qc_outcome` is `held`, and `tests/test_pipeline_e2e.py` tests that. A release therefore needs its own place in the schema. Don't change `qc_outcome`, which would erase the hold.
- `reporting.v_compliance_summary` counts only `accepted` results, so a released result won't appear there until the view handles it.
- `validated.audit_log` records `actor_role`, not a person. `validated.quarantine_queue` already has `QC_HOLD` items with `status`, `resolved_at` and `resolution_note`.

**Decided by Russell, 2026-12-26 (not built yet)**

1. **A failed LCS holds the whole batch** until a reviewer has checked it. This changes decision 8, which holds only the failed analyte today.
2. **The pipeline then suggests "flag" or "rerun"** using the published marginal-exceedance rule in [1VAC30-45-770](https://law.lis.virginia.gov/admincode/title1/agency30/chapter45/section770/). A miss is marginal between 3 and 4 standard deviations from the mean. The number allowed depends on the analytes in the LCS: over 90, five; 71-90, four; 51-70, three; 31-50, two; 11-30, one; under 11, none. More misses than that, or any miss beyond 4, suggests a rerun. The reviewer makes the final call.
3. **After a rerun that passes, the report shows the new result.** The old value, why it was held and who ordered the rerun stay in the history.
4. **Every action records a made-up user ID and a role. Releasing a held result needs a second person to approve it,** and that can't be the person who asked for the release.
5. **Step 3 report governance (S10):** add standardized result qualifiers (`<LOR`, `H`, `Q`/`J`, `D`), clear client-facing inconclusive wording, and an explicit adverse-result / MAC exceedance escalation flag.

**Build it in this order, one PR each**

1. **First task when hold lifts:** a longer synthetic metals list, about 20 from EPA 200.8. Batches have one to three analytes today, so rule 2 would never allow a flag.
2. The LCS rule (1 and 2). It needs a mean and standard deviation per analyte. Proposed: treat the 85-115% recovery limits in EPA 200.8 as 3 standard deviations, which puts the marginal limit at 80-120%. Confirm with Russell first.
3. Reviewer actions, report qualifiers, and adverse-result alert flag (3, 4, and 5).

**Done when:** both actions work from Python with tests written first, the original hold can still be read, nobody can approve their own release, the report counts released results separately with qualifiers and adverse-result flags, and `docs/decisions.md` has the new decision.

#### Rest of Tier 1, in order

The generated report stays as it is for now: compliance and lab operations in one file. That is temporary. Build the pipeline further before redesigning it, and agree the design with Russell before saving a sample in `docs/` and linking it from the README.

1. **Harden ingest,** with a failing test first for each: quarantine a `<` value that disagrees with its LOR field; quarantine `NaN` and `Infinity` instead of aborting the load; make reloading the same file safe.
2. **Load a real BC Data Catalogue export.** The adapter can't read one yet: old EMS files write dates as `20250416110000`, and EnMoDS files, which replaced them in 2026, use other column names (`Location_ID`, `Observed_Date_Time`, `Observed_Property_Name`, `Result_Value`; see `bcgov/renmods`). Load it with matching BC source-water guidelines, and review the turbidity threshold (published limits depend on filtration type).
3. **Power BI dashboard (Windows 11) + report redesign** on top of the PostgreSQL `reporting` views (Compliance & Elevated-LOR Risk; Operational SLA & QC/Rerun Bottlenecks).

### Tier 2 — Lean intake, rack lineage, and pre-run screening (after Tier 1)

1. **Receiving & table-driven hold times (Step 1 Parts 4–5):** minimal `test_request` contract; validate hold times (`validated.hold_time_rules`), preservation/temperature, and custody mismatches at intake.
2. **Bottle/tube lineage & serial dilutions (Step 1 Part 6):** `sample → bottle → tube`, separate `rack_position` (`1..N`) and `run_position`, structured `dilution_steps`.
3. **Lean screening (Step 2):** conductivity screen (USGS `< 2,500 µS/cm`), over-range dilute & rerun (EPA 200.8/200.7), universal pre-run LOR check, optional known-site history.

## What is built

- Three-schema PostgreSQL DDL and reporting views; Health Canada guideline thresholds; QC, `<LOR` and duplicate rules; seeded synthetic generator; ingest, quarantine and audit pipeline; BC EMS / EnMoDs CSV adapter; Markdown report and CLI; architecture and decision docs; walkthrough notebook.
- **Imported public data carries no invented fields.** If the source has no batch QC, received time, SLA, region or matrix, those stay empty or "Not stated". `qc_pass` is `NULL`, and a guideline is applied only when its matrix matches the sample's.
- **Batch QC is calculated, not supplied.** `analysis/batch_qc.py` decides `released`, `released_with_flag` or `held` per result from the batch's checks and run order. Rules are in `docs/decisions.md` (decision 8).
- `db/schema.sql` changed after PR #4 without a migration: recreate older local databases with `--reset-schema`.

## What was checked

| Check | Result | When |
|---|---|---|
| `uv run ruff check .` | Passed | 2026-12-26, at `c3f11c6` |
| `uv run pytest` with `DATABASE_URL` (PostgreSQL 16) | 50 passed | 2026-12-26, at `c3f11c6` |
| `uv run pytest` without a database | 38 passed, 12 skipped | 2026-12-26, at `8a01017` |
| Report CLI with `--reset-schema --seed 20261225 --n-samples 36` | Passed | 2026-12-26, at `c3f11c6` |
| `notebooks/01_v1_walkthrough.ipynb`, end to end | Passed | Earlier on 2026-12-26, not rerun at `8a01017` |

Two bugs were reproduced at `c3f11c6`: a second load of the same data took the results from 216 to 432, and one `NaN` or `Infinity` result aborted the load. The README lists both as known gaps; remove that line in the PR that fixes them.

**Not built or checked:** loading a real BC export (only a made-up file in the same format), the v2 comparison of ML and rules (`src/labpipe/ml/`), and the v3 SQL agent bridge.

## Settled, so don't reopen

- The repo is public. Everything in it comes from public or synthetic sources.
- Public text stays neutral and names no organization as its audience.
- Old commits, old PRs and existing code wording stay as they are.
- Stay on PostgreSQL; build BI visuals in Power BI Desktop on Windows 11.
- Raw GC-MS signal simulation is out of v1 (decision 6).

## Open / to verify before coding

- Confirm BC drinking-water (EWQA) nitrate hold time before seeding `validated.hold_time_rules`.
- Choose which BC source-water guidelines to load for surface water and groundwater.
- Confirm EPA 200.8 85–115% as 3σ (80–120% as 4σ) before building the LCS rule PR.
- Confirm partial vs. full-sample release rule when one analyte in a sample is held for rerun.

