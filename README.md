# lab-data-pipeline

> **Status: v1 implemented and verified against PostgreSQL 16 (2026-12-25).** Start with the
> [executed walkthrough notebook](notebooks/01_v1_walkthrough.ipynb),
> [architecture](docs/architecture.md), [design decisions](docs/decisions.md), or the
> [2027 Health Authority plan](docs/health-authority-plan.md). v2 (regulated ML vs. rules) and
> v3 (audited SQL agent bridge) remain planned.

A public-health and analytical-lab data pipeline built in Python and PostgreSQL, aimed at **BC
Health Authority data, analytics, and lab-informatics roles** (e.g., PHSA, VCH, Fraser Health, BC
Cancer / BCCDC): from public monitoring records (BC EMS / EnMoDs CSV format) and published Health
Canada drinking-water guidelines, through a three-schema PostgreSQL warehouse
(`raw` → `validated` → `reporting`) with synthetic batch QC, quarantine routing, and audit trails,
to BI-ready SQL views and an auditable Decision-Support & Compliance report.

See [`docs/health-authority-plan.md`](docs/health-authority-plan.md) for the full 2027 sequence
(including measuring BC Health Authority requirements in `russells-scout`).

## Why this exists

A public-health or analytical lab turns physical samples (water, clinical/environmental matrices,
food) into numbers that people act on: is this water safe to drink, does this batch pass QC, can
this result be trusted against a guideline? Most of the work between the instrument and the decision
is data engineering and quality control: parsing, validating, applying decision rules, handling
censored `<LOR` values, running QC statistics, and keeping a clear audit trail.

I bring 15 years of analytical-lab data-systems experience (VBA and SQL). Rather than trying to
reconstruct past employer work, this repo applies that domain judgment **forward** to a clean,
modern Python + PostgreSQL pipeline built on **public Canadian/BC open data and synthetic QC**, so
the engineering and reasoning can be shared openly without crossing privacy boundaries.

## What's public, what's synthetic, what carries over

| From 15 years in analytical labs | New and open for this repo |
|---|---|
| Domain judgment: QC, detection limits, regulations, auditability | All code (Python + PostgreSQL) |
| Knowing where real lab data breaks (drift, shifting LORs, noisy flags) | 100% public Canadian/BC open datasets + public regulatory guidelines |
| Decision-rule thinking (RPD vs. LOR, false-negative risk) | Synthetic batch-QC / LIMS layers, database schema, names and parameters |

Nothing here is copied from an employer: no code, data, documents, schemas, or client, product
or system names. Methods cited are public standard methods, and guideline values come from
public regulations. v2 and v3 are new work, not something done at a past lab, and are labelled that way.

---

## The plan

### Part A: what the raw data looks like → [`docs/raw-data.md`](docs/raw-data.md)

1. **Sample login.** Each sample arrives with a matrix (water, soil, ore, tissue…), the methods
   requested, around 50 analyses, a required LOR for each analysis, and one or more regulatory
   guidelines to compare against.
2. **Instrument output, at two levels.**
   - *Raw signal*: GC-MS chromatograms and mass spectra; ICP-OES emission intensities.
   - *Vendor result tables*: peak areas, retention times, concentrations.
3. **Batch structure.** Calibration standards, ICV/CCV, blanks, LCS, matrix spikes (MS/MSD), lab
   duplicates, surrogates and internal standards, certified reference materials.
4. **Human labels.** Login metadata, review decisions (accept, reject, rerun, dilute), manual
   integrations, result qualifiers, and values transcribed by hand from one system into another.
5. **Why a data scientist should care.** The labels are noisy and only partly recorded;
   transcription is a data-quality risk the pipeline can check for; and recorded review decisions
   are the natural training target for v2.

### Part B: what clients want → [`docs/client-questions.md`](docs/client-questions.md)

1. **Compliance.** Is each result above or below each guideline that applies? One sample is often
   compared against several standards (land use, aquatic life, drinking water). Regulations also
   set the method, the QC acceptance criteria and the LOR needed.
2. **Ultra-low detection limits in a difficult matrix.** When interference makes the required LOR
   hard to reach: switch method or instrument (ICP-OES → ICP-MS, GC-MS → GC-MS/MS), or remove the
   interference before measuring.
3. **Can the result be trusted?** Batch QC, and the duplicate rule: relative percent difference
   (RPD) when both results are well above the LOR, absolute difference against a multiple of the
   LOR near it, where RPD becomes meaningless.
4. **Shifting LORs.** The reported LOR changes by client or project, by sample (dilution, sample
   size, moisture) and by analyte. With about 50 analyses per sample, that becomes a decision for
   every cell: *is this result's LOR low enough to judge against this limit?*

### Architecture (v1)

```mermaid
flowchart LR
    L[Sample login<br/>matrix, analyses, required LORs, guidelines] --> DB
    I1[GC-MS<br/>signal + result table] --> P
    I2[ICP-OES<br/>signal + result table] --> P
    P[pipeline<br/>parse → validate → load] --> DB[(Postgres<br/>LIMS-like schema)]
    DB --> A[analysis<br/>peaks, calibration, batch QC,<br/>duplicate + LOR rules, exceedances]
    A --> DB
    DB --> R[Client report]
    H[Human labels<br/>review decisions, qualifiers,<br/>manual integrations] --> DB
```

### Repo layout

```text
lab-data-pipeline/
├── AGENTS.md               # lean working rules & honest "Who We Are"
├── README.md               # this plan, later the project story
├── agent-handoff/
│   └── HANDOFF.md          # current stage, last verified checks, next task
├── docs/
│   ├── health-authority-plan.md # 2027 Health Authority direction and execution sequence
│   ├── raw-data.md         # Part A
│   ├── client-questions.md # Part B
│   ├── architecture.md     # the system, generalized
│   ├── decisions.md        # why it was designed this way
│   └── glossary.md         # LOR, RPD, CCV, LCS, MS/MSD… for non-chemists
├── db/
│   └── schema.sql          # raw / validated / reporting PostgreSQL schemas & BI views
├── src/labpipe/
│   ├── synth/              # synthetic batch-QC, timestamps, and imperfection generator
│   ├── pipeline/           # ingest public data + parse exports → validate → load/quarantine
│   ├── analysis/           # batch QC, duplicate + LOR adequacy rules, exceedances
│   ├── report/             # decision-support and compliance report
│   └── ml/                 # v2, new work
├── notebooks/              # companion walkthrough notebook
└── tests/
```

### Roadmap

See [`docs/health-authority-plan.md`](docs/health-authority-plan.md) for the full rationale and
Fall 2027 portfolio alignment.

**Step 0, measure the bar (`russells-scout`):** add BC Health Authority job-description adapters
(PHSA, VCH, Fraser Health, etc.) in `russells-scout` and review its Phase 5 requirements report so
v1–v3 align with real Metro Vancouver health-authority expectations.

**v0, the frame:** this structure, tooling, Postgres in Codespaces, one passing test.

**v1, public data + LIMS/QC pipeline + lab operational analytics:**

1. **Schema & BI views (`db/schema.sql`):** three PostgreSQL schemas (`raw`, `validated`,
   `reporting`) covering ingest lineage, published guidelines, batches, QC controls, samples with
   lifecycle timestamps & SLA targets, analytical results (`<LOR` flags, shifting LORs), a
   quarantine/exception queue, an audit log, and BI-ready views for compliance (with small-cell
   suppression flags), QC/quarantine backlogs, lab turnaround time (TAT)/SLA, and rerun bottleneck
   attribution.
2. **Public data + guidelines (`pipeline/`):** verify and ingest 100% public, license-cleared
   Canadian/BC water-quality monitoring data (Open Government Licence – BC EMS/EnMoDs) and
   published Health Canada *Guidelines for Canadian Drinking Water Quality* thresholds.
3. **Synthetic QC & lab operations (`synth/`):** generate realistic batch QC (blanks, ICV/CCV,
   LCS, MS/MSD, lab duplicates), dilution-driven LOR shifts, drift, transcription mismatches,
   noisy reviewer flags, and realistic turnaround/rerun timestamps. *(Raw GC-MS chromatogram /
   peak-picking simulation is intentionally deferred out of v1.)*
4. **Validation & analysis (`pipeline/`, `analysis/`):** parse → validate → load/quarantine; apply
   batch QC, duplicate rule (RPD vs. LOR), per-cell LOR adequacy, and exceedances.
5. **Reporting (`report/`):** auditable compliance and operational decision-support report +
   companion walkthrough notebook.

**v2, regulated ML & governance** (pick one first):

- **ML vs rules:** train a triage classifier on synthetic review decisions and compare it against
  deterministic QC rules on precision, recall, calibration, and every disagreement—including
  explicit false-negative risk analysis.
- **Drift and anomaly detection** on QC samples over time, with alerts.

**v3, audited SQL agent bridge:**

- Connect `Russells_BaseAgent` (Jack's read-only SQL MCP analyst) to answer verifiable, logged
  decision-support questions over the `reporting` views.

### Open questions

- [ ] Which exact BC EMS/EnMoDs open-data slice and analyte subset (e.g., Arsenic, Lead,
      Manganese, Copper, Nitrate, Turbidity) best anchor v1 offline fixtures and live download?
- [ ] What specific SQL/BI/governance skills show up most in `russells-scout`'s BC Health Authority
      Phase 5 requirements report?
- [ ] Should v1 include a lightweight marimo dashboard alongside SQL views and the compliance report?
- [ ] Which decisions should stay strictly rule-based versus assisted by ML triage?

---

## Getting started

**Codespaces:** open the repo in a Codespace. The devcontainer starts Python and Postgres,
installs dependencies with uv and loads `db/schema.sql`. Then:

```bash
uv run pytest
```

**Locally:** install [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync --all-groups
docker compose -f .devcontainer/docker-compose.yml up -d db
DATABASE_URL=postgresql://lab:lab@localhost:5432/lab uv run pytest -v
DATABASE_URL=postgresql://lab:lab@localhost:5432/lab uv run python -m labpipe.report.cli --reset-schema
```

To run against a BC EMS / EnMoDs water-quality CSV export instead of the seeded synthetic generator,
pass `--bc-ems-csv path/to/export.csv` (see `tests/fixtures/bc_ems_sample.csv` for the expected
column structure).

## Ground rules

- **Public open data + synthetic QC only.** No employer, client, or private clinical results—even anonymized.
- **Nothing copied.** Every file is written from scratch from public methods and public guidelines.
- **Generic names.** No employer, client, product, system or instrument identifiers.
- `.gitignore` blocks spreadsheet, database and instrument data file types as a safety net.
