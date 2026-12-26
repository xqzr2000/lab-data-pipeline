# Health Authority Direction & 2027 Build Plan

*Recorded 2026-12-25 · Status: planning draft (no code yet).*

## 1. Strategic shift

Originally, `lab-data-pipeline` was framed as a synthetic reconstruction of my past analytical-lab data system. Because past work belongs to former employers, reconstructing it directly requires constant caution around privacy boundaries and keeps the repository private.

Instead of looking backward to showcase past company work, this project will **build forward toward BC Health Authority data, analytics, and lab-informatics roles** (e.g., PHSA, VCH, Fraser Health, BC Cancer / BCCDC) ahead of a **Fall 2027 hiring target**.

What still carries over from 15 years in analytical laboratories is the domain judgment that transfers directly to public-health and clinical/environmental lab data:

- relational data modeling, validation, and audit trails in SQL/PostgreSQL;
- batch quality control (blanks, LCS, duplicates, RPD vs. LOR rules, drift);
- censored / below-detection-limit (`<LOR`) values and shifting limits of reporting;
- comparing measurements against public regulatory guidelines;
- careful handling of noisy human review flags and false-negative risk.

## 2. Privacy & open-data boundary

- **No employer code, schemas, data, names, or internal documents**—ever.
- **Public data first, synthetic QC & operations second.** Anchor the pipeline on 100% public, license-cleared Canadian/BC open datasets—specifically B.C. Environmental Monitoring System / EnMoDs water-quality results (Open Government Licence – British Columbia) and Health Canada's *Guidelines for Canadian Drinking Water Quality* (which BC Health Authorities apply under the *Drinking Water Protection Act*)—paired with a synthetic LIMS batch-QC and lab-timestamp layer built from public standard methods.
- The repository is **public** from the start of v1 under these strict ground rules.

## 3. Execution sequence (measure first, then build)

### Step 0 · Measure what BC Health Authorities actually ask for (`russells-scout`)

Before locking in every downstream feature, use [russells-scout](https://github.com/xqzr2000/russells-scout) to measure the local market:

- Add job-description adapters for BC Health Authorities (PHSA, VCH, Fraser Health, etc.) in Scout so their postings move out of the "no description" bucket.
- Use Scout's Phase 5 requirements report to record what local health-authority data roles actually require (SQL patterns, BI/reporting layers, governance/privacy, Python/R expectations) and distill **aggregate themes only** (never raw postings) into `lab-data-pipeline`.

### Step 1 · v1: Public data + LIMS/QC pipeline + Operational Decision Support

Build an end-to-end, reproducible, tested pipeline in Python and PostgreSQL across **three schemas (`raw` → `validated` → `reporting`)**:

1. **PostgreSQL schema & BI-ready views (`db/schema.sql`):**
   - `raw`: immutable ingest batches (`file_sha256`, license/provenance, `rule_version`) and staged raw rows so nothing is silently coerced or lost.
   - `validated`: published regulatory guidelines, analytical batches, samples with lifecycle timestamps (`collected_at → received_at → analyzed_at → reviewed_at → released_at`, priority, SLA hours, reruns), QC controls (blanks, ICV/CCV, LCS, MS/MSD, lab duplicates, CRM), normalized analytical results (`<LOR` flags, shifting LORs, LOR adequacy), a **quarantine / exception queue** with plain-English reason codes, and an immutable **audit log**.
   - `reporting`: BI-ready Decision Support SQL views covering regulatory exceedances & `<LOR` adequacy (with FIPPA-style small-cell suppression flags for `n < 5`), quarantine/QC failure backlogs, **lab Turnaround Time (TAT) & SLA compliance** (median/p90 hours split across analytical time vs. review wait vs. release lag), and **rerun bottleneck attribution**.
2. **Public dataset + public guidelines ingestion (`pipeline/`):** load verified public BC/Canadian water-quality data and published Health Canada MAC/AO thresholds with provenance and checksums.
3. **Synthetic batch-QC & operational imperfection layer (`src/labpipe/synth/`):** generate realistic batch QC, dilution-driven LOR shifts, drift, transcription mismatches, noisy reviewer flags, and realistic lab turnaround/rerun timestamps. *(Scope decision 2026-12-25: raw GC-MS chromatogram / peak-picking signal simulation is intentionally dropped from v1 so effort stays focused on SQL modeling, data quality, governance, and operational analytics.)*
4. **Validation, QC & decision rules (`pipeline/`, `analysis/`):** parse → validate → load (routing bad rows to `validated.quarantine_queue`); apply batch QC checks, the duplicate rule (RPD well above LOR; absolute multiple of LOR near it), per-cell LOR adequacy checks, and exceedance flags.
5. **Decision-support report (`report/`) & walkthrough notebook:** produce an auditable summary for public-health and lab-operations stakeholders, reproducible via `uv run pytest` and a clean notebook.

### Step 2 · v2: Regulated ML & governance comparison

Demonstrate modern data science *with* regulated-domain restraint:

- **ML triage vs. deterministic QC rules:** train a baseline model on synthetic reviewer flags (or QC drift/anomaly detection over time) and compare it directly against deterministic rules on precision, recall, calibration, and **every disagreement**—explicitly analyzing false-negative risk where a bad result could slip through.
- Report honestly if simple rules beat or tie ML on safety-critical criteria.

### Step 3 · v3: Audited SQL agent bridge (`Russells_BaseAgent`)

Connect [Russells_BaseAgent](https://github.com/xqzr2000/Russells_BaseAgent) (Jack's read-only SQL MCP analyst) to query this public database with logged SQL, schema checks, and explicit caveats—bridging domain data engineering and applied AI engineering in one inspectable system.

## 4. How this fits the Fall 2027 portfolio focus

Decided during the 2026-12-25 portfolio reflection:

- **Active hiring pillars (Fall 2027 target):**
  1. `lab-data-pipeline` — Health Authority & regulated lab/public-health domain flagship.
  2. `YouTube-SideKick` — SQL product analytics, labeling, and experimentation (speaks to Amazon/EA and decision-support analytics).
  3. `Russells_BaseAgent` — applied AI/agent engineering (SQL MCP, benchmarks, bounded public Jack demo).
  4. `russells-scout` — operational ETL proof and live Metro Vancouver job-market compass.
- **Completed learning records (frozen):** `Stanford-CS336-Llama-Adaptation`, `Qwen4-35B-A3B-Colab-A100`, `Mario_Ops`, and CMU 11-768 reproductions.
- **Paused until after Fall 2027:** `Russells_SmolOCR` (cleanly paused at USD 0 spent on H100s; can be resumed anytime).

## 5. Open questions to resolve before v1 code starts

- [ ] Which public BC/Canadian open dataset(s) have clean licensing, real `<LOR` / detection-limit flags, and clear regulatory guidelines to anchor v1?
- [ ] What specific tools and skills show up most often in Scout's BC Health Authority Phase 5 report?
- [ ] Should v1 include a lightweight decision-support dashboard/export (e.g., marimo or BI-ready SQL views) alongside the compliance report?
- [ ] What privacy checklist must pass before flipping this repository from private to public?
