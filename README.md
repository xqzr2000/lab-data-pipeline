# Lab data pipeline

**From raw lab results to decisions people can trust, in Python and PostgreSQL.**

I'm Russell. I bring 15 years of analytical-lab experience: reviewing instrument data, checking batch
quality control, comparing results with regulations, and automating that work with VBA and SQL. This
project puts that experience into a tested pipeline for public-health water data.

**Start here:** [walkthrough notebook](notebooks/01_v1_walkthrough.ipynb) ·
[design decisions](docs/decisions.md) · [architecture](docs/architecture.md) ·
[glossary](docs/glossary.md) for non-chemists

## What I bring on day one

| From 15 years in the lab | Where to see it here |
|---|---|
| **Knowing when a QC result means something.** Near the detection limit, a percent difference between duplicates fails good data, so the rule has to change. | [Decision 2](docs/decisions.md), [`qc_rules.py`](src/labpipe/analysis/qc_rules.py) |
| **Reading detection limits correctly.** "Not detected" isn't the same as "safe" when the test couldn't see low enough. | [Decision 3](docs/decisions.md), [`qc_rules.py`](src/labpipe/analysis/qc_rules.py) |
| **Comparing results with regulations.** The right limit, in the right unit, for the right kind of sample. | [`guidelines.py`](src/labpipe/pipeline/guidelines.py), [Decision 7](docs/decisions.md) |
| **Protecting data quality.** Bad rows are set aside with a reason, not dropped or guessed at. | [Decision 4](docs/decisions.md), [`ingest.py`](src/labpipe/pipeline/ingest.py) |
| **Seeing where lab work gets stuck.** Turnaround time split into analysis, review and release, with the cost of reruns. | [SQL views](db/schema.sql), [walkthrough](notebooks/01_v1_walkthrough.ipynb) |

**One example.** The drinking-water limit for lead is 0.005 mg/L. A diluted sample comes back as
"less than 0.010". Counting that as a pass would be wrong, because the test couldn't have seen a
result just over the limit. The pipeline marks it *inconclusive* and flags it for follow-up.

## What it does

```mermaid
flowchart LR
    A[Lab or monitoring results] --> B[raw<br/>stored before any checks]
    B --> C{Checks}
    C -->|valid| D[validated<br/>units, detection limits, guidelines]
    C -->|problem| E[quarantine<br/>with a reason]
    D --> F[reporting<br/>SQL views]
    E --> F
    F --> G[Compliance and<br/>turnaround report]
```

Built with PostgreSQL 16, Python, SQL views ready for BI tools, automated tests on every change, and
an audit log of each load.

## Where it stands

- **Works today:** the full path from raw rows to report, on made-up lab data with deliberate errors,
  against published Health Canada drinking-water guidelines.
- **Next:** calculate each batch's pass or fail from its QC checks (it's an input for now), then load
  a real BC water-quality download.
- **Later:** compare machine learning with fixed QC rules. See the [roadmap](docs/roadmap.md).

## How it's built

I set the direction, make the lab and data decisions, and approve every change. AI coding agents
write most of the code under that direction, and automated tests check it.

Everything is written from scratch from public methods, public guidelines and synthetic data. It
contains no proprietary, confidential or clinical information.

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
pass `--bc-ems-csv path/to/export.csv` and `--source-license` (see `tests/fixtures/bc_ems_sample.csv`
for the expected column structure; that file is made up). Batch QC, turnaround, region and matrix
stay empty unless the file states them.
