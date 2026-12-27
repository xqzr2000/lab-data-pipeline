# Roadmap

The build plan: the full three-step lab data scope, what is shown in detail versus outlined, and the build order.
The [README](../README.md) covers what works today. Background notes on the domain data and client questions are in [`raw-data.md`](raw-data.md) and [`client-questions.md`](client-questions.md).

## Scope: three steps, one database

This repository considers the whole path from sample intake to final report in one PostgreSQL database, while showing only part of it in code. **Metals and nitrate in drinking water** are shown in detail; **organics** are outlined.

Status labels used below:
- **Built:** tables, rules, and tests that run today
- **Planned in detail:** next to build
- **Outlined:** explained as part of the whole system, with no code planned in v1

| Step | Starts with | Ends with | Built | Planned in detail | Outlined |
| --- | --- | --- | --- | --- | --- |
| **1. Log-in & prepare** | A client's question | A labelled tube ready to run | — | Receiving & intake checks (hold times, preservation/temp, custody mismatches), minimal `test_request` contract, `sample → bottle → tube` lineage with rack index (`1..N`) and serial `dilution_steps` | Inquiry/quote, bottle order, field sampling |
| **2. Screen & test** | A labelled tube | A result with automated quality checks | Selective batch QC (`batch_qc.py`: blanks, ICV/CCV, LCS, MS/MSD, duplicates) | Expanded metals list (~20 EPA 200.8), LCS marginal-exceedance rule, conductivity screen (USGS `< 2,500 µS/cm`), over-range dilute & rerun (EPA 200.8 / 200.7), universal pre-run LOR check, optional known-site history | Multi-batch OES → ICP-MS screening, 500× unknown-matrix screens, organics / GC-MS signal simulation |
| **3. Review & report** | A checked result | A report and dashboard the client can use | Three-schema PostgreSQL layers (`raw`, `validated`, `reporting`), small-cell suppression (`n < 5`), compliance & turnaround Markdown report | Two-person reviewer actions (rerun vs. flag-and-release), report qualifiers, adverse-result / MAC exceedance alert flag, ingest hardening, real BC EnMoDs / EMS open data + BC source-water guidelines, Power BI dashboard on `reporting` views | Amended-report versioning & partial-release policy (lightweight or outlined in v1) |

### Design boundaries across all three steps

- **Batch QC split:** Step 2 runs automated batch checks and holds affected results (instrument analyst); Step 3 handles human disposition of held results, two-person release approval, and reporting (reviewer).
- **Eliminating handwriting and retyping without barcode fragility:** Physical tubes sit in an indexed batch/rack (`1..N`) carrying the batch ID, slot index, and printed serial dilution steps (e.g., `×20 → ×50 → ×10`) as the bench instruction. The database holds the full sample and dilution metadata keyed by `(batch_id, rack_position)` and maps it onto instrument tables, keeping `rack_position` separate from `run_position`.
- **Table-driven regulatory rules:** Both guidelines (`validated.guidelines`) and sample hold times (`validated.hold_time_rules`) are stored as effective-dated reference tables with public source citations—never hardcoded—so BC monitoring rules and drinking-water/EPA rules can coexist cleanly.
- **Public data vs. synthetic layers:** Real public monitoring exports carry no invented QC, turnaround, region, or matrix fields (`NULL` stays "not supplied"). Synthetic layers model batch QC, operational timestamps, and controlled failure modes from published standard methods.

---

## Build order

### Built today (v0 + v1 core)

- **Three-schema PostgreSQL 16 DDL & BI views (`db/schema.sql`):** `raw` (immutable ingest batches with SHA-256 checksums and verbatim staged rows), `validated` (Health Canada drinking-water guidelines, analytical batches, samples with lifecycle timestamps & SLAs, QC controls, censored `<LOR` results, quarantine queue, audit log), and `reporting` (five BI-ready views including `n < 5` small-cell suppression, TAT/SLA splits, and rerun bottlenecks).
- **Rules & pipeline (`analysis/`, `pipeline/`, `synth/`, `report/`):** LOR-aware duplicate rule (RPD vs. LOR multiple), three-valued guideline compliance, selective batch QC (`batch_qc.py`), seeded synthetic generator, ingest/quarantine loader, Markdown decision-support report + CLI, and walkthrough notebook.

### Tier 1 — Governance, real public data, and BI (next when coding resumes)

1. **Expanded metals list (~20 from EPA 200.8):** enables multi-analyte LCS rules on realistic batches.
2. **LCS marginal-exceedance rule:** failed LCS holds the whole batch; pipeline suggests `flag` or `rerun` using the published marginal-exceedance table in [1VAC30-45-770](https://law.lis.virginia.gov/admincode/title1/agency30/chapter45/section770/).
3. **Two-person reviewer actions & report governance:**
   - Reviewer orders a rerun or releases a held result with a flag and written reason; a second person approves every release (no self-approval); original holds are never erased.
   - Report qualifiers (`<LOR`, `H`, `Q`/`J`, `D`), clear client-facing inconclusive messaging, and an explicit adverse-result / MAC exceedance alert flag.
4. **Harden ingest:** quarantine `<LOR` value mismatches, quarantine `NaN`/`Infinity` instead of aborting, and make reloading the same file idempotent.
5. **Load real BC Data Catalogue exports (EnMoDs / EMS):** update the adapter for real BC EMS dates and 2026 EnMoDs column names, load with matching BC source-water guidelines, and review the turbidity threshold by filtration type.
6. **Power BI dashboard + report redesign:** connect Power BI directly to the PostgreSQL `reporting` views for two decision-support views (Compliance & Elevated-LOR Risk; Operational SLA & QC/Rerun Bottlenecks), and agree on the redesigned compliance vs. operations report format.

### Tier 2 — Lean intake, rack lineage, and pre-run screening (Step 1 & Step 2)

7. **Receiving & table-driven hold times (Step 1 Parts 4–5):** minimal `test_request` contract (matrix, requested methods, guideline set, `required_lor`, SLA priority); validate hold times via `validated.hold_time_rules`, preservation/temperature, and custody mismatches at intake.
8. **Bottle/tube lineage & serial dilutions (Step 1 Part 6):** `sample → bottle → tube` with separate `rack_position` (`1..N`) and `run_position`, plus structured `dilution_steps` that compute effective dilution factor and `reported_lor`.
9. **Pre-run screening & LOR feasibility check (Step 2):** conductivity screen (USGS I-2477-92 `< 2,500 µS/cm`), over-range dilute & rerun (EPA 200.8 / 200.7), universal pre-run LOR check (`method_lor × dilution <= required_lor`), and optional known-site history by `station_code`.

### Tier 3 — Regulated ML and audited SQL agent (later)

- **v2 · ML vs. deterministic QC rules:** train a baseline triage classifier on synthetic reviewer decisions (or QC drift/anomaly detection) and compare it against deterministic rules on precision, recall, calibration, and every disagreement—including explicit false-negative risk analysis.
- **v3 · Audited SQL agent bridge:** connect a read-only SQL MCP analyst over the `reporting` views to answer verifiable, logged decision-support questions.

---

## To verify before coding their step

- [ ] BC drinking-water (EWQA) nitrate hold time versus BC ENV environmental monitoring (3 days) and US EPA 300.0 / 40 CFR 136 (48 hours) before seeding `validated.hold_time_rules`.
- [ ] Exact BC source-water guidelines to load alongside real BC EnMoDs exports.
- [ ] Treating EPA 200.8 85–115% LCS recovery limits as 3σ (putting 4σ marginal bounds at 80–120%).
- [ ] Partial vs. full-sample release rule when one analyte in a sample is held for rerun.

