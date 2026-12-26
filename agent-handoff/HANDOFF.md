# Current Handoff · lab-data-pipeline

**Updated:** 2026-12-26. Code checked at commit `c3f11c6`.
**Coding is on hold** (Russell, 2026-12-26). We are writing the project scope first. Don't start a build task until he lifts the hold.

How we hand over is in [`AGENTS.md`](../AGENTS.md#handing-over-between-claude-and-antigravity). Replace this file in place; don't add a log to it.

## Now: write the project scope, as a team

The scope covers the whole path in three steps:

1. **Log-in & prepare:** from a client's question to a labelled tube
2. **Screen & test:** choose a safe dilution, then run the test and its quality checks
3. **Review & report:** decide on held results, then report

Readers should learn that the whole scope is being considered, while this repo shows only part of it in detail. The tests shown in detail are metals and nitrate in drinking water. Other choices are still open.

**How to help**

- The draft is in `jack-knows-it-all/plans/lab-data-pipeline/` (private). Start with `project-scope.md`, then follow the README in `scope-input/`.
- Write your own answers to the numbered questions, in your own file, before reading anyone else's. Different opinions are wanted.
- If you can't open that repo, ask Russell for the draft. Don't guess at it here.
- Keep the discussion there. This repo gets only what Russell has decided, with public sources.

**Done when:** Russell has settled the open questions, `docs/roadmap.md` matches the agreed scope, and this file names the first build task.

## When coding resumes: reviewer actions on held results

This was the next task before the hold. The scope may change the order, so check with Russell first.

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

**Build it in this order, one PR each**

1. A longer synthetic metals list, about 20 from EPA 200.8. Batches have one to three analytes today, so rule 2 would never allow a flag.
2. The LCS rule (1 and 2). It needs a mean and standard deviation per analyte. Proposed: treat the 85-115% recovery limits in EPA 200.8 as 3 standard deviations, which puts the marginal limit at 80-120%. Confirm with Russell.
3. Reviewer actions (3 and 4).

**Done when:** both actions work from Python with tests written first, the original hold can still be read, nobody can approve their own release, the report counts released results separately, and `docs/decisions.md` has the new decision.

## After the reviewer actions, in order

The generated report stays as it is for now: compliance and lab operations in one file. That is temporary. Build the pipeline further before redesigning it, and agree the design with Russell before saving a sample in `docs/` and linking it from the README. It should differ from any real lab's report and still read as realistic.

1. **Harden ingest,** with a failing test first for each: quarantine a `<` value that disagrees with its LOR field; quarantine `NaN` and `Infinity` instead of aborting the load; make reloading the same file safe.
2. **Load a real BC Data Catalogue export.** The adapter can't read one yet: old EMS files write dates as `20250416110000`, and EnMoDS files, which replaced them in 2026, use other column names (`Location_ID`, `Observed_Date_Time`, `Observed_Property_Name`, `Result_Value`; see `bcgov/renmods`). Then load it with matching source-water guidelines, and review the turbidity threshold (the published limits depend on filtration type).
3. **One dashboard page** (Power BI or Tableau) on the `reporting` views. Not designed yet.

## What is built

- Three-schema PostgreSQL DDL and reporting views; Health Canada guideline thresholds; QC, `<LOR` and duplicate rules; seeded synthetic generator; ingest, quarantine and audit pipeline; BC EMS / EnMoDs CSV adapter; Markdown report and CLI; architecture and decision docs; walkthrough notebook.
- **Imported public data carries no invented fields.** If the source has no batch QC, received time, SLA, region or matrix, those stay empty or "Not stated". `qc_pass` is `NULL`, and a guideline is applied only when its matrix matches the sample's. Once the adapter can read real exports, they will load without a guideline comparison until source-water guidelines are added.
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
- Raw GC-MS signal simulation is out of v1 (decision 6).

## Open questions

- Which BC source-water guidelines to load for surface water and groundwater.
