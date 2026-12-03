# lab-data-pipeline

> **Status: planning.** For now this README is the build plan. Edit it freely: sections get
> rewritten as the code lands, and it becomes the project README once v1 runs.

An analytical testing lab's data system, rebuilt on synthetic data: from sample login and raw
instrument output, through a LIMS-like database, to QC checks, regulatory comparisons and a
client report. After that comes v2: the machine learning I would add to it today.

## Why this exists

A testing lab turns physical samples (water, soil, ore, food) into numbers that people act on:
is this site contaminated, is this water safe to drink, does this shipment pass? Most of the
work between the instrument and the report is data work: parsing instrument output, validating
it, applying decision rules, running QC statistics and comparing results against regulations.

I designed and ran that layer for 15 years, in VBA and SQL. This repo rebuilds it in Python and
Postgres, on synthetic data, so the design and the reasoning can be shown in the open.

## What's real, what's reconstructed

| Real: from my lab work | Reconstructed: new for this repo |
|---|---|
| The problems the system had to solve | All code |
| The shape of the design and the decision rules | All data (synthetic) |
| The domain knowledge: QC, detection limits, regulations | The database schema, names and parameters |

Nothing here is copied from an employer: no code, data, documents, schemas, or client, product
or system names. Methods cited are public standard methods, and guideline values come from
public regulations. v2 is new work, not something done at the lab, and is labelled that way.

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
├── README.md               # this plan, later the project story
├── docs/
│   ├── raw-data.md         # Part A
│   ├── client-questions.md # Part B
│   ├── architecture.md     # the system, generalized
│   ├── decisions.md        # why it was designed this way
│   └── glossary.md         # LOR, RPD, CCV, LCS, MS/MSD… for non-chemists
├── db/
│   └── schema.sql          # LIMS-like schema, loaded when Postgres starts
├── src/labpipe/
│   ├── synth/              # synthetic data generator
│   ├── pipeline/           # parse instrument exports → validate → load
│   ├── analysis/           # peak selection, calibration, QC, flag and LOR rules
│   ├── report/             # client report
│   └── ml/                 # v2, new work
├── notebooks/              # companion walkthrough notebook
└── tests/
```

### Roadmap

**v0, the frame:** this structure, tooling, Postgres in Codespaces, one passing test.

**v1, the reconstruction** (GC-MS for organics, ICP-OES for metals):

1. Schema: samples, requested analyses and LORs, guidelines, batches, QC samples, results,
   qualifiers, review decisions.
2. `synth`: sample login and guideline tables (values from public regulations).
3. `synth`: ICP-OES result tables, then emission data.
4. `synth`: GC-MS chromatograms and result tables, with drift, bad injections, interference,
   transcription errors and inconsistent reviewer labels built in on purpose.
5. `pipeline`: parse → validate → load.
6. `analysis`: peak selection, calibration and batch QC.
7. `analysis` + `report`: duplicate rule, LOR logic, exceedances, the client report.
8. Companion notebook.

**v1.x:** LC-MS/MS and ICP-MS, following the same pattern.

**v2, what I'd add today** (pick one first):

- **ML vs rules:** train a classifier on the synthetic review decisions and compare it with the
  rule set on precision and recall, listing every disagreement.
- **Drift and anomaly detection** on QC samples over time, with alerts.
- *(later)* An agent that answers lab questions in SQL over the schema.

### Open questions

- [ ] Interference removal: which techniques go in (collision/reaction cell, chemical
      pretreatment, cleanup…)?
- [ ] Which decisions did the code make, and which did an analyst make?
- [ ] Which human labels were stored in the database, and which lived only on paper or in
      people's heads?
- [ ] How consistent were reviewers with each other?
- [ ] Which public guideline sets to model (e.g. CCME, BC CSR, Health Canada drinking water)?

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
DATABASE_URL=postgresql://lab:lab@localhost:5432/lab uv run pytest
```

## Ground rules

- **Synthetic data only.** No real results, even anonymized.
- **Nothing copied.** Every file is written from scratch.
- **Generic names.** No employer, client, product, system or instrument identifiers.
- `.gitignore` blocks spreadsheet, database and instrument data file types as a safety net.
